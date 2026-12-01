"""Build PI dual exports for open-field frailty (AnyMaze sidecar + OEM tables).

Output A: non-destructive copy of AnyMaze Excel with Parks-aligned
``oem_rearing_frequency`` / ``oem_rearing_time_s`` in Open field columns R/S.

Output B: two CSVs (grain = time bin; typically 2 rows per ~20 min video) —
  * ``oem_parks_fi_session.csv`` — condensed Parks/Whitehead FI items + bin cols
  * ``oem_of_full_session.csv`` — ambulation + Sturman ethogram + QC per bin

Example (PowerShell)::

    uv sync --extra dev
    uv run maze-of-frailty-export `
      --out-dir "of_rear_classifier/runs/frailty_pi_dryrun" `
      --rear-bout-csv of_rear_classifier/runs/frailty_rear_pi/bout_detail_smooth5.csv `
      --pred-tag pooled_ft_fill --post smooth_5 `
      --sample-key-xlsx "D:/Open Field Frailty/sample key.xlsx" `
      --behavior-xlsx "D:/Open Field Frailty/Full HuT Het Behavior Data.xlsx" `
      --h5-dir "D:/Open Field Frailty/Open Field - superanimal" `
      --video-dir "D:/Open Field Frailty/Open Field - mp4" `
      --quad-csv "D:/DeepLabCut/of_frailty/floor_quads/floor_quads.csv" `
      --modes a,b

Lab paths are CLI args only — no drive-letter defaults in ``maze/``.
Mode ``b`` requires ``--h5-dir`` / ``--video-dir`` / ``--quad-csv`` so tables are filled.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

from maze.pipeline.open_field.frailty_export import (
    METHODS_FILENAME,
    AmbulationKnobs,
    build_output_b_tables,
    cohort_median_px_per_cm,
    default_export_dirname,
    load_rear_bout_table,
    load_sample_key,
    write_cohort_info,
    write_methods_blurb,
    write_output_a_excel,
    write_params_json,
)


def _discover_h5(h5_dir: Path, video_id: str) -> Path:
    matches = sorted(h5_dir.glob(f"{video_id}_superanimal*.h5"))
    if not matches:
        raise FileNotFoundError(f"no H5 for {video_id} in {h5_dir}")
    return matches[0]


def _pred_path(pred_dir: Path, video_id: str, pred_tag: str, post: str) -> Path:
    """Prefer smoothed sidecar when ``post`` is ``smooth_N``."""
    if post.startswith("smooth_"):
        try:
            w = int(post.split("_", 1)[1])
        except ValueError:
            w = None
        if w is not None:
            s_path = pred_dir / f"pred_{video_id}_{pred_tag}_s{w}.csv"
            if s_path.is_file():
                return s_path
    return pred_dir / f"pred_{video_id}_{pred_tag}.csv"


def _compute_ambulation_bins_for_videos(
    video_ids: list[str],
    *,
    h5_dir: Path,
    video_dir: Path,
    quad_csv: Path,
    knobs: AmbulationKnobs,
    allow_review: bool,
    px_per_cm: float,
    pred_dir: Path | None,
    pred_tag: str,
    post: str,
) -> dict[str, list[dict]]:
    from maze.cli.of_feature_table import video_fps_and_duration
    from maze.cli.of_mask_video import vertices_for_video
    from maze.pipeline.open_field.dlc_h5 import MOUSE_CENTER, bodypart_xy_likelihood, read_pose_table
    from maze.pipeline.open_field.features import feature_rows_for_video
    from maze.pipeline.open_field.frailty_export import (
        quad_px_per_cm,
        rear_ethogram_in_time_window,
        scale_session_px_to_cm,
    )

    if not (px_per_cm == px_per_cm) or px_per_cm <= 0:
        raise ValueError(f"px_per_cm must be positive, got {px_per_cm}")
    px_map = quad_px_per_cm(quad_csv, arena_cm=knobs.arena_cm)
    out: dict[str, list[dict]] = {}
    n = len(video_ids)
    for i, video_id in enumerate(video_ids, start=1):
        print(f"[{i}/{n}] ambulation bins {video_id}", file=sys.stderr, flush=True)
        h5 = _discover_h5(h5_dir, video_id)
        video = video_dir / f"{video_id}.mp4"
        if not video.is_file():
            raise FileNotFoundError(video)
        df = read_pose_table(h5)
        xy, lik = bodypart_xy_likelihood(df, MOUSE_CENTER)
        fps, duration_s = video_fps_and_duration(video, len(df))
        floor = vertices_for_video(quad_csv, video_id, allow_review=allow_review)
        rows = feature_rows_for_video(
            video_id=video_id,
            xy=xy,
            likelihood=lik,
            fps=fps,
            duration_s=duration_s,
            bin_width_s=knobs.bin_width_s,
            min_bin_duration_s=knobs.min_bin_duration_s,
            floor_vertices_xy=floor,
            likelihood_min=knobs.likelihood_min,
            move_start_speed_px_s=knobs.move_start_speed_px_s,
            move_stop_speed_px_s=knobs.move_stop_speed_px_s,
            move_entry_debounce_frames=knobs.move_entry_debounce_frames,
            move_exit_debounce_frames=knobs.move_exit_debounce_frames,
            move_speed_median_window=knobs.move_speed_median_window,
            min_bout_frames=knobs.min_bout_frames,
            inter_bout_gap_frames=knobs.inter_bout_gap_frames,
            thigmotaxis_band_px=knobs.thigmotaxis_band_px,
            interpolate_gaps=knobs.interpolate_gaps,
            max_gap_frames=knobs.max_gap_frames,
            trace_smooth=knobs.trace_smooth,
            trace_smooth_window=knobs.trace_smooth_window,
        )
        if not rows:
            print(
                f"  warning: no bins for {video_id} "
                f"(duration_s={duration_s:.1f}, min_bin={knobs.min_bin_duration_s})",
                file=sys.stderr,
                flush=True,
            )
            out[video_id] = []
            continue

        pred_csv = None
        if pred_dir is not None:
            cand = _pred_path(pred_dir, video_id, pred_tag, post)
            if cand.is_file():
                pred_csv = cand
            else:
                print(f"  warning: missing pred {cand.name}", file=sys.stderr, flush=True)

        bin_rows: list[dict] = []
        for row in rows:
            raw = row.as_dict()
            scaled = scale_session_px_to_cm(raw, float(px_per_cm))
            bin_row = {
                **raw,
                **scaled,
                "px_per_cm": float(px_per_cm),
                "px_per_cm_quad": float(px_map.get(video_id, float("nan"))),
                "session_duration_s": float(duration_s),
                "fps": float(fps),
            }
            if pred_csv is not None:
                eth = rear_ethogram_in_time_window(
                    pred_csv,
                    t0_s=float(raw["t0_s"]),
                    t1_s=float(raw["t1_s"]),
                    fps=float(fps),
                )
                bin_row.update(eth)
            else:
                for k in (
                    "supported_count",
                    "unsupported_count",
                    "grooming_count",
                    "supported_time_s",
                    "unsupported_time_s",
                    "grooming_time_s",
                    "rearing_frequency",
                    "rearing_time_s",
                ):
                    bin_row[k] = float("nan")
            bin_rows.append(bin_row)
        out[video_id] = bin_rows
        print(f"  → {len(bin_rows)} bin(s)", file=sys.stderr, flush=True)
    return out


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out-dir", type=Path, required=True, help="Export run folder (created)")
    p.add_argument("--rear-bout-csv", type=Path, required=True, help="bout_detail_smoothN.csv")
    p.add_argument("--pred-tag", type=str, default="pooled_ft_fill")
    p.add_argument("--post", type=str, default="smooth_5")
    p.add_argument("--sample-key-xlsx", type=Path, required=True)
    p.add_argument(
        "--behavior-xlsx",
        type=Path,
        default=None,
        help="AnyMaze Full HuT Het Behavior Data.xlsx (required for mode a)",
    )
    p.add_argument(
        "--modes",
        type=str,
        default="a,b",
        help="Comma list: a (Excel sidecar), b (OEM Parks FI + full tables)",
    )
    p.add_argument("--h5-dir", type=Path, default=None)
    p.add_argument("--video-dir", type=Path, default=None)
    p.add_argument("--quad-csv", type=Path, default=None)
    p.add_argument(
        "--px-per-cm",
        type=float,
        default=None,
        help="Global scale (default: median of all floor quads in --quad-csv)",
    )
    p.add_argument(
        "--px-per-cm-from",
        choices=("cohort", "export"),
        default="cohort",
        help="If --px-per-cm omitted: median over all quads (cohort) or only exported videos",
    )
    p.add_argument("--allow-review", action="store_true")
    p.add_argument(
        "--bin-width-s",
        type=float,
        default=600.0,
        help="Maximum bin duration in seconds (default 600 = 10 min)",
    )
    p.add_argument(
        "--min-bin-duration-s",
        type=float,
        default=60.0,
        help="Drop a final partial bin shorter than this (default 60 = 1 min)",
    )
    p.add_argument(
        "--pred-dir",
        type=Path,
        default=None,
        help="MLP pred CSVs for per-bin rearing (default: D:/Open Field Frailty/base_transfer_pred if present)",
    )
    p.add_argument("--smooth-window", type=int, default=5, help="Documented SmoothLabel ±window")
    p.add_argument("--recipe-tag", type=str, default=None, help="Defaults to pred_tag + post")
    p.add_argument(
        "--recompute-ambulation",
        action="store_true",
        help="Ignore out-dir/ambulation_bins_by_video.json cache and recompute",
    )
    args = p.parse_args(argv)

    modes = {m.strip().lower() for m in args.modes.split(",") if m.strip()}
    if not modes <= {"a", "b"}:
        p.error(f"unknown modes in {args.modes!r}; expected a and/or b")
    if "a" in modes and args.behavior_xlsx is None:
        p.error("--behavior-xlsx required for mode a")
    if "b" in modes and not (args.h5_dir and args.video_dir and args.quad_csv):
        p.error("mode b requires --h5-dir --video-dir --quad-csv (filled ambulation)")

    out_dir = args.out_dir
    if out_dir.name == "":
        out_dir = out_dir / default_export_dirname()
    out_dir.mkdir(parents=True, exist_ok=True)

    recipe_tag = args.recipe_tag or f"{args.pred_tag}_{args.post}"
    knobs = AmbulationKnobs(
        bin_width_s=args.bin_width_s,
        min_bin_duration_s=args.min_bin_duration_s,
    )

    sample_key = load_sample_key(args.sample_key_xlsx)
    rear = load_rear_bout_table(args.rear_bout_csv, pred_tag=args.pred_tag, post=args.post)
    print(f"rear videos={len(rear)} recipe={recipe_tag}", file=sys.stderr)

    methods_path = write_methods_blurb(out_dir / METHODS_FILENAME)

    if "a" in modes:
        assert args.behavior_xlsx is not None
        out_a = out_dir / f"{out_dir.name}_OpenField_AnyMaze_plus_OEM_rear.xlsx"
        write_output_a_excel(
            behavior_xlsx=args.behavior_xlsx,
            out_xlsx=out_a,
            sample_key=sample_key,
            rear=rear,
        )
        print(f"wrote Output A {out_a} (Open field R/S)", file=sys.stderr)

    if "b" in modes:
        import json

        assert args.h5_dir and args.video_dir and args.quad_csv
        key_ids = set(sample_key["video_id"].astype(str))
        video_ids = [v for v in rear["video_id"].astype(str).tolist() if v in key_ids]
        pred_dir = args.pred_dir
        if pred_dir is None:
            guess = Path(r"D:/Open Field Frailty/base_transfer_pred")
            pred_dir = guess if guess.is_dir() else None
        if args.px_per_cm is not None:
            px_per_cm = float(args.px_per_cm)
            px_src = "cli"
        else:
            subset = video_ids if args.px_per_cm_from == "export" else None
            px_per_cm = cohort_median_px_per_cm(
                args.quad_csv, arena_cm=knobs.arena_cm, video_ids=subset
            )
            px_src = f"median_{args.px_per_cm_from}"
        print(
            f"global px_per_cm={px_per_cm:.6f} ({px_src}); "
            f"videos={len(video_ids)} bin_width={knobs.bin_width_s} "
            f"min_bin={knobs.min_bin_duration_s}",
            file=sys.stderr,
        )
        amb_cache = out_dir / "ambulation_bins_by_video.json"
        legacy_cache = out_dir / "ambulation_by_video.json"
        ambulation: dict[str, list[dict]]
        cache_ok = (
            amb_cache.is_file()
            and not args.recompute_ambulation
        )
        if cache_ok:
            raw = json.loads(amb_cache.read_text(encoding="utf-8"))
            # New format: video -> list[dict]. Reject old session-dict cache.
            if raw and isinstance(next(iter(raw.values())), list):
                ambulation = {str(k): list(v) for k, v in raw.items()}
                need = [
                    v
                    for v in video_ids
                    if v not in ambulation
                    or not ambulation[v]
                    or "bin_duration_s" not in ambulation[v][0]
                ]
            else:
                need = list(video_ids)
                ambulation = {}
            if need:
                print(f"ambulation bin cache miss for {len(need)}; computing…", file=sys.stderr)
                extra = _compute_ambulation_bins_for_videos(
                    need,
                    h5_dir=args.h5_dir,
                    video_dir=args.video_dir,
                    quad_csv=args.quad_csv,
                    knobs=knobs,
                    allow_review=args.allow_review,
                    px_per_cm=px_per_cm,
                    pred_dir=pred_dir,
                    pred_tag=args.pred_tag,
                    post=args.post,
                )
                ambulation.update(extra)
                amb_cache.write_text(json.dumps(ambulation, indent=2) + "\n", encoding="utf-8")
            else:
                print(f"loaded ambulation bin cache {amb_cache} n={len(ambulation)}", file=sys.stderr)
        else:
            ambulation = _compute_ambulation_bins_for_videos(
                video_ids,
                h5_dir=args.h5_dir,
                video_dir=args.video_dir,
                quad_csv=args.quad_csv,
                knobs=knobs,
                allow_review=args.allow_review,
                px_per_cm=px_per_cm,
                pred_dir=pred_dir,
                pred_tag=args.pred_tag,
                post=args.post,
            )
            amb_cache.write_text(json.dumps(ambulation, indent=2) + "\n", encoding="utf-8")
            print(f"wrote {amb_cache}", file=sys.stderr)
            if legacy_cache.is_file():
                legacy_cache.unlink()

        parks, full = build_output_b_tables(
            sample_key=sample_key,
            ambulation_bins_by_video=ambulation,
            recipe_tag=recipe_tag,
            pred_tag=args.pred_tag,
            post=args.post,
        )
        parks_path = out_dir / "oem_parks_fi_session.csv"
        full_path = out_dir / "oem_of_full_session.csv"
        parks.to_csv(parks_path, index=False)
        full.to_csv(full_path, index=False)
        legacy = out_dir / "oem_of_session_table.csv"
        if legacy.exists():
            legacy.unlink()
        n_bins = int(full["bin_index"].nunique()) if not full.empty else 0
        print(
            f"wrote Output B {parks_path.name} + {full_path.name} "
            f"rows={len(full)} videos={full['video_id'].nunique() if not full.empty else 0} "
            f"bin_index_levels={n_bins}",
            file=sys.stderr,
        )

        regen = (
            f"uv run maze-of-frailty-export --out-dir {out_dir} "
            f"--rear-bout-csv {args.rear_bout_csv} --pred-tag {args.pred_tag} "
            f"--post {args.post} --sample-key-xlsx {args.sample_key_xlsx} "
            f"--h5-dir {args.h5_dir} --video-dir {args.video_dir} "
            f"--quad-csv {args.quad_csv} --modes b "
            f"--bin-width-s {knobs.bin_width_s} "
            f"--min-bin-duration-s {knobs.min_bin_duration_s}"
        )
        write_cohort_info(
            out_dir / "INFO_of_frailty_cohort.md",
            n_animals=int(full["video_id"].nunique()) if not full.empty else 0,
            recipe_tag=recipe_tag,
            regen_cmd=regen,
        )
        write_params_json(
            out_dir / "params.json",
            knobs=knobs,
            pred_tag=args.pred_tag,
            post=args.post,
            recipe_tag=recipe_tag,
            smooth_window=args.smooth_window,
            extra={
                "grain": "time_bin",
                "bin_width_s": knobs.bin_width_s,
                "min_bin_duration_s": knobs.min_bin_duration_s,
                "ambulation_status": f"computed for {len(ambulation)} videos",
                "n_bin_rows": int(len(full)),
                "px_per_cm": px_per_cm,
                "px_per_cm_source": px_src,
                "methods": str(methods_path.name),
                "rear_bout_csv": str(args.rear_bout_csv),
                "pred_dir": str(pred_dir) if pred_dir else None,
                "outputs": ["oem_parks_fi_session.csv", "oem_of_full_session.csv"],
            },
        )

    print(f"methods {methods_path}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
