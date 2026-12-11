"""Pose-only SA-TVM using pre-exported SLEAP boxes (no Faster R-CNN).

Requires ``export_sleap_bboxes.py`` output (OEM ``uv run``). Then DeepLabCut venv::

    .\\Code\\DeepLabCut\\.venv\\Scripts\\python.exe `
      .\\Code\\OpenEthoMaze\\ehram_sa_tvm_repose\\scripts\\smoke_sleap_bbox_pose.py --mode both
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

# ehram_sa_tvm_repose/scripts → repo root (OpenEthoMaze)
_REPO_ROOT = Path(__file__).resolve().parents[2]
_PILOT_OUT = _REPO_ROOT / "ehram_sa_tvm_repose" / "out"
_DEFAULT_LADDER_D_POSE = (
    _REPO_ROOT / "inputs" / "models" / "sa_tvm_ladder_d" / "snapshot-best-050.pt"
)


def load_contexts(
    bboxes_path: Path,
    *,
    carry_forward: bool,
    min_side: float = 0.0,
) -> tuple[list[dict], dict]:
    data = np.load(bboxes_path)
    bboxes = data["bboxes"]
    valid = data["valid"].astype(bool)
    n = int(bboxes.shape[0])
    contexts: list[dict] = []
    last: np.ndarray | None = None
    n_fresh = n_carry = n_empty = n_reject_tiny = 0
    for fi in range(n):
        ok = bool(valid[fi]) and not np.any(np.isnan(bboxes[fi]))
        if ok and min_side > 0:
            if float(bboxes[fi][2]) < min_side or float(bboxes[fi][3]) < min_side:
                ok = False
                n_reject_tiny += 1
        if ok:
            last = bboxes[fi].reshape(1, 4).astype(np.float64)
            contexts.append({"bboxes": last.copy()})
            n_fresh += 1
        elif carry_forward and last is not None:
            contexts.append({"bboxes": last.copy()})
            n_carry += 1
        else:
            contexts.append({"bboxes": np.zeros((0, 4), dtype=np.float64)})
            n_empty += 1
    stats = {
        "n_frames": n,
        "n_fresh": n_fresh,
        "n_carry": n_carry,
        "n_empty": n_empty,
        "n_reject_tiny": n_reject_tiny,
        "min_side": min_side,
        "bboxes_path": str(bboxes_path),
    }
    return contexts, stats


def run_pose_only(
    *,
    video: Path,
    contexts: list[dict],
    dest: Path,
    pose_checkpoint: Path,
    tag: str,
    batch_size: int,
    labeled: bool,
    dotsize: int = 2,
) -> Path:
    import deeplabcut.pose_estimation_pytorch as pep
    from deeplabcut.pose_estimation_pytorch.apis.videos import (
        create_df_from_prediction,
        video_inference,
    )
    from deeplabcut.pose_estimation_pytorch.config import PoseConfig
    from deeplabcut.modelzoo.utils import get_super_animal_scorer
    from deeplabcut.utils.pseudo_label import NumpyEncoder

    dest.mkdir(parents=True, exist_ok=True)
    model_cfg = PoseConfig.build_for_superanimal_inference(
        super_animal="superanimal_topviewmouse",
        model_name="hrnet_w32",
        detector_name="fasterrcnn_resnet50_fpn_v2",
        max_individuals=1,
        device="cuda",
    )
    pose_runner = pep.get_pose_inference_runner(
        model_cfg,
        snapshot_path=str(pose_checkpoint),
        max_individuals=1,
        batch_size=batch_size,
        device="cuda",
    )
    video_it = pep.VideoIterator(str(video))
    video_it.set_context(contexts)

    print(f"[{tag}] pose-only infer checkpoint={pose_checkpoint}", flush=True)
    predictions = video_inference(video_it, pose_runner=pose_runner, detector_runner=None)
    dlc_scorer = get_super_animal_scorer(
        "superanimal_topviewmouse",
        str(pose_checkpoint),
        None,
        None,
    )
    prefix = f"{video.stem}_{dlc_scorer}_sleap_bbox_{tag}"
    create_df_from_prediction(
        predictions=predictions,
        dlc_scorer=dlc_scorer,
        multi_animal=True,
        model_cfg=model_cfg,
        output_path=dest,
        output_prefix=prefix,
    )
    with (dest / f"{prefix}.json").open("w", encoding="utf-8") as f:
        json.dump(predictions, f, cls=NumpyEncoder)

    if labeled:
        try:
            from deeplabcut.modelzoo.utils import get_superanimal_colormaps
            from deeplabcut.utils.make_labeled_video import create_video

            h5 = dest / f"{prefix}.h5"
            out_vid = dest / f"{prefix}_labeled.mp4"
            cmap = get_superanimal_colormaps()["superanimal_topviewmouse"]
            w, h = video_it.dimensions
            create_video(
                str(video),
                str(h5),
                pcutoff=0.4,
                fps=video_it.fps,
                bbox=(0, w, 0, h),
                cmap=cmap,
                output_path=str(out_vid),
                dotsize=int(dotsize),
                plot_bboxes=True,
                bboxes_list=[
                    {
                        "bboxes": c["bboxes"],
                        "bbox_scores": np.ones((len(c["bboxes"]),), dtype=np.float64),
                    }
                    for c in contexts
                ],
                bboxes_pcutoff=0.0,
            )
            print(f"[{tag}] labeled -> {out_vid}", flush=True)
        except Exception as exc:  # noqa: BLE001
            print(f"[{tag}] labeled video skipped: {exc}", flush=True)

    out_h5 = dest / f"{prefix}.h5"
    print(f"[{tag}] h5 -> {out_h5}", flush=True)
    return out_h5


def qc_h5(h5: Path, tag: str) -> None:
    import pandas as pd

    df = pd.read_hdf(h5)
    scorer = df.columns.get_level_values(0)[0]
    ind = df.columns.get_level_values(1)[0]
    floor = 0.5
    parts = ["head_midpoint", "nose", "neck", "mouse_center", "tail_base"]
    print(f"=== QC {tag} frames={len(df)} ===", flush=True)
    for part in parts:
        lik = df[(scorer, ind, part, "likelihood")].to_numpy(float)
        print(
            f"  {part:16s} median={np.nanmedian(lik):.3f} pct<{floor}={100 * np.mean(lik < floor):.1f}%",
            flush=True,
        )
    arr = df.xs("likelihood", axis=1, level="coords").to_numpy(float)
    mx = np.nanmax(arr, axis=1)
    hm = df[(scorer, ind, "head_midpoint", "likelihood")].to_numpy(float)
    nose = df[(scorer, ind, "nose", "likelihood")].to_numpy(float)
    neck = df[(scorer, ind, "neck", "likelihood")].to_numpy(float)
    mc = df[(scorer, ind, "mouse_center", "likelihood")].to_numpy(float)
    ok = (hm >= floor) | (nose >= floor) | (neck >= floor) | (mc >= floor)
    print(f"  any>=0.5 frames {int(np.sum(mx >= 0.5))}/{len(mx)}", flush=True)
    print(f"  spot_chain_ok @{floor} {100 * ok.mean():.1f}%", flush=True)
    print(f"  pct cells >0 {100 * np.mean(arr > 0):.2f}%", flush=True)


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--video",
        type=Path,
        default=_PILOT_OUT / "Test1_masked_noholes.mp4",
        help="Local video (gitignored out/ or machine data root)",
    )
    p.add_argument(
        "--bboxes",
        type=Path,
        default=_PILOT_OUT / "sleap_bbox" / "bboxes.npz",
        help="From export_sleap_bboxes.py (or detector→npz.npz)",
    )
    p.add_argument(
        "--dest",
        type=Path,
        default=_PILOT_OUT / "sleap_bbox",
        help="QC outputs under gitignored out/",
    )
    p.add_argument(
        "--fine-tune-pose",
        type=Path,
        default=_DEFAULT_LADDER_D_POSE,
        help="Ladder-D pose checkpoint (default: inputs/models/sa_tvm_ladder_d/)",
    )
    p.add_argument("--mode", choices=("stock", "finetune", "both"), default="both")
    p.add_argument("--batch-size", type=int, default=1)
    p.add_argument("--no-carry-forward", action="store_true")
    p.add_argument("--no-labeled", action="store_true")
    p.add_argument(
        "--dotsize",
        type=int,
        default=2,
        help="Overlay marker radius in labeled video (DLC default was 6)",
    )
    p.add_argument(
        "--min-box-side",
        type=float,
        default=64.0,
        help="Ignore exported boxes smaller than this (use carry-forward instead)",
    )
    args = p.parse_args()

    video = args.video.resolve()
    bboxes_path = args.bboxes.resolve()
    dest = args.dest.resolve()
    if not bboxes_path.is_file():
        raise FileNotFoundError(f"missing {bboxes_path}; run export_sleap_bboxes.py first")

    contexts, stats = load_contexts(
        bboxes_path,
        carry_forward=not args.no_carry_forward,
        min_side=float(args.min_box_side),
    )
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "bbox_context_stats.json").write_text(json.dumps(stats, indent=2), encoding="utf-8")
    print("bbox_stats", stats, flush=True)

    from deeplabcut.pose_estimation_pytorch.modelzoo.utils import get_super_animal_snapshot_path

    runs: list[tuple[str, Path]] = []
    if args.mode in ("stock", "both"):
        stock = Path(
            get_super_animal_snapshot_path(
                dataset="superanimal_topviewmouse",
                model_name="hrnet_w32",
            )
        )
        runs.append(("stock", stock))
    if args.mode in ("finetune", "both"):
        ft = args.fine_tune_pose.resolve()
        if not ft.is_file():
            raise FileNotFoundError(ft)
        runs.append(("finetune", ft))

    for tag, ckpt in runs:
        h5 = run_pose_only(
            video=video,
            contexts=contexts,
            dest=dest / tag,
            pose_checkpoint=ckpt,
            tag=tag,
            batch_size=args.batch_size,
            labeled=not args.no_labeled,
            dotsize=args.dotsize,
        )
        qc_h5(h5, tag)
    return 0


if __name__ == "__main__":
    sys.exit(main())
