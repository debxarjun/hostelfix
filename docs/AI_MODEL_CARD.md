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

## Repair comparison

The verification module applies EXIF orientation, ORB feature matching, RANSAC homography alignment, SSIM, and an explicitly thresholded grayscale changed-pixel ratio. These are descriptive image metrics. The changed-pixel ratio counts aligned pixels with grayscale delta at least 30/255; lighting and shadows affect it. Neither metric is validated as a repair score. Too few features, unstable alignment, or too little overlap leaves the comparison inconclusive. Plumbing and electrical work always require a physical inspection note before warden approval. A warden remains responsible for every closure.

## Operational limitations

- Current complaint categories do not separate tile, plaster, and wall defects. Model class names are preserved in the report, while the broad app grouping remains `Other` until taxonomy is upgraded.
- Model inference runs on the web process and may increase request time; large volume inference should move to a background worker.
- ONNX CPU Runtime is required for configured inference. Keep model files outside public static paths and outside version control unless redistribution is approved.
- There is no voice reporting, trained prediction model, or validated safety classifier in this implementation.

