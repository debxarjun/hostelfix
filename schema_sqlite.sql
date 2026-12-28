CREATE TABLE IF NOT EXISTS users (
 id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, email TEXT NOT NULL UNIQUE,
 password_hash TEXT NOT NULL, role TEXT NOT NULL CHECK(role IN ('student','admin','technician')),
 phone TEXT, is_active INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS students (
 user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE, block_name TEXT, room_number TEXT
);
CREATE TABLE IF NOT EXISTS maintenance_staff (
 user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE, skill_area TEXT
);
CREATE TABLE IF NOT EXISTS complaints (
 id INTEGER PRIMARY KEY AUTOINCREMENT, student_id INTEGER NOT NULL REFERENCES students(user_id),
 category TEXT NOT NULL, title TEXT NOT NULL, description TEXT NOT NULL, block_name TEXT NOT NULL,
 location_type TEXT NOT NULL CHECK(location_type IN ('ROOM','COMMON')), room_number TEXT, location_detail TEXT NOT NULL,
 severity TEXT NOT NULL CHECK(severity IN ('Minor','Moderate','Severe')),
 priority TEXT NOT NULL CHECK(priority IN ('Low','Medium','High')),
 status TEXT NOT NULL CHECK(status IN ('Submitted','Assigned','In Progress','Resolved','Cancelled')),
 image_path TEXT, resolution_notes TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
 resolved_at TEXT, overdue_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_complaints_status ON complaints(status);
CREATE INDEX IF NOT EXISTS idx_complaints_location ON complaints(block_name,category,location_detail,status);
CREATE TABLE IF NOT EXISTS maintenance_assessments (
 id INTEGER PRIMARY KEY AUTOINCREMENT, complaint_id INTEGER NOT NULL UNIQUE REFERENCES complaints(id) ON DELETE CASCADE,
 urgency_level TEXT NOT NULL, legacy_priority TEXT NOT NULL, recurrence_count INTEGER NOT NULL DEFAULT 0,
 affected_students INTEGER NOT NULL DEFAULT 1, reasons_json TEXT NOT NULL, rule_version TEXT NOT NULL,
 created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS ai_inspections (
 id INTEGER PRIMARY KEY AUTOINCREMENT, complaint_id INTEGER NOT NULL REFERENCES complaints(id) ON DELETE CASCADE,
 image_path TEXT NOT NULL, annotated_path TEXT, status TEXT NOT NULL, model_name TEXT, model_version TEXT,
 report_json TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_inspections_complaint ON ai_inspections(complaint_id,created_at);
CREATE TABLE IF NOT EXISTS repair_submissions (
 id INTEGER PRIMARY KEY AUTOINCREMENT, complaint_id INTEGER NOT NULL REFERENCES complaints(id) ON DELETE CASCADE,
 technician_id INTEGER NOT NULL REFERENCES maintenance_staff(user_id), image_path TEXT NOT NULL,
 notes TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_repair_submissions_complaint ON repair_submissions(complaint_id,created_at);
CREATE TABLE IF NOT EXISTS repair_verifications (
 id INTEGER PRIMARY KEY AUTOINCREMENT, submission_id INTEGER NOT NULL REFERENCES repair_submissions(id) ON DELETE CASCADE,
 outcome TEXT NOT NULL, report_json TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS repair_decisions (
 id INTEGER PRIMARY KEY AUTOINCREMENT, submission_id INTEGER NOT NULL REFERENCES repair_submissions(id) ON DELETE CASCADE,
 admin_id INTEGER NOT NULL REFERENCES users(id), decision TEXT NOT NULL, comment TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_repair_decisions_submission ON repair_decisions(submission_id,created_at);
CREATE TABLE IF NOT EXISTS complaint_assignments (
 id INTEGER PRIMARY KEY AUTOINCREMENT, complaint_id INTEGER NOT NULL REFERENCES complaints(id) ON DELETE CASCADE,
 staff_id INTEGER NOT NULL REFERENCES maintenance_staff(user_id), assigned_by INTEGER NOT NULL REFERENCES users(id),
 assigned_at TEXT NOT NULL, ended_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_assignments_current ON complaint_assignments(complaint_id,ended_at);
CREATE TABLE IF NOT EXISTS complaint_history (
 id INTEGER PRIMARY KEY AUTOINCREMENT, complaint_id INTEGER NOT NULL REFERENCES complaints(id) ON DELETE CASCADE,
 changed_by INTEGER NOT NULL REFERENCES users(id), old_status TEXT, new_status TEXT NOT NULL,
 note TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS notifications (
 id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 complaint_id INTEGER REFERENCES complaints(id) ON DELETE SET NULL, message TEXT NOT NULL,
 is_read INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_notifications_user ON notifications(user_id,is_read,created_at);
CREATE TABLE IF NOT EXISTS feedback (
 id INTEGER PRIMARY KEY AUTOINCREMENT, complaint_id INTEGER NOT NULL UNIQUE REFERENCES complaints(id) ON DELETE CASCADE,
 student_id INTEGER NOT NULL REFERENCES students(user_id), rating INTEGER NOT NULL CHECK(rating BETWEEN 1 AND 5),
 comment TEXT, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS settings (setting_key TEXT PRIMARY KEY, setting_value TEXT NOT NULL);

