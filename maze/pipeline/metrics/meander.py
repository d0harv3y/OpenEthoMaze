"""Parks / Whitehead meander (heading change per unit path).

Shared by open-field frailty features and VAST trial-summary / halfbin exports.
"""

from __future__ import annotations

import numpy as np


def meander_deg_per_px(
    xy: np.ndarray,
    trusted: np.ndarray,
    step_px: np.ndarray,
    moving: np.ndarray,
) -> float:
    """Sum of absolute heading changes (deg) / moving path (px). Parks #5.

    Each step is one inter-frame centroid displacement. A step contributes only when
    both endpoints are trusted, ``step > 0``, and **both frames are moving** (same
    hysteresis gate as Parks path length), so immobility jitter does not inflate
    tortuosity. Per-turn ``|Δheading|`` is wrapped into ``[0°, 180°]`` (Whitehead
    “change in direction … from 0° to 180°”).
    """
    points = np.asarray(xy, dtype=np.float64)
    trust = np.asarray(trusted, dtype=bool)
    step = np.asarray(step_px, dtype=np.float64)
    mov = np.asarray(moving, dtype=bool)
    if len(points) != len(trust) or len(points) != len(step) or len(points) != len(mov):
        raise ValueError("xy, trusted, step_px, and moving length mismatch")
    path = 0.0
    turn = 0.0
    prev_heading: float | None = None
    prev_i: int | None = None
    for i in range(1, len(points)):
        ok = (
            trust[i]
            and trust[i - 1]
            and mov[i]
            and mov[i - 1]
            and np.isfinite(step[i])
            and step[i] > 0
        )
        if not ok:
            # Break heading chain across gaps / immobility (no phantom turns).
            prev_heading = None
            prev_i = None
            continue
        delta = points[i] - points[i - 1]
        heading = float(np.degrees(np.arctan2(delta[1], delta[0])))
        path += float(step[i])
        if prev_heading is not None and prev_i is not None and i == prev_i + 1:
            d = heading - prev_heading
            while d > 180.0:
                d -= 360.0
            while d < -180.0:
                d += 360.0
            turn += abs(d)
        prev_heading = heading
        prev_i = i
    if path <= 0:
        return 0.0 if trust.any() else float("nan")
    return float(turn / path)


def step_px_from_xy(xy: np.ndarray, trusted: np.ndarray) -> np.ndarray:
    """Per-frame inbound step length (px); ``step[0]`` is NaN."""
    points = np.asarray(xy, dtype=np.float64)
    trust = np.asarray(trusted, dtype=bool)
    step = np.full(len(points), np.nan, dtype=np.float64)
    for i in range(1, len(points)):
        if trust[i] and trust[i - 1]:
            step[i] = float(np.linalg.norm(points[i] - points[i - 1]))
    return step


def meander_deg_per_cm(
    xy: np.ndarray,
    valid: np.ndarray,
    is_moving: np.ndarray,
    px_per_cm: float,
) -> float:
    """Parks meander in deg/cm from a pixel track + movement mask."""
    if px_per_cm <= 0:
        return float("nan")
    points = np.asarray(xy, dtype=np.float64)
    trust = np.asarray(valid, dtype=bool)
    moving = np.asarray(is_moving, dtype=bool)
    if points.ndim != 2 or points.shape[1] != 2:
        raise ValueError(f"xy must be (N, 2), got {points.shape}")
    if len(trust) != len(points) or len(moving) != len(points):
        raise ValueError("valid/is_moving length must match xy")
    step = step_px_from_xy(points, trust)
    deg_per_px = meander_deg_per_px(points, trust, step, moving)
    if not np.isfinite(deg_per_px):
        return float(deg_per_px)
    return float(deg_per_px * px_per_cm)
