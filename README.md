# HostelFix

HostelFix is a responsive hostel maintenance and complaint management system built with Python Flask, HTML/CSS/JavaScript, and MySQL-compatible relational data. The quick demo uses SQLite so it runs on a lab computer without installing a database server; the included MySQL schema and configuration use the same tables and business rules.

## Features

- Separate student, warden/admin, and maintenance technician workspaces.
- Student registration, secure password hashing, sign-in, profile editing, complaint history, cancellation before assignment, validated image attachment, and feedback after warden approval.
- Student-side computer-vision preview using an operator-configured ONNX detector. Missing weights/configuration produce an explicit unavailable state.
- Warden complaint search and filters, student/staff account management, technician assignment/reassignment, priority override, CSV report, dashboard analytics, repair review queue, and configurable response deadlines.
- Warden infrastructure command centre with database-backed complaint, SLA, recurring-location, block workload, technician workload, computer-vision, and repair-review counts. Average resolution time uses recorded resolved events.
- Technician assignment queue, accept/start work, after-repair photo and work-note submissions. Technicians cannot close tickets.
- Explainable, versioned priority assessment using reported severity, electrical risk, repeat reports, and distinct reporters in a rolling 30-day window. Existing three-level SLA priorities remain supported.
- Before/after image alignment, an interactive reveal slider, a pixel-difference heatmap, optional model-proposed region-of-interest analysis, and descriptive SSIM, edge-overlap, image-difference, brightness, and sharpness measurements. Unreliable comparisons remain inconclusive; plumbing and electrical repairs require physical-inspection acknowledgement.
- Warden approve, rework, or physical-inspection decisions with an audit trail. Only a warden can close a complaint after repair evidence.
- Room-level status view based on recorded room numbers and 30-day recurring-location counts. Floor numbers are inferred from the first room-number digit; no actual hostel floor plan is bundled.
- Reproducible optional YOLOv8 training and held-out test evaluation pipeline; it exports the ONNX sidecar expected by the web app. No trained weights or claimed test metrics are bundled.
- Notifications for new submissions, assignment, status changes, and escalations.
- CSRF checks on form posts, role-based access checks, server-side image decoding, and authenticated complaint, inspection, and repair-image access.

### Computer-vision status

No model weights or HostelFix evaluation metrics are included. To enable actual defect predictions, supply a compatible ONNX detector and sidecar JSON; see [models/README.md](models/README.md), [the example model config](models/hostelfix-model.example.json), and the [AI model card and dataset notes](docs/AI_MODEL_CARD.md). The app does not fake detections. SDNET2018 provides cracked/uncracked patches, not object boxes or labels for every hostel defect, so it is not treated as a complete detection model.

## Run the quick demo (SQLite)

Requires Python 3.10+.

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
py app.py
```

Open [http://127.0.0.1:5000](http://127.0.0.1:5000). On the first start, HostelFix creates `instance/hostelfix.db` and seeds sample accounts, profiles, complaints, notifications, and feedback. Do not commit the instance database or uploaded student images.

## Demo accounts

All sample accounts use password `HostelFix@123`.

| Role | Email |
| --- | --- |
| Student | `aarav@student.hostelfix.demo` |
| Student | `mira@student.hostelfix.demo` |
| Warden / administrator | `warden@hostelfix.demo` |
| Technician | `rohan@hostelfix.demo` |
| Technician | `neha@hostelfix.demo` |

These are demonstration-only credentials. Change them before using real data.

## Use MySQL

1. Install MySQL 8 and create a local database/user, or use the included SQL script to create the `hostelfix` database and all tables.
2. Run `mysql -u root -p < schema_mysql.sql` from this folder (or execute the script with MySQL Workbench). To insert the fictional demo accounts and sample complaints explicitly, also run `mysql -u root -p < sample_data_mysql.sql`. The application seeds equivalent data automatically if the `users` table is empty.
3. Set connection variables in the same PowerShell window:

```powershell
$env:DB_DRIVER = "mysql"
$env:DB_HOST = "127.0.0.1"
$env:DB_PORT = "3306"
$env:DB_USER = "root"
$env:DB_PASSWORD = "your-local-password"
$env:DB_NAME = "hostelfix"
$env:HOSTELFIX_SECRET = "a-long-random-secret"
py app.py
```

The app initializes missing tables and seeds demo rows when `users` is empty. Use a dedicated database account with only the privileges it needs for a class demonstration.

## Put the website online (Railway)

`py app.py` is for running the site on your own computer. To give other people a public URL, deploy the Flask app to a host. These steps use Railway because it can run this Flask app and a MySQL database in one project. Railway supports GitHub deployments, Flask start commands, and a generated public domain; its MySQL service provides connection variables to the app service. Check Railway's current plans and usage charges before deploying.

1. Extract the project ZIP. Create a **private GitHub repository** and upload the contents of the inner `HostelFix` folder so `app.py` and `requirements.txt` are at the repository root. Do not upload `.venv`, `instance`, or files from `static/uploads`.
2. In Railway, create a project and choose **Deploy from GitHub repo**. Select that repository. Railway detects Python and installs packages from `requirements.txt`. Set the web service's start command to:

   ```text
   gunicorn --bind 0.0.0.0:$PORT app:app
   ```

3. Add a MySQL service to the same Railway project. In the web service's Variables, add the following. Name the database service `MySQL` for these references; if you use another name, change the prefix before each dot to match it.

   ```text
   APP_ENV=production
   DB_DRIVER=mysql
   DB_HOST=${{MySQL.MYSQLHOST}}
   DB_PORT=${{MySQL.MYSQLPORT}}
   DB_USER=${{MySQL.MYSQLUSER}}
   DB_PASSWORD=${{MySQL.MYSQLPASSWORD}}
   DB_NAME=${{MySQL.MYSQLDATABASE}}
   HOSTELFIX_SECRET=<paste a generated secret>
   SEED_DEMO_DATA=0
   BOOTSTRAP_ADMIN_EMAIL=<your warden email>
   BOOTSTRAP_ADMIN_PASSWORD=<unique password with at least 12 characters>
   BOOTSTRAP_ADMIN_NAME=<warden name>
   UPLOAD_FOLDER=/data/uploads
   ```

   Generate a secret in PowerShell with `py -c "import secrets; print(secrets.token_hex(32))"`, then paste the output into Railway's `HOSTELFIX_SECRET` variable. Enter the warden password directly in Railway's Variables, not in this README or in GitHub. On first startup the app creates that warden account and does not add sample students or complaints. After the first successful deployment, remove `BOOTSTRAP_ADMIN_PASSWORD` (and the other `BOOTSTRAP_ADMIN_*` variables) from Railway.

4. Attach a Railway volume to the **web service** with mount path `/data`. The app stores uploaded complaint images at `/data/uploads`; without persistent storage, images can disappear when the service is redeployed. Keep database backups enabled for real records.
5. Generate a public domain in the web service's **Settings → Networking**. Open that HTTPS URL to use the site from other devices. Railway's Flask guide, [MySQL guide](https://docs.railway.com/databases/mysql), [variable reference](https://docs.railway.com/variables/reference), and [volume guide](https://docs.railway.com/volumes) show the current dashboard steps.
6. For SLA escalation even when no one is signed in, create a second Railway service from the same repository. Give it the same database and production variables, set its start command to `python escalation_job.py`, and set its Cron Schedule to `*/5 * * * *`. Railway cron runs use UTC and must be at least five minutes apart. The web app also checks overdue complaints when signed-in pages load.

This deployment gives HostelFix an always-running backend and public website URL. You do not need to rewrite it as a static site. To use your own domain instead of the Railway domain, add it in the service's Networking settings and follow Railway's DNS instructions.

## Configuration

| Variable | Default | Purpose |
| --- | --- | --- |
| `DB_DRIVER` | `sqlite` | `sqlite` for quick demo or `mysql` for MySQL |
| `HOSTELFIX_DATABASE` | `instance/hostelfix.db` | SQLite file path |
| `DB_HOST`, `DB_PORT`, `DB_USER`, `DB_PASSWORD`, `DB_NAME` | Local MySQL defaults | MySQL connection |
| `HOSTELFIX_SECRET` | Development-only value | Flask session signing key |
| `APP_ENV` | `development` | Set to `production` to require a secret and mark session cookies secure |
| `SEED_DEMO_DATA` | `1` | Set to `0` online to disable fictional sample accounts and complaints |
| `BOOTSTRAP_ADMIN_EMAIL`, `BOOTSTRAP_ADMIN_PASSWORD`, `BOOTSTRAP_ADMIN_NAME` | Empty / `Hostel Warden` | Creates the first warden when demo seeding is disabled and no active admin exists |
| `UPLOAD_FOLDER` | `instance/uploads` | Private image storage directory; point this at persistent storage when hosted |
| `HOSTELFIX_MODEL_PATH` | Empty | Optional private path to a compatible ONNX detector; no weights are bundled |
| `HOSTELFIX_MODEL_CONFIG` | Model path + `.json` | Optional path to the detector sidecar JSON |
| `PORT` | `5000` | Local web port |
| `FLASK_DEBUG` | `0` | Set to `1` only during local development |

The warden can edit High, Medium, and Low SLAs under **Escalation rules** (defaults: 12, 24, and 48 hours). The local `py app.py` runner checks deadlines every minute and each signed-in page load. Overdue requests stay flagged until resolved or cancelled.

## Tests

Run the functional suite with:

```powershell
py -m pytest -q
```

The suite uses isolated SQLite databases. It covers registration/sign-in, invalid credentials, upload validation, detector decoding and unavailable-model states, priority rules, duplicate warnings, assignment, technician evidence submission, rework, warden approval, physical inspection requirements, feedback, authorization, infrastructure views, escalation, reporting, and responsive breakpoints.

## Project files

```text
app.py                 Flask routes, validation, and role checks
Procfile               Production Gunicorn web process
escalation_job.py      One-shot SLA check for scheduled hosting jobs
db.py                  SQLite/PyMySQL adapter, initialization, demo seed data
services.py             Priority, duplicate, SLA, and status-history rules
hostelfix_ai.py         Secure image validation and optional ONNX inference
maintenance_intelligence.py  Explainable urgency and recurrence rules
repair_verification.py  Conservative before/after alignment and metrics
schema_mysql.sql        Normalized MySQL schema
sample_data_mysql.sql   MySQL sample accounts and complaint data
schema_sqlite.sql       Quick-demo schema
templates/              Responsive role-based pages
static/styles.css       Responsive visual design
static/uploads/         Uploaded complaint images (created at runtime)
instance/               Local SQLite database (created at runtime)
tests/test_app.py       Functional regression tests
docs/PROJECT_DOCUMENTATION.md  SRS, 10 lab experiments, diagrams, and test plan
docs/AI_MODEL_CARD.md          Inference contract, dataset limits, evaluation protocol
docs/HOSTELFIX_AI_DEMO.md      Architecture, demo script, presentation, judge Q&A
docs/API.md                    Route roles, preview contract, additive data tables
requirements.txt        Python dependencies
```

## Software engineering documentation

See [docs/PROJECT_DOCUMENTATION.md](docs/PROJECT_DOCUMENTATION.md) for the architecture, SRS, normalized ER model, WBS variants, DFD/state/use-case/class/sequence/component/deployment diagrams, storyboard, Agile plan, feasibility, risks, requirements traceability matrix, detailed test cases, and presentation outline.
