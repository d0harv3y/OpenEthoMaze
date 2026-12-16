"""Run YOLO over a video → ``bboxes.npz`` (pose consumer contract).

Same keys as ``export_sleap_bboxes.py``: ``bboxes`` (T,4) xywh, ``valid`` (T,).

``--box-mode natural`` (default): keep the detector's tight xywh (clamped).
``--box-mode fixed``: square of ``--fixed-side`` on the detector center
(rat SLEAP-style crop; optional for mice).

    uv run --extra yolo python ehram_sa_tvm_repose/scripts/export_yolo_bboxes.py \\
      --video <mp4> --weights <best.pt> --out <dest>/bboxes.npz --box-mode natural
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bbox_geom import box_fixed_from_center, clamp_xywh, xyxy_to_xywh  # noqa: E402


def pick_detection(
    xyxy: np.ndarray,
    conf: np.ndarray,
    *,
    last_center: tuple[float, float] | None,
    conf_min: float,
    max_jump: float,
) -> tuple[float, float, float, float, float] | None:
    """Return (x1, y1, x2, y2, score) or None."""
    if xyxy is None or len(xyxy) == 0:
        return None
    cands: list[tuple[float, float, float, float, float, float]] = []
    for box, sc in zip(xyxy, conf, strict=False):
        score = float(sc)
        if score < conf_min:
            continue
        x1, y1, x2, y2 = map(float, box[:4])
        cx = 0.5 * (x1 + x2)
        cy = 0.5 * (y1 + y2)
        dist = 0.0
        if last_center is not None:
            dist = float(np.hypot(cx - last_center[0], cy - last_center[1]))
        cands.append((score, -dist, x1, y1, x2, y2))
    if not cands:
        return None
    if last_center is not None:
        near = [c for c in cands if (-c[1]) <= max_jump]
        if near:
            near.sort(reverse=True)
            score, _, x1, y1, x2, y2 = near[0]
            return x1, y1, x2, y2, float(score)
    cands.sort(reverse=True)
    score, _, x1, y1, x2, y2 = cands[0]
    return x1, y1, x2, y2, float(score)


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--video", type=Path, required=True)
    p.add_argument("--weights", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument(
        "--box-mode",
        choices=("natural", "fixed"),
        default="natural",
        help="natural=raw detector xywh; fixed=square on center",
    )
    p.add_argument(
        "--fixed-side",
        type=float,
        default=290.0,
        help="Used only with --box-mode fixed",
    )
    p.add_argument("--conf-min", type=float, default=0.25)
    p.add_argument("--max-jump", type=float, default=200.0)
    p.add_argument("--max-carry", type=int, default=15, help="Frames to carry last box")
    p.add_argument("--imgsz", type=int, default=640)
    p.add_argument("--device", type=str, default="0")
    p.add_argument("--class-id", type=int, default=0)
    args = p.parse_args()

    if not args.video.is_file():
        print(f"missing video: {args.video}", file=sys.stderr)
        return 2
    if not args.weights.is_file():
        print(f"missing weights: {args.weights}", file=sys.stderr)
        return 2

    try:
        from ultralytics import YOLO
    except ImportError:
        print(
            "ultralytics not installed — run: uv sync --extra yolo",
            file=sys.stderr,
        )
        return 2

    model = YOLO(str(args.weights))
    cap = cv2.VideoCapture(str(args.video))
    if not cap.isOpened():
        print(f"cannot open video: {args.video}", file=sys.stderr)
        return 2
    n_hint = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
    cap.release()

    # Stream the file once — much faster than per-frame predict(ndarray).
    preds = model.predict(
        source=str(args.video),
        stream=True,
        imgsz=args.imgsz,
        conf=args.conf_min,
        device=args.device,
        verbose=False,
    )

    box_rows: list[np.ndarray] = []
    valid_rows: list[bool] = []
    score_rows: list[float] = []
    status_rows: list[str] = []

    last_center: tuple[float, float] | None = None
    last_box: tuple[float, float, float, float] | None = None
    carry_left = 0
    n_fresh = n_carry = n_empty = n_multi = 0

    for pred in preds:
        if width <= 0 or height <= 0:
            # Fallback if OpenCV metadata was empty.
            shape = getattr(pred, "orig_shape", None)
            if shape is not None and len(shape) >= 2:
                height, width = int(shape[0]), int(shape[1])

        xyxy = pred.boxes.xyxy.cpu().numpy() if pred.boxes is not None else np.zeros((0, 4))
        conf = pred.boxes.conf.cpu().numpy() if pred.boxes is not None else np.zeros(0)
        cls = pred.boxes.cls.cpu().numpy() if pred.boxes is not None else np.zeros(0)
        if len(cls):
            mask = cls.astype(int) == int(args.class_id)
            xyxy, conf = xyxy[mask], conf[mask]
        if len(xyxy) > 1:
            n_multi += 1

        picked = pick_detection(
            xyxy,
            conf,
            last_center=last_center,
            conf_min=args.conf_min,
            max_jump=args.max_jump,
        )
        if picked is not None:
            x1, y1, x2, y2, sc = picked
            cx = 0.5 * (x1 + x2)
            cy = 0.5 * (y1 + y2)
            if args.box_mode == "fixed":
                box = box_fixed_from_center(
                    cx,
                    cy,
                    side=float(args.fixed_side),
                    width=width,
                    height=height,
                )
            else:
                x, y, w, h = xyxy_to_xywh(x1, y1, x2, y2)
                box = clamp_xywh(x, y, w, h, width, height)
            if box is not None:
                box_rows.append(np.asarray(box, dtype=np.float64))
                valid_rows.append(True)
                score_rows.append(float(sc))
                status_rows.append("fresh")
                last_center = (cx, cy)
                last_box = box
                carry_left = args.max_carry
                n_fresh += 1
                continue

        if last_box is not None and carry_left > 0:
            box_rows.append(np.asarray(last_box, dtype=np.float64))
            valid_rows.append(True)
            score_rows.append(float("nan"))
            status_rows.append("carry")
            carry_left -= 1
            n_carry += 1
        else:
            box_rows.append(np.full(4, np.nan, dtype=np.float64))
            valid_rows.append(False)
            score_rows.append(float("nan"))
            status_rows.append("empty")
            n_empty += 1
            carry_left = 0

    n = len(box_rows)
    if n_hint and n != n_hint:
        # Ultralytics/OpenCV frame-count mismatch is common; keep streamed length.
        pass
    bboxes = np.stack(box_rows, axis=0) if n else np.zeros((0, 4), dtype=np.float64)
    valid = np.asarray(valid_rows, dtype=bool)
    scores = np.asarray(score_rows, dtype=np.float64)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(
        args.out,
        bboxes=bboxes,
        valid=valid,
        scores=scores,
        width=width,
        height=height,
        n_frames=n,
    )
    meta = {
        "video": str(args.video.resolve()),
        "weights": str(args.weights.resolve()),
        "out": str(args.out.resolve()),
        "n_frames": n,
        "width": width,
        "height": height,
        "box_mode": args.box_mode,
        "fixed_side": args.fixed_side if args.box_mode == "fixed" else None,
        "conf_min": args.conf_min,
        "max_jump": args.max_jump,
        "max_carry": args.max_carry,
        "n_fresh": n_fresh,
        "n_carry": n_carry,
        "n_empty": n_empty,
        "n_multi_candidate_frames": n_multi,
        "class_id": args.class_id,
    }
    args.out.with_suffix(".json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(json.dumps(meta, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
