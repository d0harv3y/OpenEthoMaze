"""Lever 1: memory-replay train with SLEAP boxes as top-down crops.

Pre-req (OEM env)::

    uv run python ehram_sa_tvm_repose/scripts/build_sleap_bbox_train_map.py

DeepLabCut venv::

    .\\.venv\\Scripts\\python.exe ...\\train_memory_replay_sleap_boxes.py --shuffle 2
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path


def patch_coco_bboxes(train_json: Path, image_to_bbox: dict[str, list[float]]) -> dict:
    data = json.loads(train_json.read_text(encoding="utf-8"))
    id_to_rel: dict[int, str] = {}
    for image in data["images"]:
        parts = Path(image["file_name"]).parts
        if len(parts) >= 3 and "labeled-data" in parts:
            i = parts.index("labeled-data")
            rel = "/".join(parts[i : i + 3])
        else:
            rel = "/".join(Path(image["file_name"]).as_posix().split("/")[-3:])
        id_to_rel[int(image["id"])] = rel

    n_patched = 0
    n_keep = 0
    for anno in data["annotations"]:
        rel = id_to_rel.get(int(anno["image_id"]))
        if rel and rel in image_to_bbox:
            anno["bbox"] = image_to_bbox[rel]
            _, _, w, h = anno["bbox"]
            anno["area"] = float(w * h)
            n_patched += 1
        else:
            n_keep += 1
    train_json.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return {
        "n_images": len(id_to_rel),
        "n_patched": n_patched,
        "n_keep_kp_hull": n_keep,
    }


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--config",
        type=Path,
        default=Path(
            r"C:\Users\d0harv3y\Code\OpenEthoMaze\ehram_sa_tvm_repose\out\ladder_d"
            r"\ehram_sa_tvm_D-oem-2026-12-09\config.yaml"
        ),
    )
    p.add_argument(
        "--bbox-map",
        type=Path,
        default=None,
        help="Default: <project>/sleap_bbox_train_map.json",
    )
    p.add_argument("--shuffle", type=int, default=2)
    p.add_argument("--epochs", type=int, default=50)
    p.add_argument("--save-epochs", type=int, default=10)
    p.add_argument("--batch-size", type=int, default=8)
    p.add_argument("--prepare-only", action="store_true")
    p.add_argument("--train-only", action="store_true")
    args = p.parse_args()

    import deeplabcut
    from deeplabcut import Engine
    from deeplabcut.modelzoo import build_weight_init
    from deeplabcut.pose_estimation_pytorch.modelzoo import memory_replay as mr
    from deeplabcut.utils import auxiliaryfunctions

    config_path = str(args.config.resolve())
    project = Path(config_path).parent
    map_path = (
        args.bbox_map.resolve()
        if args.bbox_map
        else project / "sleap_bbox_train_map.json"
    )
    if not map_path.is_file():
        raise FileNotFoundError(
            f"missing {map_path}; run build_sleap_bbox_train_map.py in OEM env first"
        )
    image_to_bbox = json.loads(map_path.read_text(encoding="utf-8"))
    print(f"loaded SLEAP bbox map: {len(image_to_bbox)} images")

    weight_init = build_weight_init(
        cfg=auxiliaryfunctions.read_config(config_path),
        super_animal="superanimal_topviewmouse",
        model_name="hrnet_w32",
        detector_name="fasterrcnn_resnet50_fpn_v2",
        with_decoder=True,
        memory_replay=True,
    )

    if not args.train_only:
        print(f"create_training_dataset shuffle={args.shuffle}")
        deeplabcut.create_training_dataset(
            config_path,
            Shuffles=[args.shuffle],
            engine=Engine.PYTORCH,
            net_type="top_down_hrnet_w32",
            detector_type="fasterrcnn_resnet50_fpn_v2",
            weight_init=weight_init,
            userfeedback=False,
        )

    mr_cache = project / "memory_replay"
    if mr_cache.is_dir():
        shutil.rmtree(mr_cache)
        print(f"cleared {mr_cache}")

    _orig = mr.prepare_memory_replay_dataset

    def _patched(
        loader,
        source_dataset_folder,
        superanimal_name,
        model_snapshot_path,
        detector_snapshot_path,
        max_individuals=1,
        train_file="train.json",
        pose_threshold=0.0,
        device=None,
    ):
        train_json = Path(source_dataset_folder) / "annotations" / train_file
        stats = patch_coco_bboxes(train_json, image_to_bbox)
        print(f"patched COCO bboxes with SLEAP: {stats}", flush=True)
        (Path(source_dataset_folder) / "sleap_bbox_patch_stats.json").write_text(
            json.dumps(stats, indent=2), encoding="utf-8"
        )
        return _orig(
            loader,
            source_dataset_folder,
            superanimal_name,
            model_snapshot_path,
            detector_snapshot_path,
            max_individuals=max_individuals,
            train_file=train_file,
            pose_threshold=pose_threshold,
            device=device,
        )

    mr.prepare_memory_replay_dataset = _patched

    meta = {
        "lever": "sleap_bbox_memory_replay",
        "shuffle": args.shuffle,
        "n_sleap_bboxes": len(image_to_bbox),
        "bbox_map": str(map_path),
        "epochs": args.epochs,
        "baseline_spot_chain_pct": 35.7,
    }
    (project / "memory_replay_sleap_boxes_meta.json").write_text(
        json.dumps(meta, indent=2), encoding="utf-8"
    )

    if args.prepare_only:
        print("--prepare-only")
        return 0

    print(f"train_network shuffle={args.shuffle} epochs={args.epochs}")
    deeplabcut.train_network(
        config_path,
        shuffle=args.shuffle,
        detector_epochs=0,
        epochs=args.epochs,
        save_epochs=args.save_epochs,
        batch_size=args.batch_size,
        displayiters=5,
    )
    print("train_network finished")
    return 0


if __name__ == "__main__":
    sys.exit(main())
