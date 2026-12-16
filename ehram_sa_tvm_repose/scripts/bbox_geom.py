"""Shared pixel-box helpers for SLEAP / YOLO → fixed-square ``bboxes.npz``."""

from __future__ import annotations


def clamp_xywh(
    x: float,
    y: float,
    w: float,
    h: float,
    width: int,
    height: int,
) -> tuple[float, float, float, float] | None:
    """Keep size; shift into frame. Returns None if unusable."""
    w = max(1.0, w)
    h = max(1.0, h)
    if w > width:
        w = float(width)
    if h > height:
        h = float(height)
    x = min(max(0.0, x), float(width) - w)
    y = min(max(0.0, y), float(height) - h)
    if w < 2 or h < 2:
        return None
    return x, y, w, h


def box_fixed_from_center(
    cx: float,
    cy: float,
    *,
    side: float,
    width: int,
    height: int,
) -> tuple[float, float, float, float] | None:
    """Axis-aligned square of ``side`` centered on ``(cx, cy)``, clamped."""
    x = cx - side / 2.0
    y = cy - side / 2.0
    return clamp_xywh(x, y, side, side, width, height)


def xyxy_to_xywh(x1: float, y1: float, x2: float, y2: float) -> tuple[float, float, float, float]:
    xa, xb = (x1, x2) if x1 <= x2 else (x2, x1)
    ya, yb = (y1, y2) if y1 <= y2 else (y2, y1)
    return xa, ya, max(1.0, xb - xa), max(1.0, yb - ya)


def xywh_to_yolo_norm(
    x: float,
    y: float,
    w: float,
    h: float,
    width: int,
    height: int,
) -> tuple[float, float, float, float]:
    """Pixel top-left xywh → YOLO normalized center xywh."""
    cx = (x + w / 2.0) / float(width)
    cy = (y + h / 2.0) / float(height)
    nw = w / float(width)
    nh = h / float(height)
    return cx, cy, nw, nh


def yolo_norm_to_xywh(
    cx: float,
    cy: float,
    nw: float,
    nh: float,
    width: int,
    height: int,
) -> tuple[float, float, float, float]:
    """YOLO normalized center xywh → pixel top-left xywh."""
    w = nw * float(width)
    h = nh * float(height)
    x = cx * float(width) - w / 2.0
    y = cy * float(height) - h / 2.0
    return x, y, w, h
