"""Duplicate-frame collapse → accumulated Δt for EHRAM-style timing."""

from __future__ import annotations

import numpy as np

from maze.pipeline.metrics.ambulation import calculate_ambulation_metrics
from maze.pipeline.metrics.frame_timing import (
    collapse_duplicate_xy,
    remap_bout_frames_to_source,
    unique_pose_frame_indices,
)


def test_unique_pose_frame_indices_collapses_exact_duplicates() -> None:
    xy = np.array(
        [
            [0.0, 0.0],
            [0.0, 0.0],
            [0.0, 0.0],
            [10.0, 0.0],
            [10.0, 0.0],
            [20.0, 0.0],
        ],
        dtype=np.float32,
    )
    idx = unique_pose_frame_indices(xy)
    np.testing.assert_array_equal(idx, [0, 3, 5])


def test_collapse_duplicate_xy_accumulates_dt() -> None:
    xy = np.array(
        [
            [0.0, 0.0],
            [0.0, 0.0],
            [0.0, 0.0],
            [10.0, 0.0],
        ],
        dtype=np.float64,
    )
    valid = np.ones(len(xy), dtype=bool)
    fps = 10.0
    collapsed = collapse_duplicate_xy(xy, valid, fps=fps)
    assert collapsed.n_collapsed == 2
    assert collapsed.n_duplicate_steps == 2
    np.testing.assert_array_equal(collapsed.orig_index, [0, 3])
    np.testing.assert_allclose(collapsed.dt_s, [0.3])  # 3 frames / 10 fps


def test_ambulation_speed_uses_accumulated_dt() -> None:
    # Three held frames at origin, then 10 px step. px_per_cm=1 → 10 px = 0.1 m.
    # Δt = 0.3 s → speed = 0.1/0.3 (not 0.1*10 from fake uniform fps).
    xy = np.array(
        [
            [0.0, 0.0],
            [0.0, 0.0],
            [0.0, 0.0],
            [10.0, 0.0],
        ],
        dtype=np.float64,
    )
    valid = np.ones(len(xy), dtype=bool)
    fps = 10.0
    collapsed = collapse_duplicate_xy(xy, valid, fps=fps)
    amb = calculate_ambulation_metrics(
        xy=collapsed.xy,
        valid=collapsed.valid,
        px_per_cm=1.0,
        fps=fps,
        dt_s=collapsed.dt_s,
        start_threshold_m=0.0,
        stop_threshold_m=0.0,
        speed_median_window_frames=1,
        entry_debounce_frames=1,
        exit_debounce_frames=1,
        min_bout_duration_frames=1,
        inter_bout_interval_frames=0,
    )
    np.testing.assert_allclose(amb.max_speed_mps, 0.1 / 0.3, rtol=1e-9)
    uniform = calculate_ambulation_metrics(
        xy=xy,
        valid=valid,
        px_per_cm=1.0,
        fps=fps,
        start_threshold_m=0.0,
        stop_threshold_m=0.0,
        speed_median_window_frames=1,
        entry_debounce_frames=1,
        exit_debounce_frames=1,
        min_bout_duration_frames=1,
        inter_bout_interval_frames=0,
    )
    assert uniform.max_speed_mps > amb.max_speed_mps


def test_remap_bout_frames_spans_source_duplicates() -> None:
    orig_index = np.array([0, 3, 5], dtype=np.int64)
    bouts = [{"start_frame": 0, "end_frame": 1, "duration_frames": 1}]
    mapped = remap_bout_frames_to_source(bouts, orig_index, n_source_frames=6)
    assert mapped[0]["start_frame"] == 0
    assert mapped[0]["end_frame"] == 4
    assert mapped[0]["duration_frames"] == 5
