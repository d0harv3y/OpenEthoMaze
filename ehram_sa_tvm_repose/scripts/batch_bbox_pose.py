"""Batch pose-only SA-TVM from pre-exported ``bboxes.npz`` (YOLO or SLEAP).

Run in the **DeepLabCut** CUDA venv::

    cd C:\\Users\\d0harv3y\\Code\\DeepLabCut
    .\\.venv\\Scripts\\python.exe `
      C:\\Users\\d0harv3y\\Code\\OpenEthoMaze\\ehram_sa_tvm_repose\\scripts\\batch_bbox_pose.py `
      --data-dir "C:\\Users\\d0harv3y\\Desktop\\ehram\\EHRAM_KesnerLab_Vids_for_DOH\\Coh4" `
      --boxes-root C:\\Users\\d0harv3y\\Code\\OpenEthoMaze\\ehram_sa_tvm_repose\\out\\batch_pose_kesner_mouse `
      --mode stock --min-box-side 24 --batch-size 8 --no-labeled --limit 3

Discovers ``**/bboxes.npz`` under ``--boxes-root`` (skipping ``bork/``), resolves
the matching ``.mp4`` under ``--data-dir`` (or sibling ``bboxes.json``), and runs
``smoke_sleap_bbox_pose.py`` serially on GPU. Writes pose H5s under
``<out>/<rel_parent>/<stem>/<mode>/*.h5`` (default ``--out`` = ``--boxes-root``).
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
SMOKE_POSE = SCRIPT_DIR / "smoke_sleap_bbox_pose.py"
REPO_ROOT = SCRIPT_DIR.parents[1]
DEFAULT_LADDER_D = REPO_ROOT / "inputs" / "models" / "sa_tvm_ladder_d" / "snapshot-best-050.pt"


@dataclass(frozen=True)
class BoxWorkItem:
    rel_parent: Path
    stem: str
    bboxes_npz: Path
    video: Path
    dest: Path

    def pose_h5_exists(self, mode: str) -> bool:
        d = self.dest / mode
        return d.is_dir() and any(d.glob(f"*_{mode}.h5"))


def _is_skipped(rel: Path, skip_names: set[str]) -> bool:
    return any(part.lower() in skip_names for part in rel.parts)


def _resolve_video(
    rel_parent: Path,
    stem: str,
    bboxes_npz: Path,
    data_dir: Path | None,
) -> Path | None:
    if data_dir is not None:
        cand = data_dir / rel_parent / f"{stem}.mp4"
        if cand.is_file():
            return cand
        # Fallback: flat or nested stem search only if exact mirrored path missing.
    meta_json = bboxes_npz.with_suffix(".json")
    if meta_json.is_file():
        try:
            meta = json.loads(meta_json.read_text(encoding="utf-8"))
            v = meta.get("video")
            if v and Path(v).is_file():
                return Path(v)
        except (OSError, ValueError):
            pass
    return None


def discover_box_items(
    boxes_root: Path,
    *,
    data_dir: Path | None,
    out_root: Path,
    skip_names: set[str],
    stems_filter: set[str] | None,
) -> tuple[list[BoxWorkItem], list[str]]:
    items: list[BoxWorkItem] = []
    missing_video: list[str] = []
    for npz in sorted(boxes_root.rglob("bboxes.npz")):
        rel_dir = npz.parent.relative_to(boxes_root)
        if _is_skipped(rel_dir, skip_names):
            continue
        stem = rel_dir.name
        rel_parent = rel_dir.parent
        if stems_filter is not None and stem not in stems_filter:
            continue
        video = _resolve_video(rel_parent, stem, npz, data_dir)
        if video is None:
            missing_video.append(str(rel_dir))
            continue
        items.append(
            BoxWorkItem(
                rel_parent=rel_parent,
                stem=stem,
                bboxes_npz=npz,
                video=video,
                dest=out_root / rel_parent / stem,
            )
        )
    return items, missing_video


def _load_stems_file(path: Path) -> set[str]:
    stems: set[str] = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if s and not s.startswith("#"):
            stems.add(s)
    return stems


def _run_with_progress(
    items: list[BoxWorkItem],
    *,
    mode: str,
    batch_size: int,
    min_box_side: float,
    labeled: bool,
    fine_tune_pose: Path,
    force: bool,
    fail_fast: bool,
    log_path: Path,
) -> tuple[list[dict], int, int, int]:
    try:
        from rich.progress import (
            BarColumn,
            MofNCompleteColumn,
            Progress,
            SpinnerColumn,
            TextColumn,
            TimeElapsedColumn,
            TimeRemainingColumn,
        )

        use_rich = True
    except ImportError:
        use_rich = False

    results: list[dict] = []
    n_ok = n_skip = n_err = 0

    def _run_one(item: BoxWorkItem, log_fp) -> tuple[str, dict]:
        if item.pose_h5_exists(mode) and not force:
            return "skip", {
                "stem": item.stem,
                "rel": str(item.rel_parent / item.stem),
                "status": "skip",
                "dest": str(item.dest / mode),
            }
        item.dest.mkdir(parents=True, exist_ok=True)
        cmd = [
            sys.executable,
            str(SMOKE_POSE),
            "--mode",
            mode,
            "--video",
            str(item.video),
            "--bboxes",
            str(item.bboxes_npz),
            "--dest",
            str(item.dest),
            "--batch-size",
            str(batch_size),
            "--min-box-side",
            str(min_box_side),
        ]
        if mode in ("finetune", "both"):
            cmd.extend(["--fine-tune-pose", str(fine_tune_pose)])
        if not labeled:
            cmd.append("--no-labeled")

        t0 = time.perf_counter()
        log_fp.write(f"[pose:{mode}] {item.rel_parent / item.stem} cmd={' '.join(cmd)}\n")
        log_fp.flush()
        proc = subprocess.run(
            cmd, capture_output=True, text=True, encoding="utf-8", errors="replace"
        )
        dt = time.perf_counter() - t0
        log_fp.write(proc.stdout or "")
        log_fp.write(proc.stderr or "")
        log_fp.flush()

        ok = proc.returncode == 0 and item.pose_h5_exists(mode)
        if ok:
            h5s = sorted((item.dest / mode).glob(f"*_{mode}.h5"))
            log_fp.write(f"pose_ok {item.stem} ({dt:.1f}s)\n")
            return "ok", {
                "stem": item.stem,
                "rel": str(item.rel_parent / item.stem),
                "status": "ok",
                "seconds": round(dt, 2),
                "h5": str(h5s[0]) if h5s else None,
            }
        log_fp.write(f"pose_fail {item.stem} rc={proc.returncode} ({dt:.1f}s)\n")
        return "error", {
            "stem": item.stem,
            "rel": str(item.rel_parent / item.stem),
            "status": "error",
            "returncode": proc.returncode,
            "seconds": round(dt, 2),
        }

    with log_path.open("a", encoding="utf-8") as log_fp:
        log_fp.write(
            f"\n=== {datetime.now(timezone.utc).isoformat()} mode={mode} n={len(items)} ===\n"
        )
        if use_rich:
            with Progress(
                SpinnerColumn(),
                TextColumn("[bold]{task.description}"),
                BarColumn(),
                MofNCompleteColumn(),
                TimeElapsedColumn(),
                TimeRemainingColumn(),
            ) as progress:
                tid = progress.add_task(f"pose ({mode})", total=len(items))
                for item in items:
                    kind, rec = _run_one(item, log_fp)
                    results.append(rec)
                    if kind == "ok":
                        n_ok += 1
                    elif kind == "skip":
                        n_skip += 1
                    else:
                        n_err += 1
                        if fail_fast:
                            progress.advance(tid)
                            break
                    progress.update(
                        tid,
                        advance=1,
                        description=f"pose ({mode}) ok={n_ok} skip={n_skip} err={n_err}",
                    )
        else:
            for idx, item in enumerate(items, 1):
                kind, rec = _run_one(item, log_fp)
                results.append(rec)
                if kind == "ok":
                    n_ok += 1
                elif kind == "skip":
                    n_skip += 1
                else:
                    n_err += 1
                print(
                    f"[{idx}/{len(items)}] {kind:5} {item.rel_parent / item.stem} "
                    f"(ok={n_ok} skip={n_skip} err={n_err})",
                    flush=True,
                )
                if kind == "error" and fail_fast:
                    break
    return results, n_ok, n_skip, n_err


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--boxes-root",
        type=Path,
        required=True,
        help="Root containing mirrored <session>/<stem>/bboxes.npz",
    )
    p.add_argument(
        "--data-dir",
        type=Path,
        default=None,
        help="Video root matching boxes-root relative layout (falls back to bboxes.json)",
    )
    p.add_argument(
        "--out",
        type=Path,
        default=None,
        help="Pose output root (default: same as --boxes-root)",
    )
    p.add_argument("--mode", choices=("stock", "finetune", "both"), default="stock")
    p.add_argument("--fine-tune-pose", type=Path, default=DEFAULT_LADDER_D)
    p.add_argument("--batch-size", type=int, default=8)
    p.add_argument(
        "--min-box-side",
        type=float,
        default=24.0,
        help="Reject boxes smaller than this (px); 24 for natural mouse boxes, 64 for fixed-130 rat",
    )
    p.add_argument("--no-labeled", action="store_true")
    p.add_argument("--skip-dir", action="append", default=["bork"])
    p.add_argument("--stems-file", type=Path, default=None)
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--force", action="store_true")
    p.add_argument("--fail-fast", action="store_true")
    p.add_argument("--dry-run", action="store_true")
    args = p.parse_args()

    boxes_root = args.boxes_root.resolve()
    out_root = (args.out or boxes_root).resolve()
    data_dir = args.data_dir.resolve() if args.data_dir else None
    skip_names = {s.lower() for s in args.skip_dir}
    stems_filter = _load_stems_file(args.stems_file) if args.stems_file else None

    items, missing_vid = discover_box_items(
        boxes_root,
        data_dir=data_dir,
        out_root=out_root,
        skip_names=skip_names,
        stems_filter=stems_filter,
    )
    if args.limit > 0:
        items = items[: args.limit]

    print(
        f"items={len(items)} missing_video={len(missing_vid)} mode={args.mode} "
        f"min_box_side={args.min_box_side} out={out_root}",
        flush=True,
    )
    if missing_vid:
        print(f"  missing_video examples: {missing_vid[:5]}", flush=True)

    if args.dry_run:
        for it in items:
            print(f"  {it.rel_parent / it.stem} -> {it.dest / args.mode}")
        return 0

    if not items:
        print("no box items found", file=sys.stderr)
        return 2

    out_root.mkdir(parents=True, exist_ok=True)
    log_path = out_root / f"batch_pose_{args.mode}.log"
    results, n_ok, n_skip, n_err = _run_with_progress(
        items,
        mode=args.mode,
        batch_size=args.batch_size,
        min_box_side=float(args.min_box_side),
        labeled=not args.no_labeled,
        fine_tune_pose=args.fine_tune_pose.resolve(),
        force=bool(args.force),
        fail_fast=bool(args.fail_fast),
        log_path=log_path,
    )
    summary = {
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "boxes_root": str(boxes_root),
        "data_dir": str(data_dir) if data_dir else None,
        "out": str(out_root),
        "mode": args.mode,
        "min_box_side": float(args.min_box_side),
        "batch_size": int(args.batch_size),
        "n_items": len(items),
        "n_missing_video": len(missing_vid),
        "n_ok": n_ok,
        "n_skip": n_skip,
        "n_error": n_err,
        "log": str(log_path),
        "results": results,
    }
    summary_path = out_root / f"batch_summary_pose_{args.mode}.json"
    summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(
        f"done ok={n_ok} skip={n_skip} fail={n_err}/{len(items)} "
        f"summary={summary_path} log={log_path}",
        flush=True,
    )
    return 0 if n_err == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
