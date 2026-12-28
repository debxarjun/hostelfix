from datetime import datetime, timedelta
from io import BytesIO
from pathlib import Path

from PIL import Image

import pytest

from app import create_app
from db import connect
from hostelfix_ai import _decode, inspect_image, validate_image
from repair_verification import compare_repair


@pytest.fixture
def app(tmp_path):
    return create_app({
        "TESTING": True,
        "SECRET_KEY": "test-session-secret",
        "DB_DRIVER": "sqlite",
        "DATABASE_PATH": str(tmp_path / "hostelfix-test.db"),
        "UPLOAD_FOLDER": str(tmp_path / "uploads"),
    })


@pytest.fixture
def client(app):
    return app.test_client()


def csrf(client):
    with client.session_transaction() as session:
        token = session.get("csrf_token")
    if not token:
        client.get("/login")
        with client.session_transaction() as session:
            token = session["csrf_token"]
    return token


def post(client, url, data=None, **kwargs):
    payload = {"csrf_token": csrf(client)}
    payload.update(data or {})
    return client.post(url, data=payload, **kwargs)


def login(client, email, password="HostelFix@123"):
    with client.session_transaction() as session:
        already_signed_in = bool(session.get("user_id"))
    if already_signed_in:
        post(client, "/logout", follow_redirects=True)
    client.get("/login")
    return post(client, "/login", {"email": email, "password": password}, follow_redirects=True)


def make_complaint(client, **overrides):
    values = {
        "category": "Plumbing", "title": "Sink pipe leak", "description": "Water is dripping steadily below the sink.",
        "block_name": "A Block", "location_type": "ROOM", "room_number": "204", "severity": "Moderate",
    }
    values.update(overrides)
    return post(client, "/complaints/new", values, follow_redirects=True)


def png_bytes(color=(180, 180, 180)):
    stream = BytesIO()
    Image.new("RGB", (320, 240), color).save(stream, format="PNG")
    stream.seek(0)
    return stream


def get_db(app):
    return connect(app.config)


def test_student_registration_and_login_and_invalid_credentials(client):
    client.get("/login")
    bad = post(client, "/login", {"email": "no-one@campus.demo", "password": "wrong"}, follow_redirects=True)
    assert b"Email or password is incorrect" in bad.data
    response = post(client, "/register", {
        "name": "New Student", "email": "new@student.demo", "password": "newstudent123",
        "phone": "5550001", "block_name": "C Block", "room_number": "302",
    }, follow_redirects=True)
    assert b"account is ready" in response.data
    response = login(client, "new@student.demo", "newstudent123")
    assert b"Student overview" in response.data


def test_complaint_validation_priority_and_common_area_duplicate(client):
    login(client, "mira@student.hostelfix.demo")
    missing = post(client, "/complaints/new", {"category": "", "title": "", "description": "", "block_name": "", "location_type": "ROOM", "room_number": "", "severity": ""}, follow_redirects=True)
    assert b"Choose a valid complaint category" in missing.data
    response = make_complaint(client, category="Plumbing", title="Laundry pipe leak", block_name="B Block",
                              location_type="COMMON", room_number="", location_detail="Laundry area",
                              severity="", severity_common="Severe")
    assert b"similar open complaint" in response.data
    db = get_db(client.application)
    try:
        row = db.execute("SELECT priority,status FROM complaints WHERE title=?", ("Laundry pipe leak",)).fetchone()
        assert row == {"priority": "High", "status": "Submitted"}
    finally:
        db.close()


def test_assignment_repair_evidence_warden_approval_and_feedback(client, app):
    login(client, "aarav@student.hostelfix.demo")
    response = make_complaint(client, title="Room furniture repair", category="Furniture", severity="Minor")
    assert b"submitted at low priority" in response.data
    db = get_db(app)
    try:
        complaint = db.execute("SELECT id FROM complaints WHERE title=?", ("Room furniture repair",)).fetchone()
        technician = db.execute("SELECT id FROM users WHERE email=?", ("neha@hostelfix.demo",)).fetchone()
        cid = complaint["id"]
    finally:
        db.close()
    login(client, "warden@hostelfix.demo")
    assigned = post(client, f"/admin/complaints/{cid}/assign", {"staff_id": str(technician["id"])}, follow_redirects=True)
    assert b"Complaint assigned to Neha Plumber" in assigned.data
    login(client, "neha@hostelfix.demo")
    started = post(client, f"/complaints/{cid}/status", {"status": "In Progress"}, follow_redirects=True)
    assert b"Complaint marked in progress" in started.data
    denied = post(client, f"/complaints/{cid}/status", {"status": "Resolved", "resolution_notes": "Replaced the worn pipe connection."})
    assert denied.status_code == 403
    submitted = post(client, f"/complaints/{cid}/repair-submissions", {
        "notes": "Replaced and checked the worn pipe connection.",
        "image": (png_bytes((190, 190, 190)), "after.png"),
    }, content_type="multipart/form-data", follow_redirects=True)
    assert b"Repair evidence submitted" in submitted.data
    db = get_db(app)
    try:
        submission_id = db.execute("SELECT id FROM repair_submissions WHERE complaint_id=?", (cid,)).fetchone()["id"]
        verification = db.execute("SELECT outcome FROM repair_verifications WHERE submission_id=?", (submission_id,)).fetchone()
        assert verification["outcome"] == "VERIFICATION INCONCLUSIVE"
    finally:
        db.close()
    login(client, "warden@hostelfix.demo")
    rework = post(client, f"/admin/repair-submissions/{submission_id}/decision", {
        "decision": "rework", "comment": "Please add a closer photo of the repaired joint.",
    }, follow_redirects=True)
    assert b"Rework requested; complaint remains open" in rework.data
    db = get_db(app)
    try:
        assert db.execute("SELECT status FROM complaints WHERE id=?", (cid,)).fetchone()["status"] == "In Progress"
    finally:
        db.close()
    login(client, "neha@hostelfix.demo")
    resubmitted = post(client, f"/complaints/{cid}/repair-submissions", {
        "notes": "Added a closer photo after rechecking the joint.",
        "image": (png_bytes((185, 185, 185)), "after-second.png"),
    }, content_type="multipart/form-data", follow_redirects=True)
    assert b"Repair evidence submitted" in resubmitted.data
    db = get_db(app)
    try:
        submission_id = db.execute("SELECT id FROM repair_submissions WHERE complaint_id=? ORDER BY id DESC LIMIT 1", (cid,)).fetchone()["id"]
    finally:
        db.close()
    login(client, "warden@hostelfix.demo")
    approved = post(client, f"/admin/repair-submissions/{submission_id}/decision", {
        "decision": "approve", "comment": "Reviewed the submitted after-repair photo and technician notes.",
    }, follow_redirects=True)
    assert b"Repair approved and complaint closed" in approved.data
    login(client, "aarav@student.hostelfix.demo")
    feedback = post(client, f"/complaints/{cid}/feedback", {"rating": "5", "comment": "Quick repair."}, follow_redirects=True)
    assert b"Thank you for rating" in feedback.data


def test_escalation_rules_and_notification(client, app):
    db = get_db(app)
    try:
        db.execute("UPDATE settings SET setting_value='1' WHERE setting_key='sla_high'")
        db.execute("UPDATE complaints SET created_at=? WHERE id=1", ((datetime.now()-timedelta(hours=3)).isoformat(sep=" "),))
        db.commit()
    finally:
        db.close()
    login(client, "warden@hostelfix.demo")
    response = client.get("/dashboard")
    assert b"Overdue" in response.data
    db = get_db(app)
    try:
        row = db.execute("SELECT overdue_at FROM complaints WHERE id=1").fetchone()
        notification = db.execute("SELECT id FROM notifications WHERE user_id=3 AND complaint_id=1 AND message LIKE '%passed its high priority deadline%' LIMIT 1").fetchone()
        assert row["overdue_at"] is not None
        assert notification is not None
    finally:
        db.close()


def test_role_access_filter_and_csv_report(client):
    login(client, "aarav@student.hostelfix.demo")
    assert client.get("/admin/users").status_code == 403
    assert client.get("/admin/reports.csv").status_code == 403
    assert client.get("/dashboard?search=wifi").status_code == 200
    login(client, "warden@hostelfix.demo")
    report = client.get("/admin/reports.csv")
    assert report.status_code == 200
    assert b"Complaint ID,Title,Category" in report.data
    assert client.get("/admin/users").status_code == 200


def test_warden_dashboard_shows_live_command_center_metrics(client, app):
    login(client, "warden@hostelfix.demo")
    response = client.get("/dashboard")
    assert response.status_code == 200
    assert b"Infrastructure command centre" in response.data
    assert b"Block-wise workload" in response.data
    assert b"Technician workload" in response.data
    assert b"LIVE DATABASE" in response.data
    db = get_db(app)
    try:
        total = db.execute("SELECT COUNT(*) AS n FROM complaints").fetchone()["n"]
        assert f"<strong>{total}</strong>".encode() in response.data
    finally:
        db.close()
    filtered = client.get("/dashboard?block=A%20Block")
    assert filtered.status_code == 200
    assert b"Weak Wi-Fi in room" in filtered.data


def test_csrf_required_for_mutations(client):
    client.get("/login")
    response = client.post("/login", data={"email": "warden@hostelfix.demo", "password": "HostelFix@123"})
    assert response.status_code == 400


def test_student_can_cancel_only_unassigned_complaint_and_sees_profile(client, app):
    login(client, "aarav@student.hostelfix.demo")
    assert client.get("/profile").status_code == 200
    assert client.get("/notifications").status_code == 200
    response = make_complaint(client, title="Loose window latch", category="Other", severity="Minor")
    assert response.status_code == 200
    db = get_db(app)
    try:
        cid = db.execute("SELECT id FROM complaints WHERE title=?", ("Loose window latch",)).fetchone()["id"]
    finally:
        db.close()
    cancelled = post(client, f"/complaints/{cid}/cancel", follow_redirects=True)
    assert b"Complaint cancelled" in cancelled.data
    login(client, "mira@student.hostelfix.demo")
    assert client.get(f"/complaints/{cid}").status_code == 403


def test_admin_priority_sla_and_people_management(client, app):
    login(client, "warden@hostelfix.demo")
    override = post(client, "/admin/complaints/1/priority", {"priority": "Low"}, follow_redirects=True)
    assert b"Priority updated to Low" in override.data
    page = client.get("/admin/settings")
    assert page.status_code == 200 and b"Response deadlines" in page.data
    saved = post(client, "/admin/settings", {"sla_high": "10", "sla_medium": "24", "sla_low": "48"}, follow_redirects=True)
    assert b"Escalation deadlines saved" in saved.data
    created = post(client, "/admin/users", {
        "action": "create", "name": "New Technician", "email": "new.tech@hostelfix.demo",
        "password": "ChangeMe123", "role": "technician", "skill_area": "Furniture",
    }, follow_redirects=True)
    assert b"Technician account created" in created.data
    db = get_db(app)
    try:
        row = db.execute("SELECT role FROM users WHERE email=?", ("new.tech@hostelfix.demo",)).fetchone()
        assert row["role"] == "technician"
    finally:
        db.close()


def test_complaint_image_upload_is_scoped_to_complaint_owner(client, app):
    login(client, "aarav@student.hostelfix.demo")
    values = {
        "category": "Other", "title": "Door closer is loose", "description": "The door swings shut too quickly.",
        "block_name": "A Block", "location_type": "ROOM", "room_number": "204", "severity": "Moderate",
        "image": (png_bytes(), "issue.png"),
    }
    response = post(client, "/complaints/new", values, content_type="multipart/form-data", follow_redirects=True)
    assert response.status_code == 200
    db = get_db(app)
    try:
        row = db.execute("SELECT id,image_path FROM complaints WHERE title=?", ("Door closer is loose",)).fetchone()
        cid, filename = row["id"], row["image_path"].replace("uploads/", "")
    finally:
        db.close()
    assert client.get(f"/uploads/{filename}").status_code == 200
    login(client, "mira@student.hostelfix.demo")
    assert client.get(f"/uploads/{filename}").status_code == 404
    assert client.get(f"/complaints/{cid}").status_code == 403


def test_responsive_breakpoint_is_present():
    css = (create_app.__globals__["ROOT"] / "static" / "styles.css").read_text(encoding="utf-8")
    assert "@media(max-width:720px)" in css
    assert "@media(max-width:450px)" in css
    assert ".menu-open .sidebar" in css


def test_image_validation_rejects_fake_image_and_inspection_does_not_fake_model(tmp_path):
    class Upload:
        def __init__(self, content): self.stream = BytesIO(content)

    valid, _ = validate_image(Upload(png_bytes().getvalue()))
    invalid, _ = validate_image(Upload(b"this is not a PNG"))
    assert valid is True
    assert invalid is False
    path = tmp_path / "photo.png"
    path.write_bytes(png_bytes().getvalue())
    report = inspect_image(path, tmp_path, model_path=tmp_path / "missing.onnx")
    assert report["status"] == "unavailable"
    assert report["detections"] == []
    assert "not found" in report["message"]


def test_repair_comparison_reports_inconclusive_without_stable_features(tmp_path):
    before = tmp_path / "before.png"
    after = tmp_path / "after.png"
    Image.new("RGB", (240, 240), (120, 120, 120)).save(before)
    Image.new("RGB", (240, 240), (180, 180, 180)).save(after)
    report = compare_repair(before, after, "Furniture")
    assert report["outcome"] == "VERIFICATION INCONCLUSIVE"
    assert report["aligned"] is False
    assert report["before_quality"]["mean_gray_0_255"] == 120


def test_aligned_repair_comparison_saves_review_images(tmp_path):
    import cv2
    import numpy as np

    rng = np.random.default_rng(4)
    pixels = rng.integers(0, 256, size=(320, 320, 3), dtype=np.uint8)
    after_pixels = pixels.copy()
    cv2.rectangle(after_pixels, (100, 100), (150, 150), (255, 255, 255), thickness=-1)
    before, after = tmp_path / "before.png", tmp_path / "after.png"
    Image.fromarray(pixels).save(before)
    Image.fromarray(after_pixels).save(after)
    report = compare_repair(before, after, "Furniture", roi_box=[70, 70, 180, 180])
    assert report["aligned"] is True
    assert report["analysis_region"] == "model-proposed defect bounding box"
    assert report["edge_iou"] is not None
    assert report["aligned_after_path"] and report["difference_path"]
    assert (tmp_path / Path(report["aligned_after_path"]).name).is_file()
    assert (tmp_path / Path(report["difference_path"]).name).is_file()


def test_plumbing_repair_comparison_always_requires_physical_inspection(tmp_path):
    before = tmp_path / "before.png"
    after = tmp_path / "after.png"
    Image.new("RGB", (240, 240), (120, 120, 120)).save(before)
    Image.new("RGB", (240, 240), (180, 180, 180)).save(after)
    report = compare_repair(before, after, "Plumbing")
    assert report["physical_check_required"] is True
    assert report["outcome"] == "PHYSICAL INSPECTION REQUIRED"


def test_yolov8_decoder_returns_only_real_configured_class_boxes():
    import numpy as np
    # One YOLO output: center (320,320), 120x100 box, wall-crack score .91.
    raw = np.array([[[320.0], [320.0], [120.0], [100.0], [0.91], [0.09]]], dtype=np.float32)
    detections = _decode(raw, "yolo_v8", ["wall crack", "water seepage"], 0.25,
                         1.0, 0.0, 0.0, 640, 640)
    assert detections == [{"class_name": "wall crack", "class_group": "Other",
                           "confidence": 0.91, "box_xyxy": [260, 270, 380, 370]}]


def test_infrastructure_map_uses_live_complaint_data(client):
    login(client, "warden@hostelfix.demo")
    response = client.get("/admin/infrastructure")
    assert response.status_code == 200
    assert b"Infrastructure map" in response.data
    assert b"Room order is schematic" in response.data
    assert b"Room history" in response.data
    assert client.get("/static/infrastructure.css").status_code == 200
    filtered = client.get("/admin/infrastructure?block=A%20Block&category=Wi-Fi%20%2F%20Internet")
    assert filtered.status_code == 200
    assert b"Room 204" in filtered.data


def test_student_can_preview_image_and_get_explicit_unavailable_result(client):
    login(client, "aarav@student.hostelfix.demo")
    response = post(client, "/complaints/inspect", {
        "image": (png_bytes(), "preview.png"),
    }, content_type="multipart/form-data")
    assert response.status_code == 200
    body = response.get_json()
    assert body["status"] == "unavailable"
    assert body["detections"] == []
    assert "manual inspection" in body["message"]


def test_electrical_issue_is_critical_with_explainable_assessment(client, app):
    login(client, "aarav@student.hostelfix.demo")
    response = make_complaint(client, category="Electricity", title="Damaged outlet sparks",
                              description="The socket cover is cracked and sparks when used.", severity="Minor")
    assert response.status_code == 200
    db = get_db(app)
    try:
        row = db.execute("""SELECT c.priority,a.urgency_level,a.reasons_json FROM complaints c
            JOIN maintenance_assessments a ON a.complaint_id=c.id WHERE c.title=?""",
            ("Damaged outlet sparks",)).fetchone()
        assert row["urgency_level"] == "CRITICAL"
        assert row["priority"] == "High"
        assert "Electrical complaints" in row["reasons_json"]
    finally:
        db.close()


def test_plumbing_repair_needs_recorded_physical_check_before_approval(client, app):
    login(client, "aarav@student.hostelfix.demo")
    make_complaint(client, title="Shared bathroom pipe leak", category="Plumbing", severity="Moderate")
    db = get_db(app)
    try:
        cid = db.execute("SELECT id FROM complaints WHERE title=?", ("Shared bathroom pipe leak",)).fetchone()["id"]
        technician = db.execute("SELECT id FROM users WHERE email=?", ("neha@hostelfix.demo",)).fetchone()["id"]
    finally:
        db.close()
    login(client, "warden@hostelfix.demo")
    post(client, f"/admin/complaints/{cid}/assign", {"staff_id": str(technician)})
    login(client, "neha@hostelfix.demo")
    post(client, f"/complaints/{cid}/status", {"status": "In Progress"})
    submitted = post(client, f"/complaints/{cid}/repair-submissions", {
        "notes": "Replaced the pipe seal and cleaned the surrounding area.",
        "image": (png_bytes(), "pipe-after.png"),
    }, content_type="multipart/form-data", follow_redirects=True)
    assert b"Repair evidence submitted" in submitted.data
    db = get_db(app)
    try:
        submission_id = db.execute("SELECT id FROM repair_submissions WHERE complaint_id=?", (cid,)).fetchone()["id"]
        outcome = db.execute("SELECT outcome FROM repair_verifications WHERE submission_id=?", (submission_id,)).fetchone()["outcome"]
        assert outcome == "PHYSICAL INSPECTION REQUIRED"
    finally:
        db.close()
    login(client, "warden@hostelfix.demo")
    refused = post(client, f"/admin/repair-submissions/{submission_id}/decision", {
        "decision": "approve", "comment": "The uploaded photos look acceptable to me.",
    }, follow_redirects=True)
    assert b"Confirm in the form that a physical inspection was completed" in refused.data
    db = get_db(app)
    try:
        assert db.execute("SELECT status FROM complaints WHERE id=?", (cid,)).fetchone()["status"] == "In Progress"
    finally:
        db.close()
    approved = post(client, f"/admin/repair-submissions/{submission_id}/decision", {
        "decision": "approve", "physical_check_confirmed": "yes",
        "comment": "Physically checked the fixture and confirmed there is no active leak.",
    }, follow_redirects=True)
    assert b"Repair approved and complaint closed" in approved.data
