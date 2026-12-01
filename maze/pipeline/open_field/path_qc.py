"""Open-field path QC composites (dwell heatmap + floor quad + trajectory).

Mirrors maze trial QC style (TURBO dwell + polyline) for a square floor quad
instead of a circular arena.
"""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from maze.pipeline.defaults import DWELL_HEATMAP_BLUR_SIGMA, MAX_DWELL_TIME_S

_COLORMAP = getattr(cv2, "COLORMAP_TURBO", cv2.COLORMAP_JET)


def _bbox_from_quad(floor: np.ndarray, *, margin_px: float) -> tuple[float, float, float, float]:
    xs = floor[:, 0]
    ys = floor[:, 1]
    return (
        float(xs.min() - margin_px),
        float(ys.min() - margin_px),
        float(xs.max() + margin_px),
        float(ys.max() + margin_px),
    )


def _to_image(
    x: float,
    y: float,
    *,
    x0: float,
    y0: float,
    scale: float,
) -> tuple[int, int]:
    return int(round((x - x0) * scale)), int(round((y - y0) * scale))


def render_of_path_composite(
    xy: np.ndarray,
    trusted: np.ndarray,
    floor_vertices_xy: np.ndarray,
    *,
    fps: float,
    image_size: int = 512,
    margin_px: float = 20.0,
    title: str = "",
    subtitle: str = "",
    path_length_m: float | None = None,
    blur_sigma: float = DWELL_HEATMAP_BLUR_SIGMA,
    max_dwell_time_s: float = MAX_DWELL_TIME_S,
) -> np.ndarray:
    """BGR composite: dwell heatmap + floor outline + segmented path."""
    floor = np.asarray(floor_vertices_xy, dtype=np.float64)
    if floor.shape != (4, 2):
        raise ValueError(f"floor_vertices_xy must be (4, 2), got {floor.shape}")
    points = np.asarray(xy, dtype=np.float64)
    trust = np.asarray(trusted, dtype=bool)
    if points.shape[0] != trust.shape[0]:
        raise ValueError("xy / trusted length mismatch")

    x0, y0, x1, y1 = _bbox_from_quad(floor, margin_px=margin_px)
    span = max(x1 - x0, y1 - y0, 1.0)
    scale = (image_size - 2) / span
    # square canvas covering the longer side
    w = image_size
    h = image_size

    heat = np.zeros((h, w), dtype=np.float64)
    for i in range(len(points)):
        if not trust[i]:
            continue
        x, y = float(points[i, 0]), float(points[i, 1])
        if not (np.isfinite(x) and np.isfinite(y)):
            continue
        ix, iy = _to_image(x, y, x0=x0, y0=y0, scale=scale)
        if 0 <= ix < w and 0 <= iy < h:
            heat[iy, ix] += 1.0
    dwell = heat / float(fps) if fps > 0 else heat
    if blur_sigma > 0 and float(np.nanmax(dwell)) > 0:
        k = max(3, int(round(blur_sigma * 6)) | 1)
        dwell = cv2.GaussianBlur(dwell, (k, k), blur_sigma)
    scale_max = float(max_dwell_time_s) if max_dwell_time_s > 0 else max(float(np.nanmax(dwell)), 1e-9)
    heat8 = np.clip((dwell / scale_max) * 255.0, 0, 255).astype(np.uint8)
    base = cv2.applyColorMap(heat8, _COLORMAP)

    # Floor quad
    quad_pts = np.array(
        [_to_image(float(x), float(y), x0=x0, y0=y0, scale=scale) for x, y in floor],
        dtype=np.int32,
    )
    cv2.polylines(base, [quad_pts], True, (220, 220, 220), 2, cv2.LINE_AA)

    # Segmented trajectory (break on untrusted)
    seg: list[tuple[int, int]] = []
    for i in range(len(points)):
        if not trust[i] or not np.isfinite(points[i]).all():
            if len(seg) >= 2:
                cv2.polylines(
                    base,
                    [np.asarray(seg, dtype=np.int32).reshape((-1, 1, 2))],
                    False,
                    (0, 255, 0),
                    1,
                    cv2.LINE_AA,
                )
            seg = []
            continue
        ix, iy = _to_image(float(points[i, 0]), float(points[i, 1]), x0=x0, y0=y0, scale=scale)
        if 0 <= ix < w and 0 <= iy < h:
            seg.append((ix, iy))
        else:
            if len(seg) >= 2:
                cv2.polylines(
                    base,
                    [np.asarray(seg, dtype=np.int32).reshape((-1, 1, 2))],
                    False,
                    (0, 255, 0),
                    1,
                    cv2.LINE_AA,
                )
            seg = []
    if len(seg) >= 2:
        cv2.polylines(
            base,
            [np.asarray(seg, dtype=np.int32).reshape((-1, 1, 2))],
            False,
            (0, 255, 0),
            1,
            cv2.LINE_AA,
        )

    # HUD
    y_text = 22
    if title:
        cv2.putText(base, title, (10, y_text), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 2, cv2.LINE_AA)
        y_text += 20
    if subtitle:
        cv2.putText(base, subtitle, (10, y_text), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (220, 220, 220), 1, cv2.LINE_AA)
        y_text += 18
    if path_length_m is not None and np.isfinite(path_length_m):
        cv2.putText(
            base,
            f"path={path_length_m:.1f} m",
            (10, y_text),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.5,
            (255, 255, 0),
            1,
            cv2.LINE_AA,
        )

    return base


def side_by_side(left: np.ndarray, right: np.ndarray, *, gap: int = 8) -> np.ndarray:
    h = max(left.shape[0], right.shape[0])
    w = left.shape[1] + gap + right.shape[1]
    out = np.zeros((h, w, 3), dtype=np.uint8)
    out[: left.shape[0], : left.shape[1]] = left
    out[: right.shape[0], left.shape[1] + gap : left.shape[1] + gap + right.shape[1]] = right
    return out


def write_png(path: Path, image_bgr: np.ndarray) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if not cv2.imwrite(str(path), image_bgr):
        raise RuntimeError(f"failed to write {path}")
