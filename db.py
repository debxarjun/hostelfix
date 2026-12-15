"""Small database adapter: SQLite for a quick demo, PyMySQL for MySQL."""
from __future__ import annotations

import os
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

import pymysql
from pymysql.cursors import DictCursor
from werkzeug.security import generate_password_hash


ROOT = Path(__file__).resolve().parent


class CursorResult:
    def __init__(self, cursor, sqlite=False):
        self.cursor = cursor
        self.sqlite = sqlite
        self.lastrowid = cursor.lastrowid
        self.rowcount = cursor.rowcount

    def fetchone(self):
        row = self.cursor.fetchone()
        if row is None:
            return None
        values = dict(row) if self.sqlite else row
        return {key: value.isoformat(sep=" ") if isinstance(value, datetime) else value for key, value in values.items()}

    def fetchall(self):
        rows = self.cursor.fetchall()
        values = [dict(row) for row in rows] if self.sqlite else rows
        return [{key: value.isoformat(sep=" ") if isinstance(value, datetime) else value for key, value in row.items()} for row in values]


class Database:
    def __init__(self, config):
        self.config = config
        self.driver = config.get("DB_DRIVER", "sqlite").lower()
        self.sqlite = self.driver == "sqlite"
        if self.sqlite:
            path = config["DATABASE_PATH"]
            Path(path).parent.mkdir(parents=True, exist_ok=True)
            self.connection = sqlite3.connect(path)
            self.connection.row_factory = sqlite3.Row
            self.connection.execute("PRAGMA foreign_keys = ON")
        elif self.driver == "mysql":
            self.connection = pymysql.connect(
                host=config.get("DB_HOST", "127.0.0.1"),
                port=int(config.get("DB_PORT", 3306)),
                user=config.get("DB_USER", "root"),
                password=config.get("DB_PASSWORD", ""),
                database=config.get("DB_NAME", "hostelfix"),
                charset="utf8mb4",
                cursorclass=DictCursor,
                autocommit=False,
            )
        else:
            raise ValueError("DB_DRIVER must be 'sqlite' or 'mysql'.")

    def execute(self, sql, params=()):
        if self.sqlite:
            cursor = self.connection.execute(sql, params)
            return CursorResult(cursor, sqlite=True)
        cursor = self.connection.cursor()
        cursor.execute(sql.replace("?", "%s"), params)
        return CursorResult(cursor)

    def commit(self):
        self.connection.commit()

    def rollback(self):
        self.connection.rollback()

    def close(self):
        self.connection.close()


def connect(config):
    return Database(config)


def initialize(config):
    db = connect(config)
    schema = ROOT / ("schema_sqlite.sql" if db.sqlite else "schema_mysql.sql")
    for statement in schema.read_text(encoding="utf-8").split(";"):
        statement = statement.strip()
        if not statement:
            continue
        if not db.sqlite and statement.lower().startswith(("create database", "use ")):
            # The MySQL connection already selected DB_NAME; schema bootstrap only needs table privileges.
            continue
        db.execute(statement)
    db.commit()
    try:
        if config.get("SEED_DEMO_DATA", True):
            seed_demo_data(db)
        else:
            ensure_bootstrap_admin(db, config)
    finally:
        db.close()


def ensure_bootstrap_admin(db, config):
    """Create the first production warden once, without inserting demo accounts."""
    admin = db.execute("SELECT id FROM users WHERE role='admin' AND is_active=1 LIMIT 1").fetchone()
    if admin:
        return

    email = config.get("BOOTSTRAP_ADMIN_EMAIL", "").strip().lower()
    password = config.get("BOOTSTRAP_ADMIN_PASSWORD", "")
    name = config.get("BOOTSTRAP_ADMIN_NAME", "Hostel Warden").strip() or "Hostel Warden"
    if not email or "@" not in email or len(password) < 12:
        raise RuntimeError(
            "No active warden exists. Set BOOTSTRAP_ADMIN_EMAIL and a unique "
            "BOOTSTRAP_ADMIN_PASSWORD of at least 12 characters."
        )
    existing = db.execute("SELECT id FROM users WHERE lower(email)=lower(?)", (email,)).fetchone()
    if existing:
        raise RuntimeError("The bootstrap warden email belongs to a non-admin account; choose another email.")

    now = datetime.now().replace(microsecond=0).isoformat(sep=" ")
    db.execute(
        "INSERT INTO users (name,email,password_hash,role,is_active,created_at) VALUES (?,?,?,?,?,?)",
        (name, email, generate_password_hash(password), "admin", 1, now),
    )
    db.commit()


def seed_demo_data(db):
    if db.execute("SELECT COUNT(*) AS total FROM users").fetchone()["total"]:
        return

    now = datetime.now().replace(microsecond=0)
    password = generate_password_hash("HostelFix@123")
    users = [
        ("Aarav Student", "aarav@student.hostelfix.demo", "student", "9876501001", 1),
        ("Mira Student", "mira@student.hostelfix.demo", "student", "9876501002", 1),
        ("Warden Demo", "warden@hostelfix.demo", "admin", "9876502000", 1),
        ("Rohan Electrician", "rohan@hostelfix.demo", "technician", "9876503001", 1),
        ("Neha Plumber", "neha@hostelfix.demo", "technician", "9876503002", 1),
    ]
    ids = []
    for name, email, role, phone, active in users:
        result = db.execute(
            "INSERT INTO users (name,email,password_hash,role,phone,is_active,created_at) VALUES (?,?,?,?,?,?,?)",
            (name, email, password, role, phone, active, now.isoformat(sep=" ")),
        )
        ids.append(result.lastrowid)
    db.execute("INSERT INTO students (user_id,block_name,room_number) VALUES (?, ?, ?)", (ids[0], "A Block", "204"))
    db.execute("INSERT INTO students (user_id,block_name,room_number) VALUES (?, ?, ?)", (ids[1], "B Block", "108"))
    db.execute("INSERT INTO maintenance_staff (user_id,skill_area) VALUES (?, ?)", (ids[3], "Electricity"))
    db.execute("INSERT INTO maintenance_staff (user_id,skill_area) VALUES (?, ?)", (ids[4], "Plumbing"))
    samples = [
        (ids[0], "Electricity", "Corridor light is sparking", "There are sparks from the second-floor corridor light near the stairs.", "A Block", "COMMON", None, "2nd floor corridor", "Severe", "High", "Submitted", 3),
        (ids[1], "Plumbing", "Leak near the laundry area", "Water is pooling around the shared laundry room pipe.", "B Block", "COMMON", None, "Laundry area", "Severe", "High", "In Progress", 4),
        (ids[0], "Wi-Fi / Internet", "Weak Wi-Fi in room", "The connection drops several times each evening.", "A Block", "ROOM", "204", "Room 204", "Moderate", "Medium", "Assigned", 3),
        (ids[1], "Furniture", "Desk drawer is loose", "The bottom drawer has come off its runner.", "B Block", "ROOM", "108", "Room 108", "Minor", "Low", "Resolved", 10),
        (ids[0], "Cleaning", "Common room needs cleaning", "The common room floor needs a routine clean.", "A Block", "COMMON", None, "Common room", "Minor", "Low", "Resolved", 30),
    ]
    complaint_ids = []
    for student, category, title, description, block, location_type, room, detail, severity, priority, status, age in samples:
        created = now - timedelta(hours=age)
        result = db.execute(
            """INSERT INTO complaints (student_id,category,title,description,block_name,location_type,room_number,
               location_detail,severity,priority,status,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (student, category, title, description, block, location_type, room, detail, severity, priority,
             status, created.isoformat(sep=" "), created.isoformat(sep=" ")),
        )
        cid = result.lastrowid
        complaint_ids.append(cid)
        db.execute(
            "INSERT INTO complaint_history (complaint_id,changed_by,old_status,new_status,note,created_at) VALUES (?,?,?,?,?,?)",
            (cid, student, None, "Submitted", "Complaint submitted", created.isoformat(sep=" ")),
        )
        if status not in ("Submitted", "Cancelled"):
            tech = ids[3] if category == "Electricity" else ids[4]
            db.execute("INSERT INTO complaint_assignments (complaint_id,staff_id,assigned_by,assigned_at) VALUES (?,?,?,?)",
                       (cid, tech, ids[2], (created + timedelta(minutes=20)).isoformat(sep=" ")))
        if status == "Resolved":
            resolved = created + timedelta(hours=2)
            db.execute("UPDATE complaints SET resolved_at=? WHERE id=?", (resolved.isoformat(sep=" "), cid))
            db.execute(
                "INSERT INTO complaint_history (complaint_id,changed_by,old_status,new_status,note,created_at) VALUES (?,?,?,?,?,?)",
                (cid, ids[2], "In Progress", "Resolved", "Work completed and checked", resolved.isoformat(sep=" ")),
            )
    db.execute("INSERT INTO feedback (complaint_id,student_id,rating,comment,created_at) VALUES (?,?,?,?,?)",
               (complaint_ids[3], ids[1], 5, "The desk was repaired quickly. Thank you!", (now-timedelta(hours=8)).isoformat(sep=" ")))
    for key, value in (("sla_high", "12"), ("sla_medium", "24"), ("sla_low", "48")):
        db.execute("INSERT INTO settings (setting_key,setting_value) VALUES (?,?)", (key, value))
    db.commit()
