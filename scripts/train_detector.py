"""Train, evaluate and export a reproducible HostelFix YOLO detection candidate.

The script expects a permissioned Ultralytics YOLO detection dataset with a
source-grouped, untouched test split. It deliberately does not download data or
publish metrics until a real training and held-out evaluation run is completed.
"""
from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

import yaml


def ordered_names(value):
    if isinstance(value, list):
        names = [str(name).strip() for name in value]
    elif isinstance(value, dict):
        names = [str(name).strip() for _, name in sorted(value.items(), key=lambda item: int(item[0]))]
    else:
        raise ValueError("Dataset YAML must define `names` as a list or integer-keyed mapping.")
    if not names or any(not name for name in names) or len({name.lower() for name in names}) != len(names):
        raise ValueError("Dataset class names must be non-empty and unique, ignoring case.")
    return names


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", required=True, type=Path, help="YOLO dataset YAML with train, val, test and names")
    parser.add_argument("--pretrained", default="yolov8n.pt", help="Ultralytics detection checkpoint")
    parser.add_argument("--output", type=Path, default=Path("models/trained"))
    parser.add_argument("--run-name", default="hostelfix-defects-v1")
    parser.add_argument("--model-version", default="candidate-1")
    parser.add_argument("--epochs", type=int, default=100)
    parser.add_argument("--imgsz", type=int, default=640)
    parser.add_argument("--batch", type=int, default=16)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--device", default="0", help="GPU index, mps, or cpu")
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()

    data_path = args.data.resolve()
    if not data_path.is_file():
        parser.error(f"Dataset YAML not found: {data_path}")
    data_config = yaml.safe_load(data_path.read_text(encoding="utf-8")) or {}
    if not data_config.get("test"):
        parser.error("Dataset YAML must define a held-out `test:` split; validation data is not a substitute.")
    names = ordered_names(data_config.get("names"))
    if args.epochs < 1 or args.imgsz < 32 or args.batch < 1 or args.workers < 0:
        parser.error("epochs, imgsz and batch must be positive; workers cannot be negative.")

    try:
        from ultralytics import YOLO
    except ImportError as error:
        raise SystemExit("Install optional training dependencies with: py -m pip install -r requirements-training.txt") from error

    args.output = args.output.resolve()
    runs_dir = args.output / "runs"
    run = YOLO(args.pretrained)
    run.train(
        data=str(data_path), epochs=args.epochs, imgsz=args.imgsz, batch=args.batch,
        device=args.device, workers=args.workers, seed=args.seed, deterministic=True,
        project=str(runs_dir), name=args.run_name, exist_ok=False, plots=True,
    )
    run_directory = Path(run.trainer.save_dir)
    best_path = run_directory / "weights" / "best.pt"
    if not best_path.is_file():
        raise RuntimeError(f"Training did not produce the expected best checkpoint: {best_path}")

    best = YOLO(str(best_path))
    evaluation = best.val(
        data=str(data_path), split="test", imgsz=args.imgsz, batch=args.batch,
        device=args.device, workers=args.workers, plots=True, save_json=True,
    )
    box = evaluation.box
    precision = [float(value) for value in box.p]
    recall = [float(value) for value in box.r]
    ap50 = [float(value) for value in box.ap50]
    ap50_95 = [float(value) for value in box.ap]
    class_ids = [int(value) for value in box.ap_class_index]
    per_class = {}
    for offset, class_id in enumerate(class_ids):
        p = precision[offset] if offset < len(precision) else 0.0
        r = recall[offset] if offset < len(recall) else 0.0
        per_class[names[class_id]] = {
            "precision": p,
            "recall": r,
            "f1": 2 * p * r / (p + r) if p + r else 0.0,
            "map50": ap50[offset] if offset < len(ap50) else 0.0,
            "map50_95": ap50_95[offset] if offset < len(ap50_95) else 0.0,
        }

    args.output.mkdir(parents=True, exist_ok=True)
    checkpoint_path = args.output / f"{args.run_name}.pt"
    shutil.copy2(best_path, checkpoint_path)
    exported_path = Path(best.export(
        format="onnx", imgsz=args.imgsz, dynamic=False, simplify=False,
        nms=False, opset=12, device="cpu",
    ))
    onnx_path = args.output / f"{args.run_name}.onnx"
    if exported_path.resolve() != onnx_path.resolve():
        shutil.copy2(exported_path, onnx_path)

    sidecar = {
        "model_name": "HostelFix infrastructure defect detector",
        "model_version": args.model_version,
        "class_names": names,
        "input_size": [args.imgsz, args.imgsz],
        "output_format": "yolo_v8",
        "confidence_threshold": 0.25,
        "nms_threshold": 0.45,
        "training_seed": args.seed,
    }
    sidecar_path = onnx_path.with_suffix(onnx_path.suffix + ".json")
    sidecar_path.write_text(json.dumps(sidecar, indent=2) + "\n", encoding="utf-8")
    metrics = {
        "split": "test",
        "precision_macro": float(box.mp),
        "recall_macro": float(box.mr),
        "f1_macro": sum(item["f1"] for item in per_class.values()) / len(per_class) if per_class else 0.0,
        "map50": float(box.map50),
        "map50_95": float(box.map),
        "per_class": per_class,
        "run_directory": str(run_directory),
        "checkpoint": str(checkpoint_path),
        "onnx": str(onnx_path),
        "seed": args.seed,
    }
    metrics_path = args.output / f"{args.run_name}-test-metrics.json"
    metrics_path.write_text(json.dumps(metrics, indent=2) + "\n", encoding="utf-8")
    print(f"ONNX: {onnx_path}")
    print(f"Sidecar: {sidecar_path}")
    print(f"Held-out test metrics: {metrics_path}")
    print(json.dumps({key: metrics[key] for key in ("precision_macro", "recall_macro", "f1_macro", "map50", "map50_95")}, indent=2))


if __name__ == "__main__":
    main()
