"""Per-trial keypoint-MoSeq (kpMS) batch runner with multi-worker CPU job pool.

Fits an independent kpMS model per trial from an OEM HDF5 manifest (local syllable
IDs per recording, following the ``of_rear_classifier`` per-video paradigm) using
OEM's canonical :class:`~maze.kpms.fit_config.FitConfig` grilling hyperparameters
(``sturman13``, ``latent_dim=10``, ``nlags=3``, ``num_states=100``, ``kappa``
``1e7 -> 1e4``, ``50 + 200`` iters, float64).

Architecture:
- Main process reads each trial's pose + 22-D Sturman features from the HDF5
  (zero concurrent HDF5 access across workers — safe on Windows).
- Bounded ``ProcessPoolExecutor`` (``<= 2 * workers`` jobs in flight) runs pure
  CPU JAX fits with ``OMP/MKL/OPENBLAS=1`` and single-threaded XLA Eigen per worker.
- Each trial writes ``<out_root>/pose/<recording_key>/model/{results.h5,
  syllable_bouts.csv, sturman_bouts.csv, fit_summary.json}``.
- Terminal stays a Rich quiet bar; verbose per-trial details and tracebacks go
  to ``<out_root>/batch.log``.
- Completed trials are merged in manifest order into ``--out-csv`` (40-D Sturman
  bout feature table).
"""

from __future__ import annotations

import argparse
import contextlib
import io
import os
import time
import traceback
from concurrent.futures import FIRST_COMPLETED, Future, ProcessPoolExecutor, wait
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Sequence

import h5py
import numpy as np
import pandas as pd

from maze.core.anatomy import STURMAN_SA_TVM_BODYPARTS, resolve_bodypart_selection
from maze.kpms.fit_config import FitConfig
from maze.kpms.frame_alignment import kpms_aligned_coordinates_and_indices
from maze.kpms.heading_idxs import anterior_posterior_idxs
from maze.kpms.io import ensure_dir, write_json
from maze.kpms.manifest_subset import SubsetConfig, filter_manifests, resolve_cohort_db_path
from maze.kpms.preprocess import KpmsPreprocessConfig
from maze.pipeline.db.trial_key import TrialKey, resolve_trial_key_for_hdf5
from maze.pipeline.io.file_discovery import TrialManifest, load_manifest_csv
from maze.pipeline.metrics.sturman_skeleton import (
    compute_sturman_features_from_pose,
    sturman_bout_feature_columns,
    summarize_sturman_bout_features,
    syllable_bouts_from_z,
)
from maze.pipeline.tracking_io import read_pose_tracking

DEFAULT_MODEL_NAME = "model"
_FALLBACK_CONF_THRESHOLDS: tuple[float, ...] = (0.3, 0.2, 0.1, 0.0)


@dataclass(frozen=True)
class PerTrialKpmsConfig:
    """Configuration for per-trial multi-worker kpMS fitting."""

    manifest_csv: Path
    out_root: Path
    out_csv: Path | None = None
    model_name: str = DEFAULT_MODEL_NAME
    use_bodyparts: tuple[str, ...] | None = STURMAN_SA_TVM_BODYPARTS
    use_float32: bool = False
    include_habituation: bool = False
    exclude_experimental: bool = False
    min_bout_frames: int = 5
    min_sturman_score: float = 0.3
    zscore_sturman_per_trial: bool = True
    workers: int = 1
    skip_existing: bool = True
    force_new: bool = False
    fail_fast: bool = False
    limit: int = 0
    dry_run: bool = False
    fit: FitConfig = field(default_factory=FitConfig)


def _configure_worker_env(*, use_float32: bool) -> None:
    """Pin single-threaded BLAS & XLA CPU per worker so N workers don't thrash."""
    for key in (
        "OMP_NUM_THREADS",
        "MKL_NUM_THREADS",
        "OPENBLAS_NUM_THREADS",
        "NUMEXPR_NUM_THREADS",
        "VECLIB_MAXIMUM_THREADS",
    ):
        os.environ.setdefault(key, "1")
    os.environ.setdefault("JAX_PLATFORMS", "cpu")
    xla_flags = os.environ.get("XLA_FLAGS", "")
    needed = "--xla_cpu_multi_thread_eigen=false intra_op_parallelism_threads=1"
    if "xla_cpu_multi_thread_eigen" not in xla_flags:
        os.environ["XLA_FLAGS"] = f"{xla_flags} {needed}".strip()

    import jax

    jax.config.update("jax_enable_x64", not use_float32)


def select_effective_pca_params(
    conf: np.ndarray,
    *,
    requested_conf: float,
    requested_latent_dim: int,
) -> tuple[float, int, int]:
    """Choose a PCA-safe ``(effective_conf, effective_latent_dim, n_clean)`` for one trial."""
    c = np.asarray(conf, dtype=np.float64)
    n_kp = c.shape[1] if c.ndim == 2 else 0
    max_ld_geom = max(2, 2 * n_kp - 2) if n_kp > 0 else 2
    target_ld = min(max(2, int(requested_latent_dim)), max_ld_geom)
    min_needed = max(20, target_ld + 2)

    candidates = [float(requested_conf)]
    for fb in _FALLBACK_CONF_THRESHOLDS:
        if fb < float(requested_conf):
            candidates.append(fb)
    if 0.0 not in candidates:
        candidates.append(0.0)

    eff_conf = float(requested_conf)
    n_clean = 0
    for thr in candidates:
        mask = np.isfinite(c) & (c > thr)
        cnt = int(mask.all(axis=-1).sum())
        eff_conf = thr
        n_clean = cnt
        if cnt >= min_needed:
            break

    if n_clean < target_ld + 2:
        # Last resort: treat all finite rows as >= 0 via threshold -1.0
        eff_conf = -1.0
        n_clean = int(np.isfinite(c).all(axis=-1).sum())

    eff_ld = min(target_ld, max(2, n_clean - 2)) if n_clean >= 4 else 2
    return eff_conf, int(eff_ld), int(n_clean)


def trial_model_dir(out_root: Path, recording_key: str, model_name: str = DEFAULT_MODEL_NAME) -> Path:
    return Path(out_root) / "pose" / recording_key / model_name


def trial_outputs_complete(out_root: Path, recording_key: str, model_name: str = DEFAULT_MODEL_NAME) -> bool:
    mdir = trial_model_dir(out_root, recording_key, model_name)
    return (mdir / "results.h5").is_file() and (mdir / "syllable_bouts.csv").is_file() and (mdir / "sturman_bouts.csv").is_file()


def _save_syllable_bouts_csv(
    path: Path,
    bouts: list[tuple[int, int, int, int, int]],
    src_frame_idx: np.ndarray,
) -> None:
    rows = []
    for bout_idx, syl_id, t0, t1, n_frames in bouts:
        rows.append(
            {
                "bout_index": int(bout_idx),
                "syllable_id": int(syl_id),
                "t0_frame": int(t0),
                "t1_frame": int(t1),
                "n_frames": int(n_frames),
                "src_t0_frame": int(src_frame_idx[t0]),
                "src_t1_frame": int(src_frame_idx[t1]),
                "label": "",
            }
        )
    cols = [
        "bout_index",
        "syllable_id",
        "t0_frame",
        "t1_frame",
        "n_frames",
        "src_t0_frame",
        "src_t1_frame",
        "label",
    ]
    pd.DataFrame(rows, columns=cols).to_csv(path, index=False)


def _build_trial_sturman_bouts_df(
    *,
    meta: dict[str, str],
    z: np.ndarray,
    src_frame_idx: np.ndarray,
    feat_aligned_t20: np.ndarray,
    min_bout_frames: int,
) -> pd.DataFrame:
    feat_cols = sturman_bout_feature_columns()
    base_cols = [
        "recording_key",
        "animal_id",
        "session",
        "trial",
        "cohort",
        "sex",
        "condition",
        "bout_index",
        "syllable_id",
        "t0_frame",
        "t1_frame",
        "n_frames",
        "src_t0_frame",
        "src_t1_frame",
    ]
    bouts = syllable_bouts_from_z(z, min_bout_frames=min_bout_frames)
    rows: list[dict[str, object]] = []
    for bout_idx, syl_id, t0, t1, n_frames in bouts:
        vec = summarize_sturman_bout_features(feat_aligned_t20[t0 : t1 + 1])
        rec: dict[str, object] = {
            "recording_key": meta["recording_key"],
            "animal_id": meta["animal_id"],
            "session": meta["session"],
            "trial": meta["trial"],
            "cohort": meta["cohort"],
            "sex": meta["sex"],
            "condition": meta["condition"],
            "bout_index": int(bout_idx),
            "syllable_id": int(syl_id),
            "t0_frame": int(t0),
            "t1_frame": int(t1),
            "n_frames": int(n_frames),
            "src_t0_frame": int(src_frame_idx[t0]),
            "src_t1_frame": int(src_frame_idx[t1]),
        }
        for col, val in zip(feat_cols, vec, strict=True):
            rec[col] = float(val)
        rows.append(rec)
    return pd.DataFrame(rows, columns=base_cols + feat_cols)


def _fit_one_trial_worker(job: dict[str, Any]) -> dict[str, Any]:
    """Process-pool entry: fit kpMS on one pre-loaded trial payload."""
    t0 = time.perf_counter()
    rec_key = str(job["recording_key"])
    use_float32 = bool(job["use_float32"])
    log_buf = io.StringIO()
    try:
        _configure_worker_env(use_float32=use_float32)
        import keypoint_moseq as kpms

        from maze.kpms.fit import (
            _prepare_checkpoint_path,
            _prepare_results_path,
            convert_data_precision,
        )

        coords = np.asarray(job["coords"], dtype=np.float64)
        conf = np.asarray(job["conf"], dtype=np.float64)
        src_frame_idx = np.asarray(job["src_frame_idx"], dtype=np.int64)
        feat_aligned_t20 = np.asarray(job["feat_aligned_t20"], dtype=np.float64)
        bodyparts = list(job["bodyparts"])
        project_dir = Path(job["project_dir"])
        model_name = str(job["model_name"])
        fit_cfg = FitConfig(**job["fit_cfg"])
        min_bout_frames = int(job["min_bout_frames"])
        force_new = bool(job["force_new"])
        meta = dict(job["meta"])

        if coords.shape[0] < fit_cfg.nlags + 4:
            raise ValueError(f"too few frames ({coords.shape[0]}) for nlags={fit_cfg.nlags}")

        eff_conf, eff_ld, n_clean = select_effective_pca_params(
            conf,
            requested_conf=fit_cfg.conf_threshold,
            requested_latent_dim=fit_cfg.latent_dim,
        )
        if n_clean < 4:
            raise ValueError(f"insufficient finite frames for PCA (n_clean={n_clean})")

        model_out = project_dir / model_name
        ensure_dir(model_out)

        with contextlib.redirect_stdout(log_buf), contextlib.redirect_stderr(log_buf):
            data, metadata = kpms.format_data(
                {rec_key: coords},
                {rec_key: conf},
                bodyparts=bodyparts,
            )
            data = convert_data_precision(data, x64=not use_float32)

            _prepare_checkpoint_path(model_out / "checkpoint.h5", data, force_new=force_new)
            anterior_idxs, posterior_idxs = anterior_posterior_idxs(bodyparts, "pose")

            trans_hypparams = {
                "num_states": fit_cfg.num_states,
                "gamma": fit_cfg.gamma,
                "alpha": fit_cfg.alpha,
                "kappa": float(fit_cfg.stage1_kappa),
            }
            ar_hypparams = {
                "latent_dim": eff_ld,
                "nlags": fit_cfg.nlags,
                "S_0_scale": fit_cfg.s0_scale,
                "K_0_scale": fit_cfg.k0_scale,
            }
            obs_hypparams = {"sigmasq_0": 0.1, "sigmasq_C": 0.1, "nu_sigma": 1e5, "nu_s": 5}
            cen_hypparams = {"sigmasq_loc": 0.5}

            model = kpms.init_model(
                data=data,
                seed=fit_cfg.seed,
                whiten=True,
                PCA_fitting_num_frames=fit_cfg.pca_num_frames,
                anterior_idxs=anterior_idxs,
                posterior_idxs=posterior_idxs,
                conf_threshold=eff_conf,
                fix_heading=False,
                verbose=False,
                trans_hypparams=trans_hypparams,
                ar_hypparams=ar_hypparams,
                obs_hypparams=obs_hypparams,
                cen_hypparams=cen_hypparams,
                error_estimator={"slope": -0.5, "intercept": 0.25},
            )

            model, fitted_name = kpms.fit_model(
                model,
                data,
                metadata,
                project_dir=str(project_dir),
                model_name=model_name,
                num_iters=fit_cfg.stage1_ar_only_iters,
                start_iter=0,
                verbose=False,
                ar_only=True,
                save_every_n_iters=fit_cfg.save_every,
                generate_progress_plots=False,
                parallel_message_passing=False,
            )

            model = kpms.update_hypparams(model, kappa=float(fit_cfg.stage2_kappa))
            model, fitted_name = kpms.fit_model(
                model,
                data,
                metadata,
                project_dir=str(project_dir),
                model_name=fitted_name,
                num_iters=fit_cfg.stage1_ar_only_iters + fit_cfg.stage2_full_iters,
                start_iter=fit_cfg.stage1_ar_only_iters,
                verbose=False,
                ar_only=False,
                save_every_n_iters=fit_cfg.save_every,
                generate_progress_plots=False,
                parallel_message_passing=False,
            )

            if fit_cfg.reindex_syllables:
                kpms.reindex_syllables_in_checkpoint(str(project_dir), fitted_name)
                model, data, metadata, _ = kpms.load_checkpoint(str(project_dir), fitted_name)

            results_path = project_dir / fitted_name / "results.h5"
            _prepare_results_path(results_path, force_new=True)
            results = kpms.extract_results(model, metadata, str(project_dir), fitted_name)

        z = np.asarray(results[rec_key]["syllable"], dtype=np.int64).reshape(-1)
        if len(z) != len(src_frame_idx):
            raise ValueError(f"syllable length {len(z)} != src_frame_idx {len(src_frame_idx)}")

        bouts_all = syllable_bouts_from_z(z, min_bout_frames=1)
        bout_csv_path = project_dir / fitted_name / "syllable_bouts.csv"
        _save_syllable_bouts_csv(bout_csv_path, bouts_all, src_frame_idx)

        sturman_df = _build_trial_sturman_bouts_df(
            meta=meta,
            z=z,
            src_frame_idx=src_frame_idx,
            feat_aligned_t20=feat_aligned_t20,
            min_bout_frames=min_bout_frames,
        )
        sturman_csv_path = project_dir / fitted_name / "sturman_bouts.csv"
        sturman_df.to_csv(sturman_csv_path, index=False)

        elapsed = float(time.perf_counter() - t0)
        summary = {
            "recording_key": rec_key,
            "status": "ok",
            "project_dir": str(project_dir),
            "model_name": fitted_name,
            "n_frames": int(coords.shape[0]),
            "n_keypoints": int(coords.shape[1]),
            "bodyparts": bodyparts,
            "n_clean_pca_frames": int(n_clean),
            "effective_conf_threshold": float(eff_conf),
            "effective_latent_dim": int(eff_ld),
            "n_bouts_all": int(len(bouts_all)),
            "n_sturman_bouts": int(len(sturman_df)),
            "n_unique_syllables": int(len(np.unique(z))),
            "results_h5": str(results_path),
            "syllable_bouts_csv": str(bout_csv_path),
            "sturman_bouts_csv": str(sturman_csv_path),
            "fit_config": asdict(fit_cfg),
            "seconds": elapsed,
            "pid": int(os.getpid()),
        }
        write_json(project_dir / fitted_name / "fit_summary.json", summary)
        summary["worker_log"] = log_buf.getvalue()
        return summary
    except Exception as exc:  # noqa: BLE001 — continue-on-error batch contract
        return {
            "recording_key": rec_key,
            "status": "error",
            "error": f"{type(exc).__name__}: {exc}",
            "traceback": traceback.format_exc(),
            "worker_log": log_buf.getvalue(),
            "seconds": float(time.perf_counter() - t0),
            "pid": int(os.getpid()),
        }


def _load_trial_job_payload(
    manifest: TrialManifest,
    *,
    cohort_db: Path | None,
    pre_cfg: KpmsPreprocessConfig,
    cfg: PerTrialKpmsConfig,
) -> dict[str, Any] | None:
    """Load one trial's pose + Sturman features in the main process."""
    rec_key = manifest.kpms_results_dict_key
    aligned = kpms_aligned_coordinates_and_indices(
        manifest,
        pre_cfg,
        conf_threshold=cfg.fit.conf_threshold,
    )
    if aligned is None:
        return None
    _rk, coords, src_frame_idx = aligned

    # Load raw pose tracking once to obtain confidences & 22-D Sturman features
    db_path = Path(manifest.input_h5_path) if str(manifest.input_h5_path or "").strip() not in ("", ".", "./") else cohort_db
    if db_path is None or not db_path.is_file():
        return None

    with h5py.File(db_path, "r") as pose_h5:
        tkey = TrialKey(str(manifest.animal_id), str(manifest.h5_session), str(manifest.trial))
        resolved_key = resolve_trial_key_for_hdf5(pose_h5, tkey)
        gpath = resolved_key.path().lstrip("/")
        if gpath not in pose_h5:
            return None
        pose = read_pose_tracking(pose_h5[gpath])
        if pose is None:
            return None

    # Resolve bodyparts in the exact same order as coords
    all_nodes = list(pose.node_names)
    if cfg.use_bodyparts is not None:
        node_to_idx = {n: i for i, n in enumerate(all_nodes)}
        missing = [bp for bp in cfg.use_bodyparts if bp not in node_to_idx]
        if missing:
            raise KeyError(f"{rec_key}: missing requested bodyparts {missing}")
        bp_idx = [node_to_idx[bp] for bp in cfg.use_bodyparts]
        bodyparts = list(cfg.use_bodyparts)
    else:
        bp_idx = list(range(len(all_nodes)))
        bodyparts = all_nodes

    fi_to_pos = {int(f): i for i, f in enumerate(pose.frame_index.tolist())}
    aligned_pos = np.array([fi_to_pos.get(int(f), -1) for f in src_frame_idx], dtype=np.int64)
    ok_pos = aligned_pos >= 0

    conf = np.zeros((len(src_frame_idx), len(bp_idx)), dtype=np.float64)
    if np.any(ok_pos):
        conf[ok_pos] = np.asarray(pose.score[aligned_pos[ok_pos]][:, bp_idx], dtype=np.float64)
    conf = np.where(np.isfinite(conf), conf, 0.0)

    feat22 = compute_sturman_features_from_pose(
        pose,
        min_score=cfg.min_sturman_score,
        zscore=cfg.zscore_sturman_per_trial,
    )
    feat_aligned_t20 = np.full((len(src_frame_idx), 20), np.nan, dtype=np.float64)
    if np.any(ok_pos):
        feat_aligned_t20[ok_pos] = feat22[aligned_pos[ok_pos], :20]

    project_dir = Path(cfg.out_root) / "pose" / rec_key
    return {
        "recording_key": rec_key,
        "coords": np.asarray(coords, dtype=np.float64),
        "conf": conf,
        "src_frame_idx": np.asarray(src_frame_idx, dtype=np.int64),
        "feat_aligned_t20": feat_aligned_t20,
        "bodyparts": bodyparts,
        "project_dir": str(project_dir),
        "model_name": cfg.model_name,
        "fit_cfg": asdict(cfg.fit),
        "use_float32": bool(cfg.use_float32),
        "min_bout_frames": int(cfg.min_bout_frames),
        "force_new": bool(cfg.force_new),
        "meta": {
            "recording_key": rec_key,
            "animal_id": str(manifest.animal_id),
            "session": str(manifest.session),
            "trial": str(manifest.trial),
            "cohort": str(manifest.cohort or ""),
            "sex": str(manifest.sex or ""),
            "condition": str(manifest.condition or ""),
        },
    }


def merge_per_trial_sturman_bouts(
    manifests: Sequence[TrialManifest],
    out_root: Path,
    out_csv: Path,
    *,
    model_name: str = DEFAULT_MODEL_NAME,
) -> tuple[int, int]:
    """Concatenate per-trial ``sturman_bouts.csv`` files in manifest order into ``out_csv``."""
    dfs: list[pd.DataFrame] = []
    n_trials = 0
    for m in manifests:
        p = trial_model_dir(out_root, m.kpms_results_dict_key, model_name) / "sturman_bouts.csv"
        if not p.is_file():
            continue
        df = pd.read_csv(p)
        n_trials += 1
        if not df.empty:
            dfs.append(df)
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    if dfs:
        merged = pd.concat(dfs, ignore_index=True)
    else:
        base_cols = [
            "recording_key",
            "animal_id",
            "session",
            "trial",
            "cohort",
            "sex",
            "condition",
            "bout_index",
            "syllable_id",
            "t0_frame",
            "t1_frame",
            "n_frames",
            "src_t0_frame",
            "src_t1_frame",
        ]
        merged = pd.DataFrame(columns=base_cols + sturman_bout_feature_columns())
    merged.to_csv(out_csv, index=False)
    return int(len(merged)), int(n_trials)


def run_per_trial_kpms(cfg: PerTrialKpmsConfig) -> dict[str, Any]:
    """Execute per-trial multi-worker kpMS fits with a quiet bar + verbose disk log."""
    out_root = Path(cfg.out_root).resolve()
    ensure_dir(out_root)
    log_path = out_root / "batch.log"

    manifests_raw = load_manifest_csv(Path(cfg.manifest_csv).resolve())
    subset_cfg = SubsetConfig(
        manifest_csv=Path(cfg.manifest_csv).resolve(),
        include_habituation=cfg.include_habituation,
        include_experimental=not cfg.exclude_experimental,
        max_trials=0,
        enrich_from_condition_labels=False,
    )
    manifests = filter_manifests(manifests_raw, subset_cfg)
    if cfg.limit > 0:
        manifests = manifests[: cfg.limit]

    cohort_db = resolve_cohort_db_path(manifests) if manifests else None
    pre_cfg = KpmsPreprocessConfig(
        pose_stream="pose",
        db_path=cohort_db,
        conf_threshold=cfg.fit.conf_threshold,
        use_bodyparts=cfg.use_bodyparts,
    )

    with log_path.open("a", encoding="utf-8", newline="\n") as log_f:
        log_f.write(
            f"\n=== kpms_per_trial start {datetime.now(timezone.utc).isoformat()} "
            f"manifest={cfg.manifest_csv} out_root={out_root} n_trials={len(manifests)} "
            f"workers={cfg.workers} bodyparts={cfg.use_bodyparts} fit={asdict(cfg.fit)} ===\n"
        )
        log_f.flush()

        if cfg.dry_run:
            n_exist = sum(1 for m in manifests if cfg.skip_existing and not cfg.force_new and trial_outputs_complete(out_root, m.kpms_results_dict_key, cfg.model_name))
            print(
                f"DRY RUN: {len(manifests)} trial(s) ({n_exist} existing/skip, "
                f"{len(manifests) - n_exist} to fit), workers={cfg.workers}, "
                f"bodyparts={len(cfg.use_bodyparts) if cfg.use_bodyparts else 'all'}, "
                f"out_root={out_root}"
            )
            for m in manifests[:10]:
                print(f"  {m.kpms_results_dict_key} ({m.cohort or '-'} / {m.sex or '-'} / {m.condition or '-'})")
            if len(manifests) > 10:
                print(f"  ... (+{len(manifests) - 10} more; full list in {log_path})")
            for m in manifests:
                log_f.write(f"DRY_RUN item {m.kpms_results_dict_key}\n")
            return {
                "dry_run": True,
                "n_trials": len(manifests),
                "n_ok": 0,
                "n_skip": n_exist,
                "n_error": 0,
                "log": str(log_path),
            }

        from rich.progress import (
            BarColumn,
            MofNCompleteColumn,
            Progress,
            SpinnerColumn,
            TextColumn,
            TimeElapsedColumn,
            TimeRemainingColumn,
        )

        n_ok = 0
        n_skip = 0
        n_error = 0
        results_list: list[dict[str, Any]] = []
        pending_manifests: list[TrialManifest] = []

        for m in manifests:
            rk = m.kpms_results_dict_key
            if cfg.skip_existing and not cfg.force_new and trial_outputs_complete(out_root, rk, cfg.model_name):
                n_skip += 1
                results_list.append({"recording_key": rk, "status": "skip"})
                log_f.write(f"SKIP {rk}\n")
            else:
                pending_manifests.append(m)
        log_f.flush()

        workers = max(1, int(cfg.workers))
        max_in_flight = max(1, 2 * workers)

        def _handle_result(res: dict[str, Any], prog: Progress, task_id: Any) -> bool:
            nonlocal n_ok, n_error
            rk = str(res.get("recording_key", "?"))
            worker_log = str(res.pop("worker_log", "") or "")
            if res.get("status") == "ok":
                n_ok += 1
                log_f.write(
                    f"OK {rk} frames={res.get('n_frames')} syl={res.get('n_unique_syllables')} "
                    f"bouts={res.get('n_sturman_bouts')} conf={res.get('effective_conf_threshold')} "
                    f"ld={res.get('effective_latent_dim')} sec={res.get('seconds', 0.0):.1f}\n"
                )
            else:
                n_error += 1
                err_msg = str(res.get("error", "unknown error"))
                prog.console.print(f"[red]FAIL[/red] {rk}: {err_msg}")
                log_f.write(f"FAIL {rk}: {err_msg}\n")
                if res.get("traceback"):
                    log_f.write(str(res["traceback"]) + "\n")
                if worker_log:
                    log_f.write(f"--- worker output ({rk}) ---\n{worker_log}\n")
            log_f.flush()
            results_list.append(res)
            prog.update(
                task_id,
                advance=1,
                description=f"kpms ok={n_ok} skip={n_skip} err={n_error} | {rk[:28]}",
            )
            return res.get("status") != "ok"

        with Progress(
            SpinnerColumn(),
            TextColumn("{task.description}"),
            BarColumn(),
            MofNCompleteColumn(),
            TimeElapsedColumn(),
            TimeRemainingColumn(),
        ) as prog:
            task_id = prog.add_task(
                f"kpms ok={n_ok} skip={n_skip} err={n_error}",
                total=len(manifests),
                completed=n_skip,
            )

            if workers == 1 or len(pending_manifests) <= 1:
                for m in pending_manifests:
                    rk = m.kpms_results_dict_key
                    try:
                        payload = _load_trial_job_payload(m, cohort_db=cohort_db, pre_cfg=pre_cfg, cfg=cfg)
                    except Exception as exc:  # noqa: BLE001
                        payload = None
                        err_res = {
                            "recording_key": rk,
                            "status": "error",
                            "error": f"load failed: {type(exc).__name__}: {exc}",
                            "traceback": traceback.format_exc(),
                        }
                        failed = _handle_result(err_res, prog, task_id)
                        if failed and cfg.fail_fast:
                            break
                        continue
                    if payload is None:
                        err_res = {
                            "recording_key": rk,
                            "status": "error",
                            "error": "no usable pose trajectory after preprocess",
                        }
                        failed = _handle_result(err_res, prog, task_id)
                        if failed and cfg.fail_fast:
                            break
                        continue
                    res = _fit_one_trial_worker(payload)
                    failed = _handle_result(res, prog, task_id)
                    if failed and cfg.fail_fast:
                        break
            else:
                it = iter(pending_manifests)
                in_flight: dict[Future[dict[str, Any]], str] = {}
                stop_early = False

                with ProcessPoolExecutor(max_workers=min(workers, len(pending_manifests))) as pool:

                    def _fill_queue() -> None:
                        nonlocal stop_early
                        while not stop_early and len(in_flight) < max_in_flight:
                            try:
                                m = next(it)
                            except StopIteration:
                                return
                            rk = m.kpms_results_dict_key
                            try:
                                payload = _load_trial_job_payload(m, cohort_db=cohort_db, pre_cfg=pre_cfg, cfg=cfg)
                            except Exception as exc:  # noqa: BLE001
                                err_res = {
                                    "recording_key": rk,
                                    "status": "error",
                                    "error": f"load failed: {type(exc).__name__}: {exc}",
                                    "traceback": traceback.format_exc(),
                                }
                                if _handle_result(err_res, prog, task_id) and cfg.fail_fast:
                                    stop_early = True
                                continue
                            if payload is None:
                                err_res = {
                                    "recording_key": rk,
                                    "status": "error",
                                    "error": "no usable pose trajectory after preprocess",
                                }
                                if _handle_result(err_res, prog, task_id) and cfg.fail_fast:
                                    stop_early = True
                                continue
                            fut = pool.submit(_fit_one_trial_worker, payload)
                            in_flight[fut] = rk

                    _fill_queue()
                    while in_flight:
                        done, _ = wait(in_flight.keys(), return_when=FIRST_COMPLETED)
                        for fut in done:
                            rk = in_flight.pop(fut)
                            try:
                                res = fut.result()
                            except Exception as exc:  # noqa: BLE001
                                res = {
                                    "recording_key": rk,
                                    "status": "error",
                                    "error": f"worker crash: {type(exc).__name__}: {exc}",
                                    "traceback": traceback.format_exc(),
                                }
                            if _handle_result(res, prog, task_id) and cfg.fail_fast:
                                stop_early = True
                        if stop_early:
                            for fut in in_flight:
                                fut.cancel()
                            break
                        _fill_queue()

        merged_info: dict[str, Any] = {}
        if cfg.out_csv is not None:
            n_bouts, n_merged_trials = merge_per_trial_sturman_bouts(
                manifests,
                out_root,
                Path(cfg.out_csv).resolve(),
                model_name=cfg.model_name,
            )
            merged_info = {
                "out_csv": str(Path(cfg.out_csv).resolve()),
                "n_merged_bouts": n_bouts,
                "n_merged_trials": n_merged_trials,
            }
            log_f.write(f"MERGED {n_bouts} bouts across {n_merged_trials} trials -> {merged_info['out_csv']}\n")

        summary_payload = {
            "created_utc": datetime.now(timezone.utc).isoformat(),
            "manifest_csv": str(Path(cfg.manifest_csv).resolve()),
            "out_root": str(out_root),
            "model_name": cfg.model_name,
            "use_bodyparts": list(cfg.use_bodyparts) if cfg.use_bodyparts else None,
            "workers": workers,
            "fit_config": asdict(cfg.fit),
            "n_trials": len(manifests),
            "n_ok": n_ok,
            "n_skip": n_skip,
            "n_error": n_error,
            "log": str(log_path),
            **merged_info,
            "results": results_list,
        }
        summary_path = out_root / "cohort_summary.json"
        write_json(summary_path, summary_payload)
        log_f.write(f"DONE ok={n_ok} skip={n_skip} fail={n_error}/{len(manifests)}\n")

    msg = f"done ok={n_ok} skip={n_skip} fail={n_error}/{len(manifests)} summary={summary_path} log={log_path}"
    if merged_info:
        msg += f" bouts={merged_info['n_merged_bouts']} csv={merged_info['out_csv']}"
    print(msg, flush=True)
    return summary_payload


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    d = FitConfig()
    p = argparse.ArgumentParser(description="Per-trial multi-worker kpMS fit + Sturman 40-D bout export.")
    p.add_argument("--manifest-csv", type=Path, required=True)
    p.add_argument("--out-root", type=Path, required=True, help="Root folder for per-trial kpMS projects & batch.log")
    p.add_argument(
        "--out-csv",
        type=Path,
        default=None,
        help="Optional cohort-wide merged 40-D Sturman bout CSV",
    )
    p.add_argument("--model-name", type=str, default=DEFAULT_MODEL_NAME)
    p.add_argument(
        "--use-bodyparts",
        type=str,
        default="sturman13",
        help="Bodypart preset (sturman13, sa_tvm27, standard, all) or comma-separated list (default: sturman13)",
    )
    p.add_argument("--latent-dim", type=int, default=d.latent_dim)
    p.add_argument("--nlags", type=int, default=d.nlags)
    p.add_argument("--num-states", type=int, default=d.num_states)
    p.add_argument("--conf-threshold", type=float, default=0.3)
    p.add_argument("--stage1-kappa", type=float, default=d.stage1_kappa)
    p.add_argument("--stage2-kappa", type=float, default=d.stage2_kappa)
    p.add_argument("--stage1-iters", type=int, default=d.stage1_ar_only_iters)
    p.add_argument("--stage2-iters", type=int, default=d.stage2_full_iters)
    p.add_argument("--alpha", type=float, default=d.alpha)
    p.add_argument("--gamma", type=float, default=d.gamma)
    p.add_argument("--save-every", type=int, default=d.save_every)
    p.add_argument("--random-seed", type=int, default=d.seed)
    p.add_argument("--float32", action="store_true", help="Use float32 instead of default float64")
    p.add_argument("--include-habituation", action="store_true")
    p.add_argument("--exclude-experimental", action="store_true")
    p.add_argument("--min-bout-frames", type=int, default=5)
    p.add_argument("--min-sturman-score", type=float, default=0.3)
    p.add_argument("--no-zscore", action="store_true")
    p.add_argument("--workers", type=int, default=1, help="Number of CPU worker processes (e.g. 8-12 on 128GB)")
    p.add_argument("--no-skip-existing", action="store_true")
    p.add_argument("--force-new", action="store_true")
    p.add_argument("--fail-fast", action="store_true")
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--dry-run", action="store_true")
    return p.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    fit_cfg = FitConfig(
        seed=args.random_seed,
        num_states=args.num_states,
        latent_dim=args.latent_dim,
        nlags=args.nlags,
        stage1_kappa=args.stage1_kappa,
        stage2_kappa=args.stage2_kappa,
        stage1_ar_only_iters=args.stage1_iters,
        stage2_full_iters=args.stage2_iters,
        alpha=args.alpha,
        gamma=args.gamma,
        save_every=args.save_every,
        conf_threshold=args.conf_threshold,
    )
    cfg = PerTrialKpmsConfig(
        manifest_csv=args.manifest_csv,
        out_root=args.out_root,
        out_csv=args.out_csv,
        model_name=args.model_name,
        use_bodyparts=resolve_bodypart_selection(args.use_bodyparts),
        use_float32=bool(args.float32),
        include_habituation=bool(args.include_habituation),
        exclude_experimental=bool(args.exclude_experimental),
        min_bout_frames=args.min_bout_frames,
        min_sturman_score=args.min_sturman_score,
        zscore_sturman_per_trial=not args.no_zscore,
        workers=max(1, int(args.workers)),
        skip_existing=not args.no_skip_existing,
        force_new=bool(args.force_new),
        fail_fast=bool(args.fail_fast),
        limit=int(args.limit),
        dry_run=bool(args.dry_run),
        fit=fit_cfg,
    )
    summary = run_per_trial_kpms(cfg)
    return 1 if int(summary.get("n_error", 0)) > 0 else 0


if __name__ == "__main__":
    raise SystemExit(main())
