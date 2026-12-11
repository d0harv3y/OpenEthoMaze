"""Write EHRAM video with pixels outside hub+8-arm walkable mask set to 0.

Uses ``/metadata/global_template`` from an ``ehram_results.h5`` (same polygons as
unified overlay). Frame size unchanged so SuperAnimal keypoints stay in camera
coords. By default **escape holes stay lit** (hole cover polygons in the H5 are
often misaligned on archival video; SA may ignore covers better than SLEAP).
Pass ``--cut-holes`` to subtract ``escape_holes`` disks (old RAM walkable behavior).

Example (PowerShell, OEM root)::

    uv run python ehram_sa_tvm_repose/scripts/mask_ehram_video.py `
      --h5 data/ehram_results.h5 `
      --video ".../Test 1.mp4" `
      --out ehram_sa_tvm_repose/out/Test1_masked.mp4
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import cv2
import h5py
import numpy as np


def _decode(val: object) -> object:
    if isinstance(val, bytes):
        return val.decode("utf-8", errors="replace")
    return val


def load_walkable_mask(
    h5_path: Path,
    frame_h: int,
    frame_w: int,
    *,
    cut_holes: bool = False,
) -> np.ndarray:
    """Full-frame uint8 mask: 255 = keep, 0 = black out."""
    with h5py.File(str(h5_path), "r") as h5:
        g = h5["metadata"]["global_template"]
        center = np.asarray(json.loads(str(_decode(g.attrs["center_poly_xy"]))), dtype=np.float64)
        arms = np.asarray(g["arms_table"][:])
        polys: list[np.ndarray] = [center]
        for row in arms:
            pts = np.array(
                [
                    [float(row["x0"]), float(row["y0"])],
                    [float(row["x1"]), float(row["y1"])],
                    [float(row["x2"]), float(row["y2"])],
                    [float(row["x3"]), float(row["y3"])],
                ],
                dtype=np.float64,
            )
            polys.append(pts)
        holes: list[tuple[float, float, float]] = []
        if cut_holes and "escape_holes" in g:
            for key in g["escape_holes"]:
                xyr = np.asarray(g["escape_holes"][key][:], dtype=np.float64).ravel()
                if xyr.size >= 3:
                    holes.append((float(xyr[0]), float(xyr[1]), float(xyr[2])))

    mask = np.zeros((frame_h, frame_w), dtype=np.uint8)
    for poly in polys:
        if poly.shape[0] < 3:
            continue
        cv2.fillPoly(mask, [poly.astype(np.int32)], 255)
    for cx, cy, r in holes:
        cv2.circle(mask, (int(round(cx)), int(round(cy))), int(max(1.0, round(r))), 0, thickness=-1)
    return mask


def write_masked(
    video_path: Path,
    out_path: Path,
    h5_path: Path,
    *,
    cut_holes: bool = False,
) -> int:
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise FileNotFoundError(video_path)
    fps = float(cap.get(cv2.CAP_PROP_FPS))
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    if width < 1 or height < 1:
        cap.release()
        raise ValueError(f"{video_path} has no frames")
    if not (1.0 < fps < 240.0):
        cap.release()
        raise ValueError(f"{video_path} reports fps={fps}")

    mask = load_walkable_mask(h5_path, height, width, cut_holes=cut_holes)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    writer = cv2.VideoWriter(str(out_path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (width, height))
    if not writer.isOpened():
        cap.release()
        raise RuntimeError(f"could not open {out_path}")

    written = 0
    started = time.monotonic()
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        frame[mask == 0] = 0
        writer.write(frame)
        written += 1
        if written % 500 == 0:
            print(f"  {written} frames ({time.monotonic() - started:.1f}s)", flush=True)
    cap.release()
    writer.release()
    return written


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--h5", type=Path, required=True, help="ehram_results.h5 with global_template")
    p.add_argument("--video", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument(
        "--cut-holes",
        action="store_true",
        help="Subtract escape_holes disks (default: leave holes lit)",
    )
    args = p.parse_args(argv)
    n = write_masked(args.video, args.out, args.h5, cut_holes=bool(args.cut_holes))
    print(f"wrote {n} frames -> {args.out} (cut_holes={bool(args.cut_holes)})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
