"""PI dual-export helpers for open-field frailty (AnyMaze sidecar + OEM tables).

Output A follows Parks/Whitehead #7 as a single rearing frequency
(supported + unsupported counts; grooming excluded). Output B splits into a
condensed Parks/Whitehead FI table and a full ambulation/ethogram table.
"""

from __future__ import annotations

import hashlib
import json
import math
import shutil
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

import numpy as np
import pandas as pd

from maze.pipeline.open_field.features import (
    DEFAULT_INTER_BOUT_GAP_FRAMES,
    DEFAULT_INTERPOLATE_GAPS,
    DEFAULT_LIKELIHOOD_MIN,
    DEFAULT_MAX_GAP_FRAMES,
    DEFAULT_MIN_BOUT_FRAMES,
    DEFAULT_MOVE_ENTRY_DEBOUNCE_FRAMES,
    DEFAULT_MOVE_EXIT_DEBOUNCE_FRAMES,
    DEFAULT_MOVE_SPEED_MEDIAN_WINDOW,
    DEFAULT_MOVE_START_SPEED_PX_S,
    DEFAULT_MOVE_STOP_SPEED_PX_S,
    DEFAULT_THIGMOTAXIS_BAND_PX,
    DEFAULT_TRACE_SMOOTH,
    DEFAULT_TRACE_SMOOTH_WINDOW,
)

ARENA_CM = 40.0
METHODS_FILENAME = "METHODS_sturman_of_rear.md"
OEM_A_REAR_COUNT = "oem_rearing_frequency"
OEM_A_REAR_TIME = "oem_rearing_time_s"
# AnyMaze Open field: col 17 = Thigmotaxis, 18–20 blank, then legend merges.
OUTPUT_A_COUNT_COL = 18  # Excel column R
OUTPUT_A_TIME_COL = 19  # Excel column S

PARKS_FI_COLUMNS = [
    "animal_id",
    "video_id",
    "test_run",
    "genotype",
    "sex",
    "age_group",
    "bin_index",
    "t0_s",
    "t1_s",
    "bin_duration_s",
    "path_length_cm",
    "max_move_bout_distance_cm",
    "move_duration_s",
    "percent_time_moving",
    "meander_deg_per_cm",
    "mean_speed_cms",
    "rearing_frequency",
    "body_weight_g",
]

FULL_SESSION_EXTRA_COLUMNS = [
    "bin_width_s",
    "frac_moving",
    "mean_active_speed_cms",
    "immobility_frac",
    "thigmotaxis_frac",
    "supported_count",
    "unsupported_count",
    "grooming_count",
    "supported_time_s",
    "unsupported_time_s",
    "grooming_time_s",
    "rearing_time_s",
    "frac_interpolated",
    "n_trusted",
    "n_frames",
    "session_duration_s",
    "px_per_cm",
    "px_per_cm_quad",
    "pred_tag",
    "post",
    "recipe_tag",
]

METHODS_BLURB = """# Methods

## Open-field performance metrics and automated rearing

Locomotor performance metrics followed the seven video-derived items of the
Parks and Whitehead performance-based frailty battery (Parks et al., 2012;
Whitehead et al., 2014). Each open-field video was partitioned into successive
time bins of at most 10 min (configurable); a final partial bin was retained when
its duration was at least 1 min (configurable), otherwise discarded. Export tables
use one row per bin (`bin_index`, `t0_s`, `t1_s`, `bin_duration_s`). For each bin
we quantified: (i) total distance moved; (ii) maximal distance moved between
bouts of inactivity; (iii) total duration of movement; (iv) percent of time spent
moving; (v) meander (absolute heading change per unit distance on moving
steps only, each turn wrapped to 0°–180°, same movement hysteresis as path
length); (vi) average
velocity; and (vii) rearing frequency. Body weight (item viii in the published
eight-item index) was recorded separately on a scale and is not derived from
video. Distance and velocity were expressed in centimetres after scaling the
top-view track to the 40 × 40 cm arena. Because the camera mount was fixed
across sessions, a single cohort scale (pixels per centimetre) was taken as
the median mean floor-side length from per-video floor quadrilaterals;
per-video quads were retained only for spatial gates (e.g. thigmotaxis).
Path length was computed from centroid steps on frames classified as moving
only, so sub-threshold pose jitter during immobility did not inflate distance.

Pose was estimated from overhead video with a SuperAnimal top-view mouse model
(Ye et al., 2024). Moving versus immobile epochs were obtained with a dual
speed-threshold hysteresis (enter-moving / exit-moving), brief debounce, a
minimum bout duration, and merging of short inter-bout gaps, following common
open-field tracking practice rather than a commercial Behaviour Recognition
module.

Rearing was scored with a supervised multilayer perceptron following the
open-field recipe of Sturman et al. (2020): skeletal features from markerless
pose, integrated over a short temporal window, with framewise classes None,
Supported, Unsupported, and Grooming. We first trained the network on the
publicly released Sturman open-field annotations (same four classes). Predictions
from that open model were then applied to our HuT-model aged-animal open-field
videos (SuperAnimal top-view pose) and used as a reference for human-in-the-loop
labeling of a representative session subset (same class set; two scorers when
available). We next fine-tuned the network on those labels for final cohort
predictions, treating unscored frames as None during fine-tuning. Deployed
predictions used argmax over the four classes, then a ±5-frame majority filter
(SmoothLabel / DLCAnalyzer post-processing) before bout counting. For the
Parks/Whitehead rearing-frequency item, supported and unsupported bouts were
summed; grooming was retained as a separate ethogram class and was not entered
into that frailty item.

## References

Parks, R. J., Fares, E., Macdonald, J. K., Ernst, M. C., Sinal, C. J.,
Rockwood, K., & Howlett, S. E. (2012). A procedure for creating a frailty index
based on deficit accumulation in aging mice. *The Journals of Gerontology:
Series A*, *67*(3), 217–227. https://doi.org/10.1093/gerona/glr193

Sturman, O., von Ziegler, L., Schläppi, C., Akyol, F., Privitera, M.,
Slominski, D., Grimm, C., Thieren, L., Zerbi, V., Grewe, B., & Bohacek, J.
(2020). Deep learning-based behavioral analysis reaches human accuracy and is
capable of outperforming commercial solutions. *Neuropsychopharmacology*,
*45*(11), 1942–1952. https://doi.org/10.1038/s41386-020-0776-y

Whitehead, J. C., Hildebrand, B. A., Sun, M., Rockwood, M. R., Rose, R. A.,
Rockwood, K., & Howlett, S. E. (2014). A clinical frailty index in aging mice:
Comparisons with frailty index data in humans. *The Journals of Gerontology:
Series A*, *69*(6), 621–632. https://doi.org/10.1093/gerona/glt136

Ye, S., Lauer, J., Zhou, M., Mathis, A., & Mathis, M. W. (2024). SuperAnimal
pretrained pose estimation models for behavioral analysis. *Nature
Communications*, *15*, 5165. https://doi.org/10.1038/s41467-024-48792-2
"""


@dataclass(frozen=True)
class AmbulationKnobs:
    move_start_speed_px_s: float = DEFAULT_MOVE_START_SPEED_PX_S
    move_stop_speed_px_s: float = DEFAULT_MOVE_STOP_SPEED_PX_S
    move_entry_debounce_frames: int = DEFAULT_MOVE_ENTRY_DEBOUNCE_FRAMES
    move_exit_debounce_frames: int = DEFAULT_MOVE_EXIT_DEBOUNCE_FRAMES
    move_speed_median_window: int = DEFAULT_MOVE_SPEED_MEDIAN_WINDOW
    min_bout_frames: int = DEFAULT_MIN_BOUT_FRAMES
    inter_bout_gap_frames: int = DEFAULT_INTER_BOUT_GAP_FRAMES
    likelihood_min: float = DEFAULT_LIKELIHOOD_MIN
    max_gap_frames: int = DEFAULT_MAX_GAP_FRAMES
    trace_smooth_window: int = DEFAULT_TRACE_SMOOTH_WINDOW
    thigmotaxis_band_px: float = DEFAULT_THIGMOTAXIS_BAND_PX
    interpolate_gaps: bool = DEFAULT_INTERPOLATE_GAPS
    trace_smooth: bool = DEFAULT_TRACE_SMOOTH
    bin_width_s: float = 600.0
    min_bin_duration_s: float = 60.0
    arena_cm: float = ARENA_CM


def require_openpyxl():
    try:
        import openpyxl
    except ImportError as e:
        raise ImportError(
            "openpyxl required for Excel exports. "
            "Declare it via `uv sync --extra dev` (or `uv run --with openpyxl …`)."
        ) from e
    return openpyxl


def load_sample_key(sample_key_xlsx: Path) -> pd.DataFrame:
    """Rows: animal_id, genotype, sex, age_group, test_run, video_id."""
    openpyxl = require_openpyxl()
    wb = openpyxl.load_workbook(sample_key_xlsx, read_only=True, data_only=True)
    key_rows = list(wb.active.iter_rows(values_only=True))
    wb.close()
    rows: list[dict[str, Any]] = []
    started = False
    for r in key_rows:
        if r and r[0] == "ID":
            started = True
            continue
        if not started or not r or r[0] is None or r[4] is None:
            continue
        test_run = int(r[4])
        rows.append(
            {
                "animal_id": int(r[0]),
                "genotype": r[1],
                "sex": r[2],
                "age_group": r[3],
                "test_run": test_run,
                "video_id": f"Test {test_run}",
            }
        )
    return pd.DataFrame(rows)


def load_rear_bout_table(
    rear_bout_csv: Path,
    *,
    pred_tag: str,
    post: str,
) -> pd.DataFrame:
    """Per-video Sturman bout summary from ``rescore_preds_smooth`` detail CSV."""
    detail = pd.read_csv(rear_bout_csv)
    needed = {
        "video_id",
        "pred_tag",
        "post",
        "supported_count_pred",
        "unsupported_count_pred",
        "grooming_count_pred",
        "supported_time_pred_s",
        "unsupported_time_pred_s",
        "grooming_time_pred_s",
    }
    missing = needed - set(detail.columns)
    if missing:
        raise ValueError(f"{rear_bout_csv} missing columns: {sorted(missing)}")
    sub = detail[(detail["pred_tag"] == pred_tag) & (detail["post"] == post)].copy()
    if sub.empty:
        raise ValueError(f"no rows for pred_tag={pred_tag!r} post={post!r} in {rear_bout_csv}")
    if sub["video_id"].duplicated().any():
        raise ValueError(f"duplicate video_id for pred_tag={pred_tag!r} post={post!r}")
    out = pd.DataFrame(
        {
            "video_id": sub["video_id"].astype(str),
            "supported_count": sub["supported_count_pred"].astype(int),
            "unsupported_count": sub["unsupported_count_pred"].astype(int),
            "grooming_count": sub["grooming_count_pred"].astype(int),
            "supported_time_s": sub["supported_time_pred_s"].astype(float),
            "unsupported_time_s": sub["unsupported_time_pred_s"].astype(float),
            "grooming_time_s": sub["grooming_time_pred_s"].astype(float),
        }
    )
    out["rearing_frequency"] = out["supported_count"] + out["unsupported_count"]
    out["rearing_time_s"] = out["supported_time_s"] + out["unsupported_time_s"]
    out["pred_tag"] = pred_tag
    out["post"] = post
    return out.reset_index(drop=True)


def parks_rearing_from_ethogram(row: Mapping[str, Any]) -> tuple[int, float]:
    """Parks #7: supported + unsupported (grooming excluded)."""
    count = int(row["supported_count"]) + int(row["unsupported_count"])
    time_s = float(row["supported_time_s"]) + float(row["unsupported_time_s"])
    return count, time_s


def _bout_count(mask: np.ndarray) -> int:
    m = np.asarray(mask, dtype=bool).reshape(-1)
    if m.size == 0:
        return 0
    prev = np.concatenate([[False], m[:-1]])
    return int(np.sum(m & ~prev))


def rear_ethogram_in_time_window(
    pred_csv: Path,
    *,
    t0_s: float,
    t1_s: float,
    fps: float,
) -> dict[str, float]:
    """Supported / unsupported / grooming bout count + time inside ``[t0_s, t1_s)``.

    Pred CSVs store a ``frame`` column (center frames) and ``y_pred`` labels.
    """
    if not (fps > 0):
        raise ValueError(f"fps must be positive, got {fps}")
    df = pd.read_csv(pred_csv, keep_default_na=False)
    if "frame" not in df.columns or "y_pred" not in df.columns:
        raise ValueError(f"{pred_csv} missing frame/y_pred columns")
    frame = df["frame"].to_numpy(dtype=float)
    t = frame / float(fps)
    in_bin = (t >= float(t0_s)) & (t < float(t1_s))
    y = df["y_pred"].astype(str).to_numpy()
    out: dict[str, float] = {}
    for name in ("Supported", "Unsupported", "Grooming"):
        m = in_bin & (y == name)
        key = name.lower()
        out[f"{key}_count"] = float(_bout_count(m))
        out[f"{key}_time_s"] = float(np.sum(m)) / float(fps)
    out["rearing_frequency"] = out["supported_count"] + out["unsupported_count"]
    out["rearing_time_s"] = out["supported_time_s"] + out["unsupported_time_s"]
    return out


def quad_px_per_cm(quad_csv: Path, *, arena_cm: float = ARENA_CM) -> dict[str, float]:
    import csv

    out: dict[str, float] = {}
    with quad_csv.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            xs = [float(row[f"x{i}"]) for i in range(4)]
            ys = [float(row[f"y{i}"]) for i in range(4)]
            sides = [
                math.hypot(xs[(i + 1) % 4] - xs[i], ys[(i + 1) % 4] - ys[i]) for i in range(4)
            ]
            out[row["video_stem"]] = float(np.mean(sides)) / float(arena_cm)
    return out


def cohort_median_px_per_cm(
    quad_csv: Path,
    *,
    arena_cm: float = ARENA_CM,
    video_ids: Sequence[str] | None = None,
) -> float:
    """Median floor-side scale; optional subset (else all rows in the CSV)."""
    px_map = quad_px_per_cm(quad_csv, arena_cm=arena_cm)
    if video_ids is None:
        vals = [v for v in px_map.values() if np.isfinite(v) and v > 0]
    else:
        vals = []
        for vid in video_ids:
            v = px_map.get(vid)
            if v is not None and np.isfinite(v) and v > 0:
                vals.append(float(v))
    if not vals:
        raise ValueError(f"no finite px_per_cm values in {quad_csv}")
    return float(np.median(np.asarray(vals, dtype=np.float64)))


def write_methods_blurb(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(METHODS_BLURB, encoding="utf-8", newline="\n")
    return path


def write_output_a_excel(
    *,
    behavior_xlsx: Path,
    out_xlsx: Path,
    sample_key: pd.DataFrame,
    rear: pd.DataFrame,
    sheet_name: str = "Open field",
    count_col: int = OUTPUT_A_COUNT_COL,
    time_col: int = OUTPUT_A_TIME_COL,
) -> Path:
    """Copy AnyMaze workbook; write Parks-aligned oem rearing into Open field R/S."""
    openpyxl = require_openpyxl()
    from openpyxl.cell.cell import MergedCell

    out_xlsx.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(behavior_xlsx, out_xlsx)

    key_by_id = sample_key.set_index("animal_id")
    rear_by_video = rear.set_index("video_id")

    wb = openpyxl.load_workbook(out_xlsx)
    if sheet_name not in wb.sheetnames:
        wb.close()
        raise ValueError(f"{behavior_xlsx} missing sheet {sheet_name!r}")
    ws = wb[sheet_name]
    headers = [cell.value for cell in ws[1]]
    try:
        id_col = headers.index("ID") + 1
    except ValueError as e:
        wb.close()
        raise ValueError(f"{sheet_name} missing ID column") from e

    for col, label in ((count_col, OEM_A_REAR_COUNT), (time_col, OEM_A_REAR_TIME)):
        cell = ws.cell(1, col)
        if isinstance(cell, MergedCell):
            wb.close()
            raise ValueError(f"{sheet_name} header cell column {col} is merged; cannot write {label}")
        existing = cell.value
        if existing not in (None, "", label):
            wb.close()
            raise ValueError(
                f"{sheet_name} column {col} already has {existing!r}; expected empty or {label!r}"
            )
        cell.value = label

    for row_i in range(2, ws.max_row + 1):
        aid_raw = ws.cell(row_i, id_col).value
        if aid_raw is None:
            continue
        aid = int(aid_raw)
        if aid not in key_by_id.index:
            continue
        video_id = str(key_by_id.loc[aid, "video_id"])
        if video_id not in rear_by_video.index:
            continue
        r = rear_by_video.loc[video_id]
        freq, t_s = parks_rearing_from_ethogram(r)
        ws.cell(row_i, count_col, freq)
        ws.cell(row_i, time_col, float(t_s))

    wb.save(out_xlsx)
    wb.close()
    return out_xlsx


def aggregate_feature_bins_to_session(bins: pd.DataFrame) -> dict[str, float]:
    """Sum/mean Parks bin rows into one session row (px units)."""
    if bins.empty:
        return {}
    path = float(bins["path_length_px"].sum())
    move_dur = float(bins["move_duration_s"].sum())
    t0 = float(bins["t0_s"].min())
    t1 = float(bins["t1_s"].max())
    wall = max(t1 - t0, 0.0)
    n_trusted = float(bins["n_trusted"].sum())
    n_frames = float(bins["n_frames"].sum())
    # Duration-weighted means for fractions.
    widths = (bins["t1_s"] - bins["t0_s"]).astype(float).clip(lower=0.0)
    wsum = float(widths.sum()) if float(widths.sum()) > 0 else float("nan")

    def wmean(col: str) -> float:
        if not np.isfinite(wsum) or wsum <= 0:
            return float("nan")
        vals = bins[col].astype(float)
        ok = vals.notna() & widths.gt(0)
        if not ok.any():
            return float("nan")
        return float(np.average(vals[ok], weights=widths[ok]))

    meander_num = 0.0
    meander_den = 0.0
    for _, row in bins.iterrows():
        p = float(row["path_length_px"])
        m = float(row["meander_deg_per_px"])
        if np.isfinite(p) and np.isfinite(m) and p > 0:
            meander_num += m * p
            meander_den += p
    meander = meander_num / meander_den if meander_den > 0 else float("nan")

    return {
        "path_length_px": path,
        "max_move_bout_distance_px": float(bins["max_move_bout_distance_px"].max()),
        "move_duration_s": move_dur,
        "frac_moving": (move_dur / wall) if wall > 0 else float("nan"),
        "meander_deg_per_px": meander,
        "mean_speed_px_s": (path / wall) if wall > 0 else float("nan"),
        "mean_active_speed_px_s": wmean("mean_active_speed_px_s"),
        "immobility_frac": wmean("immobility_frac"),
        "thigmotaxis_frac": wmean("thigmotaxis_frac"),
        "frac_interpolated": (float(bins["frac_interpolated"].fillna(0).dot(bins["n_frames"])) / n_frames)
        if n_frames > 0
        else float("nan"),
        "n_frames": n_frames,
        "n_trusted": n_trusted,
        "session_duration_s": wall,
    }


def scale_session_px_to_cm(session: Mapping[str, float], px_per_cm: float) -> dict[str, float]:
    ppc = float(px_per_cm)
    if not np.isfinite(ppc) or ppc <= 0:
        return {
            "path_length_cm": float("nan"),
            "max_move_bout_distance_cm": float("nan"),
            "mean_speed_cms": float("nan"),
            "mean_active_speed_cms": float("nan"),
            "meander_deg_per_cm": float("nan"),
            "px_per_cm": ppc,
        }
    path_px = float(session.get("path_length_px", float("nan")))
    max_bout_px = float(session.get("max_move_bout_distance_px", float("nan")))
    mean_speed_px = float(session.get("mean_speed_px_s", float("nan")))
    mean_active_px = float(session.get("mean_active_speed_px_s", float("nan")))
    meander_px = float(session.get("meander_deg_per_px", float("nan")))
    return {
        "path_length_cm": path_px / ppc if np.isfinite(path_px) else float("nan"),
        "max_move_bout_distance_cm": max_bout_px / ppc if np.isfinite(max_bout_px) else float("nan"),
        "mean_speed_cms": mean_speed_px / ppc if np.isfinite(mean_speed_px) else float("nan"),
        "mean_active_speed_cms": mean_active_px / ppc if np.isfinite(mean_active_px) else float("nan"),
        "meander_deg_per_cm": meander_px * ppc if np.isfinite(meander_px) else float("nan"),
        "px_per_cm": ppc,
    }


def build_output_b_tables(
    *,
    sample_key: pd.DataFrame,
    ambulation_bins_by_video: Mapping[str, Sequence[Mapping[str, Any]]],
    recipe_tag: str,
    pred_tag: str,
    post: str,
    body_weight_by_animal: Mapping[int, float] | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return (Parks condensed, full) tables — **one row per time bin**.

    ``ambulation_bins_by_video[video_id]`` is a list of per-bin dicts that already
    include kinematics (cm) and ethogram counts for that window.
    """
    body_weight_by_animal = body_weight_by_animal or {}
    key = sample_key.copy()
    key["video_id"] = key["video_id"].astype(str)

    def _f(row: Mapping[str, Any], key_name: str) -> float:
        v = row.get(key_name, float("nan"))
        try:
            return float(v)  # type: ignore[arg-type]
        except (TypeError, ValueError):
            return float("nan")

    full_rows: list[dict[str, Any]] = []
    empty_amb: list[str] = []
    for _, r in key.iterrows():
        video_id = str(r["video_id"])
        bins = list(ambulation_bins_by_video.get(video_id, []))
        if not bins:
            empty_amb.append(video_id)
            continue
        animal_id = int(r["animal_id"])
        bw = body_weight_by_animal.get(animal_id, float("nan"))
        for amb in bins:
            frac = _f(amb, "frac_moving")
            full_rows.append(
                {
                    "animal_id": animal_id,
                    "video_id": video_id,
                    "test_run": int(r["test_run"]),
                    "genotype": r.get("genotype"),
                    "sex": r.get("sex"),
                    "age_group": r.get("age_group"),
                    "bin_index": int(amb.get("bin_index", 0)),
                    "t0_s": _f(amb, "t0_s"),
                    "t1_s": _f(amb, "t1_s"),
                    "bin_duration_s": _f(amb, "bin_duration_s"),
                    "bin_width_s": _f(amb, "bin_width_s"),
                    "path_length_cm": _f(amb, "path_length_cm"),
                    "max_move_bout_distance_cm": _f(amb, "max_move_bout_distance_cm"),
                    "move_duration_s": _f(amb, "move_duration_s"),
                    "percent_time_moving": (100.0 * frac) if np.isfinite(frac) else float("nan"),
                    "frac_moving": frac,
                    "meander_deg_per_cm": _f(amb, "meander_deg_per_cm"),
                    "mean_speed_cms": _f(amb, "mean_speed_cms"),
                    "mean_active_speed_cms": _f(amb, "mean_active_speed_cms"),
                    "immobility_frac": _f(amb, "immobility_frac"),
                    "thigmotaxis_frac": _f(amb, "thigmotaxis_frac"),
                    "supported_count": int(_f(amb, "supported_count") or 0),
                    "unsupported_count": int(_f(amb, "unsupported_count") or 0),
                    "grooming_count": int(_f(amb, "grooming_count") or 0),
                    "supported_time_s": _f(amb, "supported_time_s"),
                    "unsupported_time_s": _f(amb, "unsupported_time_s"),
                    "grooming_time_s": _f(amb, "grooming_time_s"),
                    "rearing_frequency": int(_f(amb, "rearing_frequency") or 0),
                    "rearing_time_s": _f(amb, "rearing_time_s"),
                    "body_weight_g": float(bw) if bw is not None else float("nan"),
                    "frac_interpolated": _f(amb, "frac_interpolated"),
                    "n_trusted": _f(amb, "n_trusted"),
                    "n_frames": _f(amb, "n_frames"),
                    "session_duration_s": _f(amb, "session_duration_s"),
                    "px_per_cm": _f(amb, "px_per_cm"),
                    "px_per_cm_quad": _f(amb, "px_per_cm_quad"),
                    "pred_tag": pred_tag,
                    "post": post,
                    "recipe_tag": recipe_tag,
                }
            )
    if empty_amb:
        print(
            f"warning: no ambulation bins for {len(empty_amb)} sample-key videos "
            f"(e.g. {empty_amb[:5]})",
            flush=True,
        )
    full = pd.DataFrame(full_rows)
    if full.empty:
        parks = pd.DataFrame(columns=PARKS_FI_COLUMNS)
        return parks, full
    parks = full.loc[:, [c for c in PARKS_FI_COLUMNS if c in full.columns]].copy()
    return parks, full


def build_output_b_table(
    *,
    sample_key: pd.DataFrame,
    ambulation_bins_by_video: Mapping[str, Sequence[Mapping[str, Any]]] | None = None,
    recipe_tag: str,
    pred_tag: str = "pooled_ft_fill",
    post: str = "smooth_5",
) -> pd.DataFrame:
    """Backward-compatible alias: full bin table only."""
    ambulation_bins_by_video = ambulation_bins_by_video or {}
    _, full = build_output_b_tables(
        sample_key=sample_key,
        ambulation_bins_by_video=ambulation_bins_by_video,
        recipe_tag=recipe_tag,
        pred_tag=pred_tag,
        post=post,
    )
    return full


def write_params_json(
    path: Path,
    *,
    knobs: AmbulationKnobs,
    pred_tag: str,
    post: str,
    recipe_tag: str,
    smooth_window: int,
    extra: Mapping[str, Any] | None = None,
) -> Path:
    payload: dict[str, Any] = {
        "recipe_tag": recipe_tag,
        "pred_tag": pred_tag,
        "post": post,
        "smooth_label_window": int(smooth_window),
        "ambulation": asdict(knobs),
        "parks_rearing_rule": "supported_count + unsupported_count (grooming excluded)",
        "path_length": "moving-only inbound steps on moving frames",
    }
    if extra:
        payload.update(dict(extra))
    raw = json.dumps(payload, sort_keys=True, indent=2)
    payload["params_hash"] = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8", newline="\n")
    return path


def write_cohort_info(
    path: Path,
    *,
    n_animals: int,
    recipe_tag: str,
    regen_cmd: str,
) -> Path:
    text = f"""# INFO — OF frailty PI cohort export

| Field | Value |
|-------|-------|
| **Status** | Packaging path (rearing may be placeholder until rater2 FT locks) |
| **Grain** | Session (one row per animal / video) |
| **Recipe** | `{recipe_tag}` |
| **n animals** | {n_animals} |
| **Regen** | `{regen_cmd}` |

## Artifacts

- `oem_parks_fi_session.csv` — condensed Parks/Whitehead video items (+ empty `body_weight_g`)
- `oem_of_full_session.csv` — full ambulation extras + Sturman ethogram + QC
- Output A Excel: `{OEM_A_REAR_COUNT}` / `{OEM_A_REAR_TIME}` in Open field columns R/S
  (copy only; never overwrites the source workbook)
- `METHODS_sturman_of_rear.md` — transplantable methods prose + references

Lit map: `docs/research/rodent_frailty_index_features.md` (Parks 2012; Whitehead 2014).
"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")
    return path


def default_export_dirname(*, today: date | None = None) -> str:
    d = today or date.today()
    return f"frailty_pi_{d.isoformat()}"


def iter_missing_videos(wanted: Sequence[str], have: Iterable[str]) -> list[str]:
    have_set = set(have)
    return [v for v in wanted if v not in have_set]
