CREATE DATABASE IF NOT EXISTS hostelfix CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE hostelfix;

CREATE TABLE IF NOT EXISTS users (
 id BIGINT PRIMARY KEY AUTO_INCREMENT,
 name VARCHAR(120) NOT NULL,
 email VARCHAR(190) NOT NULL UNIQUE,
 password_hash VARCHAR(255) NOT NULL,
 role ENUM('student','admin','technician') NOT NULL,
 phone VARCHAR(30), is_active BOOLEAN NOT NULL DEFAULT TRUE,
 created_at DATETIME NOT NULL
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS students (
 user_id BIGINT PRIMARY KEY,
 block_name VARCHAR(80), room_number VARCHAR(20),
 CONSTRAINT fk_students_user FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS maintenance_staff (
 user_id BIGINT PRIMARY KEY, skill_area VARCHAR(80),
 CONSTRAINT fk_staff_user FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS complaints (
 id BIGINT PRIMARY KEY AUTO_INCREMENT,
 student_id BIGINT NOT NULL, category VARCHAR(40) NOT NULL, title VARCHAR(160) NOT NULL,
 description TEXT NOT NULL, block_name VARCHAR(80) NOT NULL,
 location_type ENUM('ROOM','COMMON') NOT NULL, room_number VARCHAR(20), location_detail VARCHAR(120) NOT NULL,
 severity ENUM('Minor','Moderate','Severe') NOT NULL,
 priority ENUM('Low','Medium','High') NOT NULL,
 status ENUM('Submitted','Assigned','In Progress','Resolved','Cancelled') NOT NULL,
 image_path VARCHAR(255), resolution_notes TEXT,
 created_at DATETIME NOT NULL, updated_at DATETIME NOT NULL, resolved_at DATETIME, overdue_at DATETIME,
 CONSTRAINT fk_complaint_student FOREIGN KEY(student_id) REFERENCES students(user_id),
 INDEX idx_complaints_status(status), INDEX idx_complaints_location(block_name,category,location_detail,status)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS maintenance_assessments (
 id BIGINT PRIMARY KEY AUTO_INCREMENT, complaint_id BIGINT NOT NULL UNIQUE,
 urgency_level VARCHAR(16) NOT NULL, legacy_priority VARCHAR(16) NOT NULL,
 recurrence_count INT NOT NULL DEFAULT 0, affected_students INT NOT NULL DEFAULT 1,
 reasons_json TEXT NOT NULL, rule_version VARCHAR(40) NOT NULL, created_at DATETIME NOT NULL,
 CONSTRAINT fk_assessment_complaint FOREIGN KEY(complaint_id) REFERENCES complaints(id) ON DELETE CASCADE
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS ai_inspections (
 id BIGINT PRIMARY KEY AUTO_INCREMENT, complaint_id BIGINT NOT NULL, image_path VARCHAR(255) NOT NULL,
 annotated_path VARCHAR(255), status VARCHAR(20) NOT NULL, model_name VARCHAR(120), model_version VARCHAR(80),
 report_json LONGTEXT NOT NULL, created_at DATETIME NOT NULL,
 CONSTRAINT fk_inspection_complaint FOREIGN KEY(complaint_id) REFERENCES complaints(id) ON DELETE CASCADE,
 INDEX idx_inspections_complaint(complaint_id,created_at)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS repair_submissions (
 id BIGINT PRIMARY KEY AUTO_INCREMENT, complaint_id BIGINT NOT NULL, technician_id BIGINT NOT NULL,
 image_path VARCHAR(255) NOT NULL, notes TEXT NOT NULL, created_at DATETIME NOT NULL,
 CONSTRAINT fk_repair_submission_complaint FOREIGN KEY(complaint_id) REFERENCES complaints(id) ON DELETE CASCADE,
 CONSTRAINT fk_repair_submission_technician FOREIGN KEY(technician_id) REFERENCES maintenance_staff(user_id),
 INDEX idx_repair_submissions_complaint(complaint_id,created_at)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS repair_verifications (
 id BIGINT PRIMARY KEY AUTO_INCREMENT, submission_id BIGINT NOT NULL, outcome VARCHAR(40) NOT NULL,
 report_json LONGTEXT NOT NULL, created_at DATETIME NOT NULL,
 CONSTRAINT fk_verification_submission FOREIGN KEY(submission_id) REFERENCES repair_submissions(id) ON DELETE CASCADE
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS repair_decisions (
 id BIGINT PRIMARY KEY AUTO_INCREMENT, submission_id BIGINT NOT NULL, admin_id BIGINT NOT NULL,
 decision VARCHAR(32) NOT NULL, comment TEXT NOT NULL, created_at DATETIME NOT NULL,
 CONSTRAINT fk_decision_submission FOREIGN KEY(submission_id) REFERENCES repair_submissions(id) ON DELETE CASCADE,
 CONSTRAINT fk_decision_admin FOREIGN KEY(admin_id) REFERENCES users(id),
 INDEX idx_repair_decisions_submission(submission_id,created_at)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS complaint_assignments (
 id BIGINT PRIMARY KEY AUTO_INCREMENT, complaint_id BIGINT NOT NULL, staff_id BIGINT NOT NULL,
 assigned_by BIGINT NOT NULL, assigned_at DATETIME NOT NULL, ended_at DATETIME,
 CONSTRAINT fk_assignment_complaint FOREIGN KEY(complaint_id) REFERENCES complaints(id) ON DELETE CASCADE,
 CONSTRAINT fk_assignment_staff FOREIGN KEY(staff_id) REFERENCES maintenance_staff(user_id),
 CONSTRAINT fk_assignment_admin FOREIGN KEY(assigned_by) REFERENCES users(id),
 INDEX idx_assignments_current(complaint_id,ended_at)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS complaint_history (
 id BIGINT PRIMARY KEY AUTO_INCREMENT, complaint_id BIGINT NOT NULL, changed_by BIGINT NOT NULL,
 old_status VARCHAR(30), new_status VARCHAR(30) NOT NULL, note VARCHAR(500) NOT NULL, created_at DATETIME NOT NULL,
 CONSTRAINT fk_history_complaint FOREIGN KEY(complaint_id) REFERENCES complaints(id) ON DELETE CASCADE,
 CONSTRAINT fk_history_user FOREIGN KEY(changed_by) REFERENCES users(id), INDEX idx_history_complaint(complaint_id,created_at)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS notifications (
 id BIGINT PRIMARY KEY AUTO_INCREMENT, user_id BIGINT NOT NULL, complaint_id BIGINT,
 message VARCHAR(500) NOT NULL, is_read BOOLEAN NOT NULL DEFAULT FALSE, created_at DATETIME NOT NULL,
 CONSTRAINT fk_notification_user FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE,
 CONSTRAINT fk_notification_complaint FOREIGN KEY(complaint_id) REFERENCES complaints(id) ON DELETE SET NULL,
 INDEX idx_notifications_user(user_id,is_read,created_at)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS feedback (
 id BIGINT PRIMARY KEY AUTO_INCREMENT, complaint_id BIGINT NOT NULL UNIQUE, student_id BIGINT NOT NULL,
 rating TINYINT NOT NULL, comment VARCHAR(1000), created_at DATETIME NOT NULL,
 CONSTRAINT chk_feedback_rating CHECK(rating BETWEEN 1 AND 5),
 CONSTRAINT fk_feedback_complaint FOREIGN KEY(complaint_id) REFERENCES complaints(id) ON DELETE CASCADE,
 CONSTRAINT fk_feedback_student FOREIGN KEY(student_id) REFERENCES students(user_id)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS settings (
 setting_key VARCHAR(40) PRIMARY KEY, setting_value VARCHAR(80) NOT NULL
) ENGINE=InnoDB;

