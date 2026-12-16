"""Sturman 22-D skeleton feature table & kpMS bout-level aggregator for SA-TVM pose.

Implements the ETHZ-INS/DLCAnalyzer ``create_skeleton_v1`` + ``ZScore_normalize_skeleton_v1``
feature recipe mapped onto canonical SuperAnimal-TopViewMouse (SA-TVM) bodyparts
(:data:`maze.core.anatomy.STURMAN_SA_TVM_BODYPARTS`, 13 parts):

- ``S1..S10``: 10 anatomical segment lengths (px)
- ``A1..A6``: 6 unsigned inter-segment angles (radians)
- ``Ar1..Ar4``: 4 polygon areas (px^2)
- ``P1, P2``: optional in-arena 0/1 flags for ``nose`` and ``head_midpoint`` (not z-scored)

Supports both:
1. Frame-level 22-D feature matrices (per-video z-scored on ``S1..Ar4``) for downstream
   windowed classifiers or ethology analyses.
2. Bout-level 40-D matrices (interleaved ``mean_*`` and ``range_*`` over ``S1..Ar4``)
   aligned to keypoint-MoSeq (kpMS) syllable bouts from ``results*.h5``.

This module provides geometry and feature tables only; assay-specific rearing MLP
weights/training stay outside ``maze/``.
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Mapping

import h5py
import numpy as np
import pandas as pd

from maze.core.anatomy import STURMAN_SA_TVM_BODYPARTS, resolve_bodypart_selection
from maze.kpms.apply import _load_fit_use_bodyparts
from maze.kpms.frame_alignment import kpms_aligned_coordinates_and_indices
from maze.kpms.manifest_subset import resolve_cohort_db_path
from maze.kpms.preprocess import KpmsPreprocessConfig
from maze.pipeline.db.trial_key import TrialKey, resolve_trial_key_for_hdf5
from maze.pipeline.io.file_discovery import load_manifest_csv
from maze.pipeline.tracking_io import PoseTrackingData, read_pose_tracking

STURMAN_FEATURE_NAMES: tuple[str, ...] = (
    "S1",
    "S2",
    "S3",
    "S4",
    "S5",
    "S6",
    "S7",
    "S8",
    "S9",
    "S10",
    "A1",
    "A2",
    "A3",
    "A4",
    "A5",
    "A6",
    "Ar1",
    "Ar2",
    "Ar3",
    "Ar4",
    "P1",
    "P2",
)
STURMAN_CONTINUOUS_FEATURE_NAMES: tuple[str, ...] = STURMAN_FEATURE_NAMES[:20]
N_STURMAN_FEATURES: int = len(STURMAN_FEATURE_NAMES)
_ZSCORE_SLICE = slice(0, 20)


def _xy(parts: Mapping[str, np.ndarray], name: str) -> np.ndarray:
    arr = np.asarray(parts[name], dtype=np.float64)
    if arr.ndim != 2 or arr.shape[1] != 2:
        raise ValueError(f"{name}: expected (T, 2), got {arr.shape}")
    return arr


def segment_lengths(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Euclidean distance per frame between two ``(T, 2)`` tracks."""
    return np.linalg.norm(a - b, axis=1)


def angle_between_segments(
    p1: np.ndarray,
    p2: np.ndarray,
    p3: np.ndarray,
    p4: np.ndarray,
) -> np.ndarray:
    """Unsigned angle (radians) between vectors ``p1-p2`` and ``p3-p4``."""
    a = p1 - p2
    b = p3 - p4
    na = np.linalg.norm(a, axis=1)
    nb = np.linalg.norm(b, axis=1)
    denom = na * nb
    dot = np.sum(a * b, axis=1)
    finite_inputs = np.isfinite(na) & np.isfinite(nb)
    cos = np.full_like(dot, np.nan)
    zero_len = finite_inputs & (denom == 0)
    pos_len = finite_inputs & (denom > 0)
    cos[zero_len] = 0.0
    cos[pos_len] = dot[pos_len] / denom[pos_len]
    valid = np.isfinite(cos)
    out = np.full_like(cos, np.nan)
    out[valid] = np.arccos(np.clip(cos[valid], -1.0, 1.0))
    return out


def polygon_areas(points: list[np.ndarray]) -> np.ndarray:
    """Shoelace absolute area/2 per frame for cyclic ``(T, 2)`` vertex tracks."""
    n = len(points)
    if n < 3:
        raise ValueError("polygon needs >= 3 vertices")
    area = np.zeros(points[0].shape[0], dtype=np.float64)
    for i in range(n):
        x_i, y_i = points[i][:, 0], points[i][:, 1]
        x_j, y_j = points[(i + 1) % n][:, 0], points[(i + 1) % n][:, 1]
        area += x_i * y_j - y_i * x_j
    return np.abs(area) * 0.5


def compute_sturman_skeleton_features(
    parts_xy: Mapping[str, np.ndarray],
    *,
    in_arena_nose: np.ndarray | None = None,
    in_arena_head: np.ndarray | None = None,
) -> np.ndarray:
    """Build ``(T, 22)`` Sturman skeleton feature matrix from SA-TVM ``(T, 2)`` tracks.

    ``in_arena_nose`` / ``in_arena_head`` are optional 0/1 flags of length ``T``
    for ``P1`` / ``P2``. When omitted, ``P1`` and ``P2`` are zeros.
    """
    missing = [p for p in STURMAN_SA_TVM_BODYPARTS if p not in parts_xy]
    if missing:
        raise KeyError(f"missing SA-TVM parts for Sturman skeleton: {missing}")

    nose = _xy(parts_xy, "nose")
    head = _xy(parts_xy, "head_midpoint")
    neck = _xy(parts_xy, "neck")
    body = _xy(parts_xy, "mouse_center")
    bcl = _xy(parts_xy, "left_midside")
    bcr = _xy(parts_xy, "right_midside")
    hipl = _xy(parts_xy, "left_hip")
    hipr = _xy(parts_xy, "right_hip")
    earl = _xy(parts_xy, "left_ear")
    earr = _xy(parts_xy, "right_ear")
    tailbase = _xy(parts_xy, "tail_base")
    tailmid = _xy(parts_xy, "tail2")
    tailtip = _xy(parts_xy, "tail_end")

    t = nose.shape[0]
    for name in STURMAN_SA_TVM_BODYPARTS:
        arr = parts_xy[name]
        if arr.shape[0] != t:
            raise ValueError(f"length mismatch: {name} has {arr.shape[0]}, expected {t}")

    cols = [
        segment_lengths(nose, head),  # S1
        segment_lengths(head, neck),  # S2
        segment_lengths(neck, body),  # S3
        segment_lengths(body, bcr),  # S4
        segment_lengths(body, bcl),  # S5
        segment_lengths(body, tailbase),  # S6
        segment_lengths(tailbase, hipr),  # S7
        segment_lengths(tailbase, hipl),  # S8
        segment_lengths(tailbase, tailmid),  # S9
        segment_lengths(tailmid, tailtip),  # S10
        angle_between_segments(tailbase, tailmid, tailmid, tailtip),  # A1
        angle_between_segments(hipr, tailbase, tailbase, hipl),  # A2
        angle_between_segments(tailbase, body, body, neck),  # A3
        angle_between_segments(bcr, body, body, bcl),  # A4
        angle_between_segments(body, neck, neck, head),  # A5
        angle_between_segments(tailbase, body, neck, head),  # A6
        polygon_areas([tailbase, hipr, hipl]),  # Ar1
        polygon_areas([hipr, hipl, bcl, bcr]),  # Ar2
        polygon_areas([bcr, earr, earl, bcl]),  # Ar3
        polygon_areas([earr, nose, earl]),  # Ar4
    ]

    if in_arena_nose is None:
        p1 = np.zeros(t, dtype=np.float64)
    else:
        p1 = np.asarray(in_arena_nose, dtype=np.float64).reshape(-1)
        if p1.shape[0] != t:
            raise ValueError("in_arena_nose length mismatch")
    if in_arena_head is None:
        p2 = np.zeros(t, dtype=np.float64)
    else:
        p2 = np.asarray(in_arena_head, dtype=np.float64).reshape(-1)
        if p2.shape[0] != t:
            raise ValueError("in_arena_head length mismatch")

    cols.extend([p1, p2])
    return np.column_stack(cols)


def zscore_sturman_skeleton(features: np.ndarray) -> np.ndarray:
    """Per-trial z-score on ``S1..Ar4``; leave ``P1/P2`` unchanged."""
    f = np.asarray(features, dtype=np.float64)
    if f.ndim != 2 or f.shape[1] != N_STURMAN_FEATURES:
        raise ValueError(f"expected (T, {N_STURMAN_FEATURES}), got {f.shape}")
    out = f.copy()
    block = out[:, _ZSCORE_SLICE]
    with np.errstate(invalid="ignore"):
        mean = np.nanmean(block, axis=0)
        sd = np.nanstd(block, axis=0, ddof=0)
    mean = np.where(np.isfinite(mean), mean, 0.0)
    sd = np.where(np.isfinite(sd) & (sd > 0), sd, 1.0)
    out[:, _ZSCORE_SLICE] = (block - mean) / sd
    return out


def compute_sturman_features_from_pose(
    pose: PoseTrackingData,
    *,
    min_score: float | None = None,
    zscore: bool = True,
    in_arena_nose: np.ndarray | None = None,
    in_arena_head: np.ndarray | None = None,
) -> np.ndarray:
    """Compute ``(T, 22)`` Sturman skeleton features directly from H5 :class:`PoseTrackingData`."""
    name_to_idx = {str(n): i for i, n in enumerate(pose.node_names)}
    missing = [p for p in STURMAN_SA_TVM_BODYPARTS if p not in name_to_idx]
    if missing:
        raise KeyError(f"H5 tracking/pose missing SA-TVM parts: {missing}")

    parts_xy: dict[str, np.ndarray] = {}
    for part in STURMAN_SA_TVM_BODYPARTS:
        idx = name_to_idx[part]
        xy = np.column_stack([pose.x[:, idx], pose.y[:, idx]]).astype(np.float64, copy=True)
        if min_score is not None:
            low = np.asarray(pose.score[:, idx], dtype=np.float64) < float(min_score)
            xy[low] = np.nan
        parts_xy[part] = xy

    feat = compute_sturman_skeleton_features(
        parts_xy,
        in_arena_nose=in_arena_nose,
        in_arena_head=in_arena_head,
    )
    return zscore_sturman_skeleton(feat) if zscore else feat


def sturman_bout_feature_columns() -> list[str]:
    """Return 40 interleaved ``mean_*`` / ``range_*`` column names for ``S1..Ar4``."""
    cols: list[str] = []
    for name in STURMAN_CONTINUOUS_FEATURE_NAMES:
        cols.append(f"mean_{name}")
        cols.append(f"range_{name}")
    return cols


def summarize_sturman_bout_features(feat_t20: np.ndarray) -> np.ndarray:
    """Summarize ``(n_frames, 20)`` continuous Sturman frame features -> length-40 vector."""
    x = np.asarray(feat_t20, dtype=np.float64)
    if x.ndim != 2 or x.shape[1] != 20:
        raise ValueError(f"expected (n, 20), got {x.shape}")
    if x.shape[0] == 0:
        return np.full(40, np.nan, dtype=np.float64)
    valid = np.any(np.isfinite(x), axis=0)
    means = np.full(20, np.nan, dtype=np.float64)
    ranges = np.full(20, np.nan, dtype=np.float64)
    if np.any(valid):
        xv = x[:, valid]
        means[valid] = np.nanmean(xv, axis=0)
        ranges[valid] = np.nanmax(xv, axis=0) - np.nanmin(xv, axis=0)
    out = np.empty(40, dtype=np.float64)
    out[0::2] = means
    out[1::2] = ranges
    return out


def syllable_bouts_from_z(
    z: np.ndarray,
    *,
    min_bout_frames: int = 5,
) -> list[tuple[int, int, int, int, int]]:
    """Run-length encode syllable sequence ``z`` into ``(bout_idx, syl_id, t0, t1, n_frames)``."""
    arr = np.asarray(z, dtype=np.int64).ravel()
    if arr.size == 0:
        return []
    changes = np.flatnonzero(np.diff(arr) != 0) + 1
    starts = np.concatenate(([0], changes))
    ends = np.concatenate((changes - 1, [arr.size - 1]))
    bouts: list[tuple[int, int, int, int, int]] = []
    bout_idx = 0
    for s, e in zip(starts.tolist(), ends.tolist()):
        n = e - s + 1
        if n < int(min_bout_frames):
            continue
        bouts.append((bout_idx, int(arr[s]), int(s), int(e), int(n)))
        bout_idx += 1
    return bouts


def extract_sturman_bout_table(
    manifest_csv: Path,
    results_h5_path: Path,
    *,
    zscore_per_trial: bool = True,
    min_bout_frames: int = 5,
    min_score: float | None = None,
    use_bodyparts: tuple[str, ...] | None = None,
    conf_threshold: float = 0.2,
) -> pd.DataFrame:
    """Build a bout-level Sturman 40-D feature table aligned to kpMS ``results*.h5``.

    Aligns each recording's kpMS syllable vector ``z`` back to its H5
    ``tracking/pose`` frames via :func:`maze.kpms.frame_alignment.kpms_aligned_coordinates_and_indices`
    so it works regardless of whether kpMS was fit on ``sturman13`` or full ``sa_tvm27``.
    """
    manifests = load_manifest_csv(Path(manifest_csv))
    cohort_db = resolve_cohort_db_path(manifests)

    resolved_bps = use_bodyparts
    if resolved_bps is None:
        # Infer from sibling fit_summary.json next to results*.h5 when present.
        model_dir = Path(results_h5_path).resolve().parent
        resolved_bps = _load_fit_use_bodyparts(model_dir.parent, model_dir.name)

    pre_cfg = KpmsPreprocessConfig(
        pose_stream="pose",
        db_path=cohort_db,
        conf_threshold=conf_threshold,
        use_bodyparts=resolved_bps,
    )

    feat_cols = sturman_bout_feature_columns()
    rows: list[dict[str, object]] = []

    with h5py.File(results_h5_path, "r") as res_h5:
        for m in manifests:
            rec_key = m.kpms_results_dict_key
            if rec_key not in res_h5 or "syllable" not in res_h5[rec_key]:
                continue
            z = np.asarray(res_h5[rec_key]["syllable"][:], dtype=np.int64).ravel()
            if z.size == 0:
                continue

            aligned = kpms_aligned_coordinates_and_indices(
                m,
                pre_cfg,
                conf_threshold=conf_threshold,
            )
            if aligned is None:
                continue
            _rk, _coords, src_frame_idx = aligned
            if len(src_frame_idx) != len(z):
                continue

            db_path = Path(m.input_h5_path) if str(m.input_h5_path or "").strip() not in ("", ".", "./") else cohort_db
            if db_path is None or not db_path.is_file():
                continue

            with h5py.File(db_path, "r") as pose_h5:
                tkey = TrialKey(str(m.animal_id), str(m.h5_session), str(m.trial))
                resolved_key = resolve_trial_key_for_hdf5(pose_h5, tkey)
                gpath = resolved_key.path().lstrip("/")
                if gpath not in pose_h5:
                    continue
                pose = read_pose_tracking(pose_h5[gpath])
                if pose is None:
                    continue

            feat22 = compute_sturman_features_from_pose(
                pose,
                min_score=min_score,
                zscore=zscore_per_trial,
            )
            # Map H5 frame_index -> row position in feat22
            fi_to_pos = {int(f): i for i, f in enumerate(pose.frame_index.tolist())}
            aligned_pos = np.array([fi_to_pos.get(int(f), -1) for f in src_frame_idx], dtype=np.int64)
            feat_aligned = np.full((len(z), 20), np.nan, dtype=np.float64)
            ok_pos = aligned_pos >= 0
            feat_aligned[ok_pos] = feat22[aligned_pos[ok_pos], :20]

            for bout_idx, syl_id, t0, t1, n_frames in syllable_bouts_from_z(z, min_bout_frames=min_bout_frames):
                vec = summarize_sturman_bout_features(feat_aligned[t0 : t1 + 1])
                rec: dict[str, object] = {
                    "recording_key": rec_key,
                    "animal_id": m.animal_id,
                    "session": m.session,
                    "trial": m.trial,
                    "cohort": m.cohort or "",
                    "sex": m.sex or "",
                    "condition": m.condition or "",
                    "bout_index": bout_idx,
                    "syllable_id": syl_id,
                    "t0_kpms": t0,
                    "t1_kpms": t1,
                    "t0_frame": int(src_frame_idx[t0]),
                    "t1_frame": int(src_frame_idx[t1]),
                    "n_frames": n_frames,
                }
                for col, val in zip(feat_cols, vec):
                    rec[col] = float(val)
                rows.append(rec)

    return pd.DataFrame(rows)


def main() -> int:
    p = argparse.ArgumentParser(description="Export kpMS bout-level Sturman 40-D skeleton feature CSV.")
    p.add_argument("--manifest-csv", type=Path, required=True)
    p.add_argument("--results-h5", type=Path, required=True)
    p.add_argument("--out-csv", type=Path, required=True)
    p.add_argument("--min-bout-frames", type=int, default=5)
    p.add_argument("--min-score", type=float, default=None)
    p.add_argument("--no-zscore", action="store_true")
    p.add_argument("--use-bodyparts", type=str, default=None)
    p.add_argument("--conf-threshold", type=float, default=0.2)
    args = p.parse_args()

    df = extract_sturman_bout_table(
        args.manifest_csv.resolve(),
        args.results_h5.resolve(),
        zscore_per_trial=not args.no_zscore,
        min_bout_frames=args.min_bout_frames,
        min_score=args.min_score,
        use_bodyparts=resolve_bodypart_selection(args.use_bodyparts),
        conf_threshold=args.conf_threshold,
    )
    args.out_csv.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(args.out_csv, index=False)
    print(f"Wrote {len(df)} bouts ({df['recording_key'].nunique() if len(df) else 0} trials) -> {args.out_csv}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
