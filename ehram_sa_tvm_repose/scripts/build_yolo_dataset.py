"""Build Ultralytics YOLO detect dataset from a labeled frame pack.

Expects pack layout from ``select_detector_label_frames.py`` +
``label_yolo_boxes.py`` (``images/``, ``labels/``, ``manifest.jsonl``).

Writes ``dataset/`` with train/val splits, ``dataset.yaml``, and split
manifest. Only images with a non-empty label file are included.

    uv run --extra yolo python ehram_sa_tvm_repose/scripts/build_yolo_dataset.py \\
      --pack ehram_sa_tvm_repose/out/detector_labels/kesner_mouse_pack \\
      --out ehram_sa_tvm_repose/out/detector_labels/kesner_mouse_yolo \\
      --val-fraction 0.2
"""

from __future__ import annotations

import argparse
import json
import random
import shutil
import sys
from pathlib import Path


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--pack", type=Path, required=True)
    p.add_argument(
        "--out",
        type=Path,
        default=Path("ehram_sa_tvm_repose/out/detector_labels/kesner_mouse_yolo"),
    )
    p.add_argument("--val-fraction", type=float, default=0.2)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--class-name", type=str, default="rodent")
    args = p.parse_args()

    images_dir = args.pack / "images"
    labels_dir = args.pack / "labels"
    if not images_dir.is_dir():
        print(f"missing images: {images_dir}", file=sys.stderr)
        return 2

    labeled: list[Path] = []
    for img in sorted(images_dir.glob("*.png")):
        lab = labels_dir / f"{img.stem}.txt"
        if lab.is_file() and lab.read_text(encoding="utf-8").strip():
            labeled.append(img)
    if len(labeled) < 5:
        print(
            f"need ≥5 labeled frames, found {len(labeled)} — finish label_yolo_boxes.py",
            file=sys.stderr,
        )
        return 2

    rng = random.Random(args.seed)
    order = labeled[:]
    rng.shuffle(order)
    n_val = max(1, int(round(len(order) * args.val_fraction)))
    if n_val >= len(order):
        n_val = max(1, len(order) // 5)
    val_set = set(order[:n_val])
    train_set = [x for x in order if x not in val_set]

    for split in ("train", "val"):
        (args.out / "images" / split).mkdir(parents=True, exist_ok=True)
        (args.out / "labels" / split).mkdir(parents=True, exist_ok=True)

    def copy_split(imgs: list[Path], split: str) -> None:
        for img in imgs:
            lab = labels_dir / f"{img.stem}.txt"
            shutil.copy2(img, args.out / "images" / split / img.name)
            shutil.copy2(lab, args.out / "labels" / split / lab.name)

    copy_split(train_set, "train")
    copy_split(sorted(val_set, key=lambda p: p.name), "val")

    yaml_path = args.out / "dataset.yaml"
    yaml_path.write_text(
        "\n".join(
            [
                f"path: {args.out.resolve().as_posix()}",
                "train: images/train",
                "val: images/val",
                "names:",
                f"  0: {args.class_name}",
                "",
            ]
        ),
        encoding="utf-8",
    )

    split_manifest = {
        "pack": str(args.pack.resolve()),
        "out": str(args.out.resolve()),
        "class_name": args.class_name,
        "n_labeled": len(labeled),
        "n_train": len(train_set),
        "n_val": len(val_set),
        "val_fraction": args.val_fraction,
        "seed": args.seed,
        "train": [p.name for p in train_set],
        "val": [p.name for p in sorted(val_set, key=lambda x: x.name)],
    }
    (args.out / "split_manifest.json").write_text(
        json.dumps(split_manifest, indent=2),
        encoding="utf-8",
    )
    print(json.dumps({k: split_manifest[k] for k in split_manifest if k not in ("train", "val")}, indent=2))
    print(f"dataset.yaml → {yaml_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
