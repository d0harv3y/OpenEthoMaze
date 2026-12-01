"""Litmus checks for open-field session time bins."""

from __future__ import annotations

import pytest

from maze.pipeline.open_field.time_bins import (
    BIN_WIDTH_10MIN_S,
    BIN_WIDTH_5MIN_S,
    DEFAULT_MIN_BIN_DURATION_S,
    endpoint_bins,
    equal_width_bins,
)


def test_twenty_minute_file_is_first_and_last_10() -> None:
    bins = equal_width_bins(1200.05, BIN_WIDTH_10MIN_S)
    assert [(b.bin_index, b.t0_s, b.t1_s) for b in bins] == [
        (0, 0.0, 600.0),
        (1, 600.0, 1200.05),
    ]
    pair = endpoint_bins(bins)
    assert pair is not None
    assert pair[0].bin_index == 0
    assert pair[1].t0_s == 600.0
    assert pair[1].t1_s == 1200.05


def test_ten_minute_file_is_one_bin_and_has_no_endpoint_pair() -> None:
    bins = equal_width_bins(600.02, BIN_WIDTH_10MIN_S)
    assert len(bins) == 1
    assert bins[0].t0_s == 0.0
    assert bins[0].t1_s == 600.02
    assert endpoint_bins(bins) is None


def test_twelve_second_file_below_min_bin_is_dropped() -> None:
    assert equal_width_bins(12.0, BIN_WIDTH_10MIN_S) == []
    assert endpoint_bins([]) is None


def test_short_session_above_min_bin_is_one_partial_row() -> None:
    """~5 min mistrial: keep as one row when >= min_bin_duration_s."""
    bins = equal_width_bins(291.8, BIN_WIDTH_10MIN_S, min_bin_duration_s=60.0)
    assert len(bins) == 1
    assert bins[0].t0_s == 0.0
    assert bins[0].t1_s == 291.8
    assert bins[0].duration_s == pytest.approx(291.8)


def test_five_minute_bins_on_twenty_minutes_are_four_rows() -> None:
    bins = equal_width_bins(1200.0, BIN_WIDTH_5MIN_S)
    assert [b.t0_s for b in bins] == [0.0, 300.0, 600.0, 900.0]
    assert [b.t1_s for b in bins] == [300.0, 600.0, 900.0, 1200.0]
    pair = endpoint_bins(bins)
    assert pair is not None
    assert (pair[0].bin_index, pair[1].bin_index) == (0, 3)


def test_partial_tail_above_min_bin_is_kept() -> None:
    bins = equal_width_bins(1190.0, BIN_WIDTH_10MIN_S, min_bin_duration_s=60.0)
    assert len(bins) == 2
    assert bins[0].t1_s == 600.0
    assert bins[1].t0_s == 600.0
    assert bins[1].t1_s == 1190.0
    assert bins[1].duration_s == pytest.approx(590.0)


def test_partial_tail_below_min_bin_is_dropped() -> None:
    bins = equal_width_bins(
        600.0 + 30.0,
        BIN_WIDTH_10MIN_S,
        min_bin_duration_s=DEFAULT_MIN_BIN_DURATION_S,
    )
    assert len(bins) == 1
    assert bins[0].t1_s == 600.0


def test_tiny_tail_slop_absorbed_into_previous() -> None:
    bins = equal_width_bins(1200.05, BIN_WIDTH_10MIN_S, min_bin_duration_s=60.0)
    assert bins[-1].t1_s == 1200.05


def test_nonpositive_width_raises() -> None:
    with pytest.raises(ValueError):
        equal_width_bins(1200.0, 0.0)


def test_default_min_clamped_for_fine_toy_bins() -> None:
    # feature tests use bin_width_s=5 with default min=60 → clamp to width.
    bins = equal_width_bins(5.0, 5.0, min_bin_duration_s=60.0)
    assert len(bins) == 1
    assert bins[0].duration_s == pytest.approx(5.0)
