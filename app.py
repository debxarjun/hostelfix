"""HostelFix - a demonstrable hostel maintenance and complaint application."""
from __future__ import annotations

import csv
import io
import os
import secrets
import threading
import time
import uuid
from datetime import datetime
from functools import wraps
from pathlib import Path

from flask import (Flask, abort, flash, g, make_response, redirect, render_template,
                   request, send_from_directory, session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename

import db as database
from services import find_duplicates, priority_for, record_status, refresh_overdue


ROOT = Path(__file__).resolve().parent
CATEGORIES = ("Electricity", "Plumbing", "Wi-Fi / Internet", "Furniture", "Cleaning", "Other")
STATUSES = ("Submitted", "Assigned", "In Progress", "Resolved", "Cancelled")
SEVERITIES = ("Minor", "Moderate", "Severe")
PRIORITIES = ("Low", "Medium", "High")
ALLOWED_IMAGE_EXTENSIONS = {"png", "jpg", "jpeg", "webp"}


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
        UPLOAD_FOLDER=os.environ.get("UPLOAD_FOLDER") or str(ROOT / "static" / "uploads"),
        MAX_CONTENT_LENGTH=5 * 1024 * 1024,
    )
    if test_config:
        app.config.update(test_config)
    Path(app.config["UPLOAD_FOLDER"]).mkdir(parents=True, exist_ok=True)
    database.initialize(app.config)

    @app.before_request
    def load_user_and_update_deadlines():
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

        filters = {key: request.args.get(key, "").strip() for key in ("status", "category", "priority", "search", "from", "to")}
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
        return render_template("dashboard.html", complaints=complaints, counts=counts, overdue=overdue,
                               active_students=active_students, duplicate_ids=duplicate_ids, filters=filters,
                               category_counts=category_counts, max_category=max_category,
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
            if errors:
                for error in errors: flash(error, "error")
                return render_template("complaint_new.html", student_profile=student)
            block = block or student["block_name"] or ""
            if location_type == "ROOM":
                location_detail = f"Room {room}"
            if upload and upload.filename:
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
        return render_template("complaint_detail.html", complaint=complaint, history=history, feedback=feedback,
                               staff=staff, assignment=assignment, duplicates=duplicates)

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
            allowed = assignment and ((complaint["status"] == "Assigned" and next_status == "In Progress") or (complaint["status"] == "In Progress" and next_status == "Resolved"))
        else:
            allowed = g.user["role"] == "admin" and complaint["status"] not in ("Resolved","Cancelled") and next_status in ("Assigned","In Progress","Resolved","Cancelled")
        if not allowed or next_status not in STATUSES:
            abort(403)
        if next_status == "Resolved" and len(note) < 5:
            flash("Add a short resolution note before closing this complaint.", "error")
            return redirect(url_for("complaint_detail", complaint_id=complaint_id))
        record_status(get_db(), complaint, g.user["id"], next_status, note or f"Status changed to {next_status}")
        if next_status == "Resolved":
            get_db().execute("UPDATE complaints SET resolution_notes=? WHERE id=?", (note,complaint_id))
            get_db().execute("UPDATE complaint_assignments SET ended_at=? WHERE complaint_id=? AND ended_at IS NULL", (now_string(),complaint_id))
        get_db().commit()
        flash(f"Complaint marked {next_status.lower()}.", "success")
        return redirect(url_for("complaint_detail", complaint_id=complaint_id))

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

    @app.route("/uploads/<path:filename>")
    @login_required
    def uploaded_image(filename):
        complaint = get_db().execute("SELECT * FROM complaints WHERE image_path=?", (f"uploads/{filename}",)).fetchone()
        if not complaint or not can_view(complaint): abort(404)
        return send_from_directory(app.config["UPLOAD_FOLDER"],filename)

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
    return bool(get_db().execute("SELECT id FROM complaint_assignments WHERE complaint_id=? AND staff_id=?",(complaint["id"],g.user["id"])).fetchone())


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
