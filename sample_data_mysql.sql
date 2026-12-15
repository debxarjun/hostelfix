USE hostelfix;
START TRANSACTION;

-- Demo password for every account: HostelFix@123
INSERT IGNORE INTO users (id,name,email,password_hash,role,phone,is_active,created_at) VALUES
(1,'Aarav Student','aarav@student.hostelfix.demo','scrypt:32768:8:1$f6IW88TkBDsmw0ez$8fd3db027a86bf5ebe950c8f31d4ba0a63ec38aca86c3987f368375b07f2d1ce1c606bf14714bfa6f85bd19d0904c834235a93165a58cd58ce480d666766924e','student','9876501001',1,NOW()),
(2,'Mira Student','mira@student.hostelfix.demo','scrypt:32768:8:1$f6IW88TkBDsmw0ez$8fd3db027a86bf5ebe950c8f31d4ba0a63ec38aca86c3987f368375b07f2d1ce1c606bf14714bfa6f85bd19d0904c834235a93165a58cd58ce480d666766924e','student','9876501002',1,NOW()),
(3,'Warden Demo','warden@hostelfix.demo','scrypt:32768:8:1$f6IW88TkBDsmw0ez$8fd3db027a86bf5ebe950c8f31d4ba0a63ec38aca86c3987f368375b07f2d1ce1c606bf14714bfa6f85bd19d0904c834235a93165a58cd58ce480d666766924e','admin','9876502000',1,NOW()),
(4,'Rohan Electrician','rohan@hostelfix.demo','scrypt:32768:8:1$f6IW88TkBDsmw0ez$8fd3db027a86bf5ebe950c8f31d4ba0a63ec38aca86c3987f368375b07f2d1ce1c606bf14714bfa6f85bd19d0904c834235a93165a58cd58ce480d666766924e','technician','9876503001',1,NOW()),
(5,'Neha Plumber','neha@hostelfix.demo','scrypt:32768:8:1$f6IW88TkBDsmw0ez$8fd3db027a86bf5ebe950c8f31d4ba0a63ec38aca86c3987f368375b07f2d1ce1c606bf14714bfa6f85bd19d0904c834235a93165a58cd58ce480d666766924e','technician','9876503002',1,NOW());

INSERT IGNORE INTO students (user_id,block_name,room_number) VALUES (1,'A Block','204'),(2,'B Block','108');
INSERT IGNORE INTO maintenance_staff (user_id,skill_area) VALUES (4,'Electricity'),(5,'Plumbing');

INSERT IGNORE INTO complaints (id,student_id,category,title,description,block_name,location_type,room_number,location_detail,severity,priority,status,created_at,updated_at,resolved_at) VALUES
(1,1,'Electricity','Corridor light is sparking','There are sparks from the second-floor corridor light near the stairs.','A Block','COMMON',NULL,'2nd floor corridor','Severe','High','Submitted',NOW()-INTERVAL 3 HOUR,NOW()-INTERVAL 3 HOUR,NULL),
(2,2,'Plumbing','Leak near the laundry area','Water is pooling around the shared laundry room pipe.','B Block','COMMON',NULL,'Laundry area','Severe','High','In Progress',NOW()-INTERVAL 8 HOUR,NOW()-INTERVAL 2 HOUR,NULL),
(3,1,'Wi-Fi / Internet','Weak Wi-Fi in room','The connection drops several times each evening.','A Block','ROOM','204','Room 204','Moderate','Medium','Assigned',NOW()-INTERVAL 16 HOUR,NOW()-INTERVAL 15 HOUR,NULL),
(4,2,'Furniture','Desk drawer is loose','The bottom drawer has come off its runner.','B Block','ROOM','108','Room 108','Minor','Low','Resolved',NOW()-INTERVAL 30 HOUR,NOW()-INTERVAL 28 HOUR,NOW()-INTERVAL 28 HOUR),
(5,1,'Cleaning','Common room needs cleaning','The common room floor needs a routine clean.','A Block','COMMON',NULL,'Common room','Minor','Low','Resolved',NOW()-INTERVAL 40 HOUR,NOW()-INTERVAL 38 HOUR,NOW()-INTERVAL 38 HOUR);

INSERT IGNORE INTO complaint_assignments (id,complaint_id,staff_id,assigned_by,assigned_at,ended_at) VALUES
(1,2,5,3,NOW()-INTERVAL 7 HOUR,NULL),(2,3,4,3,NOW()-INTERVAL 15 HOUR,NULL),(3,4,5,3,NOW()-INTERVAL 29 HOUR,NOW()-INTERVAL 28 HOUR);
INSERT IGNORE INTO complaint_history (id,complaint_id,changed_by,old_status,new_status,note,created_at) VALUES
(1,1,1,NULL,'Submitted','Complaint submitted',NOW()-INTERVAL 3 HOUR),
(2,2,2,NULL,'Submitted','Complaint submitted',NOW()-INTERVAL 8 HOUR),
(3,2,3,'Submitted','Assigned','Assigned to Neha Plumber',NOW()-INTERVAL 7 HOUR),
(4,2,5,'Assigned','In Progress','Technician accepted the repair',NOW()-INTERVAL 2 HOUR),
(5,3,1,NULL,'Submitted','Complaint submitted',NOW()-INTERVAL 16 HOUR),
(6,3,3,'Submitted','Assigned','Assigned to Rohan Electrician',NOW()-INTERVAL 15 HOUR),
(7,4,2,NULL,'Submitted','Complaint submitted',NOW()-INTERVAL 30 HOUR),
(8,4,3,'Submitted','Assigned','Assigned to Neha Plumber',NOW()-INTERVAL 29 HOUR),
(9,4,3,'In Progress','Resolved','Work completed and checked',NOW()-INTERVAL 28 HOUR),
(10,5,1,NULL,'Submitted','Complaint submitted',NOW()-INTERVAL 40 HOUR),
(11,5,3,'In Progress','Resolved','Work completed and checked',NOW()-INTERVAL 38 HOUR);
INSERT IGNORE INTO notifications (id,user_id,complaint_id,message,is_read,created_at) VALUES
(1,3,1,'New electricity complaint #1 submitted.',0,NOW()-INTERVAL 3 HOUR),
(2,2,4,'Complaint #4 status changed to Resolved.',1,NOW()-INTERVAL 28 HOUR),
(3,5,2,'Complaint #2 was assigned to you.',0,NOW()-INTERVAL 7 HOUR);
INSERT IGNORE INTO feedback (id,complaint_id,student_id,rating,comment,created_at) VALUES
(1,4,2,5,'The desk was repaired quickly. Thank you!',NOW()-INTERVAL 20 HOUR);
INSERT INTO settings (setting_key,setting_value) VALUES ('sla_high','12'),('sla_medium','24'),('sla_low','48')
ON DUPLICATE KEY UPDATE setting_value=VALUES(setting_value);

COMMIT;
