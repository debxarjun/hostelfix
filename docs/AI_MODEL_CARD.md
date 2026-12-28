# HostelFix AI image analysis: model card and data plan

## Current status

The app contains an ONNX inference adapter, image validation, explainable priority rules, and conservative repair-image comparison. **There are no model weights in this repository, no model training run, and no HostelFix model evaluation results.** Until an audited ONNX detector and its sidecar configuration are provided, a complaint image is stored and the report says the model is unavailable. The application never substitutes sample detections.

## Dataset review

| Source | What it contains | Licence / constraint | Use in HostelFix |
| --- | --- | --- | --- |
| [SDNET2018, Utah State University](https://digitalcommons.usu.edu/all_datasets/48/) | Over 56,000 256×256 image patches from concrete bridge decks, walls, and pavements. Each patch is labeled cracked or uncracked. | CC BY 4.0. Cite the dataset authors and retain attribution. | Useful for a crack-patch classifier baseline. Its labels are patch-level binary labels, not object boxes; it does not cover water leakage, broken tiles, plaster, or electrical fittings. It cannot alone validate a broad hostel defect detector. |
| [SDNET2018 dataset article](https://pmc.ncbi.nlm.nih.gov/articles/PMC6247444/) | Describes the dataset design and published AlexNet classification benchmarks. | Article is CC BY. The paper's scores are not HostelFix results. | Reference for protocol and limitations only. |
| [HKU building surface set on Roboflow Universe](https://universe.roboflow.com/hku-sdauc/building-surface) | 171 object-detection images across tile crack, tile delamination, and water seepage. | Listed as CC BY 4.0 by the dataset page. Verify the specific downloaded version and attribution before use. | Candidate for an exploratory baseline only. Its small size and three-class scope do not support claims about other defects or reliable field performance. |

The current adapter accepts a detector that returns actual boxes. It does not infer results from SDNET2018's binary patches. If the team trains a patch classifier, it must be integrated as a different task with tile-level candidate regions clearly labelled as classifier tiles, and it must not be presented as object-level localization.

## Inference contract

Set `HOSTELFIX_MODEL_PATH` to an ONNX detector and `HOSTELFIX_MODEL_CONFIG` to a JSON file. The model must accept float RGB NCHW input normalized to 0–1, with the configured width and height. Supported output formats are `yolo_v8` (`[1, 4 + classes, candidates]` or transposed) and `xyxy_conf_class` (`N × 6` in model-input pixels). Coordinates are mapped back through the adapter's letterbox transform. A sample sidecar is in `models/hostelfix-model.example.json`.

The sidecar's ordered `class_names` must exactly match the model output. Only the names explicitly mapped in `hostelfix_ai.py` are grouped into HostelFix categories. Unknown names are presented as unmapped. Confidence is the model's output score, not probability of truth, calibrated certainty, defect severity, or repair success.

## Training and evaluation protocol

Do not mix incompatible labels. For a new detector, collect permissioned hostel or comparable building images for the target classes and label boxes or masks consistently. Group images by source building, room, inspection session, or original photograph before making train/validation/test partitions to reduce near-duplicate leakage. Freeze the test split before tuning. Record dataset version, class map, licences, preprocessing, augmentation, seed, hardware, model hash, per-class precision/recall/F1, mAP@50, mAP@50–95, and confusion matrix. Report test results only after final evaluation. No evaluation numbers are published here because no HostelFix model has been trained or tested.

## Reproducible training implementation

`scripts/train_detector.py` starts from a YOLOv8 detector, trains on a YOLO-format dataset, requires an explicit `test:` split, evaluates that held-out split, and exports the best checkpoint to ONNX with a matching sidecar. It writes per-class and macro precision, recall, F1, mAP50, and mAP50-95 from the actual test run. Optional dependencies live in `requirements-training.txt`; no weights, datasets, or results are committed. The test split should be grouped by source room/building/photo session before training to limit near-duplicate leakage.

Promising public starting points have different task and domain limits: [SynCrack3D](https://huggingface.co/datasets/shiven2001/syncrack3d-dataset) offers synthetic cracked-wall boxes/masks under CC BY 4.0; [Mendeley water leakage](https://data.mendeley.com/datasets/xz2nykszbs/1) lists leakage images and train/validation JSON labels under CC BY 4.0 but no held-out test split; and [AV-Water Damage](https://universe.roboflow.com/assuralabs/av-water-damage) lists crack/stain/mold/damp classes and a CC BY 4.0 page licence. Review the specific versions, label quality, schema, and terms before use. None alone supports all target defects or establishes VIT-hostel performance. Electrical fittings and representative local surfaces still need permitted, expert-labelled photographs.

## Repair comparison

The verification module applies EXIF orientation, ORB feature matching, RANSAC homography alignment, SSIM, and an explicitly thresholded grayscale changed-pixel ratio. When alignment is stable, it saves an aligned after image and a pixel-difference heatmap for warden review. If a stored original model inspection has a category-matching bounding box, the difference metrics are also computed inside that model-proposed ROI; otherwise they use the whole aligned image. Canny edge overlap is descriptive. None of these signals establishes repair success. These are descriptive image metrics. The changed-pixel ratio counts aligned pixels with grayscale delta at least 30/255; lighting and shadows affect it. Neither metric is validated as a repair score. Too few features, unstable alignment, or too little overlap leaves the comparison inconclusive. Plumbing and electrical work always require a physical inspection note before warden approval. A warden remains responsible for every closure.

## Operational limitations

- Current complaint categories do not separate tile, plaster, and wall defects. Model class names are preserved in the report, while the broad app grouping remains `Other` until taxonomy is upgraded.
- ONNX sessions are cached per model revision and web worker, with conservative CPU thread counts. The first inference still loads the model and requests remain synchronous; sustained or heavy inference should move behind a background queue.
- ONNX CPU Runtime is required for configured inference. Keep model files outside public static paths and outside version control unless redistribution is approved.
- There is no voice reporting, trained prediction model, or validated safety classifier in this implementation.
