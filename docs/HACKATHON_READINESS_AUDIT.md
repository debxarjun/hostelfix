# HostelFix hackathon readiness audit

## Existing product audit

| Area | Current implementation | Readiness and remaining constraint |
| --- | --- | --- |
| Sign-in and roles | Student registration, warden bootstrap, password hashing, CSRF-protected forms, role checks, account activation. | Implemented. Live account credentials remain deployment secrets. |
| Student workflow | Submit a complaint with location, severity, optional image, track status, cancel before assignment, and rate a resolved repair. | Implemented. An uploaded photo is not automatically a verified diagnosis. |
| Warden workflow | Search and filter complaints, view priorities and duplicates, adjust priority, assign technicians, manage users and SLA rules, export CSV, and review repair evidence. | Implemented. Dashboard now includes database-backed command-centre metrics and workload summaries. |
| Technician workflow | View active assignments, update status, upload an after photo and notes, and receive warden feedback. | Implemented. Technicians cannot approve or close their own repairs. |
| Defect inference | ONNX adapter validates image bytes, letterboxes RGB input, decodes real detector output, applies class-aware NMS, draws boxes, and reports explicit unavailable/error states. | Adapter is implemented and sessions are cached per model revision and web worker. **No model weights, dataset split, or HostelFix evaluation results are present**, so the live app cannot honestly claim defect predictions yet. |
| Repair verification | ORB feature matching, RANSAC homography alignment, SSIM, changed-pixel ratio, brightness/sharpness observations, and mandatory physical inspection for plumbing/electrical repairs. | Implemented as evidence description, not a validated repair-success classifier. Stable alignments now produce a reveal slider, difference heatmap, edge-overlap metric, and optional model-proposed region-of-interest analysis. Warden approval remains mandatory. |
| Infrastructure view | Recorded rooms, inferred floor labels, current open status, report history, and observed 30-day recurring-location counts. | Now filters by block, floor, category, and urgency. Room ordering is explicitly schematic; no physical floor plan or room coordinates are in project data. |
| Data and APIs | SQLite demo and MySQL deployment, schema initialization, private authenticated image route, complaint CSV, notifications and escalation job. | Implemented. Preview-only inference is not persisted or counted in analytics. |
| Deployment | Gunicorn Flask web process, Railway MySQL, Railway persistent upload volume, and scheduled SLA worker are the established architecture. | Keep existing DB and volume. Production redeploy and smoke check must run through Railway; this workspace may not have that connector enabled. |

## Changes in this upgrade

- Added the warden command centre: complaint totals, unresolved high priority, pending maintenance, average resolution time, recurring locations, block distribution, technician workload, saved AI inspection counts, and repair-verification outcomes. These values are queried from the database; the average uses complaint history timestamps.
- Added block filtering to the complaint table and clickable block workload rows.
- Cached loaded ONNX sessions per model file revision, capped CPU threads, validated sidecar thresholds/class names, and added conservative review guidance to actual detections.
- Added aligned after-image output and a pixel-difference heatmap when feature alignment succeeds. The detail page includes before/after images, an interactive reveal control, and metric limitations.
- Added room/category/urgency filters and expandable room history to the infrastructure view. This remains a room index rather than a fabricated physical plan.
- Added `scripts/train_detector.py` and `requirements-training.txt` for reproducible transfer learning, held-out test evaluation, metrics output, and ONNX export. Model files remain out of Git.
- Added functional tests for the command centre, block filtering, infrastructure filters, and comparison-image output.

## Blockers before claiming a genuine defect detector

1. Select and audit licensed training data for each claimed class. Available public candidates cover subsets and differ in image domain/annotation type; they are not a ready-made HostelFix dataset.
2. Collect institution-approved hostel-like images for wall cracks, leakage/dampness, tile/plaster damage, electrical fittings, and clean negatives. Keep people and identifying details out of training images or redact them.
3. Have knowledgeable reviewers label boxes consistently. Split by source room/building/session before augmentation and keep a test split untouched.
4. Run the training script and review per-class false positives/false negatives, precision, recall, F1, mAP50, and mAP50-95. Record exact data version, model hash, class order, seed, hardware, and results.
5. Install the exported ONNX and sidecar on private persistent deployment storage, set Railway variables, then test actual uploads and production latency.

The current repository includes a pipeline, not trained weights or evaluated results. A live demo should show the real unavailable state until steps 1–5 are completed. Do not claim that model inference works in production before installing and validating the model.

## Demo readiness

The complaint → assignment → technician evidence → warden review/rework/approval path is already covered by functional tests and the existing [demo script](HOSTELFIX_AI_DEMO.md). A water-leakage demo can reliably show workflow and visual comparison using real uploaded photos. The defect-detection step can only be demonstrated as real inference after the missing model artifact has been trained, evaluated, and configured.

Voice reporting and multilingual UI are not implemented. They are optional compared with completing the permissioned data/model evaluation and verifying the production deployment.
