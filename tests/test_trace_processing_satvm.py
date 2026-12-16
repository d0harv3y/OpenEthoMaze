"""Regression tests for non-SLEAP multi-keypoint schemas (SA-TVM 27) in trace_processing."""

from __future__ import annotations

import numpy as np

from maze.core.anatomy import STANDARD_NODE_NAMES
from maze.pipeline.defaults import IN_RANGE_POINT_NAME
from maze.pipeline.tracking.trace_processing import filter_frames_no_animal

SA_TVM_SAMPLE_NODES = (
    "nose",
    "left_ear",
    "right_ear",
    "head_midpoint",
    "neck",
    "mid_back",
    "mouse_center",
    "tail_base",
)


def _node(n: int, score: float, visible: bool = True) -> dict[str, np.ndarray]:
    return {
        "x": np.full(n, 100.0, dtype=np.float64),
        "y": np.full(n, 100.0, dtype=np.float64),
        "score": np.full(n, score, dtype=np.float32),
        "visible": np.full(n, visible, dtype=bool),
    }


def test_filter_frames_no_animal_counts_satvm_nodes() -> None:
    """SA-TVM traces (only 'nose' in STANDARD_NODE_NAMES) must not all be rejected."""
    n = 30
    traces = {name: _node(n, 0.85) for name in SA_TVM_SAMPLE_NODES}
    valid = filter_frames_no_animal(
        traces,
        n,
        min_confident_nodes=3,
        min_confidence=0.5,
        min_valid_run_length=3,
        min_mean_confidence=0.4,
    )
    assert valid.shape == (n,)
    assert bool(valid.all())


def test_filter_frames_no_animal_rejects_low_conf_satvm() -> None:
    n = 20
    traces = {name: _node(n, 0.1) for name in SA_TVM_SAMPLE_NODES}
    valid = filter_frames_no_animal(
        traces,
        n,
        min_confident_nodes=3,
        min_confidence=0.5,
        min_valid_run_length=3,
    )
    assert not bool(valid.any())


def test_filter_frames_no_animal_legacy_sleap_and_inrange_fallback() -> None:
    n = 20
    sleap = {name: _node(n, 0.9) for name in STANDARD_NODE_NAMES}
    assert bool(filter_frames_no_animal(sleap, n, min_confident_nodes=3).all())

    inrange_only = {IN_RANGE_POINT_NAME: _node(n, 0.9)}
    assert bool(filter_frames_no_animal(inrange_only, n, min_confident_nodes=3).all())


def test_filter_frames_no_animal_ignores_helper_traces() -> None:
    """Helper traces like 'centroid' / 'spot_hybrid' must not count as anatomical nodes."""
    n = 20
    traces = {
        "nose": _node(n, 0.9),
        "centroid": _node(n, 0.9),
        "spot_hybrid": _node(n, 0.9),
    }
    valid = filter_frames_no_animal(
        traces,
        n,
        min_confident_nodes=3,
        min_confidence=0.5,
        min_valid_run_length=1,
    )
    assert not bool(valid.any())
