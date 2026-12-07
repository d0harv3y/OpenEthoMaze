"""Unit tests for mouse-matched distal target-arm latency."""

from __future__ import annotations

import numpy as np

from maze.pipeline.metrics.radial_arm_regions import ENTRY_DEBOUNCE_FRAMES
from maze.pipeline.metrics.target_arm_latency import (
    first_debounced_region_frame,
    hole_region_code,
    latency_to_target_arm_distal_s,
    target_arm_distal_region_code,
    target_arm_distal_region_codes,
)


def test_target_arm_distal_region_code_matches_map() -> None:
    assert target_arm_distal_region_code(0) == 3
    assert target_arm_distal_region_code(1) == 5
    assert target_arm_distal_region_code(7) == 17
    assert hole_region_code() == 99
    assert target_arm_distal_region_codes(0) == frozenset({3, 99})


def test_first_debounced_region_frame_requires_dwell() -> None:
    # arm1_back = 5; 2-frame blip (fails debounce=3) then sustained run at index 5
    codes = np.array([1, 1, 5, 5, 1, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5], dtype=int)
    assert first_debounced_region_frame(codes, 5, debounce_frames=10) == 5
    assert first_debounced_region_frame(codes, 5, debounce_frames=3) == 5
    assert first_debounced_region_frame(codes, 5, debounce_frames=2) == 2


def test_latency_censors_when_never_entered() -> None:
    codes = np.zeros(100, dtype=int)
    lat = latency_to_target_arm_distal_s(
        codes,
        exit_arm_index=0,
        fps=10.0,
        debounce_frames=ENTRY_DEBOUNCE_FRAMES,
        censor_duration_s=9.5,
    )
    assert abs(lat - 9.5) < 1e-9


def test_latency_uses_run_start_after_debounce() -> None:
    # exit arm 0 → back code 3; enter at frame 20, hold 10 frames
    codes = np.ones(50, dtype=int)
    codes[20:35] = 3
    lat = latency_to_target_arm_distal_s(
        codes,
        exit_arm_index=0,
        fps=10.0,
        debounce_frames=10,
    )
    assert abs(lat - 2.0) < 1e-9


def test_latency_respects_valid_mask() -> None:
    codes = np.full(40, 3, dtype=int)
    valid = np.zeros(40, dtype=bool)
    valid[15:] = True
    lat = latency_to_target_arm_distal_s(
        codes,
        exit_arm_index=0,
        fps=10.0,
        debounce_frames=5,
        valid=valid,
    )
    assert abs(lat - 1.5) < 1e-9


def test_hole_counts_as_distal_target() -> None:
    # Never labeled arm-back; only hole (99). Distal latency must still fire.
    codes = np.ones(40, dtype=int)
    codes[10:25] = 99
    lat = latency_to_target_arm_distal_s(
        codes,
        exit_arm_index=2,
        fps=10.0,
        debounce_frames=5,
    )
    assert abs(lat - 1.0) < 1e-9


def test_back_then_hole_keeps_distal_run() -> None:
    # Mixed distal labels (back + hole) should not reset the dwell run.
    codes = np.ones(30, dtype=int)
    codes[5:8] = 3  # arm0_back
    codes[8:12] = 99  # hole
    lat = latency_to_target_arm_distal_s(
        codes,
        exit_arm_index=0,
        fps=10.0,
        debounce_frames=5,
    )
    assert abs(lat - 0.5) < 1e-9
