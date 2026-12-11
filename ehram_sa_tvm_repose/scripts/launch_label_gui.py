"""Launch napari-deeplabcut and keep it open; auto-zoom to keypoints per frame.

The one-liner ``python -c "... label_frames(...)"`` returns immediately and
**kills the window**. This script calls ``napari.run()`` so the GUI stays up.

Auto-zoom: on frame change, fit camera to finite keypoints on that frame with
``pad`` fraction of the bbox size on each side (default 1.0 = ~100% pad).

DeepLabCut venv (PowerShell)::

    cd C:\\Users\\d0harv3y\\Code\\DeepLabCut
    .\\.venv\\Scripts\\python.exe `
      C:\\Users\\d0harv3y\\Code\\OpenEthoMaze\\ehram_sa_tvm_repose\\scripts\\launch_label_gui.py
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np


def _points_layers(viewer):
    import napari

    for layer in viewer.layers:
        if isinstance(layer, napari.layers.Points):
            yield layer


def _zoom_to_keypoints(viewer, *, pad: float, min_span_px: float = 32.0) -> None:
    """Fit 2D camera to keypoints on the current frame index."""
    step = viewer.dims.current_step
    if not step:
        return
    frame_idx = int(step[0])

    xs: list[float] = []
    ys: list[float] = []
    for layer in _points_layers(viewer):
        data = np.asarray(layer.data)
        if data.size == 0:
            continue
        if data.ndim != 2 or data.shape[1] < 3:
            continue
        # napari-deeplabcut: (frame, y, x)
        mask = np.isclose(data[:, 0], frame_idx)
        if not np.any(mask):
            # sometimes shown as int equality
            mask = data[:, 0].astype(int) == frame_idx
        if not np.any(mask):
            continue
        ys.extend(data[mask, 1].tolist())
        xs.extend(data[mask, 2].tolist())

    if len(xs) < 1:
        return

    x0, x1 = float(min(xs)), float(max(xs))
    y0, y1 = float(min(ys)), float(max(ys))
    bw = max(min_span_px, x1 - x0)
    bh = max(min_span_px, y1 - y0)
    # pad fraction on each side
    x0 -= pad * bw
    x1 += pad * bw
    y0 -= pad * bh
    y1 += pad * bh
    cx = 0.5 * (x0 + x1)
    cy = 0.5 * (y0 + y1)
    span = max(x1 - x0, y1 - y0, min_span_px)

    # Prefer image layer extent for a sensible zoom scale
    img_span = None
    for layer in viewer.layers:
        name = type(layer).__name__
        if name in ("Image", "Labels"):
            shape = getattr(layer.data, "shape", None)
            if shape is not None and len(shape) >= 2:
                img_span = float(max(shape[-2], shape[-1]))
                break
    if img_span is None or img_span <= 0:
        img_span = 480.0

    # zoom≈1 shows roughly full image; increase to tighten on span
    zoom = max(0.2, img_span / span)

    # 2D center is (y, x) in image coords for napari
    try:
        viewer.camera.center = (cy, cx)
        viewer.camera.zoom = zoom
    except Exception:
        # ndim mismatch (e.g. 3D center) — pad with leading 0
        viewer.camera.center = (0, cy, cx)
        viewer.camera.zoom = zoom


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
    p.add_argument(
        "--image-folder",
        type=str,
        default="Test1_masked_noholes",
        help="Subfolder under labeled-data/",
    )
    p.add_argument(
        "--pad",
        type=float,
        default=1.0,
        help="BBox pad as fraction of size on each side (1.0 ≈ 100% pad)",
    )
    p.add_argument("--no-autozoom", action="store_true")
    args = p.parse_args()

    import napari
    from deeplabcut.gui.widgets import launch_napari

    config = args.config.resolve()
    image_dir = config.parent / "labeled-data" / args.image_folder
    if not image_dir.is_dir():
        raise FileNotFoundError(image_dir)

    files = [str(image_dir), str(config)]
    print(f"opening {image_dir}", flush=True)
    print(f"autozoom pad={args.pad} (disable with --no-autozoom)", flush=True)
    viewer = launch_napari(files=files)

    if not args.no_autozoom:

        def _on_step(_event=None):
            _zoom_to_keypoints(viewer, pad=float(args.pad))

        viewer.dims.events.current_step.connect(_on_step)
        # initial frame
        _on_step()

    # Keep process alive — this is what label_frames() alone does not do
    napari.run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
