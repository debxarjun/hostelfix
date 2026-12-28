"""Optional, real ONNX defect inference for HostelFix.

No model or result is bundled. Operators must supply model weights and a sidecar
JSON describing the model's classes and output format before inference runs.
"""
from __future__ import annotations

import json
import os
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageOps


CLASS_GROUPS = {
    "wall crack": "Other", "crack": "Other", "tile crack": "Other",
    "broken tile": "Other", "damaged plaster": "Other", "plaster damage": "Other",
    "water leakage": "Plumbing", "water leak": "Plumbing", "dampness": "Plumbing",
    "water seepage": "Plumbing", "leakage": "Plumbing",
    "damaged electrical fitting": "Electricity", "electrical damage": "Electricity",
    "electrical fitting": "Electricity", "broken switch": "Electricity",
}

REVIEW_GUIDANCE = {
    "Electricity": {
        "suggested_severity": "Immediate warden review",
        "recommended_action": "Keep people clear of the fitting and have a qualified electrician inspect it.",
    },
    "Plumbing": {
        "suggested_severity": "Confirm active leak and spread",
        "recommended_action": "Check whether water is still flowing and inspect nearby surfaces for spread.",
    },
    "Other": {
        "suggested_severity": "Manual maintenance assessment",
        "recommended_action": "Inspect the visible area and confirm the defect and scope before assigning work.",
    },
}


@lru_cache(maxsize=2)
def _onnx_session(model_path, modified_ns, model_size):
    """Reuse a loaded CPU session within each web worker; reload after file changes."""
    import onnxruntime as ort

    options = ort.SessionOptions()
    options.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
    options.intra_op_num_threads = max(1, int(os.environ.get("HOSTELFIX_INFERENCE_THREADS", "1")))
    options.inter_op_num_threads = 1
    options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
    return ort.InferenceSession(model_path, sess_options=options, providers=["CPUExecutionProvider"])


def validate_image(file_storage):
    """Validate decoded image content rather than trusting its filename/MIME."""
    try:
        file_storage.stream.seek(0)
        with Image.open(file_storage.stream) as image:
            image.verify()
            fmt = (image.format or "").upper()
        file_storage.stream.seek(0)
        with Image.open(file_storage.stream) as image:
            if image.width * image.height > 40_000_000:
                return False, None
        if fmt not in {"PNG", "JPEG", "WEBP"}:
            return False, None
        return True, fmt
    except Exception:
        try:
            file_storage.stream.seek(0)
        except Exception:
            pass
        return False, None


def _load_config(model_path: Path, config_path: Path | None):
    path = config_path or model_path.with_suffix(model_path.suffix + ".json")
    config = json.loads(path.read_text(encoding="utf-8"))
    classes = config.get("class_names")
    size = config.get("input_size", [640, 640])
    if not isinstance(classes, list) or not classes or not all(isinstance(x, str) for x in classes):
        raise ValueError("Model config must provide class_names as an ordered string list.")
    if any(not name.strip() for name in classes) or len({name.strip().lower() for name in classes}) != len(classes):
        raise ValueError("Model class_names must be non-empty and unique, ignoring case.")
    if not isinstance(size, list) or len(size) != 2 or min(map(int, size)) < 32:
        raise ValueError("Model config input_size must be [width, height].")
    if config.get("output_format", "yolo_v8") not in {"yolo_v8", "xyxy_conf_class"}:
        raise ValueError("Supported output_format values are yolo_v8 and xyxy_conf_class.")
    if not 0 <= float(config.get("confidence_threshold", 0.25)) <= 1:
        raise ValueError("confidence_threshold must be between 0 and 1.")
    if not 0 <= float(config.get("nms_threshold", 0.45)) <= 1:
        raise ValueError("nms_threshold must be between 0 and 1.")
    return config, int(size[0]), int(size[1])


def _letterbox(image, target_width, target_height):
    from PIL import Image
    width, height = image.size
    ratio = min(target_width / width, target_height / height)
    resized = image.resize((round(width * ratio), round(height * ratio)), Image.Resampling.BILINEAR)
    pad_x = (target_width - resized.width) / 2
    pad_y = (target_height - resized.height) / 2
    canvas = Image.new("RGB", (target_width, target_height), (114, 114, 114))
    canvas.paste(resized, (round(pad_x), round(pad_y)))
    return canvas, ratio, pad_x, pad_y


def _decode(output, fmt, classes, confidence_threshold, ratio, pad_x, pad_y, width, height):
    import numpy as np

    values = np.asarray(output)
    while values.ndim > 2 and values.shape[0] == 1:
        values = values[0]
    decoded = []
    if fmt == "xyxy_conf_class":
        if values.ndim != 2 or values.shape[1] < 6:
            raise ValueError("xyxy_conf_class output must be an N by 6 tensor.")
        for row in values:
            x1, y1, x2, y2, score, class_id = map(float, row[:6])
            cid = int(class_id)
            if score < confidence_threshold or cid < 0 or cid >= len(classes):
                continue
            decoded.append((x1, y1, x2, y2, score, cid))
    else:
        if values.ndim != 2:
            raise ValueError("YOLOv8 output must be a two-dimensional detection tensor.")
        # Ultralytics ONNX commonly emits [4+classes, candidates]; accept its transpose too.
        if values.shape[0] == 4 + len(classes):
            values = values.T
        if values.shape[1] != 4 + len(classes):
            raise ValueError("YOLOv8 output columns must match 4 box values plus configured classes.")
        for row in values:
            scores = row[4:]
            cid = int(np.argmax(scores))
            score = float(scores[cid])
            if score < confidence_threshold:
                continue
            cx, cy, box_width, box_height = map(float, row[:4])
            decoded.append((cx - box_width / 2, cy - box_height / 2,
                            cx + box_width / 2, cy + box_height / 2, score, cid))
    result = []
    for x1, y1, x2, y2, score, cid in decoded:
        coords = [
            max(0, min(width, round((x1 - pad_x) / ratio))),
            max(0, min(height, round((y1 - pad_y) / ratio))),
            max(0, min(width, round((x2 - pad_x) / ratio))),
            max(0, min(height, round((y2 - pad_y) / ratio))),
        ]
        if coords[2] <= coords[0] or coords[3] <= coords[1]:
            continue
        result.append({"class_name": classes[cid], "class_group": CLASS_GROUPS.get(classes[cid].strip().lower()),
                       "confidence": round(float(score), 6), "box_xyxy": coords})
    return result


def inspect_image(image_path, upload_folder, model_path=None, config_path=None):
    """Run configured ONNX inference and save a real annotated image if available."""
    model_path = Path(model_path or os.environ.get("HOSTELFIX_MODEL_PATH", "")) if (model_path or os.environ.get("HOSTELFIX_MODEL_PATH")) else None
    config_path = Path(config_path or os.environ.get("HOSTELFIX_MODEL_CONFIG", "")) if (config_path or os.environ.get("HOSTELFIX_MODEL_CONFIG")) else None
    base = {"status": "unavailable", "model_name": None, "model_version": None,
            "detections": [], "unsupported_classes": [], "annotated_path": None}
    if not model_path:
        base["message"] = "No defect model is configured. Image saved; manual inspection is required."
        return base
    if not model_path.is_file():
        base["message"] = "Configured model file was not found. Image saved; manual inspection is required."
        return base
    try:
        config, target_width, target_height = _load_config(model_path, config_path)
        import numpy as np
        with Image.open(image_path) as source:
            image = ImageOps.exif_transpose(source).convert("RGB")
        padded, ratio, pad_x, pad_y = _letterbox(image, target_width, target_height)
        tensor = np.asarray(padded, dtype=np.float32).transpose(2, 0, 1)[None, ...] / 255.0
        stat = model_path.stat()
        session = _onnx_session(str(model_path.resolve()), stat.st_mtime_ns, stat.st_size)
        raw = session.run(None, {session.get_inputs()[0].name: tensor})[0]
        detections = _decode(raw, config.get("output_format", "yolo_v8"), config["class_names"],
                             float(config.get("confidence_threshold", 0.25)), ratio, pad_x, pad_y,
                             image.width, image.height)
        # Class-aware NMS is delegated to OpenCV when it is installed; without it the
        # model's thresholded detections remain real and are not silently discarded.
        try:
            import cv2
            kept = []
            for group in sorted({d["class_name"] for d in detections}):
                subset = [d for d in detections if d["class_name"] == group]
                boxes = [[d["box_xyxy"][0], d["box_xyxy"][1], d["box_xyxy"][2]-d["box_xyxy"][0], d["box_xyxy"][3]-d["box_xyxy"][1]] for d in subset]
                indices = cv2.dnn.NMSBoxes(boxes, [d["confidence"] for d in subset],
                                           float(config.get("confidence_threshold", 0.25)),
                                           float(config.get("nms_threshold", 0.45)))
                kept.extend(subset[int(i)] for i in (indices.flatten() if len(indices) else []))
            detections = kept
        except ImportError:
            pass
        for detection in detections:
            guidance = REVIEW_GUIDANCE.get(detection.get("class_group"), REVIEW_GUIDANCE["Other"])
            detection.update(guidance)
        annotated = image.copy()
        draw = ImageDraw.Draw(annotated)
        for detection in detections:
            box = detection["box_xyxy"]
            draw.rectangle(box, outline=(236, 69, 79), width=max(2, image.width // 400))
            draw.text((box[0], max(0, box[1] - 18)),
                      f"{detection['class_name']} {detection['confidence']:.2f}", fill=(190, 25, 36))
        out_name = f"inspection-{os.urandom(8).hex()}.jpg"
        annotated.save(Path(upload_folder) / out_name, format="JPEG", quality=90)
        base.update(status="ready", model_name=str(config.get("model_name") or model_path.stem),
                    model_version=str(config.get("model_version") or "unspecified"), detections=detections,
                    unsupported_classes=sorted({d["class_name"] for d in detections if not d["class_group"]}),
                    annotated_path=f"uploads/{out_name}",
                    message=("No supported defect class was detected above the configured threshold." if not detections
                             else "Detections are model predictions and require staff review; confidence is not certainty."))
        return base
    except Exception as error:
        base.update(status="error", message=f"Model inference could not be completed ({type(error).__name__}). Check the model and configuration.")
        return base
