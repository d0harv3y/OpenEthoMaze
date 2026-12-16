"""Regression tests for legacy EHRAM sidecar CSV loading."""

from __future__ import annotations

from pathlib import Path

from maze.pipeline.sources.legacy_ehram import (
    build_trial_ns_index,
    load_trial_ns_rows,
)


def test_load_trial_ns_rows_handles_session_and_condition(tmp_path: Path) -> None:
    csv_path = tmp_path / "trial_ns.csv"
    csv_path.write_text(
        "parent_directory,file_name,id,condition,sex,session,trial,escape_arm,start_datetime\n"
        "EHRAM Cohort 1 DARPA videos,Test 1.mp4,3201,RBSD,F,train_1,1,5,2025-11-18T13:06:32\n",
        encoding="utf-8",
    )
    rows = load_trial_ns_rows(csv_path)
    assert len(rows) == 1
    row = rows[0]
    assert row.animal_id == "3201"
    assert row.condition == "RBSD"
    assert row.tx == "RBSD"
    assert row.sex == "F"
    assert row.phase == "train_1"
    assert row.session_key == "train-1"
    assert row.trial_key == "T01"
    assert row.escape_arm == 5
    idx = build_trial_ns_index(rows)
    assert ("ehram cohort 1 darpa videos", "test 1.mp4") in idx


def test_load_trial_ns_rows_handles_legacy_phase_and_tx_columns(tmp_path: Path) -> None:
    csv_path = tmp_path / "trial_ns.csv"
    csv_path.write_text(
        "parent_directory,file_name,id,tx,sex,phase,trial,escape_arm,start_datetime\n" "CohortX,clip.mp4,4001,CTRL,M,SD,2,3,\n",
        encoding="utf-8",
    )
    rows = load_trial_ns_rows(csv_path)
    assert len(rows) == 1
    assert rows[0].condition == "CTRL"
    assert rows[0].phase == "SD"
    assert rows[0].session_key == "SD"
    assert rows[0].trial_key == "T02"
