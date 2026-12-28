"""HostelFix - a demonstrable hostel maintenance and complaint application."""
from __future__ import annotations

import csv
import base64
import io
import json
import os
import secrets
import threading
import time
import uuid
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from functools import wraps
from pathlib import Path

from flask import (Flask, abort, flash, g, make_response, redirect, render_template,
                   request, send_from_directory, session, url_for, jsonify)
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename

import db as database
from services import find_duplicates, priority_for, record_status, refresh_overdue
from hostelfix_ai import inspect_image, validate_image
from maintenance_intelligence import assess_complaint, store_assessment
from repair_verification import compare_repair


ROOT = Path(__file__).resolve().parent
CATEGORIES = ("Electricity", "Plumbing", "Wi-Fi / Internet", "Furniture", "Cleaning", "Other")
STATUSES = ("Submitted", "Assigned", "In Progress", "Resolved", "Cancelled")
SEVERITIES = ("Minor", "Moderate", "Severe")
PRIORITIES = ("Low", "Medium", "High")
ALLOWED_IMAGE_EXTENSIONS = {"png", "jpg", "jpeg", "webp"}


def format_local_datetime(value, display_timezone):
    """Display naive UTC database timestamps in the hostel's local timezone."""
    if value is None or value == "":
        return ""
    try:
        parsed = value if isinstance(value, datetime) else datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return str(value)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    local = parsed.astimezone(display_timezone)
    return f"{local.strftime('%d %b %Y').lstrip('0')}, {local.strftime('%H:%M')} {local.tzname()}"


def create_app(test_config=None):
    app = Flask(__name__)
    instance = ROOT / "instance"
    instance.mkdir(exist_ok=True)
    production = os.environ.get("APP_ENV", "development").strip().lower() == "production"
    secret_key = os.environ.get("HOSTELFIX_SECRET")
    if production and not secret_key:
        raise RuntimeError("Set HOSTELFIX_SECRET before starting HostelFix in production.")
    app.config.update(
        SECRET_KEY=secret_key or "replace-this-secret-before-deployment",
        SESSION_COOKIE_SECURE=production,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        DB_DRIVER=os.environ.get("DB_DRIVER", "sqlite"),
        DATABASE_PATH=os.environ.get("HOSTELFIX_DATABASE", str(instance / "hostelfix.db")),
        DB_HOST=os.environ.get("DB_HOST") or os.environ.get("MYSQLHOST", "127.0.0.1"),
        DB_PORT=os.environ.get("DB_PORT") or os.environ.get("MYSQLPORT", "3306"),
        DB_USER=os.environ.get("DB_USER") or os.environ.get("MYSQLUSER", "root"),
        DB_PASSWORD=os.environ.get("DB_PASSWORD") or os.environ.get("MYSQLPASSWORD", ""),
        DB_NAME=os.environ.get("DB_NAME") or os.environ.get("MYSQLDATABASE", "hostelfix"),
        SEED_DEMO_DATA=os.environ.get("SEED_DEMO_DATA", "1").strip().lower() in {"1", "true", "yes", "on"},
        BOOTSTRAP_ADMIN_EMAIL=os.environ.get("BOOTSTRAP_ADMIN_EMAIL", "").strip().lower(),
        BOOTSTRAP_ADMIN_PASSWORD=os.environ.get("BOOTSTRAP_ADMIN_PASSWORD", ""),
        BOOTSTRAP_ADMIN_NAME=os.environ.get("BOOTSTRAP_ADMIN_NAME", "Hostel Warden").strip(),
        UPLOAD_FOLDER=os.environ.get("UPLOAD_FOLDER") or str(instance / "uploads"),
        MAX_CONTENT_LENGTH=5 * 1024 * 1024,
        DISPLAY_TIMEZONE=os.environ.get("HOSTELFIX_TIMEZONE", "Asia/Kolkata").strip() or "Asia/Kolkata",
    )
    if test_config:
        app.config.update(test_config)
    display_timezone = ZoneInfo(app.config["DISPLAY_TIMEZONE"])
    app.add_template_filter(lambda value: format_local_datetime(value, display_timezone), "local_datetime")
    Path(app.config["UPLOAD_FOLDER"]).mkdir(parents=True, exist_ok=True)
    database.initialize(app.config)

    @app.before_request
    def load_user_and_update_deadlines():
        if request.path.startswith("/static/uploads/"):
            abort(404)
        g.user = None
        user_id = session.get("user_id")
        if user_id:
            g.user = get_db().execute("SELECT * FROM users WHERE id=? AND is_active=1", (user_id,)).fetchone()
            if not g.user:
                session.clear()
            else:
                refresh_overdue(get_db())
        if request.method == "POST" and request.endpoint != "static":
            if not session.get("csrf_token") or request.form.get("csrf_token") != session.get("csrf_token"):
                abort(400, "Your form session expired. Reload the page and try again.")

    @app.teardown_appcontext
    def close_db(_error=None):
        db = g.pop("db", None)
        if db:
            db.close()

    @app.context_processor
    def template_context():
        unread = 0
        if getattr(g, "user", None):
            unread = get_db().execute("SELECT COUNT(*) AS n FROM notifications WHERE user_id=? AND is_read=0", (g.user["id"],)).fetchone()["n"]
        return {"current_user": getattr(g, "user", None), "unread_notifications": unread,
                "csrf_token": csrf_token, "categories": CATEGORIES, "statuses": STATUSES,
                "priorities": PRIORITIES, "severities": SEVERITIES}

    @app.errorhandler(413)
    def too_large(_error):
        flash("That image is too large. Please choose an image under 5 MB.", "error")
        return redirect(request.referrer or url_for("complaint_new"))

    @app.route("/")
    def index():
        return redirect(url_for("dashboard" if g.user else "login"))

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if g.user:
            return redirect(url_for("dashboard"))
        if request.method == "POST":
            email = request.form.get("email", "").strip().lower()
            password = request.form.get("password", "")
            user = get_db().execute("SELECT * FROM users WHERE lower(email)=lower(?)", (email,)).fetchone()
            if user and user["is_active"] and check_password_hash(user["password_hash"], password):
                session.clear()
                session["user_id"] = user["id"]
                flash(f"Welcome back, {user['name'].split()[0]}.", "success")
                return redirect(url_for("dashboard"))
            flash("Email or password is incorrect, or this account is inactive.", "error")
        return render_template("login.html")

    @app.route("/register", methods=["GET", "POST"])
    def register():
        if g.user:
            return redirect(url_for("dashboard"))
        if request.method == "POST":
            name, email = request.form.get("name", "").strip(), request.form.get("email", "").strip().lower()
            password, phone = request.form.get("password", ""), request.form.get("phone", "").strip()
            block, room = request.form.get("block_name", "").strip(), request.form.get("room_number", "").strip()
            errors = []
            if len(name) < 2: errors.append("Enter your full name.")
            if "@" not in email or len(email) > 190: errors.append("Enter a valid email address.")
            if len(password) < 8: errors.append("Use a password with at least 8 characters.")
            if not block or not room: errors.append("Enter your hostel block and room number.")
            if get_db().execute("SELECT id FROM users WHERE lower(email)=lower(?)", (email,)).fetchone(): errors.append("An account with that email already exists.")
            if errors:
                for error in errors: flash(error, "error")
                return render_template("register.html")
            db = get_db()
            now = now_string()
            result = db.execute("INSERT INTO users (name,email,password_hash,role,phone,is_active,created_at) VALUES (?,?,?,?,?,?,?)",
                                (name,email,generate_password_hash(password),"student",phone,1,now))
            db.execute("INSERT INTO students (user_id,block_name,room_number) VALUES (?,?,?)", (result.lastrowid,block,room))
            db.commit()
            flash("Your student account is ready. Please sign in.", "success")
            return redirect(url_for("login"))
        return render_template("register.html")

    @app.post("/logout")
    @login_required
    def logout():
        session.clear()
        flash("You have been signed out.", "success")
        return redirect(url_for("login"))

    @app.route("/dashboard")
    @login_required
    def dashboard():
        user = g.user
        if user["role"] == "student":
            complaints = get_db().execute("SELECT * FROM complaints WHERE student_id=? ORDER BY created_at DESC LIMIT 12", (user["id"],)).fetchall()
            counts = {row["status"]: row["n"] for row in get_db().execute("SELECT status,COUNT(*) AS n FROM complaints WHERE student_id=? GROUP BY status", (user["id"],)).fetchall()}
            return render_template("dashboard.html", complaints=complaints, counts=counts, page_title="Student overview")
        if user["role"] == "technician":
            complaints = get_db().execute("""SELECT c.*, s.name AS student_name FROM complaint_assignments a
                JOIN complaints c ON c.id=a.complaint_id JOIN users s ON s.id=c.student_id
                WHERE a.staff_id=? AND a.ended_at IS NULL AND c.status NOT IN ('Resolved','Cancelled')
                ORDER BY CASE c.priority WHEN 'High' THEN 0 WHEN 'Medium' THEN 1 ELSE 2 END,c.created_at""", (user["id"],)).fetchall()
            completed = get_db().execute("""SELECT COUNT(*) AS n FROM complaint_assignments a JOIN complaints c ON c.id=a.complaint_id
                WHERE a.staff_id=? AND c.status='Resolved'""", (user["id"],)).fetchone()["n"]
            counts = {"active": len(complaints), "completed": completed}
            return render_template("dashboard.html", complaints=complaints, counts=counts, page_title="My work")

        blocks = [row["block_name"] for row in get_db().execute(
            "SELECT DISTINCT block_name FROM complaints WHERE trim(block_name)<>'' ORDER BY block_name").fetchall()]
        filters = {key: request.args.get(key, "").strip() for key in ("status", "category", "priority", "search", "from", "to", "block")}
        if filters["block"] not in blocks:
            filters["block"] = ""
        where, params = [], []
        for key, column in (("status", "c.status"), ("category", "c.category"), ("priority", "c.priority")):
            if filters[key] and filters[key] in (STATUSES if key == "status" else CATEGORIES if key == "category" else PRIORITIES):
                where.append(f"{column}=?"); params.append(filters[key])
        if filters["search"]:
            where.append("(c.title LIKE ? OR c.block_name LIKE ? OR CAST(c.id AS CHAR) LIKE ? OR u.name LIKE ?)")
            term = f"%{filters['search']}%"; params.extend([term,term,term,term])
        if filters["from"]:
            where.append("date(c.created_at)>=date(?)"); params.append(filters["from"])
        if filters["to"]:
            where.append("date(c.created_at)<=date(?)"); params.append(filters["to"])
        if filters["block"]:
            where.append("c.block_name=?"); params.append(filters["block"])
        query = """SELECT c.*,u.name AS student_name,staff.name AS technician_name FROM complaints c
            JOIN users u ON u.id=c.student_id LEFT JOIN complaint_assignments a ON a.id=(
              SELECT a2.id FROM complaint_assignments a2 WHERE a2.complaint_id=c.id AND a2.ended_at IS NULL ORDER BY a2.assigned_at DESC LIMIT 1)
            LEFT JOIN users staff ON staff.id=a.staff_id"""
        if where: query += " WHERE " + " AND ".join(where)
        query += " ORDER BY CASE WHEN c.overdue_at IS NOT NULL THEN 0 ELSE 1 END, c.created_at DESC"
        complaints = get_db().execute(query, params).fetchall()
        duplicate_ids = set()
        for complaint in complaints:
            if find_duplicates(get_db(), complaint, complaint["id"]): duplicate_ids.add(complaint["id"])
        counts = {row["status"]: row["n"] for row in get_db().execute("SELECT status,COUNT(*) AS n FROM complaints GROUP BY status").fetchall()}
        category_counts = {row["category"]: row["n"] for row in get_db().execute("SELECT category,COUNT(*) AS n FROM complaints GROUP BY category").fetchall()}
        max_category = max(category_counts.values(), default=0)
        overdue = get_db().execute("SELECT COUNT(*) AS n FROM complaints WHERE overdue_at IS NOT NULL AND status NOT IN ('Resolved','Cancelled')").fetchone()["n"]
        active_students = get_db().execute("SELECT COUNT(*) AS n FROM users WHERE role='student' AND is_active=1").fetchone()["n"]
        critical_count = get_db().execute("""SELECT COUNT(*) AS n FROM complaints c JOIN maintenance_assessments a ON a.complaint_id=c.id
            WHERE a.urgency_level='CRITICAL' AND c.status NOT IN ('Resolved','Cancelled')""").fetchone()["n"]
        pending_reviews = get_db().execute("""SELECT COUNT(*) AS n FROM repair_submissions r LEFT JOIN repair_decisions d
            ON d.id=(SELECT MAX(d2.id) FROM repair_decisions d2 WHERE d2.submission_id=r.id)
            WHERE d.id IS NULL""").fetchone()["n"]
        db = get_db()
        total_complaints = db.execute("SELECT COUNT(*) AS n FROM complaints").fetchone()["n"]
        high_open = db.execute("SELECT COUNT(*) AS n FROM complaints WHERE priority='High' AND status NOT IN ('Resolved','Cancelled')").fetchone()["n"]
        pending_maintenance = db.execute("SELECT COUNT(*) AS n FROM complaints WHERE status IN ('Submitted','Assigned','In Progress')").fetchone()["n"]
        block_distribution = db.execute("""SELECT c.block_name,COUNT(*) AS total,
            SUM(CASE WHEN c.status NOT IN ('Resolved','Cancelled') THEN 1 ELSE 0 END) AS open,
            SUM(CASE WHEN a.urgency_level='CRITICAL' AND c.status NOT IN ('Resolved','Cancelled') THEN 1 ELSE 0 END) AS critical
            FROM complaints c LEFT JOIN maintenance_assessments a ON a.id=(
              SELECT MAX(a2.id) FROM maintenance_assessments a2 WHERE a2.complaint_id=c.id)
            GROUP BY c.block_name ORDER BY total DESC,c.block_name""").fetchall()
        max_block_count = max((int(row["total"] or 0) for row in block_distribution), default=0)
        technician_workload = db.execute("""SELECT u.id,u.name,m.skill_area,
            COUNT(DISTINCT CASE WHEN c.status NOT IN ('Resolved','Cancelled') AND a.ended_at IS NULL THEN c.id END) AS active,
            COUNT(DISTINCT CASE WHEN c.status='Resolved' THEN c.id END) AS completed
            FROM users u LEFT JOIN maintenance_staff m ON m.user_id=u.id
            LEFT JOIN complaint_assignments a ON a.staff_id=u.id
            LEFT JOIN complaints c ON c.id=a.complaint_id
            WHERE u.role='technician' AND u.is_active=1
            GROUP BY u.id,u.name,m.skill_area ORDER BY completed DESC,active DESC,u.name""").fetchall()
        resolution_rows = db.execute("""SELECT c.created_at,MIN(h.created_at) AS resolved_at
            FROM complaints c JOIN complaint_history h ON h.complaint_id=c.id AND h.new_status='Resolved'
            GROUP BY c.id,c.created_at""").fetchall()
        resolution_hours = []
        for row in resolution_rows:
            try:
                started = datetime.fromisoformat(str(row["created_at"]).replace("Z", "+00:00"))
                ended = datetime.fromisoformat(str(row["resolved_at"]).replace("Z", "+00:00"))
                elapsed = (ended - started).total_seconds() / 3600
                if elapsed >= 0:
                    resolution_hours.append(elapsed)
            except (TypeError, ValueError):
                continue
        from datetime import timedelta
        since = (datetime.now() - timedelta(days=30)).isoformat(sep=" ", timespec="seconds")
        recurring_locations = db.execute("""SELECT COUNT(*) AS n FROM (
            SELECT 1 FROM complaints WHERE created_at>=?
            GROUP BY block_name,location_type,lower(location_detail),category HAVING COUNT(*)>=2
            ) recurring_locations""", (since,)).fetchone()["n"]
        ai_stats = db.execute("""SELECT COUNT(*) AS total,
            SUM(CASE WHEN status='ready' THEN 1 ELSE 0 END) AS model_ready
            FROM ai_inspections""").fetchone()
        verification_rows = db.execute("""SELECT v.outcome,COUNT(*) AS n FROM repair_verifications v
            JOIN (SELECT submission_id,MAX(id) AS latest_id FROM repair_verifications GROUP BY submission_id) latest
              ON latest.latest_id=v.id GROUP BY v.outcome""").fetchall()
        verification_counts = {row["outcome"]: int(row["n"] or 0) for row in verification_rows}
        ai_total = int(ai_stats["total"] or 0)
        ai_ready = int(ai_stats["model_ready"] or 0)
        metrics = {
            "total": int(total_complaints or 0), "high_open": int(high_open or 0),
            "pending_maintenance": int(pending_maintenance or 0),
            "average_resolution_hours": round(sum(resolution_hours) / len(resolution_hours), 1) if resolution_hours else None,
            "resolved_sample_size": len(resolution_hours), "recurring_locations": int(recurring_locations or 0),
            "ai_total": ai_total, "ai_ready": ai_ready, "ai_unavailable": ai_total - ai_ready,
            "verification_counts": verification_counts,
            "verification_total": sum(verification_counts.values()),
        }
        return render_template("dashboard.html", complaints=complaints, counts=counts, overdue=overdue,
                               active_students=active_students, duplicate_ids=duplicate_ids, filters=filters,
                               category_counts=category_counts, max_category=max_category,
                               critical_count=critical_count, pending_reviews=pending_reviews,
                               blocks=blocks, block_distribution=block_distribution,
                               max_block_count=max_block_count, technician_workload=technician_workload,
                               metrics=metrics,
                               page_title="Warden overview")

    @app.route("/complaints/new", methods=["GET", "POST"])
    @role_required("student")
    def complaint_new():
        student = get_db().execute("SELECT block_name,room_number FROM students WHERE user_id=?", (g.user["id"],)).fetchone()
        if request.method == "POST":
            category = request.form.get("category", "")
            title = request.form.get("title", "").strip()
            description = request.form.get("description", "").strip()
            block = request.form.get("block_name", "").strip()
            location_type = request.form.get("location_type", "ROOM")
            room = request.form.get("room_number", "").strip()
            location_detail = request.form.get("location_detail", "").strip()
            severity = request.form.get("severity_common" if location_type == "COMMON" else "severity", "")
            errors = []
            if category not in CATEGORIES: errors.append("Choose a valid complaint category.")
            if not 4 <= len(title) <= 160: errors.append("The title must be 4 to 160 characters.")
            if len(description) < 10: errors.append("Add at least 10 characters describing the problem.")
            if not block: errors.append("Enter the hostel block.")
            if location_type not in ("ROOM", "COMMON"): errors.append("Choose a valid location type.")
            if location_type == "ROOM" and not room: errors.append("Enter the room number.")
            if location_type == "COMMON" and not location_detail: errors.append("Describe the common area, such as '2nd floor corridor'.")
            if severity not in SEVERITIES: errors.append("Choose the issue severity.")
            upload = request.files.get("image")
            image_path = None
            if upload and upload.filename:
                safe_name = secure_filename(upload.filename)
                extension = safe_name.rsplit(".",1)[-1].lower() if "." in safe_name else ""
                if extension not in ALLOWED_IMAGE_EXTENSIONS: errors.append("Upload a PNG, JPG, JPEG, or WEBP image.")
                else:
                    valid_image, _ = validate_image(upload)
                    if not valid_image: errors.append("The selected file is not a readable PNG, JPG, or WEBP image.")
            if errors:
                for error in errors: flash(error, "error")
                return render_template("complaint_new.html", student_profile=student)
            block = block or student["block_name"] or ""
            if location_type == "ROOM":
                location_detail = f"Room {room}"
            if upload and upload.filename:
                valid_image, image_format = validate_image(upload)
                extension = {"JPEG": "jpg", "PNG": "png", "WEBP": "webp"}.get(image_format, extension)
                saved = f"{uuid.uuid4().hex}.{extension}"
                upload.save(Path(current_app_upload_folder()) / saved)
                image_path = f"uploads/{saved}"
            priority = priority_for(category, severity)
            record = {"category":category,"block_name":block,"location_type":location_type,"location_detail":location_detail}
            duplicates = find_duplicates(get_db(), record)
            now = now_string()
            result = get_db().execute("""INSERT INTO complaints (student_id,category,title,description,block_name,location_type,
                room_number,location_detail,severity,priority,status,image_path,created_at,updated_at)
                VALUES (?,?,?,?,?,?,?,?,?,?,?, ?,?,?)""",
                (g.user["id"],category,title,description,block,location_type,room if location_type=="ROOM" else None,
                 location_detail,severity,priority,"Submitted",image_path,now,now))
            complaint_id = result.lastrowid
            complaint_row = get_db().execute("SELECT * FROM complaints WHERE id=?", (complaint_id,)).fetchone()
            assessment = assess_complaint(get_db(), complaint_row)
            priority = assessment["legacy_priority"]
            get_db().execute("UPDATE complaints SET priority=? WHERE id=?", (priority, complaint_id))
            store_assessment(get_db(), complaint_row, assessment, now)
            if image_path:
                inspection = inspect_image(Path(current_app_upload_folder()) / image_path.replace("uploads/", ""), current_app_upload_folder())
                get_db().execute("""INSERT INTO ai_inspections
                    (complaint_id,image_path,annotated_path,status,model_name,model_version,report_json,created_at)
                    VALUES (?,?,?,?,?,?,?,?)""",
                    (complaint_id, image_path, inspection.get("annotated_path"), inspection["status"],
                     inspection.get("model_name"), inspection.get("model_version"),
                     json.dumps(inspection, ensure_ascii=False), now))
            if assessment["urgency_level"] == "CRITICAL":
                for admin in get_db().execute("SELECT id FROM users WHERE role='admin' AND is_active=1").fetchall():
                    get_db().execute("INSERT INTO notifications (user_id,complaint_id,message,created_at) VALUES (?,?,?,?)",
                                     (admin["id"], complaint_id, f"Critical electrical complaint #{complaint_id} requires immediate review.", now))
            get_db().execute("INSERT INTO complaint_history (complaint_id,changed_by,old_status,new_status,note,created_at) VALUES (?,?,?,?,?,?)",
                             (complaint_id,g.user["id"],None,"Submitted","Complaint submitted",now))
            for admin in get_db().execute("SELECT id FROM users WHERE role='admin' AND is_active=1").fetchall():
                get_db().execute("INSERT INTO notifications (user_id,complaint_id,message,created_at) VALUES (?,?,?,?)",
                                 (admin["id"],complaint_id,f"New {category.lower()} complaint #{complaint_id} submitted.",now))
            get_db().commit()
            if duplicates:
                flash(f"Complaint #{complaint_id} submitted at {priority.lower()} priority. There are {len(duplicates)} similar open complaint(s) at this location; the warden can review them.", "warning")
            else:
                flash(f"Complaint #{complaint_id} submitted at {priority.lower()} priority.", "success")
            return redirect(url_for("complaint_detail", complaint_id=complaint_id))
        return render_template("complaint_new.html", student_profile=student)

    @app.post("/complaints/inspect")
    @role_required("student")
    def complaint_inspect_preview():
        upload = request.files.get("image")
        valid_image, image_format = validate_image(upload) if upload and upload.filename else (False, None)
        if not valid_image:
            return jsonify({"status": "error", "message": "Choose a readable PNG, JPG, or WEBP image under 5 MB."}), 400
        extension = {"JPEG": "jpg", "PNG": "png", "WEBP": "webp"}[image_format]
        token = uuid.uuid4().hex
        saved = f"preview-{token}.{extension}"
        preview_path = Path(current_app_upload_folder()) / saved
        annotated_path = None
        try:
            upload.save(preview_path)
            report = inspect_image(preview_path, current_app_upload_folder())
            if report.get("annotated_path"):
                annotated_path = Path(current_app_upload_folder()) / report["annotated_path"].replace("uploads/", "")
                report["annotated_preview"] = "data:image/jpeg;base64," + base64.b64encode(annotated_path.read_bytes()).decode("ascii")
                annotated_path.unlink(missing_ok=True)
            report["annotated_path"] = None
            return jsonify(report)
        finally:
            preview_path.unlink(missing_ok=True)
            if annotated_path:
                annotated_path.unlink(missing_ok=True)

    @app.route("/complaints/<int:complaint_id>")
    @login_required
    def complaint_detail(complaint_id):
        complaint = complaint_with_people(complaint_id)
        if not can_view(complaint): abort(403)
        history = get_db().execute("SELECT h.*,u.name AS actor_name FROM complaint_history h JOIN users u ON u.id=h.changed_by WHERE h.complaint_id=? ORDER BY h.created_at DESC,h.id DESC", (complaint_id,)).fetchall()
        feedback = get_db().execute("SELECT * FROM feedback WHERE complaint_id=?", (complaint_id,)).fetchone()
        staff = get_db().execute("SELECT u.id,u.name,m.skill_area FROM maintenance_staff m JOIN users u ON u.id=m.user_id WHERE u.is_active=1 ORDER BY u.name").fetchall() if g.user["role"] == "admin" else []
        assignment = get_db().execute("SELECT a.*,u.name AS staff_name FROM complaint_assignments a JOIN users u ON u.id=a.staff_id WHERE a.complaint_id=? AND a.ended_at IS NULL ORDER BY a.assigned_at DESC LIMIT 1", (complaint_id,)).fetchone()
        duplicates = find_duplicates(get_db(), complaint, complaint_id)
        assessment = get_db().execute("SELECT * FROM maintenance_assessments WHERE complaint_id=?", (complaint_id,)).fetchone()
        if assessment:
            assessment = dict(assessment)
            assessment["reasons"] = json.loads(assessment.pop("reasons_json"))
        inspection = get_db().execute("SELECT * FROM ai_inspections WHERE complaint_id=? ORDER BY id DESC LIMIT 1", (complaint_id,)).fetchone()
        if inspection:
            inspection = dict(inspection)
            inspection["report"] = json.loads(inspection.pop("report_json"))
        repairs = get_db().execute("""SELECT r.*,u.name AS technician_name,v.outcome,v.report_json,
            d.decision,d.comment AS decision_comment,d.created_at AS decision_at
            FROM repair_submissions r JOIN users u ON u.id=r.technician_id
            LEFT JOIN repair_verifications v ON v.id=(SELECT MAX(v2.id) FROM repair_verifications v2 WHERE v2.submission_id=r.id)
            LEFT JOIN repair_decisions d ON d.id=(SELECT MAX(d2.id) FROM repair_decisions d2 WHERE d2.submission_id=r.id)
            WHERE r.complaint_id=? ORDER BY r.created_at DESC,r.id DESC""", (complaint_id,)).fetchall()
        repair_items = []
        for item in repairs:
            value = dict(item)
            value["report"] = json.loads(value.pop("report_json")) if value.get("report_json") else None
            repair_items.append(value)
        return render_template("complaint_detail.html", complaint=complaint, history=history, feedback=feedback,
                               staff=staff, assignment=assignment, duplicates=duplicates,
                               assessment=assessment, inspection=inspection, repairs=repair_items)

    @app.post("/complaints/<int:complaint_id>/cancel")
    @role_required("student")
    def complaint_cancel(complaint_id):
        complaint = complaint_with_people(complaint_id)
        if complaint["student_id"] != g.user["id"]: abort(403)
        assigned = get_db().execute("SELECT id FROM complaint_assignments WHERE complaint_id=? AND ended_at IS NULL", (complaint_id,)).fetchone()
        if complaint["status"] != "Submitted" or assigned:
            flash("Only complaints that have not been assigned can be cancelled.", "error")
        else:
            record_status(get_db(), complaint, g.user["id"], "Cancelled", "Cancelled by student before assignment")
            get_db().commit()
            flash("Complaint cancelled.", "success")
        return redirect(url_for("complaint_detail", complaint_id=complaint_id))

    @app.post("/complaints/<int:complaint_id>/feedback")
    @role_required("student")
    def complaint_feedback(complaint_id):
        complaint = complaint_with_people(complaint_id)
        if complaint["student_id"] != g.user["id"]: abort(403)
        rating = request.form.get("rating", "")
        comment = request.form.get("comment", "").strip()
        if complaint["status"] != "Resolved" or get_db().execute("SELECT id FROM feedback WHERE complaint_id=?", (complaint_id,)).fetchone():
            flash("Feedback is available once per resolved complaint.", "error")
        elif rating not in ("1","2","3","4","5"):
            flash("Choose a rating from 1 to 5 stars.", "error")
        else:
            get_db().execute("INSERT INTO feedback (complaint_id,student_id,rating,comment,created_at) VALUES (?,?,?,?,?)",
                             (complaint_id,g.user["id"],int(rating),comment,now_string()))
            get_db().commit()
            flash("Thank you for rating the maintenance service.", "success")
        return redirect(url_for("complaint_detail", complaint_id=complaint_id))

    @app.post("/admin/complaints/<int:complaint_id>/assign")
    @role_required("admin")
    def complaint_assign(complaint_id):
        complaint = complaint_with_people(complaint_id)
        staff_id = request.form.get("staff_id", type=int)
        staff = get_db().execute("SELECT u.id,u.name FROM users u JOIN maintenance_staff m ON m.user_id=u.id WHERE u.id=? AND u.is_active=1", (staff_id,)).fetchone() if staff_id else None
        if not staff or complaint["status"] in ("Resolved","Cancelled"):
            flash("Choose an active technician and an open complaint.", "error")
        else:
            now = now_string()
            get_db().execute("UPDATE complaint_assignments SET ended_at=? WHERE complaint_id=? AND ended_at IS NULL", (now,complaint_id))
            get_db().execute("INSERT INTO complaint_assignments (complaint_id,staff_id,assigned_by,assigned_at) VALUES (?,?,?,?)", (complaint_id,staff_id,g.user["id"],now))
            if complaint["status"] == "Submitted":
                record_status(get_db(), complaint, g.user["id"], "Assigned", f"Assigned to {staff['name']}")
            else:
                get_db().execute("INSERT INTO complaint_history (complaint_id,changed_by,old_status,new_status,note,created_at) VALUES (?,?,?,?,?,?)",
                                 (complaint_id,g.user["id"],complaint["status"],complaint["status"],f"Reassigned to {staff['name']}",now))
            get_db().execute("INSERT INTO notifications (user_id,complaint_id,message,created_at) VALUES (?,?,?,?)",
                             (staff_id,complaint_id,f"Complaint #{complaint_id} was assigned to you.",now))
            get_db().commit()
            flash(f"Complaint assigned to {staff['name']}.", "success")
        return redirect(url_for("complaint_detail", complaint_id=complaint_id))

    @app.post("/admin/complaints/<int:complaint_id>/priority")
    @role_required("admin")
    def complaint_priority(complaint_id):
        complaint = complaint_with_people(complaint_id)
        priority = request.form.get("priority")
        if priority not in PRIORITIES:
            flash("Choose a valid priority.", "error")
        else:
            get_db().execute("UPDATE complaints SET priority=?,updated_at=? WHERE id=?", (priority,now_string(),complaint_id))
            get_db().execute("INSERT INTO complaint_history (complaint_id,changed_by,old_status,new_status,note,created_at) VALUES (?,?,?,?,?,?)",
                             (complaint_id,g.user["id"],complaint["status"],complaint["status"],f"Priority manually changed to {priority}",now_string()))
            get_db().commit()
            flash(f"Priority updated to {priority}.", "success")
        return redirect(url_for("complaint_detail", complaint_id=complaint_id))

    @app.post("/complaints/<int:complaint_id>/status")
    @login_required
    def complaint_status(complaint_id):
        complaint = complaint_with_people(complaint_id)
        next_status = request.form.get("status", "")
        note = request.form.get("resolution_notes", "").strip()
        if g.user["role"] == "technician":
            assignment = get_db().execute("SELECT id FROM complaint_assignments WHERE complaint_id=? AND staff_id=? AND ended_at IS NULL", (complaint_id,g.user["id"])).fetchone()
            allowed = assignment and complaint["status"] == "Assigned" and next_status == "In Progress"
        else:
            allowed = g.user["role"] == "admin" and complaint["status"] not in ("Resolved","Cancelled") and next_status in ("In Progress","Cancelled")
        if not allowed or next_status not in STATUSES:
            abort(403)
        record_status(get_db(), complaint, g.user["id"], next_status, note or f"Status changed to {next_status}")
        if next_status in ("Cancelled",):
            get_db().execute("UPDATE complaint_assignments SET ended_at=? WHERE complaint_id=? AND ended_at IS NULL", (now_string(),complaint_id))
        get_db().commit()
        flash(f"Complaint marked {next_status.lower()}.", "success")
        return redirect(url_for("complaint_detail", complaint_id=complaint_id))

    @app.post("/complaints/<int:complaint_id>/repair-submissions")
    @role_required("technician")
    def repair_submission(complaint_id):
        complaint = complaint_with_people(complaint_id)
        assigned = get_db().execute("SELECT id FROM complaint_assignments WHERE complaint_id=? AND staff_id=? AND ended_at IS NULL",
                                    (complaint_id, g.user["id"])).fetchone()
        upload = request.files.get("image")
        notes = request.form.get("notes", "").strip()
        if not assigned or complaint["status"] != "In Progress": abort(403)
        valid, image_format = validate_image(upload) if upload and upload.filename else (False, None)
        if not valid or len(notes) < 5:
            flash("Add a readable after-repair PNG, JPG, or WEBP image and at least five characters of work notes.", "error")
            return redirect(url_for("complaint_detail", complaint_id=complaint_id))
        extension = {"JPEG": "jpg", "PNG": "png", "WEBP": "webp"}[image_format]
        saved = f"repair-{uuid.uuid4().hex}.{extension}"
        upload.save(Path(current_app_upload_folder()) / saved)
        image_path = f"uploads/{saved}"
        now = now_string()
        result = get_db().execute("INSERT INTO repair_submissions (complaint_id,technician_id,image_path,notes,created_at) VALUES (?,?,?,?,?)",
                                  (complaint_id, g.user["id"], image_path, notes, now))
        submission_id = result.lastrowid
        original = get_db().execute("SELECT image_path FROM complaints WHERE id=?", (complaint_id,)).fetchone()
        if original["image_path"]:
            roi_box = None
            inspection = get_db().execute("SELECT report_json FROM ai_inspections WHERE complaint_id=? ORDER BY id DESC LIMIT 1", (complaint_id,)).fetchone()
            expected_group = complaint["category"] if complaint["category"] in {"Plumbing", "Electricity", "Other"} else None
            if inspection and expected_group:
                try:
                    detections = json.loads(inspection["report_json"]).get("detections", [])
                    relevant = [item for item in detections if item.get("class_group") == expected_group and item.get("box_xyxy")]
                    if relevant:
                        roi_box = max(relevant, key=lambda item: float(item.get("confidence", 0)))["box_xyxy"]
                except (TypeError, ValueError, KeyError, json.JSONDecodeError):
                    roi_box = None
            compare = compare_repair(Path(current_app_upload_folder()) / original["image_path"].replace("uploads/", ""),
                                     Path(current_app_upload_folder()) / saved, complaint["category"], roi_box=roi_box)
        else:
            compare = {"outcome": "VERIFICATION INCONCLUSIVE", "aligned": False,
                       "physical_check_required": complaint["category"] in {"Plumbing", "Electricity"},
                       "reason": "No original complaint photograph is available for comparison; warden review is required."}
            if compare["physical_check_required"]:
                compare["outcome"] = "PHYSICAL INSPECTION REQUIRED"
        get_db().execute("INSERT INTO repair_verifications (submission_id,outcome,report_json,created_at) VALUES (?,?,?,?)",
                         (submission_id, compare["outcome"], json.dumps(compare, ensure_ascii=False), now))
        get_db().execute("INSERT INTO complaint_history (complaint_id,changed_by,old_status,new_status,note,created_at) VALUES (?,?,?,?,?,?)",
                         (complaint_id, g.user["id"], complaint["status"], complaint["status"],
                          f"Repair evidence submitted; warden review pending. Assessment: {compare['outcome']}.", now))
        for admin in get_db().execute("SELECT id FROM users WHERE role='admin' AND is_active=1").fetchall():
            get_db().execute("INSERT INTO notifications (user_id,complaint_id,message,created_at) VALUES (?,?,?,?)",
                             (admin["id"], complaint_id, f"Repair evidence for complaint #{complaint_id} needs your review.", now))
        get_db().execute("INSERT INTO notifications (user_id,complaint_id,message,created_at) VALUES (?,?,?,?)",
                         (complaint["student_id"], complaint_id, f"The technician submitted repair evidence for complaint #{complaint_id}; warden review is pending.", now))
        get_db().commit()
        flash("Repair evidence submitted. The complaint stays open until the warden reviews it.", "success")
        return redirect(url_for("complaint_detail", complaint_id=complaint_id))

    @app.post("/admin/repair-submissions/<int:submission_id>/decision")
    @role_required("admin")
    def repair_decision(submission_id):
        submission = get_db().execute("SELECT r.*,c.status,c.student_id,c.id AS cid FROM repair_submissions r JOIN complaints c ON c.id=r.complaint_id WHERE r.id=?",
                                      (submission_id,)).fetchone()
        if not submission: abort(404)
        complaint = complaint_with_people(submission["cid"])
        if complaint["status"] in ("Resolved", "Cancelled"): abort(409)
        latest_submission = get_db().execute("SELECT id FROM repair_submissions WHERE complaint_id=? ORDER BY id DESC LIMIT 1", (submission["cid"],)).fetchone()
        if not latest_submission or latest_submission["id"] != submission_id: abort(409)
        decision = request.form.get("decision", "")
        comment = request.form.get("comment", "").strip()
        if decision not in {"approve", "rework", "physical_inspection"} or len(comment) < 5:
            flash("Choose a review action and add a comment of at least five characters.", "error")
            return redirect(url_for("complaint_detail", complaint_id=submission["cid"]))
        verification = get_db().execute("SELECT outcome FROM repair_verifications WHERE submission_id=? ORDER BY id DESC LIMIT 1", (submission_id,)).fetchone()
        prior_decision = get_db().execute("SELECT decision FROM repair_decisions WHERE submission_id=? ORDER BY id DESC LIMIT 1", (submission_id,)).fetchone()
        if decision == "approve" and prior_decision and prior_decision["decision"] == "rework":
            flash("Submit new repair evidence after a rework request before approval.", "error")
            return redirect(url_for("complaint_detail", complaint_id=submission["cid"]))
        if decision == "approve" and verification and verification["outcome"] == "PHYSICAL INSPECTION REQUIRED" and request.form.get("physical_check_confirmed") != "yes":
            flash("Confirm in the form that a physical inspection was completed before approving this repair.", "error")
            return redirect(url_for("complaint_detail", complaint_id=submission["cid"]))
        now = now_string()
        get_db().execute("INSERT INTO repair_decisions (submission_id,admin_id,decision,comment,created_at) VALUES (?,?,?,?,?)",
                         (submission_id, g.user["id"], decision, comment, now))
        if decision == "approve":
            record_status(get_db(), complaint, g.user["id"], "Resolved", f"Repair approved by warden: {comment}")
            get_db().execute("UPDATE complaints SET resolution_notes=? WHERE id=?", (comment, complaint["id"]))
            get_db().execute("UPDATE complaint_assignments SET ended_at=? WHERE complaint_id=? AND ended_at IS NULL", (now, complaint["id"]))
        elif decision == "rework":
            get_db().execute("INSERT INTO complaint_history (complaint_id,changed_by,old_status,new_status,note,created_at) VALUES (?,?,?,?,?,?)",
                             (complaint["id"], g.user["id"], complaint["status"], complaint["status"], f"Warden requested rework: {comment}", now))
        else:
            get_db().execute("INSERT INTO complaint_history (complaint_id,changed_by,old_status,new_status,note,created_at) VALUES (?,?,?,?,?,?)",
                             (complaint["id"], g.user["id"], complaint["status"], complaint["status"], f"Physical inspection requested: {comment}", now))
        get_db().execute("INSERT INTO notifications (user_id,complaint_id,message,created_at) VALUES (?,?,?,?)",
                         (complaint["student_id"], complaint["id"], f"Warden decision for complaint #{complaint['id']}: {decision.replace('_', ' ')}.", now))
        get_db().execute("INSERT INTO notifications (user_id,complaint_id,message,created_at) VALUES (?,?,?,?)",
                         (submission["technician_id"], complaint["id"], f"Warden decision for complaint #{complaint['id']}: {decision.replace('_', ' ')}.", now))
        get_db().commit()
        flash({"approve": "Repair approved and complaint closed.", "rework": "Rework requested; complaint remains open.",
               "physical_inspection": "Physical inspection recorded; complaint remains open."}[decision], "success")
        return redirect(url_for("complaint_detail", complaint_id=complaint["id"]))

    @app.route("/admin/users", methods=["GET", "POST"])
    @role_required("admin")
    def admin_users():
        if request.method == "POST":
            action = request.form.get("action")
            if action == "create":
                name,email,password = request.form.get("name","").strip(),request.form.get("email","").strip().lower(),request.form.get("password","")
                role = request.form.get("role","")
                phone = request.form.get("phone","").strip()
                skill = request.form.get("skill_area","").strip()
                if len(name)<2 or "@" not in email or len(password)<8 or role not in ("student","technician"):
                    flash("Enter a name, valid email, password of 8+ characters, and allowed role.","error")
                elif get_db().execute("SELECT id FROM users WHERE lower(email)=lower(?)",(email,)).fetchone():
                    flash("That email is already registered.","error")
                else:
                    result=get_db().execute("INSERT INTO users (name,email,password_hash,role,phone,is_active,created_at) VALUES (?,?,?,?,?,?,?)",
                        (name,email,generate_password_hash(password),role,phone,1,now_string()))
                    if role=="student":
                        get_db().execute("INSERT INTO students (user_id,block_name,room_number) VALUES (?,?,?)",(result.lastrowid,request.form.get("block_name","").strip(),request.form.get("room_number","").strip()))
                    else:
                        get_db().execute("INSERT INTO maintenance_staff (user_id,skill_area) VALUES (?,?)",(result.lastrowid,skill))
                    get_db().commit(); flash(f"{role.title()} account created.","success")
            elif action == "toggle":
                target=request.form.get("user_id",type=int)
                if target==g.user["id"]:
                    flash("You cannot deactivate your own warden account.","error")
                else:
                    get_db().execute("UPDATE users SET is_active=CASE is_active WHEN 1 THEN 0 ELSE 1 END WHERE id=? AND role IN ('student','technician')",(target,))
                    get_db().commit(); flash("Account status updated.","success")
            return redirect(url_for("admin_users"))
        users=get_db().execute("SELECT u.*,s.block_name,s.room_number,m.skill_area FROM users u LEFT JOIN students s ON s.user_id=u.id LEFT JOIN maintenance_staff m ON m.user_id=u.id ORDER BY CASE u.role WHEN 'admin' THEN 0 WHEN 'technician' THEN 1 ELSE 2 END,u.name").fetchall()
        return render_template("admin_users.html",users=users)

    @app.route("/admin/settings", methods=["GET", "POST"])
    @role_required("admin")
    def admin_settings():
        if request.method == "POST":
            values={"High":request.form.get("sla_high",""),"Medium":request.form.get("sla_medium",""),"Low":request.form.get("sla_low","")}
            if any(not value.isdigit() or not 1<=int(value)<=720 for value in values.values()):
                flash("Enter SLA deadlines from 1 to 720 hours.","error")
            else:
                for priority,hours in values.items():
                    key=f"sla_{priority.lower()}"
                    if get_db().execute("SELECT setting_key FROM settings WHERE setting_key=?",(key,)).fetchone():
                        get_db().execute("UPDATE settings SET setting_value=? WHERE setting_key=?",(hours,key))
                    else:
                        get_db().execute("INSERT INTO settings (setting_key,setting_value) VALUES (?,?)",(key,hours))
                get_db().commit(); flash("Escalation deadlines saved.","success")
            return redirect(url_for("admin_settings"))
        values={row["setting_key"]:row["setting_value"] for row in get_db().execute("SELECT setting_key,setting_value FROM settings").fetchall()}
        return render_template("admin_settings.html",sla={"High":values.get("sla_high","12"),"Medium":values.get("sla_medium","24"),"Low":values.get("sla_low","48")})

    @app.route("/notifications", methods=["GET", "POST"])
    @login_required
    def notifications():
        if request.method == "POST":
            if request.form.get("action")=="read_all":
                get_db().execute("UPDATE notifications SET is_read=1 WHERE user_id=?",(g.user["id"],))
            else:
                get_db().execute("UPDATE notifications SET is_read=1 WHERE id=? AND user_id=?",(request.form.get("notification_id",type=int),g.user["id"]))
            get_db().commit()
            return redirect(url_for("notifications"))
        items=get_db().execute("SELECT * FROM notifications WHERE user_id=? ORDER BY created_at DESC LIMIT 100",(g.user["id"],)).fetchall()
        return render_template("notifications.html",items=items)

    @app.route("/profile", methods=["GET", "POST"])
    @login_required
    def profile():
        student=get_db().execute("SELECT * FROM students WHERE user_id=?",(g.user["id"],)).fetchone()
        if request.method=="POST":
            name=request.form.get("name","").strip(); phone=request.form.get("phone","").strip()
            if len(name)<2:
                flash("Enter your full name.","error")
            else:
                get_db().execute("UPDATE users SET name=?,phone=? WHERE id=?",(name,phone,g.user["id"]))
                if student:
                    get_db().execute("UPDATE students SET block_name=?,room_number=? WHERE user_id=?",(request.form.get("block_name","").strip(),request.form.get("room_number","").strip(),g.user["id"]))
                get_db().commit(); flash("Profile saved.","success")
                return redirect(url_for("profile"))
        return render_template("profile.html",student=student)

    @app.route("/admin/reports.csv")
    @role_required("admin")
    def report_csv():
        rows=get_db().execute("""SELECT c.id,c.title,c.category,c.priority,c.status,c.block_name,c.location_detail,
            c.created_at,c.resolved_at,u.name AS student,u.email FROM complaints c JOIN users u ON u.id=c.student_id ORDER BY c.created_at DESC""").fetchall()
        output=io.StringIO(newline="")
        writer=csv.writer(output)
        writer.writerow(["Complaint ID","Title","Category","Priority","Status","Block","Location","Created","Resolved","Student","Student email"])
        for row in rows: writer.writerow([row[key] for key in ("id","title","category","priority","status","block_name","location_detail","created_at","resolved_at","student","email")])
        response=make_response("\ufeff"+output.getvalue())
        response.headers["Content-Type"]="text/csv; charset=utf-8"
        response.headers["Content-Disposition"]="attachment; filename=hostelfix-complaints.csv"
        return response

    @app.route("/admin/infrastructure")
    @role_required("admin")
    def admin_infrastructure():
        db = get_db()
        blocks = [row["block_name"] for row in db.execute("""SELECT DISTINCT block_name FROM students
            WHERE block_name IS NOT NULL AND trim(block_name)<>'' UNION SELECT DISTINCT block_name FROM complaints
            ORDER BY block_name""").fetchall()]
        selected_block = request.args.get("block", "").strip()
        if selected_block not in blocks:
            selected_block = blocks[0] if blocks else ""
        room_records = []
        if selected_block:
            room_records = db.execute("""SELECT room_number FROM students WHERE block_name=? AND room_number IS NOT NULL
                UNION SELECT room_number FROM complaints WHERE block_name=? AND room_number IS NOT NULL""",
                (selected_block, selected_block)).fetchall()
        room_names = sorted({str(row["room_number"]).strip() for row in room_records if str(row["room_number"]).strip()})
        selected_floor = request.args.get("floor", "").strip()
        floors = sorted({name[0] for name in room_names if len(name) >= 3 and name[0].isdigit()})
        if selected_floor and selected_floor not in floors:
            selected_floor = ""
        selected_category = request.args.get("category", "").strip()
        if selected_category not in CATEGORIES:
            selected_category = ""
        selected_urgency = request.args.get("urgency", "").strip().upper()
        urgencies = ("LOW", "MEDIUM", "HIGH", "CRITICAL")
        if selected_urgency not in urgencies:
            selected_urgency = ""
        all_complaints = db.execute("""SELECT c.*,a.urgency_level,
            (SELECT u.name FROM complaint_assignments ca JOIN users u ON u.id=ca.staff_id
             WHERE ca.complaint_id=c.id ORDER BY ca.assigned_at DESC LIMIT 1) AS technician_name
            FROM complaints c LEFT JOIN maintenance_assessments a ON a.id=(
              SELECT MAX(a2.id) FROM maintenance_assessments a2 WHERE a2.complaint_id=c.id)
            WHERE c.block_name=? AND c.room_number IS NOT NULL
            ORDER BY c.created_at DESC""", (selected_block,)).fetchall() if selected_block else []
        room_status = {room: {"room": room, "open": [], "history": [], "recent": None, "urgency": "LOW"} for room in room_names}
        for item in all_complaints:
            room = str(item["room_number"]).strip()
            if room not in room_status: continue
            room_status[room]["history"].append(item)
            if not room_status[room]["recent"]: room_status[room]["recent"] = item
            if item["status"] not in ("Resolved", "Cancelled"):
                room_status[room]["open"].append(item)
                urgency = item["urgency_level"] or item["priority"].upper()
                ranks = {"LOW": 0, "MEDIUM": 1, "HIGH": 2, "CRITICAL": 3}
                if ranks.get(urgency, 0) > ranks.get(room_status[room]["urgency"], 0): room_status[room]["urgency"] = urgency
        ranks = {"LOW": 0, "MEDIUM": 1, "HIGH": 2, "CRITICAL": 3}
        filter_active = bool(selected_category or selected_urgency)
        rooms = []
        for name, value in room_status.items():
            if selected_floor and (len(name) < 3 or name[0] != selected_floor):
                continue
            matching_open = [item for item in value["open"]
                             if (not selected_category or item["category"] == selected_category)
                             and (not selected_urgency or (item["urgency_level"] or item["priority"].upper()) == selected_urgency)]
            visible_open = matching_open if filter_active else value["open"]
            if filter_active and not visible_open:
                continue
            value["visible_open"] = visible_open
            value["visible_urgency"] = max(
                (item["urgency_level"] or item["priority"].upper() for item in visible_open),
                key=lambda urgency: ranks.get(urgency, 0), default="LOW")
            value["visible_recent"] = visible_open[0] if filter_active and visible_open else value["recent"]
            value["history"] = value["history"][:6]
            rooms.append(value)
        # Recurrence uses a rolling 30-day window and shows observed report counts only.
        from datetime import timedelta
        since = (datetime.now() - timedelta(days=30)).isoformat(sep=" ", timespec="seconds")
        recurring = db.execute("""SELECT block_name,location_detail,category,COUNT(*) AS reports,
            COUNT(DISTINCT student_id) AS students FROM complaints WHERE created_at>=?
            GROUP BY block_name,location_detail,category HAVING COUNT(*)>=2
            ORDER BY reports DESC,block_name,location_detail""", (since,)).fetchall()
        return render_template("admin_infrastructure.html", blocks=blocks, selected_block=selected_block,
                               floors=floors, selected_floor=selected_floor, rooms=rooms, recurring=recurring,
                               categories=CATEGORIES, urgencies=urgencies,
                               selected_category=selected_category, selected_urgency=selected_urgency,
                               filter_active=filter_active)

    @app.route("/uploads/<path:filename>")
    @login_required
    def uploaded_image(filename):
        stored_path = f"uploads/{filename}"
        complaint = get_db().execute("SELECT * FROM complaints WHERE image_path=?", (stored_path,)).fetchone()
        if not complaint:
            complaint = get_db().execute("""SELECT c.* FROM ai_inspections i JOIN complaints c ON c.id=i.complaint_id
                WHERE i.image_path=? OR i.annotated_path=? LIMIT 1""", (stored_path, stored_path)).fetchone()
        if not complaint:
            complaint = get_db().execute("""SELECT c.* FROM repair_submissions r JOIN complaints c ON c.id=r.complaint_id
                WHERE r.image_path=? LIMIT 1""", (stored_path,)).fetchone()
        if not complaint:
            complaint = get_db().execute("""SELECT c.* FROM repair_verifications v
                JOIN repair_submissions r ON r.id=v.submission_id JOIN complaints c ON c.id=r.complaint_id
                WHERE v.report_json LIKE ? LIMIT 1""", (f"%{stored_path}%",)).fetchone()
        if not complaint or not can_view(complaint): abort(404)
        directory = Path(app.config["UPLOAD_FOLDER"])
        if not (directory / filename).is_file():
            directory = ROOT / "static" / "uploads"  # guarded fallback for images uploaded by older releases
        return send_from_directory(directory,filename)

    return app


def get_db():
    if "db" not in g:
        g.db=database.connect(current_app_config())
    return g.db


def current_app_config():
    from flask import current_app
    return current_app.config


def current_app_upload_folder():
    from flask import current_app
    return current_app.config["UPLOAD_FOLDER"]


def csrf_token():
    if "csrf_token" not in session:
        session["csrf_token"]=secrets.token_urlsafe(24)
    return session["csrf_token"]


def now_string():
    return datetime.now().replace(microsecond=0).isoformat(sep=" ")


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not g.user: return redirect(url_for("login", next=request.path))
        return view(*args, **kwargs)
    return wrapped


def role_required(*roles):
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if not g.user: return redirect(url_for("login", next=request.path))
            if g.user["role"] not in roles: abort(403)
            return view(*args, **kwargs)
        return wrapped
    return decorator


def complaint_with_people(complaint_id):
    complaint=get_db().execute("SELECT c.*,u.name AS student_name,u.email AS student_email FROM complaints c JOIN users u ON u.id=c.student_id WHERE c.id=?",(complaint_id,)).fetchone()
    if not complaint: abort(404)
    return complaint


def can_view(complaint):
    if g.user["role"]=="admin": return True
    if g.user["role"]=="student": return complaint["student_id"]==g.user["id"]
    return bool(get_db().execute("SELECT id FROM complaint_assignments WHERE complaint_id=? AND staff_id=? AND ended_at IS NULL",(complaint["id"],g.user["id"])).fetchone())


from flask import current_app  # used only inside helper call paths
app=create_app()

def escalation_worker(flask_app, interval_seconds=60):
    """Check SLA deadlines periodically while the local Flask server is running."""
    while True:
        try:
            with flask_app.app_context():
                connection = database.connect(flask_app.config)
                try:
                    refresh_overdue(connection)
                finally:
                    connection.close()
        except Exception:
            flask_app.logger.exception("Background escalation check failed")
        time.sleep(interval_seconds)


if __name__ == "__main__":
    threading.Thread(target=escalation_worker, args=(app,), daemon=True, name="hostelfix-escalation").start()
    app.run(debug=os.environ.get("FLASK_DEBUG","0")=="1", port=int(os.environ.get("PORT",5000)), use_reloader=False)
