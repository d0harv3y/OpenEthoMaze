"""Batch YOLO → ``bboxes.npz`` under a mirrored dest tree (skip ``bork``).

    uv run --extra yolo python ehram_sa_tvm_repose/scripts/batch_yolo_bboxes.py \\
      --data-dir <KesnerLab root> \\
      --out ehram_sa_tvm_repose/out/batch_pose_kesner_mouse \\
      --weights <best.pt> --fixed-side 290 --dry-run
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
EXPORT = SCRIPT_DIR / "export_yolo_bboxes.py"


def _is_under_skipped(path: Path, data_dir: Path, skip_names: set[str]) -> bool:
    try:
        rel = path.resolve().relative_to(data_dir.resolve())
    except ValueError:
        return True
    return any(part.lower() in skip_names for part in rel.parts)


def discover(data_dir: Path, skip_names: set[str]) -> list[Path]:
    return sorted(
        p
        for p in data_dir.rglob("*.mp4")
        if p.is_file() and not _is_under_skipped(p, data_dir, skip_names)
    )


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--data-dir", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--weights", type=Path, required=True)
    p.add_argument(
        "--box-mode",
        choices=("natural", "fixed"),
        default="natural",
        help="natural=raw YOLO xywh (default); fixed=square on center",
    )
    p.add_argument("--fixed-side", type=float, default=290.0)
    p.add_argument("--conf-min", type=float, default=0.25)
    p.add_argument("--device", type=str, default="0")
    p.add_argument("--skip-dir", action="append", default=["bork"])
    p.add_argument("--force", action="store_true")
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--fail-fast", action="store_true")
    args = p.parse_args()

    data_dir = args.data_dir.resolve()
    skip_names = {n.lower() for n in args.skip_dir}
    videos = discover(data_dir, skip_names)
    if args.limit > 0:
        videos = videos[: args.limit]
    print(f"videos={len(videos)} skip={sorted(skip_names)}", flush=True)

    if args.dry_run:
        for v in videos:
            rel = v.relative_to(data_dir)
            print(f"  {rel}")
        return 0

    if not args.weights.is_file():
        print(f"missing weights: {args.weights}", file=sys.stderr)
        return 2

    args.out.mkdir(parents=True, exist_ok=True)
    log_path = args.out / "batch_yolo_boxes.log"
    results: list[dict] = []
    n_ok = n_skip = n_err = 0

    with log_path.open("a", encoding="utf-8") as log:
        log.write(f"\n=== {datetime.now(timezone.utc).isoformat()} n={len(videos)} ===\n")
        for video in videos:
            rel_parent = video.relative_to(data_dir).parent
            dest = args.out / rel_parent / video.stem
            out_npz = dest / "bboxes.npz"
            if out_npz.is_file() and not args.force:
                n_skip += 1
                results.append({"video": str(video), "status": "skip", "out": str(out_npz)})
                print(f"skip {video.stem}", flush=True)
                continue
            dest.mkdir(parents=True, exist_ok=True)
            cmd = [
                sys.executable,
                str(EXPORT),
                "--video",
                str(video),
                "--weights",
                str(args.weights),
                "--out",
                str(out_npz),
                "--box-mode",
                str(args.box_mode),
                "--fixed-side",
                str(args.fixed_side),
                "--conf-min",
                str(args.conf_min),
                "--device",
                str(args.device),
            ]
            log.write("cmd " + " ".join(cmd) + "\n")
            log.flush()
            proc = subprocess.run(
                cmd, capture_output=True, text=True, encoding="utf-8", errors="replace"
            )
            log.write(proc.stdout or "")
            log.write(proc.stderr or "")
            if proc.returncode == 0 and out_npz.is_file():
                n_ok += 1
                results.append({"video": str(video), "status": "ok", "out": str(out_npz)})
                print(f"ok {video.stem}", flush=True)
            else:
                n_err += 1
                results.append(
                    {
                        "video": str(video),
                        "status": "error",
                        "returncode": proc.returncode,
                    }
                )
                print(f"fail {video.stem} rc={proc.returncode}", flush=True)
                if args.fail_fast:
                    break

    summary = {
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "data_dir": str(data_dir),
        "out": str(args.out.resolve()),
        "weights": str(args.weights.resolve()),
        "box_mode": args.box_mode,
        "fixed_side": args.fixed_side,
        "n_videos": len(videos),
        "n_ok": n_ok,
        "n_skip": n_skip,
        "n_error": n_err,
        "log": str(log_path.resolve()),
        "results": results,
    }
    summary_path = args.out / "batch_summary_yolo_boxes.json"
    summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(
        f"done ok={n_ok} skip={n_skip} fail={n_err}/{len(videos)} summary={summary_path}",
        flush=True,
    )
    return 0 if n_err == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
