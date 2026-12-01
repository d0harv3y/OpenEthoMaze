"""Equal-width time bins for an open-field session (one video).

The row grain of the frailty feature table is one bin, not a maze ``interval``
(``run`` / ``wait``). ``bin_width_s`` is the **maximum** bin duration (e.g. 600 s);
a final partial bin is kept when its length is at least ``min_bin_duration_s``.
"""

from __future__ import annotations

from dataclasses import dataclass

BIN_WIDTH_10MIN_S = 600.0
BIN_WIDTH_5MIN_S = 300.0
DEFAULT_TAIL_SLOP_S = 2.0
DEFAULT_MIN_BIN_DURATION_S = 60.0


@dataclass(frozen=True)
class TimeBin:
    """Half-open window ``[t0_s, t1_s)`` except the last bin, which ends at the video duration."""

    bin_index: int
    t0_s: float
    t1_s: float

    @property
    def duration_s(self) -> float:
        return self.t1_s - self.t0_s


def equal_width_bins(
    duration_s: float,
    bin_width_s: float,
    *,
    min_bin_duration_s: float = DEFAULT_MIN_BIN_DURATION_S,
    tail_slop_s: float = DEFAULT_TAIL_SLOP_S,
) -> list[TimeBin]:
    """Partition ``[0, duration_s]`` into bins of at most ``bin_width_s`` starting at 0.

    Full-width bins are always kept. A final remainder is:

    - **kept** as its own bin when ``remainder >= min_bin_duration_s``
    - **absorbed** into the previous bin when ``0 < remainder <= tail_slop_s``
      (tiny encoder overshoot, e.g. 1200.05 s)
    - **dropped** when ``tail_slop_s < remainder < min_bin_duration_s``
    """
    if bin_width_s <= 0:
        raise ValueError(f"bin_width_s must be positive, got {bin_width_s}")
    if min_bin_duration_s < 0:
        raise ValueError(f"min_bin_duration_s must be non-negative, got {min_bin_duration_s}")
    if tail_slop_s < 0:
        raise ValueError(f"tail_slop_s must be non-negative, got {tail_slop_s}")
    # Toy / fine bins: never require a partial longer than the max bin itself.
    min_bin_duration_s = min(float(min_bin_duration_s), float(bin_width_s))
    if duration_s <= 0:
        return []

    bins: list[TimeBin] = []
    index = 0
    t0 = 0.0
    while t0 < duration_s - 1e-12:
        remaining = duration_s - t0
        if remaining >= bin_width_s - 1e-9:
            t1 = t0 + bin_width_s
            # Absorb tiny overshoot into this full bin when it would be the end.
            if duration_s - t1 <= tail_slop_s:
                t1 = duration_s
            bins.append(TimeBin(bin_index=index, t0_s=t0, t1_s=t1))
            index += 1
            t0 = t1
            continue

        # Partial final segment.
        if remaining >= min_bin_duration_s - 1e-9:
            bins.append(TimeBin(bin_index=index, t0_s=t0, t1_s=duration_s))
        elif bins and remaining <= tail_slop_s + 1e-9:
            previous = bins[-1]
            bins[-1] = TimeBin(previous.bin_index, previous.t0_s, duration_s)
        # else: drop short remainder / short-only session
        break

    return bins


def endpoint_bins(bins: list[TimeBin]) -> tuple[TimeBin, TimeBin] | None:
    """First and last bin when at least two exist.

    At ``bin_width_s=600`` on a ~20 min video this is the first 10 min and the last
    10 min. At ``bin_width_s=300`` the middle bins stay in the table; this pair is
    only the two endpoints.
    """
    if len(bins) < 2:
        return None
    return bins[0], bins[-1]
