"""Export per-frame SLEAP boxes (OEM env) for pose-only SA smoke.

Writes ``bboxes.npz`` with ``bboxes`` (T, 4) xywh and ``valid`` (T,) bool.
Invalid rows are NaN (consumer may carry-forward the last *accepted* box).

Default policy for EHRAM rats: **fixed-size** square centered on the SLEAP
keypoint centroid. Hull+pad mode tends to shrink on partial/junk tracks
(rat escapes the crop, or a speck becomes a 18px box).

    uv run python ehram_sa_tvm_repose/scripts/export_sleap_bboxes.py
    uv run python ehram_sa_tvm_repose/scripts/export_sleap_bboxes.py --mode hull --pad 0.5 --min-side 96
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import cv2
import numpy as np

from maze.core.anatomy import STANDARD_NODE_NAMES
from maze.pipeline.io.sleap_loader import load_slp_file


def _frame_points(
    traces: dict,
    fi: int,
    *,
    score_min: float,
) -> tuple[np.ndarray, np.ndarray, float]:
    """Return xs, ys, mean_score for visible nodes above score_min."""
    xs: list[float] = []
    ys: list[float] = []
    scores: list[float] = []
    for name in STANDARD_NODE_NAMES:
        tr = traces[name]
        if not tr["visible"][fi]:
            continue
        x = float(tr["x"][fi])
        y = float(tr["y"][fi])
        sc = float(tr["score"][fi])
        if np.isnan(x) or np.isnan(y) or sc < score_min:
            continue
        xs.append(x)
        ys.append(y)
        scores.append(sc)
    if not xs:
        return np.array([]), np.array([]), -1.0
    return np.asarray(xs), np.asarray(ys), float(np.mean(scores))


def _clamp_xywh(x: float, y: float, w: float, h: float, width: int, height: int) -> tuple[float, float, float, float] | None:
    w = max(1.0, w)
    h = max(1.0, h)
    # keep size; shift into frame if needed
    if w > width:
        w = float(width)
    if h > height:
        h = float(height)
    x = min(max(0.0, x), float(width) - w)
    y = min(max(0.0, y), float(height) - h)
    if w < 2 or h < 2:
        return None
    return x, y, w, h


def box_fixed(
    xs: np.ndarray,
    ys: np.ndarray,
    *,
    side: float,
    width: int,
    height: int,
) -> tuple[float, float, float, float] | None:
    cx = float(np.mean(xs))
    cy = float(np.mean(ys))
    x = cx - side / 2.0
    y = cy - side / 2.0
    return _clamp_xywh(x, y, side, side, width, height)


def box_hull(
    xs: np.ndarray,
    ys: np.ndarray,
    *,
    pad: float,
    min_side: float,
    width: int,
    height: int,
) -> tuple[float, float, float, float] | None:
    x0, x1 = float(xs.min()), float(xs.max())
    y0, y1 = float(ys.min()), float(ys.max())
    bw = max(1.0, x1 - x0)
    bh = max(1.0, y1 - y0)
    # Enforce minimum side while keeping center
    cx = 0.5 * (x0 + x1)
    cy = 0.5 * (y0 + y1)
    bw = max(bw * (1.0 + 2.0 * pad), min_side)
    bh = max(bh * (1.0 + 2.0 * pad), min_side)
    x = cx - bw / 2.0
    y = cy - bh / 2.0
    return _clamp_xywh(x, y, bw, bh, width, height)


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--video",
        type=Path,
        default=Path("ehram_sa_tvm_repose/out/Test1_masked_noholes.mp4"),
    )
    p.add_argument(
        "--slp",
        type=Path,
        required=True,
        help="SLEAP predictions (.slp / .h5.slp) — machine-local; no baked lab path",
    )
    p.add_argument(
        "--out",
        type=Path,
        default=Path("ehram_sa_tvm_repose/out/sleap_bbox/bboxes.npz"),
    )
    p.add_argument("--score-min", type=float, default=0.35)
    p.add_argument("--min-nodes", type=int, default=4)
    p.add_argument(
        "--min-mean-score",
        type=float,
        default=0.45,
        help="Reject frames whose mean SLEAP score is below this (junk / non-rat)",
    )
    p.add_argument(
        "--mode",
        choices=("fixed", "hull"),
        default="fixed",
        help="fixed=constant square on centroid; hull=padded KP hull with min-side",
    )
    p.add_argument(
        "--fixed-side",
        type=float,
        default=130.0,
        help="Square side in pixels for --mode fixed (640x480 EHRAM default 130)",
    )
    p.add_argument("--pad", type=float, default=0.5, help="Per-side pad fraction for hull mode")
    p.add_argument(
        "--min-side",
        type=float,
        default=96.0,
        help="Minimum box width/height in hull mode",
    )
    p.add_argument(
        "--min-hull-span",
        type=float,
        default=12.0,
        help="Reject if raw KP span (max side) is below this — speck / non-rat",
    )
    args = p.parse_args()

    video = args.video.resolve()
    cap = cv2.VideoCapture(str(video))
    if not cap.isOpened():
        raise FileNotFoundError(video)
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    n_video = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    cap.release()

    td = load_slp_file(args.slp.resolve())
    if td is None:
        raise RuntimeError("SLEAP load failed")
    n = n_video
    bboxes = np.full((n, 4), np.nan, dtype=np.float64)
    valid = np.zeros(n, dtype=bool)
    n_ok = 0
    n_reject_score = n_reject_span = n_reject_nodes = 0

    for fi in range(min(td.n_frames, n)):
        xs, ys, mean_sc = _frame_points(td.traces, fi, score_min=args.score_min)
        if xs.size < args.min_nodes:
            n_reject_nodes += 1
            continue
        if mean_sc < args.min_mean_score:
            n_reject_score += 1
            continue
        span = max(float(xs.max() - xs.min()), float(ys.max() - ys.min()))
        if span < args.min_hull_span:
            n_reject_span += 1
            continue

        if args.mode == "fixed":
            box = box_fixed(xs, ys, side=float(args.fixed_side), width=width, height=height)
        else:
            box = box_hull(
                xs,
                ys,
                pad=float(args.pad),
                min_side=float(args.min_side),
                width=width,
                height=height,
            )
        if box is None:
            continue
        bboxes[fi] = box
        valid[fi] = True
        n_ok += 1

    args.out.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(
        args.out,
        bboxes=bboxes,
        valid=valid,
        width=width,
        height=height,
        n_frames=n,
    )
    meta = {
        "video": str(video),
        "slp": str(args.slp.resolve()),
        "n_frames": n,
        "n_valid": int(n_ok),
        "n_reject_nodes": n_reject_nodes,
        "n_reject_score": n_reject_score,
        "n_reject_span": n_reject_span,
        "score_min": args.score_min,
        "min_nodes": args.min_nodes,
        "min_mean_score": args.min_mean_score,
        "mode": args.mode,
        "fixed_side": args.fixed_side,
        "pad": args.pad,
        "min_side": args.min_side,
        "min_hull_span": args.min_hull_span,
        "out": str(args.out.resolve()),
    }
    args.out.with_suffix(".json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(json.dumps(meta, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
