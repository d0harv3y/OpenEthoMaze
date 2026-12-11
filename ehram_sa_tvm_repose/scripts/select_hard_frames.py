"""Lever 2: pick hard frames from an unseen video using a pose H5 (low spot/HM).

OEM env. Example after a failed lever-1 (or from baseline H5)::

    uv run python ehram_sa_tvm_repose/scripts/select_hard_frames.py \\
      --video \".../3216 SD Day 12-11-25 (Test 184).mp4\" \\
      --slp \".../3216 SD Day 12-11-25 (Test 184).h5.slp\" \\
      --pose-h5 <DLC pose h5 on that video> \\
      --n 30 --stem C2_Test184_SD_hard
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import cv2
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from mask_ehram_video import load_walkable_mask  # noqa: E402


def spot_scores(df: pd.DataFrame) -> np.ndarray:
    scorer = df.columns.get_level_values(0)[0]
    ind = df.columns.get_level_values(1)[0]
    parts = ["head_midpoint", "nose", "neck", "mouse_center"]
    lik = np.stack(
        [df[(scorer, ind, p, "likelihood")].to_numpy(float) for p in parts],
        axis=1,
    )
    # hardness: 1 - max spot-chain lik
    return 1.0 - np.nanmax(lik, axis=1)


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--video", type=Path, required=True)
    p.add_argument("--slp", type=Path, required=True, help="kept for manifest / later seed")
    p.add_argument("--pose-h5", type=Path, required=True)
    p.add_argument("--n", type=int, default=30)
    p.add_argument("--stem", type=str, required=True)
    p.add_argument(
        "--out-dir",
        type=Path,
        default=Path(r"C:\Users\d0harv3y\Code\OpenEthoMaze\ehram_sa_tvm_repose\out\ladder_d"),
    )
    p.add_argument(
        "--ehram-h5",
        type=Path,
        default=Path(r"C:\Users\d0harv3y\Code\OpenEthoMaze\data\ehram_results.h5"),
    )
    p.add_argument("--min-gap", type=int, default=15, help="min frames between picks")
    args = p.parse_args()

    df = pd.read_hdf(args.pose_h5.resolve())
    hard = spot_scores(df)
    order = np.argsort(-hard)  # hardest first

    picked: list[int] = []
    for fi in order:
        fi = int(fi)
        if any(abs(fi - p0) < args.min_gap for p0 in picked):
            continue
        picked.append(fi)
        if len(picked) >= args.n:
            break
    picked = sorted(picked)

    video = args.video.resolve()
    cap = cv2.VideoCapture(str(video))
    if not cap.isOpened():
        raise FileNotFoundError(video)
    h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    mask = load_walkable_mask(args.ehram_h5.resolve(), h, w, cut_holes=False)

    out_dir = args.out_dir.resolve()
    frames_dir = out_dir / "frames" / args.stem
    frames_dir.mkdir(parents=True, exist_ok=True)
    entries = []
    for fi in picked:
        cap.set(cv2.CAP_PROP_POS_FRAMES, fi)
        ok, frame = cap.read()
        if not ok:
            continue
        frame = frame.copy()
        frame[mask == 0] = 0
        fname = f"img{fi:05d}.png"
        cv2.imwrite(str(frames_dir / fname), frame)
        entries.append(
            {
                "frame_index": fi,
                "file_name": fname,
                "hardness": round(float(hard[fi]), 4),
            }
        )
    cap.release()

    man = {
        "stem": args.stem,
        "video": str(video),
        "slp": str(args.slp.resolve()),
        "pose_h5": str(args.pose_h5.resolve()),
        "n_written": len(entries),
        "frames": entries,
        "label_hint": "Hard-frame pack: prioritize head_midpoint + ears.",
    }
    man_path = out_dir / f"hard_frames_{args.stem}.json"
    man_path.write_text(json.dumps(man, indent=2), encoding="utf-8")
    print(json.dumps({"n": len(entries), "manifest": str(man_path), "frames_dir": str(frames_dir)}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
