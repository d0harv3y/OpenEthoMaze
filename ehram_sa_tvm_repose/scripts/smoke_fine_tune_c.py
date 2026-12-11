"""Ladder C smoke: adaptation_train on SLEAP→COCO pseudo, then re-infer.

Run with DeepLabCut venv python (PowerShell)::

    .\\Code\\DeepLabCut\\.venv\\Scripts\\python.exe `
      .\\Code\\OpenEthoMaze\\ehram_sa_tvm_repose\\scripts\\smoke_fine_tune_c.py
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import deeplabcut
from deeplabcut.pose_estimation_pytorch.config import PoseConfig
from deeplabcut.pose_estimation_pytorch.modelzoo.train_from_coco import adaptation_train
from deeplabcut.pose_estimation_pytorch.modelzoo.utils import get_super_animal_snapshot_path


SUPERANIMAL = "superanimal_topviewmouse"
MODEL = "hrnet_w32"
DETECTOR = "fasterrcnn_resnet50_fpn_v2"


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument(
        "--pseudo",
        type=Path,
        default=Path(r"C:\Users\d0harv3y\Code\OpenEthoMaze\ehram_sa_tvm_repose\out\pseudo_Test1_masked_noholes"),
    )
    p.add_argument(
        "--video",
        type=Path,
        default=Path(r"C:\Users\d0harv3y\Code\OpenEthoMaze\ehram_sa_tvm_repose\out\Test1_masked_noholes.mp4"),
    )
    p.add_argument(
        "--dest",
        type=Path,
        default=Path(r"C:\Users\d0harv3y\Code\OpenEthoMaze\ehram_sa_tvm_repose\out\fine_tune_c"),
    )
    p.add_argument("--epochs", type=int, default=4)
    p.add_argument("--detector-epochs", type=int, default=4)
    p.add_argument("--batch-size", type=int, default=8)
    p.add_argument("--skip-train", action="store_true")
    p.add_argument("--skip-infer", action="store_true")
    args = p.parse_args()

    pseudo = args.pseudo.resolve()
    model_folder = pseudo / "checkpoints"
    model_folder.mkdir(parents=True, exist_ok=True)
    train_json = pseudo / "annotations" / "train.json"
    if not train_json.is_file():
        raise FileNotFoundError(train_json)
    with train_json.open(encoding="utf-8") as f:
        n_ann = len(json.load(f).get("annotations", []))
    print(f"pseudo annotations: {n_ann}")
    if n_ann == 0:
        raise SystemExit("empty train.json")

    pose_snap = get_super_animal_snapshot_path(dataset=SUPERANIMAL, model_name=MODEL)
    det_snap = get_super_animal_snapshot_path(dataset=SUPERANIMAL, model_name=DETECTOR)

    config = PoseConfig.build_for_superanimal_inference(
        super_animal=SUPERANIMAL,
        model_name=MODEL,
        detector_name=DETECTOR,
        max_individuals=1,
        device="cuda",
    )
    config["runner"]["snapshot_prefix"] = f"snapshot-{MODEL}"
    config["detector"]["runner"]["snapshot_prefix"] = f"snapshot-{DETECTOR}"
    model_config_path = model_folder / "pytorch_config.yaml"
    config.to_yaml(model_config_path, overwrite=True)

    if not args.skip_train:
        print("adaptation_train starting…")
        adaptation_train(
            project_root=pseudo,
            model_folder=model_folder,
            train_file="train.json",
            test_file="test.json",
            model_config_path=model_config_path,
            device="cuda",
            epochs=args.epochs,
            save_epochs=1,
            detector_epochs=args.detector_epochs,
            detector_save_epochs=1,
            snapshot_path=str(pose_snap),
            detector_path=str(det_snap),
            batch_size=args.batch_size,
            detector_batch_size=args.batch_size,
        )
        print("adaptation_train done")

    pose_ckpts = sorted(model_folder.glob(f"snapshot-{MODEL}*.pt"))
    det_ckpts = sorted(model_folder.glob(f"snapshot-{DETECTOR}*.pt"))
    if not pose_ckpts or not det_ckpts:
        raise FileNotFoundError(f"missing checkpoints under {model_folder}")
    pose_ckpt = pose_ckpts[-1]
    det_ckpt = det_ckpts[-1]
    print(f"pose_ckpt={pose_ckpt}")
    print(f"det_ckpt={det_ckpt}")

    if not args.skip_infer:
        dest = args.dest.resolve()
        dest.mkdir(parents=True, exist_ok=True)
        video = args.video.resolve()
        print(f"re-infer {video} -> {dest}")
        deeplabcut.video_inference_superanimal(
            [str(video)],
            SUPERANIMAL,
            model_name=MODEL,
            detector_name=DETECTOR,
            max_individuals=1,
            video_adapt=False,
            cropping=None,
            dest_folder=str(dest),
            customized_pose_checkpoint=str(pose_ckpt),
            customized_detector_checkpoint=str(det_ckpt),
        )
        print("infer done")


if __name__ == "__main__":
    main()
