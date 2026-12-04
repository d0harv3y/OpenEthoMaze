"""Animal-label condition reads, including legacy tx / treatment fallbacks."""

from __future__ import annotations

from pathlib import Path

from maze.pipeline.db import init_database, open_db, read_animal_label, write_animal_label


def test_read_animal_label_prefers_condition_over_tx(tmp_path: Path) -> None:
    db = tmp_path / "labels.h5"
    init_database(db)
    write_animal_label(db, "A1", condition="noSD", sex="F")
    with open_db(db, "a") as h5:
        h5["A1"].attrs["tx"] = "RBSF"
    labels = read_animal_label(db, "A1")
    assert labels["condition"] == "noSD"


def test_read_animal_label_falls_back_to_tx(tmp_path: Path) -> None:
    db = tmp_path / "labels.h5"
    init_database(db)
    with open_db(db, "a") as h5:
        g = h5.create_group("2059")
        g.attrs["tx"] = "RBSF"
        g.attrs["experiment"] = "VASTcont"
    labels = read_animal_label(db, "2059")
    assert labels["condition"] == "RBSF"
    assert labels["experiment"] == "VASTcont"


def test_read_animal_label_falls_back_to_treatment_before_tx(tmp_path: Path) -> None:
    db = tmp_path / "labels.h5"
    init_database(db)
    with open_db(db, "a") as h5:
        g = h5.create_group("A2")
        g.attrs["treatment"] = "GHSD"
        g.attrs["tx"] = "RBSF"
    labels = read_animal_label(db, "A2")
    assert labels["condition"] == "GHSD"
