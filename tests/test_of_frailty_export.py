"""Unit checks for Parks-aligned OF frailty dual-export helpers."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from maze.pipeline.open_field.frailty_export import (
    OEM_A_REAR_COUNT,
    OEM_A_REAR_TIME,
    OUTPUT_A_COUNT_COL,
    OUTPUT_A_TIME_COL,
    PARKS_FI_COLUMNS,
    AmbulationKnobs,
    aggregate_feature_bins_to_session,
    build_output_b_tables,
    cohort_median_px_per_cm,
    load_rear_bout_table,
    parks_rearing_from_ethogram,
    scale_session_px_to_cm,
    write_methods_blurb,
    write_output_a_excel,
    write_params_json,
)


def _fake_ambulation() -> dict[str, float]:
    return {
        "path_length_cm": 100.0,
        "max_move_bout_distance_cm": 20.0,
        "move_duration_s": 50.0,
        "frac_moving": 0.25,
        "meander_deg_per_cm": 0.5,
        "mean_speed_cms": 1.0,
        "mean_active_speed_cms": 4.0,
        "immobility_frac": 0.7,
        "thigmotaxis_frac": 0.4,
        "frac_interpolated": 0.01,
        "n_trusted": 1000.0,
        "n_frames": 1100.0,
        "session_duration_s": 600.0,
        "px_per_cm": 8.0,
    }


def test_parks_rearing_excludes_grooming() -> None:
    count, time_s = parks_rearing_from_ethogram(
        {
            "supported_count": 3,
            "unsupported_count": 2,
            "grooming_count": 9,
            "supported_time_s": 1.5,
            "unsupported_time_s": 0.5,
            "grooming_time_s": 99.0,
        }
    )
    assert count == 5
    assert abs(time_s - 2.0) < 1e-9


def test_load_rear_bout_table_filters_tag(tmp_path: Path) -> None:
    csv_path = tmp_path / "bout_detail.csv"
    pd.DataFrame(
        [
            {
                "video_id": "Test 1",
                "pred_tag": "pooled_ft_fill",
                "post": "smooth_5",
                "supported_count_pred": 10,
                "unsupported_count_pred": 4,
                "grooming_count_pred": 7,
                "supported_time_pred_s": 12.0,
                "unsupported_time_pred_s": 3.0,
                "grooming_time_pred_s": 8.0,
            },
            {
                "video_id": "Test 1",
                "pred_tag": "pooled_ft_fill",
                "post": "raw",
                "supported_count_pred": 99,
                "unsupported_count_pred": 99,
                "grooming_count_pred": 99,
                "supported_time_pred_s": 99.0,
                "unsupported_time_pred_s": 99.0,
                "grooming_time_pred_s": 99.0,
            },
        ]
    ).to_csv(csv_path, index=False)
    rear = load_rear_bout_table(csv_path, pred_tag="pooled_ft_fill", post="smooth_5")
    assert len(rear) == 1
    assert int(rear.loc[0, "rearing_frequency"]) == 14
    assert abs(float(rear.loc[0, "rearing_time_s"]) - 15.0) < 1e-9


def test_build_output_b_splits_parks_and_full() -> None:
    sample = pd.DataFrame(
        [
            {
                "animal_id": 1,
                "genotype": "+/+",
                "sex": "Male",
                "age_group": 4,
                "test_run": 27,
                "video_id": "Test 27",
            }
        ]
    )
    rear = pd.DataFrame(
        [
            {
                "video_id": "Test 27",
                "supported_count": 1,
                "unsupported_count": 2,
                "grooming_count": 3,
                "supported_time_s": 0.1,
                "unsupported_time_s": 0.2,
                "grooming_time_s": 0.3,
                "rearing_frequency": 3,
                "rearing_time_s": 0.3,
                "pred_tag": "pooled_ft_fill",
                "post": "smooth_5",
            }
        ]
    )
    parks, full = build_output_b_tables(
        sample_key=sample,
        rear=rear,
        ambulation_by_video={"Test 27": _fake_ambulation()},
        recipe_tag="pooled_ft_fill_smooth_5",
    )
    assert list(parks.columns) == PARKS_FI_COLUMNS
    assert abs(float(parks.loc[0, "percent_time_moving"]) - 25.0) < 1e-9
    assert int(parks.loc[0, "rearing_frequency"]) == 3
    for col in (
        "supported_count",
        "unsupported_count",
        "grooming_count",
        "supported_time_s",
        "unsupported_time_s",
        "grooming_time_s",
        "mean_active_speed_cms",
        "thigmotaxis_frac",
    ):
        assert col in full.columns


def test_scale_and_aggregate_session() -> None:
    bins = pd.DataFrame(
        [
            {
                "path_length_px": 100.0,
                "max_move_bout_distance_px": 40.0,
                "move_duration_s": 10.0,
                "meander_deg_per_px": 0.5,
                "mean_active_speed_px_s": 8.0,
                "immobility_frac": 0.2,
                "thigmotaxis_frac": 0.4,
                "frac_interpolated": 0.1,
                "n_frames": 100,
                "n_trusted": 90,
                "t0_s": 0.0,
                "t1_s": 10.0,
            },
            {
                "path_length_px": 50.0,
                "max_move_bout_distance_px": 20.0,
                "move_duration_s": 5.0,
                "meander_deg_per_px": 0.2,
                "mean_active_speed_px_s": 6.0,
                "immobility_frac": 0.4,
                "thigmotaxis_frac": 0.6,
                "frac_interpolated": 0.0,
                "n_frames": 100,
                "n_trusted": 95,
                "t0_s": 10.0,
                "t1_s": 20.0,
            },
        ]
    )
    session = aggregate_feature_bins_to_session(bins)
    assert abs(session["path_length_px"] - 150.0) < 1e-9
    assert abs(session["session_duration_s"] - 20.0) < 1e-9
    scaled = scale_session_px_to_cm(session, px_per_cm=10.0)
    assert abs(scaled["path_length_cm"] - 15.0) < 1e-9
    assert abs(scaled["mean_speed_cms"] - (150.0 / 20.0 / 10.0)) < 1e-9


def test_write_output_a_excel_writes_columns_r_s(tmp_path: Path) -> None:
    openpyxl = pytest.importorskip("openpyxl")
    src = tmp_path / "behavior.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Open field"
    # Pad headers through Q so R/S land at 18/19 like AnyMaze.
    headers = ["ID"] + [f"c{i}" for i in range(2, OUTPUT_A_COUNT_COL)]
    ws.append(headers)
    ws.append([9335] + [0] * (OUTPUT_A_COUNT_COL - 2))
    ws.append([9999] + [0] * (OUTPUT_A_COUNT_COL - 2))
    wb.save(src)
    wb.close()

    sample = pd.DataFrame(
        [
            {
                "animal_id": 9335,
                "genotype": "+/+",
                "sex": "Male",
                "age_group": 4,
                "test_run": 27,
                "video_id": "Test 27",
            }
        ]
    )
    rear = pd.DataFrame(
        [
            {
                "video_id": "Test 27",
                "supported_count": 11,
                "unsupported_count": 4,
                "grooming_count": 8,
                "supported_time_s": 5.0,
                "unsupported_time_s": 2.0,
                "grooming_time_s": 9.0,
                "rearing_frequency": 15,
                "rearing_time_s": 7.0,
                "pred_tag": "pooled_ft_fill",
                "post": "smooth_5",
            }
        ]
    )
    out = tmp_path / "out.xlsx"
    write_output_a_excel(behavior_xlsx=src, out_xlsx=out, sample_key=sample, rear=rear)

    src_wb = openpyxl.load_workbook(src)
    assert src_wb["Open field"].cell(1, OUTPUT_A_COUNT_COL).value is None
    src_wb.close()

    out_wb = openpyxl.load_workbook(out)
    ws = out_wb["Open field"]
    assert ws.cell(1, OUTPUT_A_COUNT_COL).value == OEM_A_REAR_COUNT
    assert ws.cell(1, OUTPUT_A_TIME_COL).value == OEM_A_REAR_TIME
    assert ws.cell(2, OUTPUT_A_COUNT_COL).value == 15
    assert abs(float(ws.cell(2, OUTPUT_A_TIME_COL).value) - 7.0) < 1e-9
    assert ws.cell(3, OUTPUT_A_COUNT_COL).value is None
    out_wb.close()


def test_cohort_median_px_per_cm(tmp_path: Path) -> None:
    csv_path = tmp_path / "quads.csv"
    csv_path.write_text(
        "video_stem,x0,y0,x1,y1,x2,y2,x3,y3\n"
        "Test 1,0,0,280,0,280,280,0,280\n"  # side 280 → 7.0 px/cm
        "Test 2,0,0,240,0,240,240,0,240\n"  # side 240 → 6.0 px/cm
        "Test 3,0,0,260,0,260,260,0,260\n"  # side 260 → 6.5 px/cm
        ,
        encoding="utf-8",
    )
    assert abs(cohort_median_px_per_cm(csv_path) - 6.5) < 1e-9
    assert abs(cohort_median_px_per_cm(csv_path, video_ids=["Test 1", "Test 2"]) - 6.5) < 1e-9


def test_write_methods_and_params(tmp_path: Path) -> None:
    methods = write_methods_blurb(tmp_path / "METHODS_sturman_of_rear.md")
    text = methods.read_text(encoding="utf-8")
    assert "human-in-the-loop" in text
    assert "fine-tuned" in text
    assert "Davis" not in text
    assert "params.json" not in text
    assert "keypoint-MoSeq" not in text and "kpMS" not in text
    assert "https://doi.org/10.1093/gerona/glr193" in text
    assert "Sturman" in text
    params = write_params_json(
        tmp_path / "params.json",
        knobs=AmbulationKnobs(),
        pred_tag="pooled_ft_fill",
        post="smooth_5",
        recipe_tag="pooled_ft_fill_smooth_5",
        smooth_window=5,
    )
    assert "params_hash" in params.read_text(encoding="utf-8")
