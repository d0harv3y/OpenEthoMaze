"""kpMS syllable bouts → Sturman S/A/Ar mean+range matrix (HDBSCAN input).

Frame features are the 20 continuous Sturman skeleton columns (S1–S10, A1–A6,
Ar1–Ar4). P1/P2 arena flags are omitted from the bout matrix. Prefer
**per-video z-scored** frames (Sturman) before aggregating; each bout becomes
``mean_*`` and ``range_*`` (= max−min) over frames ``[t0, t1]``.
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Iterable, Sequence

import numpy as np
import pandas as pd

from of_rear_classifier.skeleton import FEATURE_NAMES, N_FEATURES

# Continuous Sturman columns (leave P1/P2 out of bout mean/range).
CONTINUOUS_NAMES: tuple[str, ...] = FEATURE_NAMES[:20]
CONTINUOUS_IDX = np.arange(20, dtype=int)
assert CONTINUOUS_NAMES[-1] == "Ar4"
assert N_FEATURES == 22

REAR_LABELS = frozenset({"Supported", "Unsupported"})


def bout_feature_column_names() -> list[str]:
    cols: list[str] = []
    for name in CONTINUOUS_NAMES:
        cols.append(f"mean_{name}")
        cols.append(f"range_{name}")
    return cols


def summarize_bout_features(feat_t20: np.ndarray) -> np.ndarray:
    """``feat_t20`` is ``(n_frames, 20)`` → length-40 vector (mean, range interleaved)."""
    x = np.asarray(feat_t20, dtype=np.float64)
    if x.ndim != 2 or x.shape[1] != 20:
        raise ValueError(f"expected (n, 20), got {x.shape}")
    if x.shape[0] == 0:
        return np.full(40, np.nan, dtype=np.float64)
    means = np.nanmean(x, axis=0)
    hi = np.nanmax(x, axis=0)
    lo = np.nanmin(x, axis=0)
    ranges = hi - lo
    out = np.empty(40, dtype=np.float64)
    out[0::2] = means
    out[1::2] = ranges
    return out


def majority_label(
    y_frames: np.ndarray,
    covered: np.ndarray,
    *,
    t0: int,
    t1: int,
    prefer_rear: bool = True,
) -> tuple[str, float, int]:
    """Majority human label on covered frames in ``[t0, t1]``.

    Returns ``(label, frac_covered, n_covered)``. Empty → ``("", 0.0, 0)``.
    If ``prefer_rear`` and any covered rear frame exists, majority among rear
    frames wins when rear mass ≥ 25% of covered (avoids None drowning short rears).
    """
    t0 = max(0, int(t0))
    t1 = min(len(y_frames) - 1, int(t1))
    if t1 < t0 or len(covered) != len(y_frames):
        return "", 0.0, 0
    cov = covered[t0 : t1 + 1]
    labs = y_frames[t0 : t1 + 1]
    n_cov = int(cov.sum())
    n_span = int(t1 - t0 + 1)
    frac = float(n_cov / n_span) if n_span else 0.0
    if n_cov == 0:
        return "", frac, 0
    covered_labs = [str(x) for x in labs[cov]]
    counts = Counter(covered_labs)
    if prefer_rear:
        rear_n = sum(counts[k] for k in REAR_LABELS if k in counts)
        if rear_n >= max(1, int(0.25 * n_cov)):
            rear_counts = Counter({k: counts[k] for k in REAR_LABELS if k in counts})
            return rear_counts.most_common(1)[0][0], frac, n_cov
    return counts.most_common(1)[0][0], frac, n_cov


def bout_rows_for_video(
    *,
    video_id: str,
    feat_tx22: np.ndarray,
    bouts: pd.DataFrame,
    y_frames: np.ndarray | None = None,
    covered: np.ndarray | None = None,
    min_bout_frames: int = 5,
) -> pd.DataFrame:
    """One row per kept kpMS bout with Sturman mean/range features + optional label."""
    feat = np.asarray(feat_tx22, dtype=np.float64)
    if feat.ndim != 2 or feat.shape[1] != N_FEATURES:
        raise ValueError(f"{video_id}: expected (T, 22), got {feat.shape}")
    t_max = feat.shape[0]
    feat20 = feat[:, CONTINUOUS_IDX]
    feat_cols = bout_feature_column_names()
    rows: list[dict] = []
    for _, b in bouts.iterrows():
        t0 = int(b["t0_frame"])
        t1 = int(b["t1_frame"])
        if t1 < t0:
            continue
        t0c = max(0, t0)
        t1c = min(t_max - 1, t1)
        n = int(t1c - t0c + 1)
        if n < int(min_bout_frames):
            continue
        vec = summarize_bout_features(feat20[t0c : t1c + 1])
        row = {
            "video_id": video_id,
            "bout_index": int(b["bout_index"]),
            "syllable_id": int(b["syllable_id"]),
            "t0_frame": t0c,
            "t1_frame": t1c,
            "n_frames": n,
        }
        for name, val in zip(feat_cols, vec, strict=True):
            row[name] = float(val)
        if y_frames is not None and covered is not None:
            lab, frac, n_cov = majority_label(y_frames, covered, t0=t0c, t1=t1c)
            row["label_maj"] = lab
            row["frac_covered"] = frac
            row["n_covered"] = n_cov
            row["is_rear"] = int(lab in REAR_LABELS)
        else:
            row["label_maj"] = ""
            row["frac_covered"] = float("nan")
            row["n_covered"] = 0
            row["is_rear"] = 0
        rows.append(row)
    return pd.DataFrame(rows)


def standardize_bout_matrix(X: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Column z-score (nan-safe); returns ``(Z, mean, std)``."""
    X = np.asarray(X, dtype=np.float64)
    mean = np.nanmean(X, axis=0)
    std = np.nanstd(X, axis=0, ddof=0)
    std = np.where(std > 1e-12, std, 1.0)
    Z = (X - mean) / std
    Z = np.where(np.isfinite(Z), Z, 0.0)
    return Z, mean, std


def run_hdbscan(
    Z: np.ndarray,
    *,
    min_cluster_size: int = 25,
    min_samples: int | None = 5,
    cluster_selection_method: str = "eom",
) -> tuple[np.ndarray, object]:
    try:
        import hdbscan
    except ImportError as e:
        raise ImportError(
            "hdbscan required. Run: uv sync --extra kpms  (or uv run --with hdbscan …)"
        ) from e
    clusterer = hdbscan.HDBSCAN(
        min_cluster_size=int(min_cluster_size),
        min_samples=None if min_samples is None else int(min_samples),
        cluster_selection_method=cluster_selection_method,
    )
    labels = clusterer.fit_predict(Z)
    return labels.astype(int), clusterer


def cluster_rear_enrichment(df: pd.DataFrame) -> pd.DataFrame:
    """Per-cluster counts and rear precision/recall support (needs ``cluster``, ``is_rear``)."""
    if df.empty or "cluster" not in df.columns:
        return pd.DataFrame()
    rows = []
    n_rear_all = int(df["is_rear"].sum()) if "is_rear" in df.columns else 0
    for cid, g in df.groupby("cluster", sort=True):
        n = len(g)
        n_rear = int(g["is_rear"].sum()) if "is_rear" in g.columns else 0
        n_lab = int((g["label_maj"].astype(str).str.len() > 0).sum()) if "label_maj" in g.columns else 0
        rows.append(
            {
                "cluster": int(cid),
                "n_bouts": n,
                "n_labeled": n_lab,
                "n_rear": n_rear,
                "frac_rear": (n_rear / n) if n else float("nan"),
                "frac_of_all_rear": (n_rear / n_rear_all) if n_rear_all else float("nan"),
                "noise": int(cid) < 0,
            }
        )
    return pd.DataFrame(rows).sort_values(["noise", "frac_rear", "n_bouts"], ascending=[True, False, False])


def discover_video_ids_with_bouts(kpms_root: Path, video_ids: Sequence[str] | None = None) -> list[str]:
    root = Path(kpms_root)
    if video_ids is None:
        vids = sorted(p.name for p in root.iterdir() if p.is_dir() and (p / "model" / "syllable_bouts.csv").is_file())
        return vids
    out = []
    for v in video_ids:
        if (root / v / "model" / "syllable_bouts.csv").is_file():
            out.append(v)
    return out
