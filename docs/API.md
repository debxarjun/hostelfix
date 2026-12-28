# HostelFix AI route and data reference

HostelFix uses Flask routes and form posts rather than a separate REST service. Mutating browser requests require the session CSRF token. Every endpoint below requires authentication unless noted; role restrictions are shown explicitly. Responses are HTML redirects/pages except for the inspection preview.

## Routes

| Method | Route | Role | Purpose |
| --- | --- | --- | --- |
| `GET`, `POST` | `/complaints/new` | Student | Create complaint with optional validated original photo, stored rule assessment, and post-submission model report. |
| `POST` | `/complaints/inspect` | Student | Validate and temporarily inspect a photo before submission. Returns JSON and an optional temporary annotated data URI. Temporary source and annotated files are removed after response. |
| `GET` | `/complaints/<id>` | Owner student, current assigned technician, admin | Complaint, rule reasons, model report, original image, repair evidence, verification metrics, and audit history. |
| `POST` | `/complaints/<id>/status` | Assigned technician / admin | Technician may start assigned work. Admin may record `In Progress` or cancellation. Neither role closes by this route. |
| `POST` | `/complaints/<id>/repair-submissions` | Current assigned technician | Add an after-repair image and notes; create verification assessment and request warden review. |
| `POST` | `/admin/repair-submissions/<id>/decision` | Admin | Approve, request rework, or request physical inspection. Approval of a `PHYSICAL INSPECTION REQUIRED` result must include the acknowledgement checkbox and comment. |
| `GET` | `/uploads/<filename>` | Owner student, current assigned technician, admin | Serve only files linked to a complaint the user can currently view. Upload files are outside the static web root by default. |
| `GET` | `/admin/infrastructure` | Admin | Room status inferred from stored room IDs and last-30-day repeated report counts. |

### Inspection preview JSON

Successful request, whether a model is configured or not:

```json
{
  "status": "unavailable | ready | error",
  "message": "Human-readable state and limitation",
  "model_name": null,
  "model_version": null,
  "detections": [
    {"class_name": "wall crack", "class_group": "Other", "confidence": 0.91,
     "box_xyxy": [260, 270, 380, 370]}
  ],
  "unsupported_classes": [],
  "annotated_preview": "data:image/jpeg;base64,..."
}
```

`annotated_preview` is present only when real inference completes. Confidence is the configured model score, not certainty. Invalid or undecodable image input returns HTTP 400 with `{ "status": "error", "message": "..." }`.

## Additive data tables

The existing user, student, staff, complaint, assignment, history, notification, feedback, and settings tables remain. Initialization adds:

- `maintenance_assessments`: one versioned urgency assessment per complaint, including legacy SLA priority, recurrence count, distinct reporter count, and JSON reasons.
- `ai_inspections`: inspection status, original/annotated relative paths, model identity, and JSON report per uploaded complaint image.
- `repair_submissions`: immutable technician after-photo path, notes, and submitter/time.
- `repair_verifications`: append-only outcome and JSON comparison report per repair submission.
- `repair_decisions`: append-only warden decision, admin, comment, and time.

All image files are stored as files, not database blobs. Existing SQLite and MySQL schemas use `CREATE TABLE IF NOT EXISTS`; no production reset or table drop is required.

