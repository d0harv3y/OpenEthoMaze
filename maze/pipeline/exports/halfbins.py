"""Proportional early/late run-band ambulation export (half-trial bins).

Long-format sibling of ``trial_summary.csv`` with ``segment`` ∈ {early, late, whole}
so pivot tables can take early/whole or late/whole shares of extensive metrics.

Bout counts use majority-overlap assignment (ties → early) on full-run bouts.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Optional

import csv
import math
import numpy as np

from maze.core.h5_layout import resolve_ambulation_metrics_group
from maze.pipeline.defaults import DEFAULT_FPS, EXIT_ZONE_RADIUS_CM, HYBRID_POINT_NAME
from maze.pipeline.db import (
    TrialKey,
    list_trials,
    open_db,
    read_animal_label,
    read_trial_settings,
)
from maze.pipeline.metrics.ambulation import calculate_ambulation_metrics
from maze.pipeline.metrics.exit_metrics import calculate_exit_metrics
from maze.pipeline.metrics.meander import meander_deg_per_cm
from maze.pipeline.metrics.to_exit_truncation import decode_trial_state_column
from maze.pipeline.paths import OUTPUT_H5


def _optional_filter_set(raw: Optional[str]) -> Optional[set[str]]:
    if raw is None:
        return None
    s = str(raw).strip()
    if not s:
        return None
    return {x.strip() for x in s.replace(",", " ").split() if x.strip()}


def _trial_matches_export_filters(
    key: TrialKey,
    animal_ids: Optional[set[str]],
    sessions: Optional[set[str]],
    trial_names: Optional[set[str]],
) -> bool:
    if animal_ids and key.animal_id not in animal_ids:
        return False
    if sessions and key.session not in sessions:
        return False
    if trial_names and key.trial not in trial_names:
        return False
    return True


def _is_valid_value(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
        return False
    return True


def _format_value(value: Any) -> str:
    if isinstance(value, (int, np.integer)):
        return str(int(value))
    if isinstance(value, (float, np.floating)):
        return f"{float(value):.6g}"
    return str(value)


def _format_session(key: TrialKey) -> str:
    session_num = key.session.lstrip("SHsh")
    if key.phase == "habituation":
        return f"H{session_num.zfill(2)}"
    return f"S{session_num.zfill(2)}"

SEGMENTS = ("early", "late", "whole")

# Intensive metrics: export raw; do not treat segment/whole as a share in pivots.
HALFBINS_METRICS = (
    "total_distance_m",
    "mean_speed_mps",
    "max_speed_mps",
    "time_moving_s",
    "time_immobile_s",
    "n_movement_bouts",
    "path_efficiency",
    "meander_deg_per_cm",
)

HALFBINS_FIELDNAMES = [
    "experiment",
    "session",
    "trial",
    "timestamp",
    "animal_id",
    "strain",
    "sex",
    "researcher",
    "drug",
    "condition",
    "exit#",
    "sleap_model_path",
    "trajectory_source",
    "segment",
    "segment_duration_s",
    "t0_s",
    "t1_s",
    "metric",
    "value",
]


def run_band_midpoint(n_frames: int) -> int:
    """First frame index of the late half (early = ``[0, mid)``)."""
    if n_frames < 0:
        raise ValueError(f"n_frames must be non-negative, got {n_frames}")
    return n_frames // 2


def majority_overlap_segment(
    start_frame: int,
    end_frame: int,
    mid: int,
    *,
    ties: str = "early",
) -> str:
    """Assign half-open bout ``[start_frame, end_frame)`` to early or late.

    Overlap is measured in frames. Equal overlap uses ``ties`` (default early).
    """
    if end_frame < start_frame:
        raise ValueError(f"end_frame < start_frame: {start_frame}, {end_frame}")
    if ties not in ("early", "late"):
        raise ValueError(f"ties must be 'early' or 'late', got {ties!r}")
    early_ov = max(0, min(end_frame, mid) - start_frame)
    late_ov = max(0, end_frame - max(start_frame, mid))
    if early_ov > late_ov:
        return "early"
    if late_ov > early_ov:
        return "late"
    return ties


def _transition_moving_mask(n_frames: int, bouts: list[dict[str, Any]]) -> np.ndarray:
    """Boolean mask over transitions ``i → i+1`` covered by ambulation bouts."""
    mask = np.zeros(max(0, n_frames - 1), dtype=bool)
    for bout in bouts:
        start = int(bout["start_frame"])
        end = int(bout["end_frame"])
        if end > start and start < len(mask):
            mask[start : min(end, len(mask))] = True
    return mask


def _segment_step_slice(lo: int, hi: int, n_frames: int) -> slice:
    """Transitions attributed to frames ``[lo, hi)``: step ``i`` if ``lo <= i < hi``."""
    n_steps = max(0, n_frames - 1)
    return slice(max(0, lo), min(hi, n_steps))


def compute_run_halfbin_metrics(
    *,
    xy: np.ndarray,
    valid: np.ndarray,
    fps: float,
    px_per_cm: float,
    exit_pos: tuple[float, float] | None,
    exit_zone_radius_cm: float,
    movement_start_threshold_m_per_frame: float,
    movement_stop_threshold_m_per_frame: float,
    movement_speed_median_window_frames: int,
    movement_entry_debounce_frames: int,
    movement_exit_debounce_frames: int,
    min_movement_bout_duration_frames: int,
    movement_inter_bout_interval_frames: int,
) -> dict[str, dict[str, float]]:
    """Compute early/late/whole metric dicts for one run-band track.

    Returns ``{segment: {metric: value, segment_duration_s, t0_s, t1_s}}``.
    """
    xy = np.asarray(xy, dtype=float)
    valid = np.asarray(valid, dtype=bool)
    n = int(xy.shape[0])
    if n == 0 or fps <= 0 or px_per_cm <= 0:
        return {}

    amb = calculate_ambulation_metrics(
        xy=xy,
        valid=valid,
        px_per_cm=px_per_cm,
        fps=fps,
        start_threshold_m=movement_start_threshold_m_per_frame,
        stop_threshold_m=movement_stop_threshold_m_per_frame,
        speed_median_window_frames=movement_speed_median_window_frames,
        entry_debounce_frames=movement_entry_debounce_frames,
        exit_debounce_frames=movement_exit_debounce_frames,
        min_bout_duration_frames=min_movement_bout_duration_frames,
        inter_bout_interval_frames=movement_inter_bout_interval_frames,
    )
    is_moving = np.zeros(n, dtype=bool)
    for bout in amb.movement_bouts:
        start = int(bout["start_frame"])
        end = int(bout["end_frame"])
        # Match ambulation.py: mark through end inclusive when end indexes a transition.
        is_moving[start : min(end + 1, n)] = True

    px_per_m = px_per_cm * 100.0
    dx = np.diff(xy[:, 0])
    dy = np.diff(xy[:, 1])
    distances_m = np.nan_to_num(np.sqrt(dx**2 + dy**2) / px_per_m, nan=0.0)
    speeds_mps = distances_m * fps
    trans_moving = _transition_moving_mask(n, amb.movement_bouts)

    mid = run_band_midpoint(n)
    windows: list[tuple[str, int, int]] = [("whole", 0, n)]
    if n >= 2 and 0 < mid < n:
        windows = [("early", 0, mid), ("late", mid, n), ("whole", 0, n)]

    bout_seg_counts = {"early": 0, "late": 0, "whole": len(amb.movement_bouts)}
    if n >= 2 and 0 < mid < n:
        for bout in amb.movement_bouts:
            seg = majority_overlap_segment(
                int(bout["start_frame"]),
                int(bout["end_frame"]),
                mid,
                ties="early",
            )
            bout_seg_counts[seg] += 1

    out: dict[str, dict[str, float]] = {}
    for name, lo, hi in windows:
        if hi <= lo:
            continue
        duration_s = float(hi - lo) / float(fps)
        t0_s = float(lo) / float(fps)
        t1_s = float(hi) / float(fps)
        step_sl = _segment_step_slice(lo, hi, n)
        mov_steps = trans_moving[step_sl]
        seg_dist = distances_m[step_sl]
        seg_speed = speeds_mps[step_sl]
        if np.any(mov_steps):
            total_distance_m = float(np.sum(seg_dist[mov_steps]))
            mean_speed_mps = float(np.mean(seg_speed[mov_steps]))
            max_speed_mps = float(np.max(seg_speed[mov_steps]))
        else:
            total_distance_m = 0.0
            mean_speed_mps = 0.0
            max_speed_mps = 0.0

        time_moving_s = float(np.sum(is_moving[lo:hi])) / float(fps)
        time_immobile_s = float(np.sum(~is_moving[lo:hi])) / float(fps)

        xy_seg = xy[lo:hi]
        valid_seg = valid[lo:hi]
        moving_seg = is_moving[lo:hi]
        meander = meander_deg_per_cm(xy_seg, valid_seg, moving_seg, px_per_cm)

        path_efficiency = float("nan")
        if exit_pos is not None:
            path_efficiency = float(
                calculate_exit_metrics(
                    xy=xy_seg,
                    valid=valid_seg,
                    exit_pos=exit_pos,
                    px_per_cm=px_per_cm,
                    fps=fps,
                    exit_zone_radius_cm=exit_zone_radius_cm,
                ).path_efficiency
            )

        out[name] = {
            "segment_duration_s": duration_s,
            "t0_s": t0_s,
            "t1_s": t1_s,
            "total_distance_m": total_distance_m,
            "mean_speed_mps": mean_speed_mps,
            "max_speed_mps": max_speed_mps,
            "time_moving_s": time_moving_s,
            "time_immobile_s": time_immobile_s,
            "n_movement_bouts": float(bout_seg_counts.get(name, 0)),
            "path_efficiency": path_efficiency,
            "meander_deg_per_cm": float(meander),
        }
    return out


def meander_for_trial_bands(
    g_trial: Any,
    *,
    px_per_cm: float,
    point_name: str = HYBRID_POINT_NAME,
) -> dict[str, float]:
    """Per ``trial_state`` band Parks meander (deg/cm) from stored hybrid xy."""
    g_amb = resolve_ambulation_metrics_group(g_trial)
    if g_amb is None or point_name not in g_amb:
        return {}
    g_pt = g_amb[point_name]
    if "xy" not in g_pt:
        return {}
    xy_table = g_pt["xy"][:]
    if xy_table.shape[0] == 0 or px_per_cm <= 0:
        return {}
    if "trial_state" not in (xy_table.dtype.names or ()):
        return {}

    states = decode_trial_state_column(xy_table["trial_state"])
    x = xy_table["x"].astype(float)
    y = xy_table["y"].astype(float)
    valid = xy_table["valid"].astype(bool)
    if "is_moving" in (xy_table.dtype.names or ()):
        moving = xy_table["is_moving"].astype(bool)
    else:
        moving = np.zeros(len(xy_table), dtype=bool)

    out: dict[str, float] = {}
    for band in sorted({str(s) for s in states if str(s).strip()}):
        mask = states == band
        if not np.any(mask):
            continue
        # Contiguous band slice (wait then run); fall back to masked copy if needed.
        idx = np.flatnonzero(mask)
        if idx.size == 0:
            continue
        if idx[-1] - idx[0] + 1 == idx.size:
            sl = slice(int(idx[0]), int(idx[-1]) + 1)
            xy = np.column_stack((x[sl], y[sl]))
            val = valid[sl]
            mov = moving[sl]
        else:
            xy = np.column_stack((x[mask], y[mask]))
            val = valid[mask]
            mov = moving[mask]
        out[band] = meander_deg_per_cm(xy, val, mov, px_per_cm)
    return out


def append_meander_metric_rows(
    rows: list[dict[str, Any]],
    base_row: dict[str, Any],
    g_trial: Any,
    *,
    px_per_cm: float,
) -> None:
    """Append long-format ``meander_deg_per_cm`` rows for wait/run bands."""
    by_band = meander_for_trial_bands(g_trial, px_per_cm=px_per_cm)
    for band, value in by_band.items():
        if not _is_valid_value(value):
            continue
        rows.append(
            {
                **base_row,
                "trial_state": band,
                "metric": "meander_deg_per_cm",
                "value": _format_value(value),
            }
        )


def _exit_zone_radius_cm(settings: Any) -> float:
    return float(getattr(settings, "exit_radius_cm", None) or EXIT_ZONE_RADIUS_CM)


def compute_halfbins_for_trial(
    db_path: Path,
    key: TrialKey,
    g_trial: Any,
) -> dict[str, dict[str, float]]:
    """Load hybrid run-band track and compute halfbin metrics."""
    try:
        settings, _h5_fps, _timing = read_trial_settings(db_path, key)
    except Exception:
        return {}
    if settings.px_per_cm <= 0:
        return {}

    g_amb = resolve_ambulation_metrics_group(g_trial)
    if g_amb is None or HYBRID_POINT_NAME not in g_amb:
        return {}
    g_pt = g_amb[HYBRID_POINT_NAME]
    if "xy" not in g_pt:
        return {}
    xy_table = g_pt["xy"][:]
    if xy_table.shape[0] == 0:
        return {}
    if "trial_state" not in (xy_table.dtype.names or ()):
        return {}

    fps = float(g_pt.attrs.get("fps", g_trial.attrs.get("fps", DEFAULT_FPS)) or DEFAULT_FPS)
    if fps <= 0:
        return {}

    states = decode_trial_state_column(xy_table["trial_state"])
    run = states == "run"
    if not np.any(run):
        return {}
    idx = np.flatnonzero(run)
    sl = slice(int(idx[0]), int(idx[-1]) + 1)
    xy = np.column_stack(
        (xy_table["x"][sl].astype(float), xy_table["y"][sl].astype(float))
    )
    valid = xy_table["valid"][sl].astype(bool)

    return compute_run_halfbin_metrics(
        xy=xy,
        valid=valid,
        fps=fps,
        px_per_cm=float(settings.px_per_cm),
        exit_pos=settings.exit_pos,
        exit_zone_radius_cm=_exit_zone_radius_cm(settings),
        movement_start_threshold_m_per_frame=settings.movement_start_threshold_m_per_frame,
        movement_stop_threshold_m_per_frame=settings.movement_stop_threshold_m_per_frame,
        movement_speed_median_window_frames=settings.movement_speed_median_window_frames,
        movement_entry_debounce_frames=settings.movement_entry_debounce_frames,
        movement_exit_debounce_frames=settings.movement_exit_debounce_frames,
        min_movement_bout_duration_frames=settings.min_movement_bout_duration_frames,
        movement_inter_bout_interval_frames=settings.movement_inter_bout_interval_frames,
    )


def export_trial_summary_halfbins(
    db_path: Optional[Path] = None,
    output_path: Optional[Path] = None,
    include_mistrials: bool = False,
    *,
    animal_ids: Optional[str] = None,
    sessions: Optional[str] = None,
    trial_names: Optional[str] = None,
) -> Path:
    """Export proportional run-band halfbins to long-format CSV."""
    db_path = Path(db_path or OUTPUT_H5)
    if output_path is None:
        output_path = db_path.parent / "exports" / "trial_summary_halfbins.csv"
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    f_aid = _optional_filter_set(animal_ids)
    f_sess = _optional_filter_set(sessions)
    f_trials = _optional_filter_set(trial_names)
    rows: list[dict[str, Any]] = []

    trials = list_trials(db_path)
    with open_db(db_path, "r") as h5:
        for key in trials:
            if not _trial_matches_export_filters(key, f_aid, f_sess, f_trials):
                continue
            g_trial = h5[key.path()]
            reason = g_trial.attrs.get("mistrial_reason", "")
            if isinstance(reason, bytes):
                reason = reason.decode("utf-8", errors="replace")
            reason = (reason or "").strip()
            if not include_mistrials and reason:
                continue

            labels = read_animal_label(db_path, key.animal_id)
            trial_str = key.trial
            if include_mistrials and reason:
                trial_str = "m" + trial_str
            exit_num = g_trial.attrs.get("exit_number", None)
            smp = g_trial.attrs.get("sleap_model_path", "")
            if isinstance(smp, bytes):
                smp = smp.decode("utf-8", errors="replace")
            pt = g_trial.attrs.get("primary_trajectory", HYBRID_POINT_NAME)
            if isinstance(pt, bytes):
                pt = pt.decode("utf-8", errors="replace")
            ts = g_trial.attrs.get("timestamp", "")
            if isinstance(ts, bytes):
                ts = ts.decode("utf-8", errors="replace")

            base = {
                "experiment": labels.get("experiment", ""),
                "session": _format_session(key),
                "trial": trial_str,
                "timestamp": str(ts or ""),
                "animal_id": key.animal_id,
                "strain": labels.get("strain", ""),
                "sex": labels.get("sex", ""),
                "researcher": labels.get("researcher", ""),
                "drug": labels.get("drug", ""),
                "condition": labels.get("condition", ""),
                "exit#": _format_value(exit_num) if _is_valid_value(exit_num) else "",
                "sleap_model_path": str(smp or ""),
                "trajectory_source": str(pt).strip() or HYBRID_POINT_NAME,
            }

            seg_metrics = compute_halfbins_for_trial(db_path, key, g_trial)
            for segment in SEGMENTS:
                metrics = seg_metrics.get(segment)
                if not metrics:
                    continue
                dur = metrics.get("segment_duration_s")
                t0 = metrics.get("t0_s")
                t1 = metrics.get("t1_s")
                seg_base = {
                    **base,
                    "segment": segment,
                    "segment_duration_s": (
                        _format_value(dur) if _is_valid_value(dur) else ""
                    ),
                    "t0_s": _format_value(t0) if _is_valid_value(t0) else "",
                    "t1_s": _format_value(t1) if _is_valid_value(t1) else "",
                }
                for metric in HALFBINS_METRICS:
                    value = metrics.get(metric)
                    if not _is_valid_value(value):
                        continue
                    if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
                        continue
                    rows.append(
                        {
                            **seg_base,
                            "metric": metric,
                            "value": _format_value(value),
                        }
                    )

    with output_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=HALFBINS_FIELDNAMES)
        writer.writeheader()
        writer.writerows(rows)

    suffix = " (mistrials excluded)" if not include_mistrials else ""
    print(f"Exported {len(rows)} halfbin rows to {output_path}{suffix}")
    return output_path
