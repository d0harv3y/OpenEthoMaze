from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np

from ..core.anatomy import BLOB_NODE_NAMES, STANDARD_NODE_NAMES
from ..pipeline.db.trial_key import TrialKey
from ..pipeline.io.file_discovery import TrialManifest
from ..pipeline.io.sleap_loader import TraceData, apply_jump_filter, load_sleap_file
from ..pipeline.tracking.trace_processing import (
    TraceProcessingParams,
    filter_frames_no_animal,
    process_trace_data,
)
from .h5_pose import (
    AnatomicalPoseLoad,
    BlobPoseLoad,
    load_anatomical_from_h5,
    load_blob_from_h5,
    resolve_canonical_trial_h5,
)
from .heading_idxs import PoseStream

# Apply-stage defaults; used when finalizing coordinates after anatomical preprocess.
_KPMS_CONF_THRESHOLD = 0.2
_KPMS_MIN_POINTS_PER_FRAME = 3


def _fill_remaining_nan_keypoints(
    coordinates: np.ndarray,
    confidences: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    """Replace any all-NaN keypoint entries left after time interpolation.

    If a keypoint is NaN for every frame in a recording, linear interpolation
    leaves it NaN, which causes ``sklearn.PCA`` inside ``kpms.init_model`` to
    see 0 finite frames. Fill remaining non-finite entries with the per-frame
    finite centroid (else 0.0) and zero their confidence so kpMS treats them as
    unobserved missing data.
    """
    bad = ~np.isfinite(coordinates).all(axis=2)  # (T, K)
    if not np.any(bad):
        return coordinates, confidences
    coords_out = coordinates.copy()
    conf_out = confidences.copy()
    good = ~bad
    n_good = good.sum(axis=1)  # (T,)
    sum_xy = np.where(good[:, :, None], coords_out, 0.0).sum(axis=1)  # (T, 2)
    centroid = np.divide(
        sum_xy,
        n_good[:, None],
        out=np.zeros((coords_out.shape[0], 2), dtype=coords_out.dtype),
        where=n_good[:, None] > 0,
    )
    t_idx, k_idx = np.where(bad)
    coords_out[t_idx, k_idx] = centroid[t_idx]
    conf_out[t_idx, k_idx] = 0.0
    return coords_out, conf_out


def finalize_kpms_recording_tensors(
    coordinates: np.ndarray,
    confidences: np.ndarray,
    cfg: KpmsPreprocessConfig,
    *,
    conf_threshold: float = _KPMS_CONF_THRESHOLD,
    min_points_per_frame: int = _KPMS_MIN_POINTS_PER_FRAME,
) -> tuple[np.ndarray, np.ndarray] | None:
    """
    Interpolate short NaN gaps per keypoint, then keep frames with enough confident nodes.

    Matches apply thresholds (``conf_threshold``, ``min_points_per_frame``,
    ``min_fragment_frames``). Called from :func:`build_kpms_inputs` so fit/apply
    see the same row count; anatomical rows are no longer dropped for single-node gaps
    before interpolation runs.
    """
    if coordinates.shape[0] != confidences.shape[0]:
        raise ValueError("coordinates and confidences time lengths must match")
    from .apply import filter_low_confidence_fragments, interpolate_nans_in_coordinates

    key = "__kpms_recording__"
    coords_map: dict[str, np.ndarray] = {key: coordinates}
    conf_map: dict[str, np.ndarray] = {key: confidences}
    interpolate_nans_in_coordinates(coords_map)
    filter_low_confidence_fragments(
        coords_map,
        conf_map,
        conf_thresh=conf_threshold,
        min_points=min_points_per_frame,
        min_fragment=cfg.min_fragment_frames,
    )
    if key not in coords_map:
        return None
    return _fill_remaining_nan_keypoints(coords_map[key], conf_map[key])


def finalize_kpms_recording_with_frame_indices(
    coordinates: np.ndarray,
    confidences: np.ndarray,
    source_frame_indices: np.ndarray,
    cfg: KpmsPreprocessConfig,
    *,
    conf_threshold: float = _KPMS_CONF_THRESHOLD,
    min_points_per_frame: int = _KPMS_MIN_POINTS_PER_FRAME,
) -> tuple[np.ndarray, np.ndarray, np.ndarray] | None:
    """Like :func:`finalize_kpms_recording_tensors` but also subset ``source_frame_indices``."""
    if not (coordinates.shape[0] == confidences.shape[0] == source_frame_indices.shape[0]):
        raise ValueError("coordinates, confidences, and source_frame_indices lengths must match")
    from .apply import interpolate_nans_in_coordinates

    key = "__kpms_recording__"
    coords_map: dict[str, np.ndarray] = {key: coordinates}
    conf_map: dict[str, np.ndarray] = {key: confidences}
    interpolate_nans_in_coordinates(coords_map)
    conf = conf_map[key]
    valid = (conf >= conf_threshold).sum(axis=1) >= min_points_per_frame
    if int(valid.sum()) < cfg.min_fragment_frames:
        return None
    fi = np.asarray(source_frame_indices, dtype=np.uint32)[valid]
    xy_out, conf_out = _fill_remaining_nan_keypoints(coords_map[key][valid], conf[valid])
    return xy_out, conf_out, fi


def _manifest_input_h5_path(manifest: TrialManifest) -> Path | None:
    """Return a declared cohort/trial H5 path, or None when unset.

    ``TrialManifest.input_h5_path`` uses ``Path("")`` as the empty sentinel; on
    Windows/POSIX that becomes ``Path(".")``, which must not count as a declared
    H5 (otherwise SLEAP-only manifests are skipped as ``missing_h5_pose``).
    """
    raw = str(getattr(manifest, "input_h5_path", "") or "").strip()
    if not raw or raw in {".", "./"}:
        return None
    return Path(raw)


def _sleap_sidecar_path(manifest: TrialManifest) -> Path | None:
    """Local SLEAP sidecar when the path exists; never probe missing cross-platform paths."""
    if manifest.sleap_path is None:
        return None
    sleap = Path(manifest.sleap_path)
    if not sleap.is_file():
        return None
    return sleap


@dataclass(frozen=True)
class KpmsPreprocessConfig:
    """Preprocessing settings before kpMS formatting."""

    min_fragment_frames: int = 4
    jump_filter_cm: float = 15.0
    jump_filter_lookahead_frames: int = 3
    px_per_cm: float = 2.42
    #: If True, keep every video frame in coordinates (NaN where invalid) so time axes
    #: match full-length kpMS ``results.h5`` / native fits. Default False matches ORM fit/apply.
    retain_all_frames: bool = False
    #: Results / cohort HDF5 passed to apply or fit; used when ``input_h5_path`` is empty.
    db_path: Path | None = None
    #: Pose product only (``pose``; legacy ``anatomical`` accepted).
    pose_stream: PoseStream = "pose"
    #: Minimum keypoint confidence for frame retention (must match fit/apply).
    conf_threshold: float = _KPMS_CONF_THRESHOLD
    #: Optional ordered subset of bodypart names to keep (default: all H5 nodes).
    use_bodyparts: tuple[str, ...] | None = None


def _effective_db_path(cfg: KpmsPreprocessConfig) -> Path:
    return Path(cfg.db_path) if cfg.db_path is not None else Path("")


_FusedStreamTensors = tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]


def build_kpms_inputs(
    manifests: list[TrialManifest],
    cfg: KpmsPreprocessConfig,
) -> tuple[dict[str, np.ndarray], dict[str, np.ndarray], list[str], list[str]]:
    """
    Convert trial manifests into kpMS-ready coordinates/confidences.

    Pose-only: read ``tracking/pose`` (else legacy ``tracking/anatomical``) from
    canonical trial H5, then ``sleap_path`` sidecar, else skip ``missing_pose``.
    Bodypart order comes from H5 ``node_names`` (e.g. SA-TVM 27), falling back to
    ``STANDARD_NODE_NAMES`` for legacy SLEAP sidecars.

    Returns:
      (coordinates, confidences, bodyparts, skipped_trial_keys)
    """
    from .heading_idxs import normalize_pose_stream

    normalize_pose_stream(cfg.pose_stream)

    coordinates: dict[str, np.ndarray] = {}
    confidences: dict[str, np.ndarray] = {}
    skipped: list[str] = []
    db_path = _effective_db_path(cfg)
    bodyparts: list[str] | None = None

    for m in manifests:
        trial_key = m.kpms_results_dict_key
        loaded = _load_anatomical_for_manifest(m, db_path, cfg)
        if isinstance(loaded, str):
            skipped.append(f"{trial_key}:{loaded}")
            continue

        arr_xy, arr_conf, keep, names = loaded
        if cfg.use_bodyparts:
            name_to_idx = {str(n): i for i, n in enumerate(names)}
            missing_bps = [b for b in cfg.use_bodyparts if b not in name_to_idx]
            if missing_bps:
                skipped.append(f"{trial_key}:missing_bodyparts({','.join(missing_bps[:3])})")
                continue
            sel = [name_to_idx[b] for b in cfg.use_bodyparts]
            arr_xy = arr_xy[:, sel, :]
            arr_conf = arr_conf[:, sel]
            names = tuple(cfg.use_bodyparts)
        if bodyparts is None:
            bodyparts = list(names)
        elif list(names) != bodyparts:
            skipped.append(f"{trial_key}:bodypart_mismatch")
            continue

        if int(keep.sum()) < cfg.min_fragment_frames:
            skipped.append(f"{trial_key}:too_short_after_filter")
            continue

        if cfg.retain_all_frames:
            xy, cf = arr_xy, arr_conf
        else:
            xy, cf = arr_xy[keep], arr_conf[keep]

        finalized = finalize_kpms_recording_tensors(xy, cf, cfg, conf_threshold=cfg.conf_threshold)
        if finalized is None:
            skipped.append(f"{trial_key}:too_short_after_filter")
            continue
        coordinates[trial_key], confidences[trial_key] = finalized

    if bodyparts is None:
        bodyparts = list(STANDARD_NODE_NAMES)

    return coordinates, confidences, bodyparts, skipped


def _load_pose_for_manifest(
    manifest: TrialManifest,
    db_path: Path,
    cfg: KpmsPreprocessConfig,
) -> tuple[np.ndarray, np.ndarray, np.ndarray] | str:
    """Return ``(xy, conf, keep)`` or a skip reason string (pose-only)."""
    loaded = _load_anatomical_for_manifest(manifest, db_path, cfg)
    if isinstance(loaded, str):
        return loaded
    xy, conf, keep, _names = loaded
    return xy, conf, keep


def _load_fused_for_manifest(
    manifest: TrialManifest,
    db_path: Path,
    cfg: KpmsPreprocessConfig,
) -> tuple[np.ndarray, np.ndarray, np.ndarray] | str:
    anat = _try_load_anatomical_tensors(manifest, db_path, cfg)
    blob = _try_load_blob_tensors(manifest, db_path, cfg)
    if anat is None and blob is None:
        return "missing_pose"
    return _fuse_anatomical_blob_tensors(anat, blob)


def _try_load_anatomical_tensors(
    manifest: TrialManifest,
    db_path: Path,
    cfg: KpmsPreprocessConfig,
) -> _FusedStreamTensors | None:
    """Return ``(frame_index, xy, conf, row_keep)`` for stream A, or ``None``."""
    canonical = resolve_canonical_trial_h5(manifest, db_path, pose_stream="anatomical")
    if canonical is not None:
        key = TrialKey(
            animal_id=str(manifest.animal_id),
            session=str(manifest.h5_session),
            trial=str(manifest.trial),
        )
        pose = load_anatomical_from_h5(canonical, key)
        if pose is not None:
            arr_xy, arr_conf, keep, names = _preprocess_h5_pose(pose, cfg)
            if cfg.use_bodyparts:
                name_to_idx = {str(n): i for i, n in enumerate(names)}
                if any(b not in name_to_idx for b in cfg.use_bodyparts):
                    return None
                sel = [name_to_idx[b] for b in cfg.use_bodyparts]
                arr_xy = arr_xy[:, sel, :]
                arr_conf = arr_conf[:, sel]
            return (
                np.asarray(pose.frame_index, dtype=np.uint32),
                arr_xy,
                arr_conf,
                keep,
            )

    sleap = _sleap_sidecar_path(manifest)
    if sleap is None:
        return None

    trace = load_sleap_file(sleap)
    if trace is None:
        return None

    arr_xy, arr_conf, keep = _preprocess_sleap_trace(trace, cfg)
    frame_index = np.arange(arr_xy.shape[0], dtype=np.uint32)
    return frame_index, arr_xy, arr_conf, keep


def _try_load_blob_tensors(
    manifest: TrialManifest,
    db_path: Path,
    cfg: KpmsPreprocessConfig,
) -> _FusedStreamTensors | None:
    """Return ``(frame_index, xy, conf, row_keep)`` for stream B, or ``None``."""
    canonical = resolve_canonical_trial_h5(manifest, db_path, pose_stream="blob")
    if canonical is None:
        return None

    key = TrialKey(
        animal_id=str(manifest.animal_id),
        session=str(manifest.h5_session),
        trial=str(manifest.trial),
    )
    pose = load_blob_from_h5(canonical, key)
    if pose is None:
        return None

    arr_xy, arr_conf, keep = _preprocess_h5_blob(pose, cfg)
    return (
        np.asarray(pose.frame_index, dtype=np.uint32),
        arr_xy,
        arr_conf,
        keep,
    )


def _fuse_anatomical_blob_tensors(
    anat: _FusedStreamTensors | None,
    blob: _FusedStreamTensors | None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """
    Align streams on sorted union of ``frame_index``; concatenate A∥B (K=16).

    Missing stream rows at a shared frame index leave that half as NaN / conf 0.
    """
    k_anat = len(STANDARD_NODE_NAMES)
    k_blob = len(BLOB_NODE_NAMES)
    k_total = k_anat + k_blob

    frame_parts: list[np.ndarray] = []
    if anat is not None:
        frame_parts.append(np.asarray(anat[0], dtype=np.uint32).reshape(-1))
    if blob is not None:
        frame_parts.append(np.asarray(blob[0], dtype=np.uint32).reshape(-1))
    union_fi = np.unique(np.concatenate(frame_parts))
    union_fi.sort()
    t = int(union_fi.shape[0])

    fused_xy = np.full((t, k_total, 2), np.nan, dtype=np.float32)
    fused_conf = np.zeros((t, k_total), dtype=np.float32)
    fused_keep = np.zeros(t, dtype=bool)

    if anat is not None:
        a_fi, a_xy, a_conf, a_keep = anat
        src_map = {int(f): i for i, f in enumerate(np.asarray(a_fi, dtype=np.uint32).reshape(-1))}
        for out_i, fi in enumerate(union_fi):
            src_i = src_map.get(int(fi))
            if src_i is None:
                continue
            fused_xy[out_i, :k_anat] = a_xy[src_i]
            fused_conf[out_i, :k_anat] = a_conf[src_i]
            if a_keep[src_i]:
                fused_keep[out_i] = True

    if blob is not None:
        b_fi, b_xy, b_conf, b_keep = blob
        src_map = {int(f): i for i, f in enumerate(np.asarray(b_fi, dtype=np.uint32).reshape(-1))}
        for out_i, fi in enumerate(union_fi):
            src_i = src_map.get(int(fi))
            if src_i is None:
                continue
            fused_xy[out_i, k_anat:] = b_xy[src_i]
            fused_conf[out_i, k_anat:] = b_conf[src_i]
            if b_keep[src_i]:
                fused_keep[out_i] = True

    return fused_xy, fused_conf, fused_keep


def _load_blob_for_manifest(
    manifest: TrialManifest,
    db_path: Path,
    cfg: KpmsPreprocessConfig,
) -> tuple[np.ndarray, np.ndarray, np.ndarray] | str:
    canonical = resolve_canonical_trial_h5(manifest, db_path, pose_stream="blob")
    if canonical is None:
        return "missing_pose"

    key = TrialKey(
        animal_id=str(manifest.animal_id),
        session=str(manifest.h5_session),
        trial=str(manifest.trial),
    )
    pose = load_blob_from_h5(canonical, key)
    if pose is None:
        return "missing_pose"
    return _preprocess_h5_blob(pose, cfg)


def _load_anatomical_for_manifest(
    manifest: TrialManifest,
    db_path: Path,
    cfg: KpmsPreprocessConfig,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, tuple[str, ...]] | str:
    canonical = resolve_canonical_trial_h5(manifest, db_path, pose_stream="pose")
    if canonical is not None:
        key = TrialKey(
            animal_id=str(manifest.animal_id),
            session=str(manifest.h5_session),
            trial=str(manifest.trial),
        )
        pose = load_anatomical_from_h5(canonical, key)
        if pose is not None:
            return _preprocess_h5_pose(pose, cfg)
        if _manifest_input_h5_path(manifest) is not None:
            return "missing_h5_pose"

    if _manifest_input_h5_path(manifest) is not None:
        return "missing_h5_pose"

    sleap = _sleap_sidecar_path(manifest)
    if sleap is None:
        return "missing_pose"

    trace = load_sleap_file(sleap)
    if trace is None:
        return "failed_load"

    return _preprocess_sleap_trace(trace, cfg)


def _preprocess_sleap_trace(
    trace: TraceData,
    cfg: KpmsPreprocessConfig,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, tuple[str, ...]]:
    trace = apply_jump_filter(
        trace,
        max_jump_cm=cfg.jump_filter_cm,
        px_per_cm=cfg.px_per_cm,
        lookahead_frames=cfg.jump_filter_lookahead_frames,
    )
    node_names = tuple(trace.node_names) if trace.node_names else STANDARD_NODE_NAMES
    processed = process_trace_data(
        trace.traces,
        list(node_names),
        TraceProcessingParams(),
    )
    arr_xy, arr_conf = _stack_pose_nodes(processed, trace.n_frames, node_names)
    valid_frames = filter_frames_no_animal(trace.traces, trace.n_frames)
    keep = valid_frames
    return arr_xy, arr_conf, keep, node_names


def _preprocess_h5_pose(
    pose: AnatomicalPoseLoad,
    cfg: KpmsPreprocessConfig,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, tuple[str, ...]]:
    traces, node_names, n_frames = _anatomical_pose_to_traces(pose)
    names = tuple(node_names)
    if pose.pose_source != "sleap_live":
        trace = TraceData(traces=traces, node_names=node_names, n_frames=n_frames)
        trace = apply_jump_filter(
            trace,
            max_jump_cm=cfg.jump_filter_cm,
            px_per_cm=cfg.px_per_cm,
            lookahead_frames=cfg.jump_filter_lookahead_frames,
        )
        traces = trace.traces
        node_names = trace.node_names
        names = tuple(node_names)
        n_frames = trace.n_frames

    processed = process_trace_data(traces, list(names), TraceProcessingParams())
    arr_xy, arr_conf = _stack_pose_nodes(processed, n_frames, names)
    valid_frames = filter_frames_no_animal(traces, n_frames)
    keep = valid_frames
    return arr_xy, arr_conf, keep, names


def _preprocess_h5_blob(
    pose: BlobPoseLoad,
    cfg: KpmsPreprocessConfig,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    del cfg  # blob stream skips jump filter and trace processing
    n_frames = int(pose.coordinates.shape[0])
    k = len(BLOB_NODE_NAMES)
    arr_xy = _stack_blob_nodes(pose.coordinates, pose.node_names, n_frames)
    frame_score = np.asarray(pose.confidences, dtype=np.float32).reshape(-1)
    arr_conf = np.broadcast_to(frame_score[:, None], (n_frames, k)).copy()
    valid = np.asarray(pose.valid, dtype=np.uint8).reshape(-1)
    invalid_frame = valid == 0
    arr_xy[invalid_frame] = np.nan
    arr_conf[invalid_frame] = 0.0
    invalid_xy = ~np.isfinite(arr_xy).all(axis=(1, 2))
    arr_conf[invalid_xy] = 0.0
    keep = (valid > 0) & np.isfinite(arr_xy).all(axis=(1, 2))
    return arr_xy, arr_conf, keep


def _anatomical_pose_to_traces(
    pose: AnatomicalPoseLoad,
) -> tuple[dict[str, dict[str, np.ndarray]], list[str], int]:
    n_frames = int(pose.frame_index.shape[0])
    traces: dict[str, dict[str, np.ndarray]] = {}
    for j, name in enumerate(pose.node_names):
        visible = np.isfinite(pose.coordinates[:, j, :]).all(axis=1)
        if pose.valid is not None:
            visible = visible & (pose.valid[:, j] > 0)
        traces[str(name)] = {
            "x": np.asarray(pose.coordinates[:, j, 0], dtype=np.float32),
            "y": np.asarray(pose.coordinates[:, j, 1], dtype=np.float32),
            "score": np.asarray(pose.confidences[:, j], dtype=np.float32),
            "visible": visible.astype(bool),
        }
    return traces, [str(n) for n in pose.node_names], n_frames


def _stack_pose_nodes(
    processed_traces: dict[str, dict[str, np.ndarray]],
    n_frames: int,
    bodyparts: tuple[str, ...] | list[str],
) -> tuple[np.ndarray, np.ndarray]:
    """Stack pipeline traces into kpMS tensor shapes for the pose product."""
    names = tuple(bodyparts) if bodyparts else STANDARD_NODE_NAMES
    k = len(names)
    xy = np.full((n_frames, k, 2), np.nan, dtype=np.float32)
    conf = np.zeros((n_frames, k), dtype=np.float32)

    for i, node_name in enumerate(names):
        node = processed_traces.get(node_name)
        if node is None:
            continue
        x = np.asarray(node.get("x"), dtype=np.float32)
        y = np.asarray(node.get("y"), dtype=np.float32)
        score = np.asarray(node.get("score"), dtype=np.float32)
        if x.shape[0] != n_frames or y.shape[0] != n_frames or score.shape[0] != n_frames:
            continue
        xy[:, i, 0] = x
        xy[:, i, 1] = y
        conf[:, i] = score
    return xy, conf


def _stack_anatomical_nodes(
    processed_traces: dict[str, dict[str, np.ndarray]],
    n_frames: int,
) -> tuple[np.ndarray, np.ndarray]:
    """Legacy helper: stack ``STANDARD_NODE_NAMES`` only."""
    return _stack_pose_nodes(processed_traces, n_frames, STANDARD_NODE_NAMES)


def _stack_blob_nodes(
    coordinates: np.ndarray,
    node_names: tuple[str, ...] | list[str],
    n_frames: int,
) -> np.ndarray:
    """Align blob H5 coordinates to canonical ``BLOB_NODE_NAMES`` order."""
    k = len(BLOB_NODE_NAMES)
    xy = np.full((n_frames, k, 2), np.nan, dtype=np.float32)
    name_to_src = {str(name): i for i, name in enumerate(node_names)}
    for i, node_name in enumerate(BLOB_NODE_NAMES):
        src = name_to_src.get(node_name)
        if src is None:
            continue
        pts = np.asarray(coordinates[:, src, :], dtype=np.float32)
        if pts.shape != (n_frames, 2):
            continue
        xy[:, i, :] = pts
    return xy
