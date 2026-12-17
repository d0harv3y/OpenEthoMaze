"""Unit tests for per-trial multi-worker kpMS helpers."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from maze.kpms.per_trial import (
    merge_per_trial_sturman_bouts,
    select_effective_pca_params,
    trial_model_dir,
    trial_outputs_complete,
)
from maze.pipeline.io.file_discovery import TrialManifest
from maze.pipeline.metrics.sturman_skeleton import sturman_bout_feature_columns


def test_select_effective_pca_params_keeps_requested_when_plenty_clean() -> None:
    conf = np.full((200, 13), 0.8, dtype=np.float64)
    eff_conf, eff_ld, n_clean = select_effective_pca_params(
        conf,
        requested_conf=0.3,
        requested_latent_dim=10,
    )
    assert eff_conf == 0.3
    assert eff_ld == 10
    assert n_clean == 200


def test_select_effective_pca_params_steps_down_conf_and_clamps_latent_dim() -> None:
    # Only 5 frames > 0.3, but 60 frames > 0.1
    conf = np.full((100, 13), 0.15, dtype=np.float64)
    conf[:5] = 0.8
    eff_conf, eff_ld, n_clean = select_effective_pca_params(
        conf,
        requested_conf=0.3,
        requested_latent_dim=10,
    )
    assert eff_conf == 0.1
    assert eff_ld == 10
    assert n_clean == 100

    # Tiny clip (8 frames) clamps latent_dim to <= n_clean - 2
    tiny = np.full((8, 13), 0.9, dtype=np.float64)
    _, eff_ld_tiny, n_clean_tiny = select_effective_pca_params(
        tiny,
        requested_conf=0.3,
        requested_latent_dim=10,
    )
    assert n_clean_tiny == 8
    assert eff_ld_tiny == 6


def test_trial_outputs_complete_and_merge_sturman_bouts(tmp_path: Path) -> None:
    m1 = TrialManifest(animal_id="A1", session="SD", trial="T01", input_h5_path=tmp_path / "x.h5")
    m2 = TrialManifest(animal_id="A2", session="SD", trial="T01", input_h5_path=tmp_path / "x.h5")

    assert not trial_outputs_complete(tmp_path, m1.kpms_results_dict_key)

    feat_cols = sturman_bout_feature_columns()
    base_cols = [
        "recording_key",
        "animal_id",
        "session",
        "trial",
        "cohort",
        "sex",
        "condition",
        "bout_index",
        "syllable_id",
        "t0_frame",
        "t1_frame",
        "n_frames",
        "src_t0_frame",
        "src_t1_frame",
    ]
    for m, n_rows in ((m1, 2), (m2, 3)):
        mdir = trial_model_dir(tmp_path, m.kpms_results_dict_key)
        mdir.mkdir(parents=True)
        (mdir / "results.h5").write_bytes(b"h5")
        (mdir / "syllable_bouts.csv").write_text("bout_index\n0\n", encoding="utf-8")
        rows = []
        for idx in range(n_rows):
            r = {
                "recording_key": m.kpms_results_dict_key,
                "animal_id": m.animal_id,
                "session": m.session,
                "trial": m.trial,
                "cohort": "Coh1",
                "sex": "F",
                "condition": "SD",
                "bout_index": idx,
                "syllable_id": idx % 2,
                "t0_frame": idx * 10,
                "t1_frame": idx * 10 + 9,
                "n_frames": 10,
                "src_t0_frame": idx * 10,
                "src_t1_frame": idx * 10 + 9,
            }
            for c in feat_cols:
                r[c] = float(idx)
            rows.append(r)
        pd.DataFrame(rows, columns=base_cols + feat_cols).to_csv(mdir / "sturman_bouts.csv", index=False)

    assert trial_outputs_complete(tmp_path, m1.kpms_results_dict_key)

    out_csv = tmp_path / "merged.csv"
    n_bouts, n_trials = merge_per_trial_sturman_bouts([m1, m2], tmp_path, out_csv)
    assert n_trials == 2
    assert n_bouts == 5
    df = pd.read_csv(out_csv)
    assert len(df) == 5
    assert list(df["animal_id"]) == ["A1", "A1", "A2", "A2", "A2"]
