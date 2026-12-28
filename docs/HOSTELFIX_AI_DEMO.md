# HostelFix AI: demo and judge notes

## Abstract

HostelFix AI extends a hostel maintenance portal into a traceable workflow for reporting infrastructure issues, assigning maintenance staff, collecting repair photographs, and requiring warden approval before closure. It adds an ONNX computer-vision integration contract, deterministic maintenance priority rules, conservative before/after image comparison, and room-level recurrence views. Every model output and image metric is labelled with its limits; staff and wardens remain accountable for decisions.

## Problem and proposed solution

Conventional complaint portals record a ticket and often treat a technician's click as proof of completion. HostelFix AI links the original report to a technician's after-repair photograph and a warden decision. The image adapter can run an explicitly configured detector; the priority rules use reported severity and observed complaint history. Image comparison uses ORB/RANSAC alignment plus descriptive SSIM and changed-pixel measurements, but never declares a repair successful by itself.

## Technology and architecture

- Flask and Jinja pages with role-gated student, warden, and technician workflows.
- Existing SQLite/MySQL adapter and non-destructive additive tables.
- Pillow for decoded image validation and orientation handling.
- OpenCV for image alignment and comparison.
- ONNX Runtime for an operator-supplied compatible detector.
- Deterministic rules for urgency and recurrence; no trained predictive-maintenance claim.

```mermaid
flowchart TD
  Student[Student uploads issue photo] --> Flask[Flask complaint workflow]
  Flask --> Inspect[Optional ONNX detector]
  Inspect --> Report[Stored model report or explicit unavailable state]
  Flask --> Priority[Explainable 30-day priority rules]
  Priority --> DB[(Existing SQLite or MySQL + additive AI tables)]
  Warden[Warden assigns technician] --> Flask
  Tech[Technician submits after photo + notes] --> Compare[OpenCV alignment and descriptive metrics]
  Compare --> Review[Warden reviews photos, metrics, and physical checks]
  Review --> Decision[Approve, request rework, or request physical inspection]
  Decision --> DB
```

## Three-minute live demo script

1. **0:00–0:25:** Sign in as a student and report a plumbing issue with a real photo, location, and severity.
2. **0:25–0:50:** Show the saved original image, model report state, rule-based urgency, and the reasons behind it. If the detector has not been installed, show the honest unavailable/manual-review message.
3. **0:50–1:15:** Sign in as the warden, inspect the ticket and assign a technician. Mention that electrical complaints are immediately escalated by the rule set.
4. **1:15–1:45:** Sign in as the assigned technician, start work, submit an after photo and work notes. Show that the technician cannot close the complaint.
5. **1:45–2:25:** Return as warden and compare before and after photos, alignment status, SSIM, and changed-pixel ratio. For plumbing, show the physical inspection requirement.
6. **2:25–2:45:** Request rework, submit a new evidence item, then approve with a review note and physical-check acknowledgement where required.
7. **2:45–3:00:** Show the activity audit, admin repair-review count, room status view, and recurring-location counts.

Do not claim computer-vision detections in the live demo unless the compatible ONNX weights and matching sidecar have been installed and independently evaluated. A useful demo photo is not evidence of model performance.

## Five-minute presentation structure

1. **Problem (45 s):** Ticket closure does not establish that a visible issue improved or that safety-critical work is safe.
2. **Product (45 s):** HostelFix AI adds a connected inspection, assignment, repair evidence, and warden approval workflow to the existing role-based portal.
3. **Technical method (90 s):** Explain the optional ONNX detector contract, the explainable 30-day recurrence rules, and ORB/RANSAC before/after alignment with descriptive metrics.
4. **Live workflow (90 s):** Show student report → technician evidence → warden review/rework/approval.
5. **Limits and impact (30 s):** Explain that no detector weights or HostelFix evaluation results are included yet, and plumbing/electrical closure requires a physical check. Ask for permissioned hostel images to validate target classes.

## Likely judge questions

**Does the current repository include a trained defect model?** No. It includes an inference adapter and model configuration contract. Without audited ONNX weights it returns an unavailable report, never demo detections.

**Why not train on SDNET2018 and claim localization?** SDNET2018 provides cracked/uncracked 256-pixel patches. Those are image-level labels, not bounding boxes or masks, and the dataset does not cover all hostel defect categories. It is a candidate for a separate crack-patch baseline, not a complete hostel detector.

**Does SSIM prove the repair worked?** No. SSIM and the thresholded changed-pixel ratio describe image differences after feature alignment. Lighting, shadows, viewpoint, and camera changes affect them. The warden decides; plumbing and electrical repairs require physical inspection.

**Can a technician close their own ticket?** No. A technician can submit evidence. Only the warden can approve, and approval is audited. A rework decision requires new evidence before approval.

**Is priority machine learning?** No. It is a deterministic, versioned rule set using reported severity, category, repeat reports, and distinct reporters over 30 days. Reasons are stored with each complaint.

**What is required to demonstrate actual detections?** A legally usable ONNX model trained or validated for the target classes, its exact ordered class names and preprocessing contract, a representative held-out hostel-like test set, and recorded per-class metrics.

