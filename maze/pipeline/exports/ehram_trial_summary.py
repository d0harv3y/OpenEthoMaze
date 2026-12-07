"""Export trial summaries from legacy EHRAM / RAM results HDF5 layouts.

The Cohort-1 style DB stores ambulation under ``ambulation metrics/{spot,centroid,nose}``
with a flat ``summary`` row (WME/RME/distance) and per-frame ``xy`` including
``region_code`` / ``is_moving``. This exporter reads that shape and adds
mouse-matched distal-arm latency plus an immobile-jitter path fraction.
"""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Any, Iterator

import numpy as np

from maze.core.h5_layout import open_db, resolve_ambulation_metrics_group
from maze.pipeline.db.trial_groups import list_trials
from maze.pipeline.metrics.radial_arm_regions import ENTRY_DEBOUNCE_FRAMES
from maze.pipeline.metrics.target_arm_latency import (
    first_debounced_region_frame,
    latency_to_target_arm_distal_s,
)

DEFAULT_POINT = "spot"


def _attr_str(attrs: Any, key: str, default: str = "") -> str:
    raw = attrs.get(key, default)
    if isinstance(raw, bytes):
        return raw.decode("utf-8", errors="replace")
    return str(raw) if raw is not None else default


def _attr_float(attrs: Any, key: str, default: float = float("nan")) -> float:
    try:
        return float(attrs.get(key, default))
    except (TypeError, ValueError):
        return float(default)


def _attr_int(attrs: Any, key: str, default: int = -1) -> int:
    try:
        return int(attrs.get(key, default))
    except (TypeError, ValueError):
        return int(default)


def _path_fractions(
    xy: np.ndarray,
) -> tuple[float, float, float]:
    """Return ``(d_raw_m_proxy_px, d_moving_px, pct_excluded)`` in pixel step units."""
    if xy.shape[0] < 2:
        return 0.0, 0.0, float("nan")
    x = np.asarray(xy["x"], dtype=float)
    y = np.asarray(xy["y"], dtype=float)
    valid = np.asarray(xy["valid"], dtype=bool)
    moving = np.asarray(xy["is_moving"], dtype=bool)
    dx = np.diff(x)
    dy = np.diff(y)
    step = np.sqrt(dx * dx + dy * dy)
    step = np.nan_to_num(step, nan=0.0)
    both = valid[:-1] & valid[1:]
    d_raw = float(np.sum(step[both]))
    d_mov = float(np.sum(step[both & moving[:-1]]))
    if d_raw <= 0.0:
        return d_raw, d_mov, float("nan")
    return d_raw, d_mov, 100.0 * (d_raw - d_mov) / d_raw


def iter_ehram_trial_metric_rows(
    db_path: Path | str,
    *,
    point_name: str = DEFAULT_POINT,
    include_mistrials: bool = False,
    debounce_frames: int = ENTRY_DEBOUNCE_FRAMES,
) -> Iterator[dict[str, Any]]:
    """Yield long-format metric rows for each trial in an EHRAM-style results H5."""
    db_path = Path(db_path)
    for key in list_trials(db_path):
        with open_db(db_path, "r") as h5:
            g_trial = h5[key.path()]
            mistrial_reason = _attr_str(g_trial.attrs, "mistrial_reason", "").strip()
            is_mistrial = bool(g_trial.attrs.get("is_mistrial", False)) or bool(mistrial_reason)
            if not include_mistrials and is_mistrial:
                continue

            g_animal = h5[key.animal_id]
            sex = _attr_str(g_animal.attrs, "sex", "")
            condition = _attr_str(g_animal.attrs, "condition", "") or _attr_str(g_animal.attrs, "tx", "")

            fps = _attr_float(g_trial.attrs, "fps", float("nan"))
            duration_s = _attr_float(g_trial.attrs, "duration_s", float("nan"))
            escape_arm = _attr_int(g_trial.attrs, "escape_arm", -1)
            px_per_cm = _attr_float(
                g_trial.attrs,
                "default_px_per_cm",
                _attr_float(g_trial.attrs, "px_per_cm", float("nan")),
            )

            g_amb = resolve_ambulation_metrics_group(g_trial)
            if g_amb is None or point_name not in g_amb:
                continue
            g_pt = g_amb[point_name]
            if "summary" not in g_pt or "xy" not in g_pt:
                continue

            summary = g_pt["summary"][0]
            xy = g_pt["xy"][:]

            region_codes = np.asarray(xy["region_code"], dtype=int)
            valid = np.asarray(xy["valid"], dtype=bool)
            lat_distal = float("nan")
            if escape_arm >= 0:
                lat_distal = latency_to_target_arm_distal_s(
                    region_codes,
                    exit_arm_index=escape_arm,
                    fps=fps,
                    debounce_frames=debounce_frames,
                    valid=valid,
                    censor_duration_s=duration_s if np.isfinite(duration_s) else None,
                )

            # Hole latency from region code 99 (companion to distal for dual reporting).
            hole_frame = first_debounced_region_frame(
                region_codes,
                99,
                debounce_frames=debounce_frames,
                valid=valid,
            )
            if hole_frame is None:
                lat_hole = float(duration_s) if np.isfinite(duration_s) else (float(region_codes.shape[0]) / fps if fps > 0 else float("nan"))
            else:
                lat_hole = float(hole_frame) / fps if fps > 0 else float("nan")

            d_raw_px, d_mov_px, pct_excl = _path_fractions(xy)
            # Convert px path to meters when calibration present.
            if np.isfinite(px_per_cm) and px_per_cm > 0:
                px_per_m = px_per_cm * 100.0
                d_raw_m = d_raw_px / px_per_m
                d_mov_m = d_mov_px / px_per_m
            else:
                d_raw_m = float("nan")
                d_mov_m = float("nan")

            base = {
                "animal_id": key.animal_id,
                "session": key.session,
                "trial": key.trial,
                "sex": sex,
                "condition": condition,
                "escape_arm": escape_arm,
                "trajectory_source": point_name,
                "trial_state": "run",
                "is_mistrial": int(is_mistrial),
                "mistrial_reason": mistrial_reason,
            }

            metrics: dict[str, float] = {
                "duration_s": duration_s,
                "total_distance_m": float(summary["total_distance_m"]),
                "mean_speed_mps": float(summary["mean_speed_mps"]),
                "time_immobile_s": float(summary["time_immobile_s"]),
                "n_movement_bouts": float(summary["bout_count"]),
                "working_memory_errors": float(summary["working_memory_errors"]),
                "reference_memory_errors": float(summary["reference_memory_errors"]),
                "reference_memory_successes": float(summary["reference_memory_successes"]),
                "latency_to_target_arm_distal_s": float(lat_distal),
                "latency_to_exit_hole_s": float(lat_hole),
                "path_length_raw_m": float(d_raw_m),
                "path_length_moving_m": float(d_mov_m),
                "immobile_jitter_pct_excluded": float(pct_excl),
            }

            for metric, value in metrics.items():
                if isinstance(value, float) and not np.isfinite(value):
                    continue
                yield {
                    **base,
                    "metric": metric,
                    "value": value,
                }


def export_ehram_trial_summary(
    db_path: Path | str,
    output_path: Path | str,
    *,
    point_name: str = DEFAULT_POINT,
    include_mistrials: bool = False,
    debounce_frames: int = ENTRY_DEBOUNCE_FRAMES,
) -> Path:
    """Write long-format EHRAM trial_summary.csv."""
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "animal_id",
        "session",
        "trial",
        "sex",
        "condition",
        "escape_arm",
        "trajectory_source",
        "trial_state",
        "is_mistrial",
        "mistrial_reason",
        "metric",
        "value",
    ]
    rows = list(
        iter_ehram_trial_metric_rows(
            db_path,
            point_name=point_name,
            include_mistrials=include_mistrials,
            debounce_frames=debounce_frames,
        )
    )
    with open(output_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            out = {k: row.get(k, "") for k in fieldnames}
            out["value"] = "" if row["value"] is None else f"{row['value']}"
            writer.writerow(out)
    return output_path


def summarize_immobile_jitter(
    db_path: Path | str,
    *,
    point_name: str = DEFAULT_POINT,
    include_mistrials: bool = False,
) -> dict[str, float]:
    """Cohort stats for ``immobile_jitter_pct_excluded`` (median/IQR/mean/n)."""
    vals: list[float] = []
    for row in iter_ehram_trial_metric_rows(
        db_path,
        point_name=point_name,
        include_mistrials=include_mistrials,
    ):
        if row["metric"] != "immobile_jitter_pct_excluded":
            continue
        v = float(row["value"])
        if np.isfinite(v):
            vals.append(v)
    if not vals:
        return {"n": 0.0, "mean": float("nan"), "median": float("nan"), "q25": float("nan"), "q75": float("nan")}
    arr = np.asarray(vals, dtype=float)
    return {
        "n": float(arr.size),
        "mean": float(np.mean(arr)),
        "median": float(np.median(arr)),
        "q25": float(np.percentile(arr, 25)),
        "q75": float(np.percentile(arr, 75)),
    }


__all__ = [
    "export_ehram_trial_summary",
    "iter_ehram_trial_metric_rows",
    "summarize_immobile_jitter",
]
