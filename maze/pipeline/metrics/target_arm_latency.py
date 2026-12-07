"""Mouse-matched RAM latency: first distal entry of the target/exit arm.

The escape hole sits in the distal half of the exit arm. Region scoring labels
the hole circle as ``hole`` (99) *before* arm polygons, so hole frames must
still count as distal-target presence for this latency.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Optional

import numpy as np

from .radial_arm_regions import ENTRY_DEBOUNCE_FRAMES, default_region_code_map


def hole_region_code() -> int:
    """Region code for the escape hole circle."""
    return int(default_region_code_map()["hole"])


def target_arm_distal_region_code(exit_arm_index: int) -> int:
    """Region code for the back/distal half of the escape arm (``arm{i}_back``)."""
    arm = int(exit_arm_index)
    if arm < 0 or arm > 7:
        raise ValueError(f"exit_arm_index must be 0..7, got {exit_arm_index}")
    return int(default_region_code_map()[f"arm{arm}_back"])


def target_arm_distal_region_codes(exit_arm_index: int) -> frozenset[int]:
    """Codes that count as distal target arm: arm-back **and** hole."""
    return frozenset(
        {
            target_arm_distal_region_code(exit_arm_index),
            hole_region_code(),
        }
    )


def first_debounced_region_frame(
    region_codes: np.ndarray,
    target_codes: int | Iterable[int],
    *,
    debounce_frames: int = ENTRY_DEBOUNCE_FRAMES,
    valid: Optional[np.ndarray] = None,
) -> Optional[int]:
    """
    Return the first frame index of a run of ``debounce_frames`` consecutive
    samples in ``target_codes`` (optionally restricted to ``valid`` frames).

    The returned index is the **start** of that run (mouse-style: first entry
    once the dwell gate is satisfied). Mixed codes within the set (e.g. arm-back
    then hole) keep the run alive.
    """
    if isinstance(target_codes, (int, np.integer)):
        wanted = {int(target_codes)}
    else:
        wanted = {int(c) for c in target_codes}
    if not wanted:
        raise ValueError("target_codes must be non-empty")

    codes = np.asarray(region_codes)
    n = int(codes.shape[0])
    if n == 0:
        return None
    deb = max(1, int(debounce_frames))
    if valid is None:
        ok = np.ones(n, dtype=bool)
    else:
        ok = np.asarray(valid, dtype=bool)
        if ok.shape[0] != n:
            raise ValueError("valid length must match region_codes")

    run = 0
    run_start = 0
    for i in range(n):
        if not bool(ok[i]):
            run = 0
            continue
        if int(codes[i]) in wanted:
            if run == 0:
                run_start = i
            run += 1
            if run >= deb:
                return int(run_start)
        else:
            run = 0
    return None


def latency_to_target_arm_distal_s(
    region_codes: np.ndarray,
    *,
    exit_arm_index: int,
    fps: float,
    debounce_frames: int = ENTRY_DEBOUNCE_FRAMES,
    valid: Optional[np.ndarray] = None,
    censor_duration_s: Optional[float] = None,
) -> float:
    """
    Seconds from band start to first debounced distal target-arm presence.

    Distal presence includes the exit-arm **back** polygon **and** the escape
    **hole** (hole is inside the distal arm; hole labels preempt arm-back).

    If the animal never satisfies the dwell gate, return ``censor_duration_s`` when
    provided, else ``n_frames / fps`` (full-band censor). Returns ``nan`` when
    ``fps`` is non-positive.
    """
    fps_f = float(fps)
    if not np.isfinite(fps_f) or fps_f <= 0.0:
        return float("nan")

    codes = np.asarray(region_codes)
    n = int(codes.shape[0])
    if censor_duration_s is None:
        censor = float(n) / fps_f
    else:
        censor = float(censor_duration_s)

    start = first_debounced_region_frame(
        codes,
        target_arm_distal_region_codes(int(exit_arm_index)),
        debounce_frames=debounce_frames,
        valid=valid,
    )
    if start is None:
        return censor
    return float(start) / fps_f


__all__ = [
    "hole_region_code",
    "target_arm_distal_region_code",
    "target_arm_distal_region_codes",
    "first_debounced_region_frame",
    "latency_to_target_arm_distal_s",
]
