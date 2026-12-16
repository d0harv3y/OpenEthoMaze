"""Unit tests for Sturman 13-keypoint SA-TVM anatomy preset and 22-D/40-D feature tables."""

from __future__ import annotations

import numpy as np

from maze.core.anatomy import (
    SA_TVM_BODYPARTS,
    STURMAN_SA_TVM_BODYPARTS,
    resolve_bodypart_selection,
    skeleton_edge_indices,
)
from maze.pipeline.metrics.sturman_skeleton import (
    N_STURMAN_FEATURES,
    compute_sturman_skeleton_features,
    sturman_bout_feature_columns,
    summarize_sturman_bout_features,
    syllable_bouts_from_z,
    zscore_sturman_skeleton,
)


def _synthetic_parts(t: int = 20) -> dict[str, np.ndarray]:
    rng = np.random.default_rng(7)
    base = {
        "nose": (0.0, 20.0),
        "head_midpoint": (0.0, 15.0),
        "neck": (0.0, 10.0),
        "mouse_center": (0.0, 0.0),
        "left_midside": (-5.0, 0.0),
        "right_midside": (5.0, 0.0),
        "left_hip": (-4.0, -8.0),
        "right_hip": (4.0, -8.0),
        "left_ear": (-3.0, 16.0),
        "right_ear": (3.0, 16.0),
        "tail_base": (0.0, -10.0),
        "tail2": (0.0, -20.0),
        "tail_end": (0.0, -30.0),
    }
    return {k: np.tile(np.array(v, dtype=np.float64), (t, 1)) + rng.normal(0.0, 0.25, size=(t, 2)) for k, v in base.items()}


def test_bodypart_presets_resolve() -> None:
    assert len(STURMAN_SA_TVM_BODYPARTS) == 13
    assert len(SA_TVM_BODYPARTS) == 27
    assert resolve_bodypart_selection("sturman13") == STURMAN_SA_TVM_BODYPARTS
    assert resolve_bodypart_selection("sa_tvm27") == SA_TVM_BODYPARTS
    assert resolve_bodypart_selection("all") is None
    assert resolve_bodypart_selection(None) is None
    assert resolve_bodypart_selection("nose, tail_base") == ("nose", "tail_base")
    edges = skeleton_edge_indices(STURMAN_SA_TVM_BODYPARTS)
    assert len(edges) == 12


def test_sturman_22d_features_and_zscore_leaves_p_raw() -> None:
    parts = _synthetic_parts(30)
    p1 = np.array([1.0 if i % 2 == 0 else 0.0 for i in range(30)])
    p2 = np.ones(30)
    feat = compute_sturman_skeleton_features(parts, in_arena_nose=p1, in_arena_head=p2)
    assert feat.shape == (30, N_STURMAN_FEATURES)
    assert np.isfinite(feat).all()
    # S1 ~ 5 px (nose (0,20) to head_midpoint (0,15))
    assert 4.0 < float(feat[:, 0].mean()) < 6.0
    # Ar4 triangle (earr, nose, earl): base 6, height 4 -> area ~ 12
    assert 9.0 < float(feat[:, 19].mean()) < 15.0

    z = zscore_sturman_skeleton(feat)
    np.testing.assert_allclose(z[:, :20].mean(axis=0), 0.0, atol=1e-10)
    np.testing.assert_allclose(z[:, :20].std(axis=0), 1.0, atol=1e-10)
    np.testing.assert_array_equal(z[:, 20], p1)
    np.testing.assert_array_equal(z[:, 21], p2)


def test_sturman_bout_summary_and_rle() -> None:
    cols = sturman_bout_feature_columns()
    assert len(cols) == 40
    assert cols[0] == "mean_S1" and cols[1] == "range_S1" and cols[-1] == "range_Ar4"

    z = np.array([2, 2, 2, 2, 2, 1, 1, 5, 5, 5, 5, 5, 5])
    bouts = syllable_bouts_from_z(z, min_bout_frames=5)
    assert bouts == [(0, 2, 0, 4, 5), (1, 5, 7, 12, 6)]

    feat20 = np.vstack([np.zeros(20), np.ones(20) * 4.0])
    vec = summarize_sturman_bout_features(feat20)
    assert vec.shape == (40,)
    np.testing.assert_allclose(vec[0::2], 2.0)
    np.testing.assert_allclose(vec[1::2], 4.0)
