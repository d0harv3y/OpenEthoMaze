"""Litmus for kpMS-bout Sturman mean/range matrix helpers."""

from __future__ import annotations

import numpy as np
import pandas as pd

from of_rear_classifier.bout_sturman_matrix import (
    bout_feature_column_names,
    bout_rows_for_video,
    majority_label,
    summarize_bout_features,
)
from of_rear_classifier.skeleton import N_FEATURES


def test_summarize_bout_mean_and_range() -> None:
    x = np.array([[1.0, 2.0], [3.0, 6.0], [5.0, 4.0]], dtype=np.float64)
    # pad to 20 cols
    x20 = np.zeros((3, 20), dtype=np.float64)
    x20[:, :2] = x
    vec = summarize_bout_features(x20)
    assert vec.shape == (40,)
    assert abs(vec[0] - 3.0) < 1e-9  # mean col0
    assert abs(vec[1] - 4.0) < 1e-9  # range col0
    assert abs(vec[2] - 4.0) < 1e-9  # mean col1
    assert abs(vec[3] - 4.0) < 1e-9  # range col1


def test_majority_prefers_rear_when_substantial() -> None:
    y = np.array(["None"] * 10 + ["Supported"] * 4, dtype=object)
    cov = np.ones(14, dtype=bool)
    lab, frac, n = majority_label(y, cov, t0=0, t1=13, prefer_rear=True)
    assert lab == "Supported"
    assert n == 14
    assert frac == 1.0


def test_bout_rows_min_frames() -> None:
    feat = np.zeros((50, N_FEATURES), dtype=np.float64)
    feat[:, 0] = np.arange(50)
    bouts = pd.DataFrame(
        [
            {"bout_index": 0, "syllable_id": 1, "t0_frame": 0, "t1_frame": 2, "n_frames": 3, "label": ""},
            {"bout_index": 1, "syllable_id": 2, "t0_frame": 10, "t1_frame": 20, "n_frames": 11, "label": ""},
        ]
    )
    rows = bout_rows_for_video(
        video_id="Test X",
        feat_tx22=feat,
        bouts=bouts,
        min_bout_frames=5,
    )
    assert len(rows) == 1
    assert int(rows.loc[0, "bout_index"]) == 1
    assert list(bout_feature_column_names())[0] in rows.columns
