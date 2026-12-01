"""Compare / tune OEM open-field ambulation knobs vs AnyMaze ``Open field`` tab.

Join: ``sample key.xlsx`` (ID → test run) × ``Full HuT Het Behavior Data.xlsx``.
Pose: SuperAnimal H5 + floor quads (px→cm via mean floor side / 40 cm).

Example (PowerShell)::

    uv run --with openpyxl python scripts/tune_of_anymaze_ambulation.py --pilot 40
    uv run --with openpyxl python scripts/tune_of_anymaze_ambulation.py --pilot 40 --grid-move
    uv run --with openpyxl python scripts/tune_of_anymaze_ambulation.py `
      --pilot 40 --start 20 --stop 10 --grid-bout --grid-smooth

Requires ``openpyxl`` for the workbooks (``uv run --with openpyxl`` or declare in pyproject).
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import sys
import time
from dataclasses import asdict, dataclass
from pathlib import Path

import cv2
import numpy as np
import pandas as pd

from maze.cli.of_mask_video import vertices_for_video
from maze.pipeline.open_field.dlc_h5 import MOUSE_CENTER, bodypart_xy_likelihood, read_pose_table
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
    distance_to_quad_edge,
    frame_speeds_px_s,
    moving_mask,
    path_and_steps,
    prepare_of_track,
)
def _bout_count(mask: np.ndarray) -> int:
    m = np.asarray(mask, dtype=bool).reshape(-1)
    if m.size == 0:
        return 0
    prev = np.concatenate([[False], m[:-1]])
    return int(np.sum(m & ~prev))


ARENA_CM = 40.0


@dataclass(frozen=True)
class MoveKnobs:
    move_start_speed_px_s: float = DEFAULT_MOVE_START_SPEED_PX_S
    move_stop_speed_px_s: float = DEFAULT_MOVE_STOP_SPEED_PX_S
    move_entry_debounce_frames: int = DEFAULT_MOVE_ENTRY_DEBOUNCE_FRAMES
    move_exit_debounce_frames: int = DEFAULT_MOVE_EXIT_DEBOUNCE_FRAMES
    move_speed_median_window: int = DEFAULT_MOVE_SPEED_MEDIAN_WINDOW
    min_bout_frames: int = DEFAULT_MIN_BOUT_FRAMES
    inter_bout_gap_frames: int = DEFAULT_INTER_BOUT_GAP_FRAMES
    trace_smooth_window: int = DEFAULT_TRACE_SMOOTH_WINDOW
    thigmotaxis_band_px: float = DEFAULT_THIGMOTAXIS_BAND_PX
    likelihood_min: float = DEFAULT_LIKELIHOOD_MIN
    max_gap_frames: int = DEFAULT_MAX_GAP_FRAMES

    @property
    def tag(self) -> str:
        return (
            f"start{self.move_start_speed_px_s:g}_stop{self.move_stop_speed_px_s:g}"
            f"_deb{self.move_entry_debounce_frames}-{self.move_exit_debounce_frames}"
            f"_minb{self.min_bout_frames}_gap{self.inter_bout_gap_frames}"
            f"_med{self.move_speed_median_window}_sm{self.trace_smooth_window}"
            f"_thig{self.thigmotaxis_band_px:g}"
        )


def _load_anymaze_join(
    *,
    behavior_xlsx: Path,
    sample_key_xlsx: Path,
) -> pd.DataFrame:
    try:
        import openpyxl
    except ImportError as e:
        raise SystemExit(
            "openpyxl required. Run: uv run --with openpyxl python scripts/tune_of_anymaze_ambulation.py … "
            "or add openpyxl to the project extras."
        ) from e

    wb = openpyxl.load_workbook(sample_key_xlsx, read_only=True, data_only=True)
    key_rows = list(wb.active.iter_rows(values_only=True))
    wb.close()
    maps: dict[int, int] = {}
    started = False
    for r in key_rows:
        if r and r[0] == "ID":
            started = True
            continue
        if not started or not r or r[0] is None or r[4] is None:
            continue
        maps[int(r[0])] = int(r[4])

    wb = openpyxl.load_workbook(behavior_xlsx, read_only=True, data_only=True)
    of = list(wb["Open field"].iter_rows(values_only=True))
    wb.close()
    rows = []
    for r in of[1:]:
        if not r or r[0] is None:
            continue
        aid = int(r[0])
        if aid not in maps:
            continue

        def _f(v):
            return float(v) if isinstance(v, (int, float)) else float("nan")

        rows.append(
            {
                "animal_id": aid,
                "test_run": maps[aid],
                "video_id": f"Test {maps[aid]}",
                "am_distance_m": _f(r[4]),
                "am_avg_speed_mps": _f(r[5]),
                "am_max_speed_mps": _f(r[6]),
                "am_time_immobile_s": _f(r[10]),
                "am_mobile_ep": _f(r[11]),
                "am_immobile_ep": _f(r[12]),
                "am_pct_center": _f(r[13]),
                "am_pct_edge": _f(r[14]),
                "am_pct_corners": _f(r[15]),
                "am_thigmotaxis": _f(r[16]),
            }
        )
    return pd.DataFrame(rows)


def _quad_px_per_cm(quad_csv: Path) -> dict[str, float]:
    out: dict[str, float] = {}
    with quad_csv.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            xs = [float(row[f"x{i}"]) for i in range(4)]
            ys = [float(row[f"y{i}"]) for i in range(4)]
            sides = [
                math.hypot(xs[(i + 1) % 4] - xs[i], ys[(i + 1) % 4] - ys[i]) for i in range(4)
            ]
            out[row["video_stem"]] = float(np.mean(sides)) / ARENA_CM
    return out


def _discover_h5(h5_dir: Path, video_id: str) -> Path:
    matches = sorted(h5_dir.glob(f"{video_id}_superanimal*.h5"))
    if not matches:
        raise FileNotFoundError(f"no H5 for {video_id} in {h5_dir}")
    return matches[0]


def _video_fps(video_path: Path) -> float:
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise FileNotFoundError(video_path)
    try:
        fps = float(cap.get(cv2.CAP_PROP_FPS))
    finally:
        cap.release()
    if not (1.0 < fps < 240.0):
        raise ValueError(f"{video_path} fps={fps}")
    return fps


@dataclass
class PreparedVideo:
    video_id: str
    animal_id: int
    fps: float
    duration_s: float
    px_per_cm: float
    xy_raw: np.ndarray
    lik_raw: np.ndarray
    xy_p: np.ndarray
    trusted: np.ndarray
    floor: np.ndarray | None
    am: dict
    smooth_window: int

    def reprep(self, knobs: MoveKnobs) -> None:
        """Re-run OEM gap-fill / smooth when ``trace_smooth_window`` (etc.) changes."""
        if (
            knobs.trace_smooth_window == self.smooth_window
            and self.xy_p is not None
            and self.trusted is not None
        ):
            return
        self.xy_p, self.trusted, _ = prepare_of_track(
            self.xy_raw,
            self.lik_raw,
            likelihood_min=knobs.likelihood_min,
            interpolate_gaps=DEFAULT_INTERPOLATE_GAPS,
            max_gap_frames=knobs.max_gap_frames,
            trace_smooth=DEFAULT_TRACE_SMOOTH,
            trace_smooth_window=knobs.trace_smooth_window,
        )
        self.smooth_window = int(knobs.trace_smooth_window)


def prepare_video(
    row: pd.Series,
    *,
    h5_dir: Path,
    video_dir: Path,
    quad_csv: Path,
    px_per_cm_map: dict[str, float],
    knobs: MoveKnobs,
) -> PreparedVideo:
    video_id = str(row["video_id"])
    h5 = _discover_h5(h5_dir, video_id)
    video_path = video_dir / f"{video_id}.mp4"
    df = read_pose_table(h5)
    xy, lik = bodypart_xy_likelihood(df, MOUSE_CENTER)
    fps = _video_fps(video_path) if video_path.is_file() else 30.0
    duration_s = len(df) / fps
    floor = None
    try:
        floor = vertices_for_video(quad_csv, video_id, allow_review=True)
    except Exception:
        floor = None
    ppc = float(px_per_cm_map.get(video_id, float("nan")))
    am = {k: float(row[k]) for k in row.index if str(k).startswith("am_")}
    prep = PreparedVideo(
        video_id=video_id,
        animal_id=int(row["animal_id"]),
        fps=fps,
        duration_s=duration_s,
        px_per_cm=ppc,
        xy_raw=xy,
        lik_raw=lik,
        xy_p=np.empty(0),
        trusted=np.empty(0, dtype=bool),
        floor=floor,
        am=am,
        smooth_window=-1,
    )
    prep.reprep(knobs)
    return prep


def score_prepared(prep: PreparedVideo, knobs: MoveKnobs) -> dict:
    prep.reprep(knobs)
    path_px, step = path_and_steps(prep.xy_p, prep.trusted)
    moving = moving_mask(
        step,
        prep.trusted,
        fps=prep.fps,
        start_speed_px_s=knobs.move_start_speed_px_s,
        stop_speed_px_s=knobs.move_stop_speed_px_s,
        entry_debounce_frames=knobs.move_entry_debounce_frames,
        exit_debounce_frames=knobs.move_exit_debounce_frames,
        speed_median_window_frames=knobs.move_speed_median_window,
        min_bout_frames=knobs.min_bout_frames,
        inter_bout_gap_frames=knobs.inter_bout_gap_frames,
    )
    speed = frame_speeds_px_s(prep.xy_p, prep.trusted, prep.fps)
    scored = prep.trusted & np.isfinite(step)
    immobile_frac = float(np.mean(~moving[scored])) if scored.any() else float("nan")
    # Wall-clock immobile proxy (matches AnyMaze time better than trusted-only)
    time_immobile_s = float((~moving & prep.trusted).sum() / prep.fps)
    move_duration_s = float(moving.sum() / prep.fps)
    mobile_ep = _bout_count(moving)
    ppc = prep.px_per_cm
    distance_m = float(path_px / ppc / 100.0) if np.isfinite(ppc) and ppc > 0 else float("nan")
    avg_speed_mps = distance_m / prep.duration_s if prep.duration_s > 0 else float("nan")
    finite = speed[np.isfinite(speed) & prep.trusted]
    max_speed_mps = float(np.max(finite) / ppc / 100.0) if finite.size and np.isfinite(ppc) else float("nan")

    thig = float("nan")
    if prep.floor is not None and np.isfinite(ppc):
        dist = distance_to_quad_edge(prep.xy_p, prep.floor)
        ok = prep.trusted & np.isfinite(dist)
        if ok.any():
            thig = float(np.mean(dist[ok] <= knobs.thigmotaxis_band_px) * 100.0)

    am = prep.am
    out = {
        "animal_id": prep.animal_id,
        "video_id": prep.video_id,
        "knob_tag": knobs.tag,
        "duration_s": prep.duration_s,
        "px_per_cm": ppc,
        "our_distance_m": distance_m,
        "our_avg_speed_mps": avg_speed_mps,
        "our_max_speed_mps": max_speed_mps,
        "our_time_immobile_s": time_immobile_s,
        "our_immobility_frac": immobile_frac,
        "our_move_duration_s": move_duration_s,
        "our_mobile_ep": mobile_ep,
        "our_thigmotaxis_pct": thig,
        **{k: am[k] for k in am},
    }
    # ratios / errors
    for ours, am_key in (
        ("our_distance_m", "am_distance_m"),
        ("our_avg_speed_mps", "am_avg_speed_mps"),
        ("our_max_speed_mps", "am_max_speed_mps"),
        ("our_time_immobile_s", "am_time_immobile_s"),
        ("our_mobile_ep", "am_mobile_ep"),
        ("our_thigmotaxis_pct", "am_thigmotaxis"),
    ):
        a = out[am_key]
        o = out[ours]
        out[f"ratio_{ours}"] = (o / a) if (isinstance(a, float) and a and np.isfinite(a) and np.isfinite(o)) else float("nan")
        out[f"err_{ours}"] = (o - a) if (np.isfinite(o) and np.isfinite(a)) else float("nan")
    return out


def summarize(df: pd.DataFrame) -> dict:
    metrics = [
        ("distance_m", "our_distance_m", "am_distance_m"),
        ("avg_speed_mps", "our_avg_speed_mps", "am_avg_speed_mps"),
        ("max_speed_mps", "our_max_speed_mps", "am_max_speed_mps"),
        ("time_immobile_s", "our_time_immobile_s", "am_time_immobile_s"),
        ("mobile_ep", "our_mobile_ep", "am_mobile_ep"),
        ("thigmotaxis", "our_thigmotaxis_pct", "am_thigmotaxis"),
    ]
    summary: dict = {"n": int(len(df)), "knob_tag": str(df["knob_tag"].iloc[0]) if len(df) else None}
    for name, ocol, acol in metrics:
        o = df[ocol].to_numpy(dtype=float)
        a = df[acol].to_numpy(dtype=float)
        m = np.isfinite(o) & np.isfinite(a)
        if not m.any():
            summary[name] = None
            continue
        oo, aa = o[m], a[m]
        corr = float(np.corrcoef(oo, aa)[0, 1]) if m.sum() > 2 else float("nan")
        summary[name] = {
            "pearson_r": corr,
            "median_ratio": float(np.median(oo / aa)),
            "mae": float(np.mean(np.abs(oo - aa))),
            "our_median": float(np.median(oo)),
            "am_median": float(np.median(aa)),
        }
    return summary


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--behavior-xlsx",
        type=Path,
        default=Path(r"D:\Open Field Frailty\Full HuT Het Behavior Data.xlsx"),
    )
    p.add_argument(
        "--sample-key-xlsx",
        type=Path,
        default=Path(r"D:\Open Field Frailty\sample key.xlsx"),
    )
    p.add_argument(
        "--h5-dir",
        type=Path,
        default=Path(r"D:\Open Field Frailty\Open Field - superanimal"),
    )
    p.add_argument(
        "--video-dir",
        type=Path,
        default=Path(r"D:\Open Field Frailty\Open Field - mp4"),
    )
    p.add_argument(
        "--quad-csv",
        type=Path,
        default=Path(r"D:\DeepLabCut\of_frailty\floor_quads\floor_quads.csv"),
    )
    p.add_argument(
        "--out-dir",
        type=Path,
        default=Path("of_rear_classifier/runs/anymaze_ambulation"),
    )
    p.add_argument("--pilot", type=int, default=40, help="first N joined animals (0=all)")
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--grid-move", action="store_true", help="sweep start/stop speeds after baseline")
    p.add_argument(
        "--grid-bout",
        action="store_true",
        help="sweep min_bout_frames × inter_bout_gap_frames (keeps start/stop/smooth)",
    )
    p.add_argument(
        "--grid-smooth",
        action="store_true",
        help="sweep trace_smooth_window for path-length (re-preps tracks)",
    )
    p.add_argument("--start", type=float, default=DEFAULT_MOVE_START_SPEED_PX_S)
    p.add_argument("--stop", type=float, default=DEFAULT_MOVE_STOP_SPEED_PX_S)
    p.add_argument("--smooth-window", type=int, default=DEFAULT_TRACE_SMOOTH_WINDOW)
    p.add_argument("--min-bout-frames", type=int, default=DEFAULT_MIN_BOUT_FRAMES)
    p.add_argument("--inter-bout-gap-frames", type=int, default=DEFAULT_INTER_BOUT_GAP_FRAMES)
    args = p.parse_args(argv)

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    join = _load_anymaze_join(behavior_xlsx=args.behavior_xlsx, sample_key_xlsx=args.sample_key_xlsx)
    join = join.sort_values(["test_run", "animal_id"]).reset_index(drop=True)
    if args.pilot and args.pilot > 0:
        join = join.head(int(args.pilot)).copy()
    print(f"pilot n={len(join)}", flush=True)

    px_map = _quad_px_per_cm(args.quad_csv)
    base = MoveKnobs(
        move_start_speed_px_s=args.start,
        move_stop_speed_px_s=args.stop,
        min_bout_frames=args.min_bout_frames,
        inter_bout_gap_frames=args.inter_bout_gap_frames,
        trace_smooth_window=args.smooth_window,
    )

    t0 = time.perf_counter()
    prepared: list[PreparedVideo] = []
    for i, (_, row) in enumerate(join.iterrows(), start=1):
        print(f"[{i}/{len(join)}] prepare {row['video_id']}…", flush=True)
        prepared.append(
            prepare_video(
                row,
                h5_dir=args.h5_dir,
                video_dir=args.video_dir,
                quad_csv=args.quad_csv,
                px_per_cm_map=px_map,
                knobs=base,
            )
        )
    print(f"prepared {len(prepared)} in {time.perf_counter()-t0:.1f}s", flush=True)

    def run_knobs(knobs: MoveKnobs) -> tuple[pd.DataFrame, dict]:
        rows = [score_prepared(prep, knobs) for prep in prepared]
        df = pd.DataFrame(rows)
        return df, summarize(df)

    def _score_ambulation(sm: dict) -> float:
        """Lower is better: immobile + mobile-ep + distance ratio (log)."""
        imm = sm["time_immobile_s"]
        mob = sm["mobile_ep"]
        dist = sm["distance_m"]
        return (
            imm["mae"] / max(imm["am_median"], 1.0)
            + mob["mae"] / max(mob["am_median"], 1.0)
            + abs(math.log(max(dist["median_ratio"], 1e-6)))
        )

    def _print_sm(label: str, sm: dict, score: float) -> None:
        imm, mob, dist = sm["time_immobile_s"], sm["mobile_ep"], sm["distance_m"]
        print(
            f"{label} "
            f"imm_mae={imm['mae']:.1f} imm_ratio={imm['median_ratio']:.3f} "
            f"mob_mae={mob['mae']:.1f} mob_ratio={mob['median_ratio']:.3f} "
            f"dist_ratio={dist['median_ratio']:.3f} dist_r={dist['pearson_r']:.3f} "
            f"score={score:.3f}",
            flush=True,
        )

    detail, summary = run_knobs(base)
    detail_path = out_dir / f"compare_detail_{base.tag}.csv"
    detail.to_csv(detail_path, index=False)
    summary_path = out_dir / f"compare_summary_{base.tag}.json"
    summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2), flush=True)
    print(f"wrote {detail_path}", flush=True)

    if args.grid_move:
        starts = [8.0, 12.0, 16.0, 20.0, 24.0, 32.0]
        grid_rows = []
        best = None
        for start in starts:
            stop = start / 2.0
            knobs = MoveKnobs(
                move_start_speed_px_s=start,
                move_stop_speed_px_s=stop,
                min_bout_frames=base.min_bout_frames,
                inter_bout_gap_frames=base.inter_bout_gap_frames,
                trace_smooth_window=base.trace_smooth_window,
            )
            df, sm = run_knobs(knobs)
            df.to_csv(out_dir / f"compare_detail_{knobs.tag}.csv", index=False)
            score = _score_ambulation(sm)
            grid_rows.append({"score": score, **sm})
            _print_sm(f"grid-move start={start:g} stop={stop:g}", sm, score)
            if best is None or score < best[0]:
                best = (score, knobs, sm)
        (out_dir / "grid_move_summaries.json").write_text(json.dumps(grid_rows, indent=2), encoding="utf-8")
        assert best is not None
        (out_dir / "grid_move_best.json").write_text(
            json.dumps({"score": best[0], "knobs": asdict(best[1]), "summary": best[2]}, indent=2),
            encoding="utf-8",
        )
        print(f"best move → score={best[0]:.3f} knobs={best[1].tag}", flush=True)

    if args.grid_bout:
        # Refine around prior winner min_bout≈30 × gap≈60 (no path-spike filter).
        min_bouts = [20, 25, 30, 35, 40]
        gaps = [45, 50, 60, 75]
        grid_rows = []
        best = None
        for min_b in min_bouts:
            for gap in gaps:
                knobs = MoveKnobs(
                    move_start_speed_px_s=base.move_start_speed_px_s,
                    move_stop_speed_px_s=base.move_stop_speed_px_s,
                    min_bout_frames=min_b,
                    inter_bout_gap_frames=gap,
                    trace_smooth_window=base.trace_smooth_window,
                )
                df, sm = run_knobs(knobs)
                df.to_csv(out_dir / f"compare_detail_{knobs.tag}.csv", index=False)
                score = _score_ambulation(sm)
                grid_rows.append({"score": score, "min_bout": min_b, "gap": gap, **sm})
                _print_sm(f"grid-bout min={min_b} gap={gap}", sm, score)
                if best is None or score < best[0]:
                    best = (score, knobs, sm)
        (out_dir / "grid_bout_refine_summaries.json").write_text(
            json.dumps(grid_rows, indent=2), encoding="utf-8"
        )
        assert best is not None
        (out_dir / "grid_bout_refine_best.json").write_text(
            json.dumps({"score": best[0], "knobs": asdict(best[1]), "summary": best[2]}, indent=2),
            encoding="utf-8",
        )
        # Keep legacy filename in sync with latest bout winner.
        (out_dir / "grid_bout_best.json").write_text(
            json.dumps({"score": best[0], "knobs": asdict(best[1]), "summary": best[2]}, indent=2),
            encoding="utf-8",
        )
        print(f"best bout → score={best[0]:.3f} knobs={best[1].tag}", flush=True)
        # Carry bout winners into a later --grid-smooth in the same process.
        base = MoveKnobs(
            move_start_speed_px_s=best[1].move_start_speed_px_s,
            move_stop_speed_px_s=best[1].move_stop_speed_px_s,
            min_bout_frames=best[1].min_bout_frames,
            inter_bout_gap_frames=best[1].inter_bout_gap_frames,
            trace_smooth_window=best[1].trace_smooth_window,
            move_entry_debounce_frames=best[1].move_entry_debounce_frames,
            move_exit_debounce_frames=best[1].move_exit_debounce_frames,
            move_speed_median_window=best[1].move_speed_median_window,
            thigmotaxis_band_px=best[1].thigmotaxis_band_px,
            likelihood_min=best[1].likelihood_min,
            max_gap_frames=best[1].max_gap_frames,
        )

    if args.grid_smooth:
        windows = [3, 5, 7, 9, 11, 15]
        grid_rows = []
        best = None
        for w in windows:
            knobs = MoveKnobs(
                move_start_speed_px_s=base.move_start_speed_px_s,
                move_stop_speed_px_s=base.move_stop_speed_px_s,
                min_bout_frames=base.min_bout_frames,
                inter_bout_gap_frames=base.inter_bout_gap_frames,
                trace_smooth_window=w,
                move_entry_debounce_frames=base.move_entry_debounce_frames,
                move_exit_debounce_frames=base.move_exit_debounce_frames,
                move_speed_median_window=base.move_speed_median_window,
                thigmotaxis_band_px=base.thigmotaxis_band_px,
                likelihood_min=base.likelihood_min,
                max_gap_frames=base.max_gap_frames,
            )
            df, sm = run_knobs(knobs)
            df.to_csv(out_dir / f"compare_detail_{knobs.tag}.csv", index=False)
            score = _score_ambulation(sm)
            grid_rows.append({"score": score, "smooth_window": w, **sm})
            _print_sm(f"grid-smooth w={w}", sm, score)
            if best is None or score < best[0]:
                best = (score, knobs, sm)
        (out_dir / "grid_smooth_summaries.json").write_text(json.dumps(grid_rows, indent=2), encoding="utf-8")
        assert best is not None
        (out_dir / "grid_smooth_best.json").write_text(
            json.dumps({"score": best[0], "knobs": asdict(best[1]), "summary": best[2]}, indent=2),
            encoding="utf-8",
        )
        print(f"best smooth → score={best[0]:.3f} knobs={best[1].tag}", flush=True)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
