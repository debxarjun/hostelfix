from datetime import datetime, timedelta
from io import BytesIO

import pytest

from app import create_app
from db import connect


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


def test_assignment_technician_status_and_resolution_feedback(client, app):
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
    resolved = post(client, f"/complaints/{cid}/status", {"status": "Resolved", "resolution_notes": "Replaced the worn pipe connection."}, follow_redirects=True)
    assert b"Complaint marked resolved" in resolved.data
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
        "image": (BytesIO(b"not-a-real-image-but-an-allowed-demo-upload"), "issue.png"),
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
