"""Draw YOLO (fixed-n) + stock FRCNN boxes on the same frames.

Uses compare-smoke outputs + batch ``bboxes.npz``.

    uv run python ehram_sa_tvm_repose/scripts/overlay_yolo_vs_stock_boxes.py
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import cv2
import numpy as np

_REPO = Path(__file__).resolve().parents[2]


def stock_boxes_from_json(path: Path) -> tuple[np.ndarray, np.ndarray]:
    frames = json.loads(path.read_text(encoding="utf-8"))
    n = len(frames)
    boxes = np.full((n, 4), np.nan, dtype=np.float64)
    valid = np.zeros(n, dtype=bool)
    for i, fr in enumerate(frames):
        b = np.asarray(fr.get("bboxes", [[]]), dtype=float)
        if b.size < 4:
            continue
        row = b.reshape(-1, 4)[0]
        if row[0] < 0 or row[2] <= 1 or row[3] <= 1:
            continue
        boxes[i] = row[:4]
        valid[i] = True
    return boxes, valid


def draw_xywh(
    frame: np.ndarray,
    box: np.ndarray,
    color: tuple[int, int, int],
    label: str,
) -> None:
    x, y, w, h = [int(round(float(v))) for v in box]
    cv2.rectangle(frame, (x, y), (x + w, y + h), color, 2)
    cv2.putText(
        frame,
        label,
        (x, max(16, y - 6)),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.55,
        color,
        2,
        cv2.LINE_AA,
    )


def overlay_one(
    video: Path,
    yolo_npz: Path,
    stock_json: Path,
    out_mp4: Path,
    *,
    max_frames: int = 0,
) -> dict:
    yd = np.load(yolo_npz)
    yb, yv = yd["bboxes"], yd["valid"].astype(bool)
    sb, sv = stock_boxes_from_json(stock_json)

    cap = cv2.VideoCapture(str(video))
    if not cap.isOpened():
        raise FileNotFoundError(video)
    fps = float(cap.get(cv2.CAP_PROP_FPS) or 20.0)
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
    n_vid = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    n = min(n_vid, len(yv), len(sv))
    if max_frames > 0:
        n = min(n, max_frames)

    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    writer = cv2.VideoWriter(
        str(out_mp4),
        cv2.VideoWriter_fourcc(*"mp4v"),
        fps,
        (width, height),
    )
    # BGR: YOLO cyan, stock magenta
    col_yolo = (255, 200, 0)
    col_stock = (255, 0, 255)

    for fi in range(n):
        ok, frame = cap.read()
        if not ok:
            break
        if yv[fi] and not np.any(np.isnan(yb[fi])):
            draw_xywh(frame, yb[fi], col_yolo, "YOLO")
        if sv[fi] and not np.any(np.isnan(sb[fi])):
            draw_xywh(frame, sb[fi], col_stock, "stock")
        status = f"f={fi}  Y={'Y' if yv[fi] else '.'}  S={'S' if sv[fi] else '.'}"
        cv2.putText(
            frame,
            status,
            (12, 28),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.8,
            (255, 255, 255),
            2,
            cv2.LINE_AA,
        )
        writer.write(frame)

    cap.release()
    writer.release()
    return {"out": str(out_mp4), "n_frames": n, "fps": fps}


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--compare-root",
        type=Path,
        default=_REPO / "ehram_sa_tvm_repose" / "out" / "detector_compare_smoke",
    )
    p.add_argument(
        "--boxes-root",
        type=Path,
        default=_REPO / "ehram_sa_tvm_repose" / "out" / "batch_pose_kesner_mouse",
    )
    p.add_argument(
        "--data-dir",
        type=Path,
        default=Path(r"C:\Users\d0harv3y\Desktop\ehram\EHRAM_KesnerLab_Vids_for_DOH\Coh4"),
    )
    p.add_argument(
        "--out",
        type=Path,
        default=_REPO
        / "ehram_sa_tvm_repose"
        / "out"
        / "detector_compare_smoke"
        / "box_overlays",
    )
    p.add_argument(
        "--stems",
        nargs="*",
        default=[
            r"SD\videoFLIR_2026-06-02T17_12_15_C_trial2",
            r"SD\videoFLIR_2026-06-02T16_15_43_C_trial1",
            r"Training 1\videoFLIR_2026-05-31T16_34_06_G_trial1",
            r"Recovery\videoFLIR_2026-06-03T16_32_36_G_trial1",
        ],
    )
    p.add_argument("--max-frames", type=int, default=0)
    args = p.parse_args()

    results = []
    for rel in args.stems:
        rel_path = Path(rel)
        stem = rel_path.name
        video = args.data_dir / rel_path.parent / f"{stem}.mp4"
        yolo_npz = args.boxes_root / rel_path / "bboxes.npz"
        stock_dir = args.compare_root / rel_path / "stock_detector_stock_pose"
        stock_jsons = list(stock_dir.glob("*before_adapt.json"))
        if not video.is_file() or not yolo_npz.is_file() or not stock_jsons:
            print(f"skip {rel}: missing inputs", file=sys.stderr)
            continue
        out_mp4 = args.out / rel_path.parent / f"{stem}_yolo_vs_stock.mp4"
        meta = overlay_one(
            video,
            yolo_npz,
            stock_jsons[0],
            out_mp4,
            max_frames=args.max_frames,
        )
        results.append(meta)
        print(json.dumps(meta), flush=True)

    (args.out / "overlay_manifest.json").write_text(
        json.dumps(results, indent=2),
        encoding="utf-8",
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
