"""Proportional run-band halfbins + meander export."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from maze.core.schema import NODE_SUMMARY_BY_STATE_DTYPE, XY_ROW_DTYPE
from maze.pipeline.db import (
    TrialKey,
    ensure_trial_group,
    init_database,
    open_db,
    write_animal_label,
    write_node_summary_by_state,
    write_trial_settings,
    write_xy_table,
)
from maze.pipeline.defaults import HYBRID_POINT_NAME
from maze.pipeline.exports.csv_trials import export_all, export_trial_summary
from maze.pipeline.exports.halfbins import (
    compute_run_halfbin_metrics,
    majority_overlap_segment,
    run_band_midpoint,
)


def test_majority_overlap_ties_go_early() -> None:
    # Bout [0, 10), mid=5 → equal 5/5 → early
    assert majority_overlap_segment(0, 10, 5, ties="early") == "early"
    assert majority_overlap_segment(0, 10, 5, ties="late") == "late"
    assert majority_overlap_segment(0, 8, 5, ties="early") == "early"
    assert majority_overlap_segment(3, 10, 5, ties="early") == "late"


def test_run_band_midpoint() -> None:
    assert run_band_midpoint(0) == 0
    assert run_band_midpoint(1) == 0
    assert run_band_midpoint(4) == 2
    assert run_band_midpoint(5) == 2


def test_halfbin_distance_partitions_and_bout_assignment() -> None:
    fps = 10.0
    px_per_cm = 10.0  # 1000 px/m
    # 10 frames along x at 50 px/frame → 0.05 m/frame if counted; keep thresholds low.
    n = 10
    xy = np.column_stack([np.arange(n, dtype=float) * 50.0, np.zeros(n)])
    valid = np.ones(n, dtype=bool)
    out = compute_run_halfbin_metrics(
        xy=xy,
        valid=valid,
        fps=fps,
        px_per_cm=px_per_cm,
        exit_pos=(500.0, 0.0),
        exit_zone_radius_cm=12.5,
        movement_start_threshold_m_per_frame=0.0,
        movement_stop_threshold_m_per_frame=0.0,
        movement_speed_median_window_frames=1,
        movement_entry_debounce_frames=1,
        movement_exit_debounce_frames=1,
        min_movement_bout_duration_frames=1,
        movement_inter_bout_interval_frames=1,
    )
    assert set(out) == {"early", "late", "whole"}
    assert abs(out["early"]["segment_duration_s"] - 0.5) < 1e-9
    assert abs(out["late"]["segment_duration_s"] - 0.5) < 1e-9
    assert abs(out["whole"]["segment_duration_s"] - 1.0) < 1e-9
    # Step distances partition exactly across the mid cut.
    assert abs(
        out["early"]["total_distance_m"]
        + out["late"]["total_distance_m"]
        - out["whole"]["total_distance_m"]
    ) < 1e-9
    assert (
        out["early"]["n_movement_bouts"] + out["late"]["n_movement_bouts"]
        == out["whole"]["n_movement_bouts"]
    )
    assert out["whole"]["meander_deg_per_cm"] == 0.0
    assert 0.0 < out["whole"]["path_efficiency"] <= 1.0


def test_halfbin_right_angle_meander() -> None:
    # Same geometry as OF meander unit test: 10 right + 10 up → 90° / 20 px.
    xy = np.array([[0.0, 0.0], [10.0, 0.0], [10.0, 10.0]], dtype=float)
    valid = np.ones(3, dtype=bool)
    out = compute_run_halfbin_metrics(
        xy=xy,
        valid=valid,
        fps=10.0,
        px_per_cm=10.0,
        exit_pos=None,
        exit_zone_radius_cm=12.5,
        movement_start_threshold_m_per_frame=0.0,
        movement_stop_threshold_m_per_frame=0.0,
        movement_speed_median_window_frames=1,
        movement_entry_debounce_frames=1,
        movement_exit_debounce_frames=1,
        min_movement_bout_duration_frames=1,
        movement_inter_bout_interval_frames=1,
    )
    # 90 deg / 20 px * 10 px/cm = 45 deg/cm
    assert abs(out["whole"]["meander_deg_per_cm"] - 45.0) < 1e-6


def _write_hybrid_trial(db: Path, key: TrialKey) -> None:
    init_database(db)
    ensure_trial_group(db, key)
    write_animal_label(
        db,
        key.animal_id,
        experiment="test",
        strain="C57",
        sex="M",
        researcher="r",
        drug="",
        condition="ctrl",
    )
    write_trial_settings(
        db,
        key,
        arena_radius_px=300.0,
        px_per_cm=10.0,
        arena_center_x_px=0.0,
        arena_center_y_px=0.0,
        exit_number=1,
        exit_x=200.0,
        exit_y=0.0,
        exit_radius_px=125.0,
        h5_fps=10.0,
    )
    with open_db(db, "a") as h5:
        g = h5[key.path()]
        g.attrs["fps"] = 10.0
        g.attrs["primary_trajectory"] = HYBRID_POINT_NAME
        g.attrs["movement_start_threshold_m_per_frame"] = 0.0
        g.attrs["movement_stop_threshold_m_per_frame"] = 0.0
        g.attrs["movement_speed_median_window_frames"] = 1
        g.attrs["movement_entry_debounce_frames"] = 1
        g.attrs["movement_exit_debounce_frames"] = 1
        g.attrs["min_movement_bout_duration_frames"] = 1
        g.attrs["movement_inter_bout_interval_frames"] = 1

    n = 10
    xy = np.zeros(n, dtype=XY_ROW_DTYPE)
    for i in range(n):
        xy[i]["frame_index"] = i
        xy[i]["t_s"] = i / 10.0
        xy[i]["x"] = float(i * 20.0)
        xy[i]["y"] = 0.0
        xy[i]["dist_to_exit_px"] = abs(200.0 - i * 20.0)
        xy[i]["trial_state"] = b"run"
        xy[i]["region_code"] = b""
        xy[i]["valid"] = 1
        xy[i]["is_moving"] = 1
    write_xy_table(db, key, HYBRID_POINT_NAME, xy, fps=10.0)
    write_node_summary_by_state(
        db,
        key,
        HYBRID_POINT_NAME,
        [
            {
                "trial_state": "run",
                "total_distance_m": 0.1,
                "mean_speed_mps": 0.1,
                "max_speed_mps": 0.2,
                "time_moving_s": 1.0,
                "time_immobile_s": 0.0,
                "n_movement_bouts": 1,
                "latency_to_exit_s": 0.5,
                "time_in_exit_zone_s": 0.0,
                "time_in_exit_zone_fraction": 0.0,
                "mean_distance_to_exit_cm": 10.0,
                "min_distance_to_exit_cm": 0.0,
                "last_frame_distance_to_exit_cm": 0.0,
                "path_efficiency": 0.8,
                "n_exit_zone_entries": 1,
                "time_in_center_s": 0.0,
                "time_in_center_fraction": 0.0,
                "n_center_entries": 0,
            }
        ],
    )
    # dtype presence sanity (summary writer uses NODE_SUMMARY_BY_STATE_DTYPE)
    assert NODE_SUMMARY_BY_STATE_DTYPE.names is not None


def test_export_all_writes_meander_and_halfbins(tmp_path: Path) -> None:
    db = tmp_path / "vast_results_legacy.h5"
    key = TrialKey(animal_id="A1", session="S01", trial="T01")
    _write_hybrid_trial(db, key)

    out_dir = tmp_path / "exports"
    exports = export_all(db, out_dir)
    assert "trial_summary" in exports
    assert "trial_summary_halfbins" in exports

    summary = pd.read_csv(exports["trial_summary"])
    assert "meander_deg_per_cm" in set(summary["metric"])
    meander_rows = summary[summary["metric"] == "meander_deg_per_cm"]
    assert not meander_rows.empty
    assert (meander_rows["trial_state"] == "run").all()
    assert float(meander_rows["value"].iloc[0]) == 0.0

    half = pd.read_csv(exports["trial_summary_halfbins"])
    assert set(half["segment"]) == {"early", "late", "whole"}
    assert "meander_deg_per_cm" in set(half["metric"])
    assert "path_efficiency" in set(half["metric"])
    assert "segment_duration_s" in half.columns


def test_export_trial_summary_alone_includes_meander(tmp_path: Path) -> None:
    db = tmp_path / "db.h5"
    key = TrialKey(animal_id="A1", session="S01", trial="T01")
    _write_hybrid_trial(db, key)
    path = export_trial_summary(db, tmp_path / "trial_summary.csv")
    df = pd.read_csv(path)
    assert "meander_deg_per_cm" in set(df["metric"])
