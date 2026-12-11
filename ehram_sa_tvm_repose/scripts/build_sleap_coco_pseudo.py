"""Build SA-TVM COCO pseudo dataset from remapped EHRAM SLEAP labels (ladder C).

Reads OEM ``.h5.slp`` via ``maze.pipeline.io.sleap_loader``, remaps 8→sparse 27
per the wayfinder alias map, extracts frames from a **masked** mp4, writes
``pseudo_*/images`` + ``annotations/{train,test}.json``.

Run from OEM root (PowerShell)::

    uv run python ehram_sa_tvm_repose/scripts/build_sleap_coco_pseudo.py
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

SA_TVM_BODYPARTS: tuple[str, ...] = (
    "nose",
    "left_ear",
    "right_ear",
    "left_ear_tip",
    "right_ear_tip",
    "left_eye",
    "right_eye",
    "neck",
    "mid_back",
    "mouse_center",
    "mid_backend",
    "mid_backend2",
    "mid_backend3",
    "tail_base",
    "tail1",
    "tail2",
    "tail3",
    "tail4",
    "tail5",
    "left_shoulder",
    "left_midside",
    "left_hip",
    "right_shoulder",
    "right_midside",
    "right_hip",
    "tail_end",
    "head_midpoint",
)

# Legacy STANDARD_NODE_NAMES → SA-TVM primary (ticket 01)
LEGACY_TO_SA: dict[str, str] = {
    "nose": "nose",
    "neck": "neck",
    "spine": "mouse_center",
    "tail": "tail_base",
    "foreL": "left_shoulder",
    "foreR": "right_shoulder",
    "hindL": "left_hip",
    "hindR": "right_hip",
}


def remapped_pose(
    traces: dict,
    frame_idx: int,
    *,
    score_min: float,
) -> np.ndarray:
    """Return (27, 3) x,y,v with v=2 for kept nodes else zeros."""
    pose = np.zeros((len(SA_TVM_BODYPARTS), 3), dtype=np.float64)
    name_to_i = {n: i for i, n in enumerate(SA_TVM_BODYPARTS)}
    for legacy in STANDARD_NODE_NAMES:
        sa = LEGACY_TO_SA[legacy]
        x = float(traces[legacy]["x"][frame_idx])
        y = float(traces[legacy]["y"][frame_idx])
        score = float(traces[legacy]["score"][frame_idx])
        if not traces[legacy]["visible"][frame_idx]:
            continue
        if np.isnan(x) or np.isnan(y) or score < score_min:
            continue
        i = name_to_i[sa]
        pose[i, 0] = x
        pose[i, 1] = y
        pose[i, 2] = 2.0
    return pose


def bbox_from_pose(pose: np.ndarray, *, pad: float, w: int, h: int) -> list[float] | None:
    vis = pose[:, 2] > 0
    if int(np.sum(vis)) < 3:
        return None
    xs = pose[vis, 0]
    ys = pose[vis, 1]
    x0, x1 = float(xs.min()), float(xs.max())
    y0, y1 = float(ys.min()), float(ys.max())
    bw = max(1.0, x1 - x0)
    bh = max(1.0, y1 - y0)
    px = pad * bw
    py = pad * bh
    x = max(0.0, x0 - px)
    y = max(0.0, y0 - py)
    bw2 = min(float(w) - x, bw + 2 * px)
    bh2 = min(float(h) - y, bh + 2 * py)
    if bw2 < 2 or bh2 < 2:
        return None
    return [x, y, bw2, bh2]


def select_frames(
    traces: dict,
    n_frames: int,
    *,
    stride: int,
    score_min: float,
    max_frames: int,
) -> list[int]:
    picked: list[int] = []
    for fi in range(0, n_frames, stride):
        pose = remapped_pose(traces, fi, score_min=score_min)
        if int(np.sum(pose[:, 2] > 0)) >= 3:
            picked.append(fi)
        if len(picked) >= max_frames:
            break
    return picked


def write_coco(
    *,
    video: Path,
    slp: Path,
    out_root: Path,
    stride: int,
    score_min: float,
    max_frames: int,
    bbox_pad: float,
) -> int:
    td = load_slp_file(slp)
    if td is None:
        raise RuntimeError(f"failed to load {slp}")
    frames = select_frames(
        td.traces,
        td.n_frames,
        stride=stride,
        score_min=score_min,
        max_frames=max_frames,
    )
    if not frames:
        raise RuntimeError("no frames passed confidence / node-count gate")

    images_dir = out_root / "images"
    anno_dir = out_root / "annotations"
    images_dir.mkdir(parents=True, exist_ok=True)
    anno_dir.mkdir(parents=True, exist_ok=True)

    cap = cv2.VideoCapture(str(video))
    if not cap.isOpened():
        raise FileNotFoundError(video)
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))

    categories = [
        {
            "name": "topviewmouse",
            "id": 1,
            "supercategory": "animal",
            "keypoints": list(SA_TVM_BODYPARTS),
        }
    ]
    images: list[dict] = []
    annotations: list[dict] = []
    ann_id = 0

    for image_id, fi in enumerate(frames):
        cap.set(cv2.CAP_PROP_POS_FRAMES, fi)
        ok, frame = cap.read()
        if not ok:
            continue
        pose = remapped_pose(td.traces, fi, score_min=score_min)
        bbox = bbox_from_pose(pose, pad=bbox_pad, w=width, h=height)
        if bbox is None:
            continue
        fname = f"frame_{fi:05d}.png"
        cv2.imwrite(str(images_dir / fname), frame)
        images.append(
            {
                "id": image_id,
                "file_name": fname,
                "width": width,
                "height": height,
            }
        )
        kps = [float(v) for v in pose.reshape(-1)]
        annotations.append(
            {
                "category_id": 1,
                "keypoints": kps,
                "num_keypoints": int(np.sum(pose[:, 2] > 0)),
                "image_id": image_id,
                "bbox": bbox,
                "area": float(bbox[2] * bbox[3]),
                "iscrowd": 0,
                "id": ann_id,
            }
        )
        ann_id += 1
    cap.release()

    if not annotations:
        raise RuntimeError("no COCO annotations written")

    train_obj = {"images": images, "annotations": annotations, "categories": categories}
    test_obj = {
        "images": images[:10],
        "annotations": annotations[:10],
        "categories": categories,
    }
    (anno_dir / "train.json").write_text(json.dumps(train_obj, indent=2), encoding="utf-8")
    (anno_dir / "test.json").write_text(json.dumps(test_obj, indent=2), encoding="utf-8")
    meta = {
        "video": str(video),
        "slp": str(slp),
        "n_images": len(images),
        "n_annotations": len(annotations),
        "stride": stride,
        "score_min": score_min,
        "frame_indices": frames[: len(images)],
        "alias": LEGACY_TO_SA,
    }
    (out_root / "build_meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return len(annotations)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--video",
        type=Path,
        default=Path("ehram_sa_tvm_repose/out/Test1_masked_noholes.mp4"),
    )
    p.add_argument(
        "--slp",
        type=Path,
        default=Path(
            r"C:\Users\d0harv3y\Desktop\ehram\IMPRESS_ehram_standard format"
            r"\EHRAM Cohort 1 DARPA videos\Test 1.h5.slp"
        ),
    )
    p.add_argument(
        "--out",
        type=Path,
        default=Path("ehram_sa_tvm_repose/out/pseudo_Test1_masked_noholes"),
    )
    p.add_argument("--stride", type=int, default=10)
    p.add_argument("--score-min", type=float, default=0.4)
    p.add_argument("--max-frames", type=int, default=100)
    p.add_argument("--bbox-pad", type=float, default=0.15)
    args = p.parse_args(argv)
    n = write_coco(
        video=args.video.resolve(),
        slp=args.slp.resolve(),
        out_root=args.out.resolve(),
        stride=args.stride,
        score_min=args.score_min,
        max_frames=args.max_frames,
        bbox_pad=args.bbox_pad,
    )
    print(f"wrote {n} annotations -> {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
