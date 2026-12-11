"""Ladder D: identity SA conversion + memory-replay fine-tune shuffle.

DeepLabCut venv (PowerShell)::

    cd C:\\Users\\d0harv3y\\Code\\DeepLabCut
    .\\.venv\\Scripts\\python.exe `
      C:\\Users\\d0harv3y\\Code\\OpenEthoMaze\\ehram_sa_tvm_repose\\scripts\\train_memory_replay_d.py

Flags:
  --prepare-only   conversion table + create_training_dataset, no train
  --shuffle N      memory-replay shuffle index (default 1)
  --epochs N       pose epochs (default 50)
  --detector-epochs N  detector epochs (default 0; Colab style — SA detector
                       snapshot still used for memory-replay prep)
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

_OEM = Path(r"C:\Users\d0harv3y\Code\OpenEthoMaze")
if str(_OEM) not in sys.path:
    sys.path.insert(0, str(_OEM))

from ehram_sa_tvm_repose.sa_tvm_parts import SA_TVM_BODYPARTS  # noqa: E402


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
    p.add_argument("--superanimal", type=str, default="superanimal_topviewmouse")
    p.add_argument("--model-name", type=str, default="hrnet_w32")
    p.add_argument("--detector-name", type=str, default="fasterrcnn_resnet50_fpn_v2")
    p.add_argument("--shuffle", type=int, default=1)
    p.add_argument("--epochs", type=int, default=50)
    p.add_argument("--save-epochs", type=int, default=10)
    p.add_argument("--detector-epochs", type=int, default=0)
    p.add_argument("--batch-size", type=int, default=8)
    p.add_argument("--displayiters", type=int, default=5)
    p.add_argument("--prepare-only", action="store_true")
    p.add_argument(
        "--train-only",
        action="store_true",
        help="Skip create_training_dataset (shuffle already built)",
    )
    p.add_argument(
        "--skip-conversion",
        action="store_true",
        help="Do not rewrite SuperAnimalConversionTables (already present)",
    )
    args = p.parse_args()

    import deeplabcut
    from deeplabcut import Engine
    from deeplabcut.modelzoo import build_weight_init
    from deeplabcut.modelzoo.utils import create_conversion_table
    from deeplabcut.utils import auxiliaryfunctions

    config_path = str(args.config.resolve())
    cfg = auxiliaryfunctions.read_config(config_path)

    # Identity map: project already uses full SA-TVM 27 names.
    # NOTE: prepare_memory_replay uses MaDLCPoseDataset when ``individuals`` is in
    # config (always true for create_new_project). CollectedData must therefore have
    # an ``individuals`` column level (see convert step in LADDER_D.md).
    if not args.skip_conversion:
        project_to_sa = {bp: bp for bp in SA_TVM_BODYPARTS}
        # Only map bodyparts that exist in project config
        bodyparts = list(cfg.get("bodyparts") or [])
        project_to_sa = {bp: bp for bp in bodyparts if bp in project_to_sa}
        missing = [bp for bp in SA_TVM_BODYPARTS if bp not in project_to_sa]
        if missing:
            print(f"warning: project missing SA parts (ok if intentional): {missing}")
        create_conversion_table(
            config=config_path,
            super_animal=args.superanimal,
            project_to_super_animal=project_to_sa,
        )
        print(f"wrote identity conversion table ({len(project_to_sa)} parts)")

    weight_init = build_weight_init(
        cfg=auxiliaryfunctions.read_config(config_path),
        super_animal=args.superanimal,
        model_name=args.model_name,
        detector_name=args.detector_name,
        with_decoder=True,
        memory_replay=True,
    )

    if not args.train_only:
        print(f"create_training_dataset shuffle={args.shuffle} net=top_down_{args.model_name}")
        deeplabcut.create_training_dataset(
            config_path,
            Shuffles=[args.shuffle],
            engine=Engine.PYTORCH,
            net_type=f"top_down_{args.model_name}",
            detector_type=args.detector_name,
            weight_init=weight_init,
            userfeedback=False,
        )
    else:
        print(f"--train-only: using existing shuffle={args.shuffle}")

    meta = {
        "config": config_path,
        "shuffle": args.shuffle,
        "superanimal": args.superanimal,
        "model_name": args.model_name,
        "detector_name": args.detector_name,
        "with_decoder": True,
        "memory_replay": True,
        "epochs": args.epochs,
        "detector_epochs": args.detector_epochs,
        "batch_size": args.batch_size,
    }
    out_meta = Path(config_path).parent / "memory_replay_train_meta.json"
    out_meta.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(f"meta -> {out_meta}")

    if args.prepare_only:
        print("--prepare-only: skipping train_network")
        return 0

    print(
        f"train_network shuffle={args.shuffle} epochs={args.epochs} "
        f"detector_epochs={args.detector_epochs} batch_size={args.batch_size}"
    )
    deeplabcut.train_network(
        config_path,
        shuffle=args.shuffle,
        detector_epochs=args.detector_epochs,
        epochs=args.epochs,
        save_epochs=args.save_epochs,
        batch_size=args.batch_size,
        displayiters=args.displayiters,
    )
    print("train_network finished")
    return 0


if __name__ == "__main__":
    sys.exit(main())
