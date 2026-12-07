"""CLI: export long-format trial summary from an EHRAM / RAM results HDF5."""

from __future__ import annotations

import argparse
from pathlib import Path

from maze.pipeline.exports.ehram_trial_summary import (
    export_ehram_trial_summary,
    summarize_immobile_jitter,
)
from maze.pipeline.metrics.radial_arm_regions import ENTRY_DEBOUNCE_FRAMES


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=("Export EHRAM-style trial_summary.csv (spot WME/RME/distance + " "latency_to_target_arm_distal_s + immobile jitter %)."))
    parser.add_argument(
        "--db-path",
        type=Path,
        required=True,
        help="Results HDF5 (e.g. data/ehram_results.h5)",
    )
    parser.add_argument(
        "--out-csv",
        type=Path,
        required=True,
        help="Output long-format CSV path",
    )
    parser.add_argument(
        "--point",
        type=str,
        default="spot",
        help="Ambulation point name (default: spot)",
    )
    parser.add_argument(
        "--include-mistrials",
        action="store_true",
        help="Include mistrial rows",
    )
    parser.add_argument(
        "--debounce-frames",
        type=int,
        default=ENTRY_DEBOUNCE_FRAMES,
        help=f"ROI dwell gate for latencies (default: {ENTRY_DEBOUNCE_FRAMES})",
    )
    parser.add_argument(
        "--print-jitter-stats",
        action="store_true",
        help="Print cohort immobile-jitter %% excluded stats to stdout",
    )
    args = parser.parse_args(argv)

    path = export_ehram_trial_summary(
        args.db_path,
        args.out_csv,
        point_name=args.point,
        include_mistrials=args.include_mistrials,
        debounce_frames=args.debounce_frames,
    )
    print(f"Wrote {path}")

    if args.print_jitter_stats:
        stats = summarize_immobile_jitter(
            args.db_path,
            point_name=args.point,
            include_mistrials=args.include_mistrials,
        )
        print("immobile_jitter_pct_excluded: " f"n={int(stats['n'])} mean={stats['mean']:.2f} " f"median={stats['median']:.2f} " f"IQR=[{stats['q25']:.2f}, {stats['q75']:.2f}]")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
