# HostelFix — Software Engineering Lab Portfolio

**Project title:** Smart Hostel Maintenance & Complaint Management System  
**Project type:** College Software Engineering Laboratory project  
**Stack:** Flask, Python, MySQL (PyMySQL) with SQLite quick-demo mode, HTML5, CSS3, JavaScript

## 1. Project overview and scope

HostelFix replaces a paper/register-based maintenance request process with one shared workflow. Students submit and track requests; a warden prioritizes and assigns work; maintenance staff record progress and resolution; students can rate completed service. Notifications and a timestamped history make each state change visible.

### In scope

- Student self-registration, sign-in, profile details, complaint submission and image attachment.
- Warden access to all requests, filters, assignments, account activation, priority override, SLA settings, CSV reporting, and summary analytics.
- Technician task queue, acceptance, progress updates, resolution notes, and completed work history.
- Automatic category/severity priority, deadline-based overdue highlighting, and exact location/category duplicate warnings.
- In-app notifications, feedback, complaint history, responsive layout, and role-based authorization.

### Out of scope

- SMS, email, push notifications, payment, inventory/procurement, facilities IoT, native mobile apps, and automated merging of duplicate complaints.
- Multi-campus tenancy and enterprise identity federation.

### Stakeholders

Students, hostel warden/administrator, maintenance staff, and the faculty evaluator.

## 2. Proposed architecture

The browser renders Flask/Jinja templates and submits standard form requests. Flask routes authenticate the user and check the role before calling the database adapter and small business-rule functions. The adapter uses SQLite for zero-setup demonstrations or PyMySQL for MySQL. Static CSS/JavaScript handles responsive presentation and small form interactions. Uploaded images are stored under `static/uploads/` and served through an authenticated route that checks complaint visibility.

```mermaid
flowchart LR
  Browser[Student / Warden / Technician browser] -->|HTTP forms and pages| Flask[Flask routes and Jinja templates]
  Flask --> Auth[Session, password hash, role checks]
  Flask --> Rules[Priority, duplicate, SLA, history rules]
  Flask --> DBAdapter[Database adapter]
  DBAdapter --> SQLite[(SQLite quick demo)]
  DBAdapter --> MySQL[(MySQL via PyMySQL)]
  Flask --> Files[Private-by-route complaint image uploads]
```

### Folder structure

```text
app.py                         Application factory and HTTP routes
db.py                          SQLite/PyMySQL adapter, initialization, demo seed data
services.py                    Priority, duplicate, escalation, and history services
schema_mysql.sql               MySQL database and normalized tables
sample_data_mysql.sql          Optional MySQL demo accounts and sample rows
schema_sqlite.sql              Local demonstration schema
templates/                     Shared shell and role-based pages
static/styles.css              Responsive design system and layouts
static/uploads/                User complaint images (runtime data)
instance/hostelfix.db           Local database (runtime data)
tests/test_app.py               Functional regression tests
docs/PROJECT_DOCUMENTATION.md   This laboratory portfolio
```

## 3. Database relationships (Experiment 3: ER diagram)

The schema separates authentication/identity (`users`) from student and technician role profiles. A complaint belongs to one student. Assignments are separate rows so reassignment history is retained. Each state/priority change can be audited in `complaint_history`; a notification belongs to a recipient; feedback is unique per complaint; SLA values live in `settings`.

```mermaid
erDiagram
  USERS ||--o| STUDENTS : profile
  USERS ||--o| MAINTENANCE_STAFF : profile
  STUDENTS ||--o{ COMPLAINTS : submits
  COMPLAINTS ||--o{ COMPLAINT_ASSIGNMENTS : has
  MAINTENANCE_STAFF ||--o{ COMPLAINT_ASSIGNMENTS : receives
  USERS ||--o{ COMPLAINT_ASSIGNMENTS : assigns
  COMPLAINTS ||--o{ COMPLAINT_HISTORY : records
  USERS ||--o{ COMPLAINT_HISTORY : changes
  USERS ||--o{ NOTIFICATIONS : receives
  COMPLAINTS o|--o{ NOTIFICATIONS : references
  COMPLAINTS ||--o| FEEDBACK : receives
  STUDENTS ||--o{ FEEDBACK : submits
  SETTINGS {
    varchar setting_key PK
    varchar setting_value
  }
```

**Keys and constraints:** user email is unique; student/staff profile keys also reference `users`; roles, severity, priority, status, and location type are restricted to allowed values; rating is 1–5; each complaint has at most one feedback row; complaint, user, and assignment references are foreign keys. Location and status indexes support the admin list and duplicate lookup. `schema_mysql.sql` contains the production-target DDL; `schema_sqlite.sql` mirrors it for the demo.

## 4. Requirements specification (SRS)

### 4.1 Purpose

Specify the behavior and quality expectations of a small, demonstrable hostel maintenance web application for students, wardens, and maintenance technicians.

### 4.2 Product perspective

HostelFix is a browser application backed by one relational database. It can run locally with SQLite or use a MySQL server through PyMySQL. The design is suitable for a single hostel/campus demonstration.

### 4.3 User classes

- **Student:** owns their profile and submitted complaints; can cancel only a complaint that remains unassigned.
- **Warden/admin:** sees all accounts and complaints; controls assignment, override, SLA settings, reporting, and user activation.
- **Technician:** sees complaints assigned to them; may accept work and resolve it with notes.

### 4.4 Functional requirements

| ID | Requirement |
| --- | --- |
| FR-01 | Students can register with a unique email and sign in with a hashed password. |
| FR-02 | The system enforces role-based route access and supports sign-out. |
| FR-03 | A student can submit a complaint with category, title, description, block, location, severity, and optional image. |
| FR-04 | The system creates a complaint ID and stores status history and timestamps. |
| FR-05 | The system assigns a default priority from category and severity; an administrator can override it. |
| FR-06 | Students can see their own complaint status/history and cancel before assignment. |
| FR-07 | An administrator can filter/search, inspect, assign, reassign, and update open complaints. |
| FR-08 | A technician can view assigned work, accept it, mark it in progress, and resolve it with a note. |
| FR-09 | Open complaints past configurable priority SLAs are marked overdue and shown to the warden. |
| FR-10 | The system suggests same-category open complaints at the same block/location; it never merges/deletes them. |
| FR-11 | The app creates in-app notifications for new complaints, assignment, status change, and overdue escalation. |
| FR-12 | A student can submit a 1–5 rating and comment once after resolution. |
| FR-13 | The warden can view active user accounts, create student/technician accounts, and deactivate/reactivate them. |
| FR-14 | A student can edit name, phone, block, and room; every role can see their profile. |
| FR-15 | The warden can download a complaint CSV and view category statistics. |

### 4.5 Non-functional requirements

| ID | Requirement |
| --- | --- |
| NFR-01 Security | Passwords use Werkzeug’s secure password hashing; secrets and DB credentials are configurable; form posts require a session CSRF token. |
| NFR-02 Authorization | Students see only their complaints; technicians must have an assignment to see or update work; admin routes require the admin role. |
| NFR-03 Usability | Forms label required fields, preserve useful validation feedback, and present clear complaint states. |
| NFR-04 Responsiveness | Navigation, cards, forms, and tables adapt to desktop and mobile widths; table content remains horizontally scrollable on narrow screens. |
| NFR-05 Maintainability | Route code is separated from business rules and schema; naming is explicit and dependencies are small. |
| NFR-06 Reliability | Foreign keys and uniqueness/check constraints protect relationships and feedback; history is append-only for state changes. |
| NFR-07 Performance | Indexed status/location lookups and bounded dashboard lists are adequate for a single hostel lab dataset. |
| NFR-08 Portability | Python and the included quick-demo SQLite path work without MySQL; MySQL can be selected through environment variables. |
| NFR-09 Privacy | Complaint images are retrieved through an authenticated, complaint-scoped route; demo data is fictional. |

### 4.6 Interfaces and assumptions

Users need a modern browser and a reachable Flask process. MySQL mode assumes the schema script has been executed and a database account can connect. The SQLite database is initialized automatically. Deadlines are measured from complaint submission time; the normal `py app.py` runner checks them every minute and on signed-in requests. A multi-worker WSGI deployment should run a single scheduled escalation worker separately.

## 5. Data Flow Diagrams (Experiment 4)

### Context diagram

```mermaid
flowchart LR
  Student[Student] -->|Register, report, cancel, feedback| System((HostelFix))
  System -->|Complaint status, notifications, history| Student
  Warden[Warden / Administrator] -->|Assign, set priority, manage users and SLA| System
  System -->|Queue, duplicate warnings, analytics, CSV report| Warden
  Technician[Maintenance technician] -->|Accept work, progress, resolution notes| System
  System -->|Assigned complaint and location details| Technician
```

### Level 1 data flow

```mermaid
flowchart LR
  S[Student] --> P1((1.0 Account and profile))
  P1 <--> D1[(D1 Users and profiles)]
  S --> P2((2.0 Submit and track complaint))
  P2 --> D2[(D2 Complaints)]
  P2 --> D3[(D3 Complaint history)]
  P2 --> P3((3.0 Detect priority and duplicates))
  P3 --> D2
  P3 --> W[Warden]
  W --> P4((4.0 Review and assign))
  P4 <--> D4[(D4 Assignments)]
  P4 --> D2
  P4 --> T[Technician]
  T --> P5((5.0 Update work and resolve))
  P5 --> D2
  P5 --> D3
  P5 --> D5[(D5 Notifications and feedback)]
  D2 --> P6((6.0 SLA escalation and reporting))
  D6[(D6 SLA settings)] --> P6
  P6 --> D5
  P6 --> W
```

## 6. State model (Experiment 5)

```mermaid
stateDiagram-v2
  [*] --> Submitted
  Submitted --> Assigned: warden assigns technician
  Submitted --> Cancelled: student cancels before assignment
  Assigned --> Assigned: warden reassigns
  Assigned --> InProgress: technician accepts / warden starts
  InProgress --> Resolved: technician adds resolution note
  InProgress --> Cancelled: warden cancels
  Submitted --> Overdue: SLA expires (flag on open state)
  Assigned --> Overdue: SLA expires (flag on open state)
  InProgress --> Overdue: SLA expires (flag on open state)
  Overdue --> Resolved: work completed
  Overdue --> Cancelled: warden cancels
  Resolved --> [*]
  Cancelled --> [*]
```

`Overdue` is an escalation flag on an open complaint, not a replacement for its lifecycle status. The database keeps the complaint status as Submitted/Assigned/In Progress and stores `overdue_at` separately.

## 7. Storyboarding and UI design (Experiment 6)

See [UI_MOCKUPS.md](UI_MOCKUPS.md) for compact screen wireframes covering the student, warden, and technician workflows.

| Frame | Screen | User action | System response |
| --- | --- | --- | --- |
| 1 | Sign-in / student registration | Student enters email and credentials or creates account | Validates input, hashes password, opens role-specific dashboard |
| 2 | Student overview | Student sees counts and recent request table | Shows priority, status, date, and detail link |
| 3 | New complaint form | Student selects category/severity, location, writes details, attaches optional image | Assigns priority, checks exact-location duplicates, generates complaint ID, notifies warden |
| 4 | Complaint detail | Student opens a request | Shows status history, assigned technician, image, and pre-assignment cancel action |
| 5 | Warden overview | Warden filters and searches all requests | Highlights overdue items and possible duplicates; shows category distribution |
| 6 | Assignment panel | Warden chooses active technician and may adjust priority | Adds assignment/history and sends technician/student notification |
| 7 | Technician queue/detail | Technician accepts and later resolves work with notes | Changes state, records actor/time/note, notifies student |
| 8 | Feedback | Student selects rating and optional comment | Stores one feedback row after resolution |

**UI sketch:** fixed navy workspace navigation and white topbar; dashboard cards summarize the role’s key counts; tables use visible priority/status badges; forms group fields into numbered sections; complaint detail places activity beside assignment/actions; mobile navigation becomes a toggle and long tables scroll horizontally.

## 8. OO design (Experiment 7)

### Use case diagram

```mermaid
flowchart LR
  Student[Student] --- UC1((Register / sign in))
  Student --- UC2((Manage profile))
  Student --- UC3((Submit complaint))
  Student --- UC4((Track / cancel request))
  Student --- UC5((Rate resolution))
  Warden[Warden] --- UC6((Review and filter complaints))
  Warden --- UC7((Assign / reassign technician))
  Warden --- UC8((Override priority / set SLA))
  Warden --- UC9((Manage accounts / export report))
  Technician[Technician] --- UC10((Accept assigned work))
  Technician --- UC11((Update progress / resolve))
  UC3 -. includes .-> UC12((Detect priority))
  UC3 -. includes .-> UC13((Suggest duplicates))
  UC6 -. includes .-> UC14((Check overdue requests))
```

### Class diagram

```mermaid
classDiagram
  class User { +id +name +email +password_hash +role +is_active }
  class Student { +user_id +block_name +room_number }
  class MaintenanceStaff { +user_id +skill_area }
  class Complaint { +id +category +title +description +location +severity +priority +status +overdue_at }
  class ComplaintAssignment { +id +complaint_id +staff_id +assigned_by +assigned_at +ended_at }
  class ComplaintHistory { +id +complaint_id +changed_by +old_status +new_status +note +created_at }
  class Notification { +id +user_id +complaint_id +message +is_read }
  class Feedback { +id +complaint_id +student_id +rating +comment }
  class Settings { +setting_key +setting_value }
  User "1" --> "0..1" Student
  User "1" --> "0..1" MaintenanceStaff
  Student "1" --> "0..*" Complaint
  Complaint "1" --> "0..*" ComplaintAssignment
  MaintenanceStaff "1" --> "0..*" ComplaintAssignment
  Complaint "1" --> "0..*" ComplaintHistory
  User "1" --> "0..*" Notification
  Complaint "1" --> "0..1" Feedback
```

## 9. Interaction models (Experiment 8)

### Submit a complaint

```mermaid
sequenceDiagram
  actor Student
  participant Browser
  participant Flask
  participant Rules as Priority / duplicate rules
  participant DB as Relational database
  participant Warden
  Student->>Browser: Enter complaint and submit
  Browser->>Flask: POST form + session token + optional image
  Flask->>Flask: Authenticate student, validate fields and image
  Flask->>Rules: Calculate priority and find similar open location/category
  Rules->>DB: Read matching open complaints
  DB-->>Rules: Matching complaint rows
  Flask->>DB: Insert complaint, history, warden notification
  DB-->>Flask: Generated complaint ID
  Flask-->>Browser: Detail page and duplicate suggestion if found
  Warden-->>DB: Later loads queue and reviews new complaint
```

### Resolve a complaint

```mermaid
sequenceDiagram
  actor Warden
  actor Technician
  participant Flask
  participant DB as Relational database
  actor Student
  Warden->>Flask: Assign complaint to technician
  Flask->>DB: Close previous assignment, insert current assignment
  Flask->>DB: Set Assigned, append history and notifications
  Technician->>Flask: Accept assigned work
  Flask->>DB: Set In Progress and append history
  Technician->>Flask: Resolve with repair note
  Flask->>Flask: Check active assignment and required note
  Flask->>DB: Set Resolved, store note, close assignment, append history
  Flask->>DB: Notify student
  Student->>Flask: Submit service rating and feedback
  Flask->>DB: Insert unique feedback row
```

## 10. Architecture models (Experiment 9)

### Package diagram

```mermaid
flowchart TB
  subgraph Presentation[Presentation package]
    Templates[Jinja templates]
    CSS[Responsive CSS]
    JS[Form interactions]
  end
  subgraph Application[Application package]
    Routes[Flask routes]
    Auth[Authentication and authorization]
    Services[Priority / SLA / duplicate rules]
  end
  subgraph Persistence[Persistence package]
    Adapter[SQLite / PyMySQL adapter]
    Schema[MySQL and SQLite DDL]
  end
  Templates --> Routes
  JS --> Templates
  Routes --> Auth
  Routes --> Services
  Routes --> Adapter
  Adapter --> Schema
```

### Component diagram

```mermaid
flowchart LR
  UI[Browser UI] --> Web[Flask web application]
  Web --> Session[Signed session and CSRF checks]
  Web --> Complaint[Complaint lifecycle component]
  Complaint --> Priority[Priority and duplicate detection]
  Complaint --> Escalation[SLA escalation]
  Complaint --> Notify[Notification and history writer]
  Web --> Accounts[Profile and account management]
  Web --> Reports[Analytics and CSV report]
  Complaint --> Repository[Database adapter]
  Accounts --> Repository
  Reports --> Repository
  Repository --> SQL[(MySQL or SQLite)]
  Web --> Uploads[Complaint image store]
```

### Deployment diagram

```mermaid
flowchart LR
  subgraph Client[Student / staff device]
    Browser[Modern browser]
  end
  subgraph AppHost[College PC or lab server]
    Flask[Python Flask process]
    Static[Templates, CSS, JS, uploaded images]
    Flask --- Static
  end
  subgraph DataHost[Same PC for demo; DB host for MySQL]
    DB[(SQLite file or MySQL 8 server)]
  end
  Browser <-->|HTTP on campus / localhost| Flask
  Flask <-->|SQLite file or PyMySQL TCP| DB
```

## 11. Process model, WBS, feasibility, and risks

### Experiment 1: Agile / Scrum process

Use a small two-week sprint with a demonstrable increment at each review. Product backlog: authentication and schema; student reporting; warden assignment; technician resolution; escalation/duplicates/feedback; lab documentation and polish. Each sprint starts with backlog selection, includes short daily progress checks, and ends with a demo, acceptance review, and retrospective. The Definition of Done is a working route, role check, schema persistence, validation, and an updated test/doc entry.

### Experiment 2: Work Breakdown Structure views

**Process-based WBS**

1. Requirements: stakeholders, scope, SRS, acceptance criteria.
2. Design: architecture, ER/schema, DFD, state model, storyboard.
3. Build: identity, student flows, warden flow, technician flow, unique features.
4. Verify: functional cases, role/security checks, responsive review, defect fixes.
5. Deliver: setup guide, sample accounts/data, diagrams, presentation.

**Product-based WBS**

1. Web client: login/register, dashboards, forms, detail/history, mobile navigation.
2. Flask app: sessions, role checks, complaint routes, account/report routes.
3. Data layer: MySQL/SQLite schema, adapter, sample seed data.
4. Business rules: priority, SLA, duplicates, notifications, feedback.
5. Project pack: README, SRS, 10 experiments, test cases, presentation outline.

**Geographical-based WBS**

1. Student rooms: room-level complaints and profile room/block data.
2. Shared campus spaces: common-area complaints and duplicate location grouping.
3. Maintenance operations: technician queue, assignments, resolution tracking.
4. Administration office: overview, reports, account management, SLA rules.

**Role-based WBS**

1. Student: register, profile, submit, track, cancel, feedback.
2. Warden: review, filter, prioritize, assign, escalate, report, manage users.
3. Technician: view, accept, progress, resolve, review history.
4. Project team: requirements/design, database, implementation, testing, documentation.

### Feasibility

- **Technical:** Flask, Python, PyMySQL, SQLite/MySQL, and browser standards are common lab technologies. No external API is needed.
- **Operational:** Three simple role workflows mirror hostel operations; demo accounts/data allow a short faculty walkthrough.
- **Economic:** Open-source runtime/database tools; runs on an existing lab PC.
- **Schedule:** A six-milestone student project can be completed incrementally within a lab term.
- **Legal/privacy:** Demo identities are fictional. Real deployments need campus data retention, access, and image-handling policies.

### Milestones

| Milestone | Deliverable | Acceptance check |
| --- | --- | --- |
| M1 Requirements/design | SRS, scope, architecture, ER and DFD | Faculty can review flows and entities |
| M2 Data/auth | Schema, seed data, registration/login, access controls | Three roles can sign in and remain isolated |
| M3 Complaint workflow | Submission, history, detail, cancellation | Student complaint persists and can be tracked |
| M4 Operations | Admin assignment, staff queue, resolution, feedback | Full complaint lifecycle completes |
| M5 Unique rules | Priority, duplicate warning, SLA escalation, notifications | Demonstrate each rule with sample data |
| M6 Verification/delivery | Responsive UI, tests, README, diagrams, presentation | Fresh install and demo walkthrough succeed |

### Risk register

| Risk | Likelihood / impact | Mitigation |
| --- | --- | --- |
| MySQL not installed on evaluator PC | Medium / Medium | SQLite quick-demo mode and MySQL script are both included |
| Demo credentials reused with real data | Low / High | Clearly label them demo-only; require a new secret for deployment |
| Image upload consumes space or contains sensitive content | Medium / Medium | 5 MB limit, image-extension allowlist, authenticated complaint-scoped retrieval |
| No background worker means overdue check is delayed while nobody visits | Medium / Medium | Check on every signed-in request; document scheduler as a deployment extension |
| Duplicate heuristic suggests unrelated tickets at a busy place | Medium / Low | Require same category, block, type, and exact normalized location; human reviews suggestion |
| SLA changed after a complaint was already flagged overdue | Low / Low | Existing overdue stamp remains until staff closes it; documented behavior |
| Student enters incomplete or inaccurate location | Medium / Medium | Required location fields, server-side validation, editable profile, warden review |

## 12. Requirements Traceability Matrix

| Requirement | Implemented module | Verification |
| --- | --- | --- |
| FR-01 / FR-02 | `app.py` auth routes, users table | Registration/login/invalid-login/access tests |
| FR-03 / FR-04 | complaint form, complaint/history tables | Complaint submit and mandatory-field tests |
| FR-05 | `services.priority_for`, admin priority route | Priority/category-severity test; manual override route review |
| FR-06 | student dashboard, cancel/detail routes | Ownership and cancellation checks |
| FR-07 | warden dashboard filters, assign route | Filter, assignment, report tests |
| FR-08 | technician dashboard/status route | Assignment-to-resolution lifecycle test |
| FR-09 | `refresh_overdue`, settings page | SLA escalation test and notification assertion |
| FR-10 | `find_duplicates`, detail/dashboard warning | Common-area duplicate test |
| FR-11 | notifications table/routes | Escalation notification and workflow assertions |
| FR-12 | feedback route/table | Rating after resolution test |
| FR-13 / FR-14 | people/profile routes | Route and template smoke checks; account creation UI |
| FR-15 | category analytics and CSV route | CSV header/access test |
| NFR-01 / NFR-02 | password hash, CSRF, role/ownership guards | CSRF and unauthorized-access tests |
| NFR-04 | `static/styles.css` media queries | Responsive breakpoint smoke test and visual review |

## 13. Test plan (Experiment 10)

**Objective:** verify the main end-to-end complaint workflow, the three differentiating rules, role isolation, input validation, and mobile layout behavior.  
**Level:** Flask test-client integration tests against a fresh SQLite database per test; a browser review should additionally check desktop and narrow viewport rendering.  
**Entry criteria:** Python dependencies installed; app factory and schema load.  
**Exit criteria:** all regression tests pass; no open severity-1 access or data-integrity defect.  
**Test data:** deterministic demo users and complaint rows from the seeder; each test uses its own temp DB.  
**Non-functional review:** keyboard labels/focus, readable status contrast, mobile menu, long-table overflow, 5 MB upload cap, and expected dashboard response for the small lab dataset.

### Test cases

| ID | Type | Scenario / steps | Expected result |
| --- | --- | --- | --- |
| TC-01 | Positive | Register student with valid unique email and required fields | User and student profile are created; sign-in works |
| TC-02 | Negative | Sign in with unknown email or wrong password | Generic error; no authenticated session |
| TC-03 | Negative | Register duplicate email or password under 8 characters | Validation shown; no duplicate user |
| TC-04 | Positive | Submit complete Electricity + Minor complaint | Complaint ID created; priority High; warden notified |
| TC-05 | Negative | Submit without category, title, room/location, or severity | Field error shown; complaint not inserted |
| TC-06 | Positive | Warden assigns an open complaint to active technician | Assignment and history recorded; status Assigned; notification created |
| TC-07 | Positive | Assigned technician accepts work and marks it In Progress | Status/history update and student notification |
| TC-08 | Positive | Technician resolves with required note | Resolved timestamp and note saved; active assignment closed |
| TC-09 | Negative | Resolve without a note or update a complaint assigned to another technician | Validation/authorization prevents update |
| TC-10 | Positive | Set High SLA to 1 hour and load an older unresolved request | `overdue_at` recorded, warden highlight/notification shown |
| TC-11 | Positive | Submit same category at same common-area location as open ticket | Similar-request warning shown; both tickets retained |
| TC-12 | Positive | Student submits 1–5 rating after resolution | One feedback record saved and visible |
| TC-13 | Negative | Student submits feedback before resolution or a second rating | Feedback rejected |
| TC-14 | Negative | Student requests admin route or another student’s complaint | HTTP 403; no protected data returned |
| TC-15 | Positive | Warden filters/searches and downloads report | Matching list and CSV response returned |
| TC-16 | Negative | POST a mutation without the session CSRF token | HTTP 400; mutation not performed |
| TC-17 | Non-functional | Inspect dashboard and form at desktop and narrow phone viewport | Sidebar toggles; form stacks; wide table can scroll; content remains usable |
| TC-18 | Negative | Upload non-image extension or oversized image | Rejected with a helpful message |

The automated suite covers TC-01, TC-02, TC-04–08, TC-10–12, TC-14–17 and the mobile CSS breakpoint. TC-03, TC-09, TC-13, and TC-18 are manual/extension cases unless covered by additional tests.

## 14. Module explanation

- **Authentication and profile:** `users` stores role and hashed credentials; students and technicians have one-to-one role profiles. Flask session stores only the user ID.
- **Complaint intake:** the student form validates required values, accepts an optional image, computes initial priority, checks active duplicates, generates a database ID, and records the first history row.
- **Warden operations:** the admin dashboard filters/sorts all complaints; detail view supports priority override and assignment. Account management deactivates rather than deletes so audit history stays intact.
- **Technician work:** active assignments appear in the queue. Staff can move Assigned → In Progress → Resolved and must provide resolution notes.
- **Escalation:** settings store priority-specific hours; the local server checks open complaints each minute and every authenticated request stamps overdue items once. Warden notifications are created at that time.
- **Duplicate review:** matching uses category, block, location type, exact location label, and open state. Suggestions link the tickets; no automatic grouping or deletion occurs.
- **Feedback and notifications:** status and assignment actions append recipient notifications. Feedback is unique per complaint and only available after resolution.
- **Reports and analytics:** category counts are shown on the warden dashboard; the CSV export includes key complaint/location/status/student fields.

## 15. Project presentation outline

1. Problem statement and manual-process pain points.
2. Stakeholders, scope, and three role workflows.
3. Architecture and ER diagram.
4. Live student demo: login, submit common-area issue, show automatic priority and duplicate suggestion.
5. Live warden demo: filter request, override priority, assign staff, show overdue alert and CSV export.
6. Live technician demo: accept, update status, add resolution note; student rates the service.
7. Unique features: priority matrix, SLA defaults/configuration, duplicate heuristic.
8. Test plan/results and the main security checks.
9. Limitations and realistic future work: background scheduler, email/SMS delivery, campus SSO, pagination, and production image storage.
10. Conclusion and questions.
