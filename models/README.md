# Defect model files and reproducible training

No trained weights are included. The web app runs real ONNX model outputs only when an operator supplies a compatible detector and its `*.onnx.json` sidecar. Keep weights on private persistent storage or in an approved artifact store; `*.pt`, `*.onnx`, and `models/trained/` are ignored by Git.

## Training workflow

The optional pipeline starts from a pretrained Ultralytics YOLOv8 detector, trains on a labeled YOLO detection dataset, evaluates the held-out `test:` split, exports an ONNX model, and writes the sidecar format consumed by `hostelfix_ai.py`.

```powershell
py -m venv .venv-train
.\.venv-train\Scripts\Activate.ps1
py -m pip install -r requirements-training.txt
py scripts/train_detector.py --data C:\datasets\hostelfix\data.yaml --device 0 --epochs 100 --seed 42
```

Use `--device cpu` on a machine without a supported GPU. The YAML must define `train`, `val`, `test`, and ordered `names`. Keep the test set untouched until final evaluation. Group images by original photograph, room, building, or inspection session before splitting so near-duplicates do not leak across splits. Verify every label overlay before a long run. The script writes `models/trained/hostelfix-defects-v1.onnx`, its `.onnx.json` sidecar, a `.pt` checkpoint, run plots, and `*-test-metrics.json` with precision, recall, macro F1, mAP50, mAP50-95, and per-class values. Those metrics are emitted from that test run; this repository currently contains no result file or trained model.

The default checkpoint is `yolov8n.pt`, a small detection baseline. Change `--pretrained` only after comparing candidate models using the same data split and input size. The training package is separate from production requirements. Do not place training data, model checkpoints, or private hostel photographs in Git.

## Data candidates and limits

| Dataset | Useful labels | Caution |
| --- | --- | --- |
| [SynCrack3D](https://huggingface.co/datasets/shiven2001/syncrack3d-dataset) | Synthetic cracked-wall images with object annotations and masks; CC BY 4.0. | Synthetic rendering is not hostel camera data. Use as a supplemental source and report the domain gap. |
| [Water leakage, Mendeley Data](https://data.mendeley.com/datasets/xz2nykszbs/1) | Leakage images and train/validation JSON labels; CC BY 4.0. | The record does not provide a held-out test split. Inspect the annotation schema and make a source-grouped test split before use. |
| [AV-Water Damage, Roboflow Universe](https://universe.roboflow.com/assuralabs/av-water-damage) | Listed object-detection classes include crack, stain, mold, damp, and dampness; the page lists CC BY 4.0. | Check the exact dataset version, class definitions, label quality, attribution, and download terms before training. |
| [SDNET2018, Utah State University](https://digitalcommons.usu.edu/all_datasets/48/) | 56k+ cracked/uncracked concrete patches; CC BY 4.0. | Patch classification only, not object boxes, and not leakage, tile, plaster, or electrical-fitting labels. Do not pass it to the object detector as if it contained boxes. |

There is no single audited public dataset in this repository that covers hostel wall cracks, water leakage, broken tiles, damaged plaster, and damaged electrical fittings. In particular, electrical-fittings coverage needs permissioned, representative photos and consistent expert labels. A team must inspect data licences and annotation quality before combining data. Use site-specific images only with the institution's permission and appropriate student/privacy controls.

## Runtime configuration

Set `HOSTELFIX_MODEL_PATH` to the private ONNX path and `HOSTELFIX_MODEL_CONFIG` to the sidecar path, for example `/data/models/hostelfix-defects-v1.onnx` and `/data/models/hostelfix-defects-v1.onnx.json`. The sidecar class order must exactly match the exported model. It must accept RGB NCHW float input in the 0–1 range and produce YOLOv8 detection output at its configured fixed input size. The adapter letterboxes input images, maps boxes back to the original image, applies class-aware NMS, and draws the actual detected class/confidence/box. It caches one loaded CPU session per model file revision in each web worker. A missing or invalid model stays an explicit unavailable/error state; it never falls back to demo detections.

Only class names mapped in `hostelfix_ai.py` receive a HostelFix category group. Review guidance is a conservative operational suggestion, not model output or a diagnosis. Model confidence is not calibrated probability, severity, repair success, or safety clearance.