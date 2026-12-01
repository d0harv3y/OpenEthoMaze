"""All-raters Sturman MLP → fine-tune on Davis DOH → LOOCV + labeler preds.

Example (18-video DOH set, Test 85 not 42)::

    uv run --extra sleap python of_rear_classifier/scripts/run_davis_finetune.py `
      --videos "133,29,154,94,247,181,85,75,141,103,241,210,86,68,148,119,228,191"

Ablations::

    # A) unscored → None during FT
    … --ft-mask-mode fill_unscored_none --pred-tag pooled_ft_fill `
      --out-dir …/davis_finetune_fill --sturman-pooled-pt …/sturman_pooled.pt

    # B) drop explicit None in FT; abstain if max-p < 0.8
    … --ft-mask-mode covered_drop_none --pred-conf-min 0.8 --pred-tag pooled_ft_p08 `
      --out-dir …/davis_finetune_p08 --sturman-pooled-pt …/sturman_pooled.pt
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from of_rear_classifier.davis_finetune import FT_MASK_MODES, run_davis_finetune


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument(
        "--oft-root",
        type=Path,
        default=Path(r"C:\Users\admin\code\DLCAnalyzer\data\OFT"),
    )
    p.add_argument(
        "--sa-h5-dir",
        type=Path,
        default=Path(r"D:\Open Field Frailty\Open Field - superanimal"),
    )
    p.add_argument(
        "--kpms-root",
        type=Path,
        default=Path(r"D:\Open Field Frailty\Open Field - kpms_sa13_per_video"),
    )
    p.add_argument(
        "--quad-csv",
        type=Path,
        default=Path(r"D:\DeepLabCut\of_frailty\floor_quads\floor_quads.csv"),
    )
    p.add_argument(
        "--videos",
        type=str,
        required=True,
        help='comma list of test numbers or "Test N" ids, e.g. "133,29,…" or "Test 133,Test 29"',
    )
    p.add_argument("--davis-scorer", type=str, default="DOH")
    p.add_argument(
        "--out-dir",
        type=Path,
        default=_ROOT / "runs" / "davis_finetune",
    )
    p.add_argument(
        "--pred-dir",
        type=Path,
        default=Path(r"D:\Open Field Frailty\base_transfer_pred"),
        help="labeler sibling folder (pred_<video>_<tag>.csv)",
    )
    p.add_argument("--sturman-epochs", type=int, default=10)
    p.add_argument("--ft-epochs", type=int, default=5)
    p.add_argument("--ft-lr", type=float, default=1e-4)
    p.add_argument("--batch-size", type=int, default=256)
    p.add_argument("--device", type=str, default=None)
    p.add_argument("--no-loocv", action="store_true", help="skip LOOCV; final preds only")
    p.add_argument(
        "--ft-mask-mode",
        type=str,
        default="covered",
        choices=list(FT_MASK_MODES),
        help="which Davis windows enter fine-tune (default: covered painted frames)",
    )
    p.add_argument(
        "--pred-conf-min",
        type=float,
        default=None,
        help="if set, force pred→None when max softmax < this (e.g. 0.8)",
    )
    p.add_argument(
        "--pred-tag",
        type=str,
        default="pooled_ft",
        help="suffix for pred_<video>_<tag>.csv",
    )
    p.add_argument(
        "--sturman-pooled-pt",
        type=Path,
        default=None,
        help="reuse existing sturman_pooled.pt (skip retrain)",
    )
    args = p.parse_args(argv)

    videos: list[str] = []
    for part in args.videos.split(","):
        s = part.strip()
        if not s:
            continue
        if s.lower().startswith("test"):
            videos.append(s if s.startswith("Test") else f"Test {s.split()[-1]}")
        else:
            videos.append(f"Test {s}")

    run_davis_finetune(
        oft_root=args.oft_root,
        davis_videos=videos,
        sa_h5_dir=args.sa_h5_dir,
        kpms_root=args.kpms_root,
        quad_csv=args.quad_csv,
        davis_scorer=args.davis_scorer,
        out_dir=args.out_dir,
        pred_dir=args.pred_dir,
        sturman_epochs=args.sturman_epochs,
        ft_epochs=args.ft_epochs,
        ft_lr=args.ft_lr,
        batch_size=args.batch_size,
        device=args.device,
        run_loocv=not args.no_loocv,
        ft_mask_mode=args.ft_mask_mode,
        pred_conf_min=args.pred_conf_min,
        pred_tag=args.pred_tag,
        sturman_pooled_pt=args.sturman_pooled_pt,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
