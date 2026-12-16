"""Minimal OpenCV box labeler for a detector frame pack.

Loads ``images/*.png`` + sibling ``labels/*.txt`` (YOLO normalized).
One class ``rodent`` (id 0). Drag LMB to draw; overwrite existing box.

Keys: ``n``/``p`` next/prev · ``d`` delete box · ``s`` save · ``q`` quit

    uv run python ehram_sa_tvm_repose/scripts/label_yolo_boxes.py \\
      --pack ehram_sa_tvm_repose/out/detector_labels/kesner_mouse_pack
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import cv2

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bbox_geom import xywh_to_yolo_norm, xyxy_to_xywh, yolo_norm_to_xywh  # noqa: E402


class DragState:
    def __init__(self) -> None:
        self.drawing = False
        self.x0 = 0
        self.y0 = 0
        self.x1 = 0
        self.y1 = 0


def load_yolo_box(path: Path, width: int, height: int) -> tuple[float, float, float, float] | None:
    if not path.is_file():
        return None
    text = path.read_text(encoding="utf-8").strip()
    if not text:
        return None
    parts = text.split()
    if len(parts) < 5:
        return None
    _, cx, cy, nw, nh = parts[:5]
    return yolo_norm_to_xywh(float(cx), float(cy), float(nw), float(nh), width, height)


def save_yolo_box(
    path: Path,
    box: tuple[float, float, float, float] | None,
    width: int,
    height: int,
) -> None:
    if box is None:
        path.write_text("", encoding="utf-8")
        return
    x, y, w, h = box
    cx, cy, nw, nh = xywh_to_yolo_norm(x, y, w, h, width, height)
    path.write_text(f"0 {cx:.6f} {cy:.6f} {nw:.6f} {nh:.6f}\n", encoding="utf-8")


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--pack", type=Path, required=True)
    p.add_argument("--start", type=int, default=0)
    args = p.parse_args()

    images_dir = args.pack / "images"
    labels_dir = args.pack / "labels"
    images = sorted(images_dir.glob("*.png"))
    if not images:
        print(f"no images in {images_dir}", file=sys.stderr)
        return 2

    idx = max(0, min(args.start, len(images) - 1))
    drag = DragState()
    box: tuple[float, float, float, float] | None = None
    dirty = False
    win = "label_yolo_boxes"

    def on_mouse(event: int, x: int, y: int, _flags: int, _param: object) -> None:
        nonlocal box, dirty
        if event == cv2.EVENT_LBUTTONDOWN:
            drag.drawing = True
            drag.x0 = drag.x1 = x
            drag.y0 = drag.y1 = y
        elif event == cv2.EVENT_MOUSEMOVE and drag.drawing:
            drag.x1 = x
            drag.y1 = y
        elif event == cv2.EVENT_LBUTTONUP and drag.drawing:
            drag.drawing = False
            drag.x1 = x
            drag.y1 = y
            box = xyxy_to_xywh(float(drag.x0), float(drag.y0), float(drag.x1), float(drag.y1))
            dirty = True

    cv2.namedWindow(win, cv2.WINDOW_NORMAL)
    cv2.setMouseCallback(win, on_mouse)

    def load_current() -> tuple[object, Path, Path, int, int]:
        nonlocal box, dirty
        img_path = images[idx]
        lab_path = labels_dir / f"{img_path.stem}.txt"
        frame = cv2.imread(str(img_path))
        if frame is None:
            raise RuntimeError(f"cannot read {img_path}")
        h, w = frame.shape[:2]
        box = load_yolo_box(lab_path, w, h)
        dirty = False
        return frame, img_path, lab_path, w, h

    frame, img_path, lab_path, width, height = load_current()
    print(
        f"{len(images)} images — drag to box; n/p next/prev; d delete; s save; q quit",
        flush=True,
    )

    while True:
        vis = frame.copy()
        status = f"{idx + 1}/{len(images)}  {img_path.name}"
        if dirty:
            status += "  [unsaved]"
        if box is not None:
            x, y, w, h = box
            cv2.rectangle(
                vis,
                (int(x), int(y)),
                (int(x + w), int(y + h)),
                (0, 255, 0),
                2,
            )
        if drag.drawing:
            cv2.rectangle(
                vis,
                (drag.x0, drag.y0),
                (drag.x1, drag.y1),
                (0, 200, 255),
                1,
            )
        cv2.putText(
            vis,
            status,
            (12, 28),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.7,
            (255, 255, 255),
            2,
            cv2.LINE_AA,
        )
        cv2.imshow(win, vis)
        key = cv2.waitKey(20) & 0xFF
        if key == ord("q"):
            if dirty:
                save_yolo_box(lab_path, box, width, height)
            break
        if key == ord("s"):
            save_yolo_box(lab_path, box, width, height)
            dirty = False
            print(f"saved {lab_path.name} box={box is not None}", flush=True)
        if key == ord("d"):
            box = None
            dirty = True
        if key in (ord("n"), ord("p")):
            if dirty:
                save_yolo_box(lab_path, box, width, height)
            idx = (idx + 1) % len(images) if key == ord("n") else (idx - 1) % len(images)
            frame, img_path, lab_path, width, height = load_current()

    cv2.destroyAllWindows()
    n_labeled = 0
    for img in images:
        lab = labels_dir / f"{img.stem}.txt"
        if lab.is_file() and lab.read_text(encoding="utf-8").strip():
            n_labeled += 1
    print(f"done labeled={n_labeled}/{len(images)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
