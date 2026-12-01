"""Post-class bout smooth (Sturman ``avgbool`` / ``SmoothLabel``) and simple counts."""

from __future__ import annotations

import numpy as np

DEFAULT_AVGBOOL_WINDOW = 10
# BehaviorFlow / DLCAnalyzer examples often use ±5 for SmoothLabels after classify.
DEFAULT_SMOOTH_LABEL_WINDOW = 5


def avgbool(mask: np.ndarray, window: int = DEFAULT_AVGBOOL_WINDOW) -> np.ndarray:
    """Majority over ±window frames (Sturman ``avgbool``)."""
    x = np.asarray(mask, dtype=np.float64).reshape(-1)
    w = int(window)
    out = np.zeros(x.shape[0], dtype=bool)
    for i in range(x.shape[0]):
        lo = max(0, i - w)
        hi = min(x.shape[0], i + w + 1)
        out[i] = np.nanmean(x[lo:hi]) > 0.5
    return out


def periodsum(mask: np.ndarray, window: int) -> np.ndarray:
    """Rolling sum over ±window frames (Sturman ``periodsum``)."""
    x = np.asarray(mask, dtype=np.float64).reshape(-1)
    w = int(window)
    n = x.shape[0]
    if n == 0:
        return np.zeros(0, dtype=np.float64)
    # inclusive window via cumsum; pad edges like the R loop
    c = np.concatenate([[0.0], np.cumsum(x)])
    out = np.empty(n, dtype=np.float64)
    for i in range(n):
        lo = max(0, i - w)
        hi = min(n, i + w + 1)
        out[i] = c[hi] - c[lo]
    return out


def smooth_labels(
    labels: np.ndarray,
    window: int = DEFAULT_SMOOTH_LABEL_WINDOW,
) -> np.ndarray:
    """Multi-class mode over ±window (Sturman ``SmoothLabel``).

    For each frame, count votes for every distinct label in ``labels[i±window]``
    and take the label with the max count (ties → first unique in appearance order,
    matching R ``which.max`` on columns built in ``unique`` order).
    """
    y = np.asarray(labels, dtype=object).reshape(-1)
    w = int(window)
    n = y.shape[0]
    if n == 0 or w <= 0:
        return y.copy()
    # Preserve first-seen order like R unique()
    types: list[object] = []
    seen: set[object] = set()
    for v in y:
        if v not in seen:
            seen.add(v)
            types.append(v)
    if len(types) == 1:
        return y.copy()
    mat = np.column_stack([periodsum(y == t, w) for t in types])
    idx = np.argmax(mat, axis=1)
    out = np.empty(n, dtype=object)
    for i, t in enumerate(types):
        out[idx == i] = t
    return out


def bout_count(mask: np.ndarray) -> int:
    """Count 0→1 onsets on a boolean stream."""
    m = np.asarray(mask, dtype=bool).reshape(-1)
    if m.size == 0:
        return 0
    prev = np.concatenate([[False], m[:-1]])
    return int(np.sum(m & ~prev))


def bout_time_s(mask: np.ndarray, fps: float) -> float:
    return float(np.sum(np.asarray(mask, dtype=bool))) / float(fps)
