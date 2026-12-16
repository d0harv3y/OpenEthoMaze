"""Fine-tune an Ultralytics YOLO detector on a rodent box dataset.

Requires ``ultralytics`` (OEM: ``uv sync --extra yolo``).

    uv run --extra yolo python ehram_sa_tvm_repose/scripts/train_yolo_detector.py \\
      --data ehram_sa_tvm_repose/out/detector_labels/kesner_mouse_yolo/dataset.yaml \\
      --project ehram_sa_tvm_repose/out/detector_train \\
      --name kesner_mouse_yolov8n \\
      --model yolov8n.pt --epochs 80 --imgsz 640
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--data", type=Path, required=True, help="dataset.yaml")
    p.add_argument("--model", type=str, default="yolov8n.pt")
    p.add_argument(
        "--project",
        type=Path,
        default=Path("ehram_sa_tvm_repose/out/detector_train"),
    )
    p.add_argument("--name", type=str, default="kesner_mouse_yolov8n")
    p.add_argument("--epochs", type=int, default=80)
    p.add_argument("--imgsz", type=int, default=640)
    p.add_argument("--batch", type=int, default=8)
    p.add_argument("--device", type=str, default="0")
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--workers", type=int, default=4)
    args = p.parse_args()

    if not args.data.is_file():
        print(f"missing dataset yaml: {args.data}", file=sys.stderr)
        return 2

    try:
        from ultralytics import YOLO
    except ImportError:
        print(
            "ultralytics not installed — run: uv sync --extra yolo",
            file=sys.stderr,
        )
        return 2

    model = YOLO(args.model)
    # Absolute project path — Ultralytics otherwise nests under runs/detect/<relative>.
    project = args.project.resolve()
    project.mkdir(parents=True, exist_ok=True)
    results = model.train(
        data=str(args.data.resolve()),
        project=str(project),
        name=args.name,
        epochs=args.epochs,
        imgsz=args.imgsz,
        batch=args.batch,
        device=args.device,
        seed=args.seed,
        workers=args.workers,
        exist_ok=True,
    )

    run_dir = Path(results.save_dir) if hasattr(results, "save_dir") else args.project / args.name
    best = run_dir / "weights" / "best.pt"
    meta = {
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "data": str(args.data.resolve()),
        "base_model": args.model,
        "epochs": args.epochs,
        "imgsz": args.imgsz,
        "batch": args.batch,
        "device": args.device,
        "seed": args.seed,
        "run_dir": str(run_dir.resolve()),
        "best_pt": str(best.resolve()) if best.is_file() else None,
    }
    (run_dir / "train_meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(json.dumps(meta, indent=2))
    if best.is_file():
        print(f"best weights: {best}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
