"""Irregular frame timing helpers (duplicate-frame collapse for EHRAM-style video)."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class CollapsedTrajectory:
    """Unique-pose subsequence with per-step wall time from duplicate holds.

    ``orig_index[j]`` is the source frame of collapsed sample ``j``.
    ``dt_s[k]`` is wall time between collapsed samples ``k`` and ``k+1``:
    ``(orig_index[k+1] - orig_index[k]) / fps``.
    """

    xy: np.ndarray
    valid: np.ndarray
    orig_index: np.ndarray
    dt_s: np.ndarray
    n_source_frames: int
    n_collapsed: int
    n_duplicate_steps: int


def unique_pose_frame_indices(xy: np.ndarray) -> np.ndarray:
    """Return indices of the first frame in each run of bit-identical XY rows.

    Non-finite rows never merge with neighbors (each is kept). Exact equality
    matches held/duplicate video frames that yield identical pose outputs.
    """
    points = np.asarray(xy)
    n = int(points.shape[0])
    if n == 0:
        return np.zeros(0, dtype=np.int64)
    if points.ndim != 2 or points.shape[1] < 2:
        raise ValueError(f"xy must be (T, 2+); got {points.shape}")

    keep: list[int] = [0]
    for i in range(1, n):
        prev = points[i - 1]
        cur = points[i]
        if not (np.isfinite(prev).all() and np.isfinite(cur).all()):
            keep.append(i)
            continue
        if np.array_equal(prev, cur):
            continue
        keep.append(i)
    return np.asarray(keep, dtype=np.int64)


def collapse_duplicate_xy(
    xy: np.ndarray,
    valid: np.ndarray,
    *,
    fps: float,
) -> CollapsedTrajectory:
    """Collapse bit-identical consecutive poses; accumulate Δt = Δframes / fps.

    Pose storage stays dense elsewhere; this is for metrics speed / bout timing.
    """
    points = np.asarray(xy, dtype=np.float64)
    trust = np.asarray(valid, dtype=bool)
    if points.shape[0] != trust.shape[0]:
        raise ValueError("xy and valid length mismatch")
    fps_f = float(fps)
    if not np.isfinite(fps_f) or fps_f <= 0.0:
        raise ValueError(f"fps must be positive, got {fps}")

    orig_index = unique_pose_frame_indices(points)
    xy_u = points[orig_index]
    valid_u = trust[orig_index]
    if orig_index.size <= 1:
        dt_s = np.zeros(0, dtype=np.float64)
    else:
        dt_s = np.diff(orig_index.astype(np.float64)) / fps_f

    n_source = int(points.shape[0])
    n_collapsed = int(orig_index.size)
    n_dup_steps = max(0, n_source - n_collapsed)
    return CollapsedTrajectory(
        xy=xy_u,
        valid=valid_u,
        orig_index=orig_index,
        dt_s=dt_s,
        n_source_frames=n_source,
        n_collapsed=n_collapsed,
        n_duplicate_steps=n_dup_steps,
    )


def remap_bout_frames_to_source(
    bouts: list[dict],
    orig_index: np.ndarray,
    *,
    n_source_frames: int,
) -> list[dict]:
    """Map ambulation bout frame indices from collapsed space back to source.

    Preserves the ambulation convention that ``process_trial`` expands with
    ``is_moving[start : end_frame + 1]``. Collapsed ``end_frame`` is the
    exclusive transition end (same as :func:`calculate_ambulation_metrics`);
    source span covers held duplicates through the last included unique pose.
    """
    idx = np.asarray(orig_index, dtype=np.int64)
    n_u = int(idx.size)
    n_src = int(n_source_frames)
    out: list[dict] = []
    for bout in bouts:
        if n_u == 0:
            out.append(dict(bout))
            continue
        start_u = int(bout["start_frame"])
        end_u = int(bout["end_frame"])
        start_u = max(0, min(start_u, n_u - 1))
        # is_moving[start:end+1] → last collapsed frame index is min(end, n_u-1).
        last_u = max(start_u, min(end_u, n_u - 1))
        start_s = int(idx[start_u])
        if last_u + 1 >= n_u:
            end_excl_s = n_src
        else:
            end_excl_s = int(idx[last_u + 1])
        end_s = max(start_s, end_excl_s - 1)
        mapped = dict(bout)
        mapped["start_frame"] = start_s
        mapped["end_frame"] = end_s
        mapped["duration_frames"] = int(end_excl_s - start_s)
        out.append(mapped)
    return out
