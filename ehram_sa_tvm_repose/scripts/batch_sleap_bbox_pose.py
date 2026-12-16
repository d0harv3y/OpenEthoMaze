"""Batch SLEAP-130 boxes → ladder-D SA-TVM pose (whole dataset).

Discovers ``*.slp`` under ``--data-dir``, strips ``.h5`` / ``.predictions`` to
match a sibling ``.mp4``, prefers ``*.h5.slp`` over ``*.predictions.slp``, and
writes under ``--out`` mirroring the relative folder tree::

    <out>/<rel-parent>/<stem>/bboxes.npz
    <out>/<rel-parent>/<stem>/bboxes.json
    <out>/<rel-parent>/<stem>/finetune/*.h5

Terminal follows **quiet bar** (rich Progress); detail goes to ``<out>/batch.log``.
Boxes may use ``--workers`` (CPU); pose stays serial (shared GPU).

Two environments (same script, different ``--step``):

**OEM** (boxes — needs ``maze`` / SLEAP loader)::

    uv run python ehram_sa_tvm_repose/scripts/batch_sleap_bbox_pose.py `
      --data-dir <DATA> --out ehram_sa_tvm_repose/out/batch_pose --step boxes

**DeepLabCut** (pose — Torch GPU)::

    cd ..\\DeepLabCut
    .\\.venv\\Scripts\\python.exe `
      ..\\OpenEthoMaze\\ehram_sa_tvm_repose\\scripts\\batch_sleap_bbox_pose.py `
      --data-dir <DATA> --out ..\\OpenEthoMaze\\ehram_sa_tvm_repose\\out\\batch_pose `
      --step pose --batch-size 8 --no-labeled

Use ``--step all`` only if the active interpreter can import both ``maze`` and
``deeplabcut`` (unusual). Prefer boxes then pose as separate commands.

Skips stems that already have outputs unless ``--force``.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import threading
import traceback
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

try:
    from rich.progress import (
        BarColumn,
        MofNCompleteColumn,
        Progress,
        TaskProgressColumn,
        TextColumn,
        TimeElapsedColumn,
        TimeRemainingColumn,
    )

    _HAS_RICH = True
except ImportError:  # pragma: no cover
    _HAS_RICH = False

_REPO_ROOT = Path(__file__).resolve().parents[2]
_SCRIPTS = Path(__file__).resolve().parent
_DEFAULT_OUT = _REPO_ROOT / "ehram_sa_tvm_repose" / "out" / "batch_pose"
_DEFAULT_POSE = _REPO_ROOT / "inputs" / "models" / "sa_tvm_ladder_d" / "snapshot-best-050.pt"
_EXPORT = _SCRIPTS / "export_sleap_bboxes.py"
_SMOKE_POSE = _SCRIPTS / "smoke_sleap_bbox_pose.py"
_DRY_RUN_PREVIEW = 20


@dataclass(frozen=True)
class Pair:
    stem: str
    video: Path
    slp: Path
    dest: Path

    @property
    def bboxes_npz(self) -> Path:
        return self.dest / "bboxes.npz"

    @property
    def bboxes_json(self) -> Path:
        return self.dest / "bboxes.json"


def stem_from_slp(path: Path) -> str:
    """Map SLEAP filename → video basename stem.

    EHRAM layouts use either ``Test 1.h5.slp`` or legacy ``Test 1.predictions.slp``
    beside ``Test 1.mp4``. Strip those suffixes so we look for the right mp4.
    """
    name = path.name
    lower = name.lower()
    if lower.endswith(".h5.slp"):
        name = name[: -len(".h5.slp")]
    elif lower.endswith(".slp"):
        name = name[: -len(".slp")]
    else:
        name = path.stem
    lower = name.lower()
    if lower.endswith(".predictions"):
        name = name[: -len(".predictions")]
    elif lower.endswith("_predictions"):
        name = name[: -len("_predictions")]
    return name


def slp_priority(path: Path) -> int:
    """Lower is better: prefer ``.h5.slp`` over ``.predictions.slp``."""
    lower = path.name.lower()
    if lower.endswith(".h5.slp"):
        return 0
    if ".predictions." in lower or lower.endswith(".predictions.slp"):
        return 2
    return 1


def find_video(directory: Path, stem: str) -> Path | None:
    """Prefer exact stem.mp4, then masked, then any stem*.mp4 in the same folder."""
    exact = directory / f"{stem}.mp4"
    if exact.is_file():
        return exact
    masked = directory / f"{stem}_masked_noholes.mp4"
    if masked.is_file():
        return masked
    matches = sorted(
        p for p in directory.glob(f"{stem}*.mp4") if p.is_file() and p.suffix.lower() == ".mp4"
    )
    return matches[0] if matches else None


def dest_for_pair(data_dir: Path, out_dir: Path, video: Path, stem: str) -> Path:
    """Unique out path: mirror relative parent under data-dir + stem.

    Avoids Cohort 1 ``Test 14`` colliding with another folder's ``Test 14``.
    """
    try:
        rel_parent = video.parent.resolve().relative_to(data_dir.resolve())
    except ValueError:
        rel_parent = Path(_safe_path_part(video.parent.name))
    parts = [_safe_path_part(p) for p in rel_parent.parts if p not in (".", "")]
    return out_dir.joinpath(*parts, _safe_path_part(stem))


def discover_pairs(
    data_dir: Path,
    out_dir: Path,
    *,
    recursive: bool,
) -> tuple[list[Pair], list[str], list[str]]:
    """Return (pairs, skip_lines, duplicate_dest_lines)."""
    data_dir = data_dir.resolve()
    if not data_dir.is_dir():
        raise FileNotFoundError(f"data-dir not found: {data_dir}")
    pattern_iter = data_dir.rglob if recursive else data_dir.glob
    # ``*.slp`` also matches ``*.h5.slp``; dedupe by path.
    slps = sorted({p.resolve() for p in pattern_iter("*.slp") if p.is_file()}, key=str)

    # Group by (directory, video stem); keep highest-priority SLEAP file only.
    best: dict[tuple[Path, str], Path] = {}
    for slp in slps:
        stem = stem_from_slp(slp)
        key = (slp.parent.resolve(), stem.casefold())
        prev = best.get(key)
        if prev is None or slp_priority(slp) < slp_priority(prev):
            best[key] = slp

    pairs: list[Pair] = []
    skipped: list[str] = []
    for (_dir, _stem_key), slp in sorted(best.items(), key=lambda kv: str(kv[1]).lower()):
        stem = stem_from_slp(slp)
        video = find_video(slp.parent, stem)
        if video is None:
            skipped.append(f"{stem}: no mp4 next to {slp.name} ({slp.parent})")
            continue
        dest = dest_for_pair(data_dir, out_dir, video, stem)
        pairs.append(Pair(stem=stem, video=video.resolve(), slp=slp, dest=dest))

    # Dest-key collisions (should be rare after relative mirroring).
    seen: set[str] = set()
    unique: list[Pair] = []
    dupes: list[str] = []
    for pair in pairs:
        key = str(pair.dest).casefold()
        if key in seen:
            dupes.append(f"duplicate dest {pair.dest} ({pair.stem!r}) -> keep first")
            continue
        seen.add(key)
        unique.append(pair)
    return unique, skipped, dupes


def _safe_path_part(part: str) -> str:
    bad = '<>:"/\\|?*'
    out = "".join("_" if c in bad else c for c in part.strip())
    return out or "unnamed"


def finetune_h5_exists(dest: Path) -> bool:
    finetune = dest / "finetune"
    if not finetune.is_dir():
        return False
    return any(finetune.glob("*.h5"))


def log_write(log_fp, msg: str, *, lock: threading.Lock | None = None) -> None:
    def _write() -> None:
        log_fp.write(msg.rstrip() + "\n")
        log_fp.flush()

    if lock is None:
        _write()
    else:
        with lock:
            _write()


def run_boxes(
    pair: Pair, *, fixed_side: float, force: bool, log_fp, log_lock: threading.Lock
) -> str:
    pair.dest.mkdir(parents=True, exist_ok=True)
    if pair.bboxes_npz.is_file() and not force:
        log_write(log_fp, f"skip_boxes {pair.stem}", lock=log_lock)
        return "skip_boxes"
    cmd = [
        sys.executable,
        str(_EXPORT),
        "--mode",
        "fixed",
        "--fixed-side",
        str(fixed_side),
        "--video",
        str(pair.video),
        "--slp",
        str(pair.slp),
        "--out",
        str(pair.bboxes_npz),
    ]
    log_write(log_fp, f"[boxes] {pair.stem} cmd={' '.join(cmd)}", lock=log_lock)
    proc = subprocess.run(
        cmd, check=False, capture_output=True, text=True, encoding="utf-8", errors="replace"
    )
    if proc.stdout:
        log_write(log_fp, proc.stdout, lock=log_lock)
    if proc.stderr:
        log_write(log_fp, proc.stderr, lock=log_lock)
    if proc.returncode != 0:
        raise subprocess.CalledProcessError(proc.returncode, cmd, proc.stdout, proc.stderr)
    log_write(log_fp, f"boxes_ok {pair.stem}", lock=log_lock)
    return "boxes_ok"


def run_pose(
    pair: Pair,
    *,
    pose_checkpoint: Path,
    batch_size: int,
    labeled: bool,
    min_box_side: float,
    force: bool,
    log_fp,
    log_lock: threading.Lock,
) -> str:
    if not pair.bboxes_npz.is_file():
        raise FileNotFoundError(f"missing {pair.bboxes_npz}; run --step boxes first")
    if finetune_h5_exists(pair.dest) and not force:
        log_write(log_fp, f"skip_pose {pair.stem}", lock=log_lock)
        return "skip_pose"
    # Prefer video path recorded in bboxes.json (may point at masked mp4).
    video = pair.video
    if pair.bboxes_json.is_file():
        meta = json.loads(pair.bboxes_json.read_text(encoding="utf-8"))
        meta_video = Path(str(meta.get("video", "") or ""))
        if meta_video.is_file():
            video = meta_video
    cmd = [
        sys.executable,
        str(_SMOKE_POSE),
        "--mode",
        "finetune",
        "--video",
        str(video),
        "--bboxes",
        str(pair.bboxes_npz),
        "--dest",
        str(pair.dest),
        "--fine-tune-pose",
        str(pose_checkpoint),
        "--batch-size",
        str(batch_size),
        "--min-box-side",
        str(min_box_side),
    ]
    if not labeled:
        cmd.append("--no-labeled")
    log_write(log_fp, f"[pose] {pair.stem} cmd={' '.join(cmd)}", lock=log_lock)
    proc = subprocess.run(
        cmd, check=False, capture_output=True, text=True, encoding="utf-8", errors="replace"
    )
    if proc.stdout:
        log_write(log_fp, proc.stdout, lock=log_lock)
    if proc.stderr:
        log_write(log_fp, proc.stderr, lock=log_lock)
    if proc.returncode != 0:
        raise subprocess.CalledProcessError(proc.returncode, cmd, proc.stdout, proc.stderr)
    log_write(log_fp, f"pose_ok {pair.stem}", lock=log_lock)
    return "pose_ok"


def _process_pair(
    pair: Pair, args: argparse.Namespace, log_fp, log_lock: threading.Lock
) -> dict:
    row: dict = {
        "stem": pair.stem,
        "video": str(pair.video),
        "slp": str(pair.slp),
        "dest": str(pair.dest),
    }
    if args.step in ("boxes", "all"):
        row["boxes"] = run_boxes(
            pair,
            fixed_side=float(args.fixed_side),
            force=bool(args.force),
            log_fp=log_fp,
            log_lock=log_lock,
        )
    if args.step in ("pose", "all"):
        row["pose"] = run_pose(
            pair,
            pose_checkpoint=args.fine_tune_pose.resolve(),
            batch_size=int(args.batch_size),
            labeled=not bool(args.no_labeled),
            min_box_side=float(args.min_box_side),
            force=bool(args.force),
            log_fp=log_fp,
            log_lock=log_lock,
        )
    row["status"] = "ok"
    return row


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--data-dir",
        type=Path,
        required=True,
        help="Root folder of EHRAM videos + SLEAP .slp / .h5.slp",
    )
    p.add_argument(
        "--out",
        type=Path,
        default=_DEFAULT_OUT,
        help="Per-stem output root (default: ehram_sa_tvm_repose/out/batch_pose)",
    )
    p.add_argument(
        "--step",
        choices=("boxes", "pose", "all"),
        default="boxes",
        help="boxes=OEM export; pose=DLC ladder-D; all=both in this interpreter",
    )
    p.add_argument("--fixed-side", type=float, default=130.0)
    p.add_argument(
        "--fine-tune-pose",
        type=Path,
        default=_DEFAULT_POSE,
        help="Ladder-D snapshot (lab-share copy into inputs/models/sa_tvm_ladder_d/)",
    )
    p.add_argument("--batch-size", type=int, default=8)
    p.add_argument("--min-box-side", type=float, default=64.0)
    p.add_argument("--no-labeled", action="store_true", help="Skip overlay mp4 (faster)")
    p.add_argument("--force", action="store_true", help="Redo even if outputs exist")
    p.add_argument("--limit", type=int, default=0, help="Process at most N pairs (0=all)")
    p.add_argument("--no-recursive", action="store_true", help="Only top-level of data-dir")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument(
        "--workers",
        type=int,
        default=1,
        help="Job pool size for --step boxes (CPU). Pose/all force serial (GPU).",
    )
    p.add_argument(
        "--fail-fast",
        action="store_true",
        help="Stop after the first item error (default: continue-on-error)",
    )
    p.add_argument(
        "--stems-file",
        type=Path,
        default=None,
        help="Only process stems listed in this text file (one stem per line; # comments ok)",
    )
    args = p.parse_args(argv)

    out_dir = args.out.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    log_path = out_dir / "batch.log"

    pairs, skipped, dupes = discover_pairs(
        args.data_dir.resolve(),
        out_dir,
        recursive=not args.no_recursive,
    )
    if args.stems_file is not None:
        stems_path = args.stems_file.resolve()
        if not stems_path.is_file():
            raise FileNotFoundError(f"stems-file not found: {stems_path}")
        wanted: set[str] = set()
        for raw in stems_path.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            wanted.add(line)
        before = len(pairs)
        pairs = [pair for pair in pairs if pair.stem in wanted]
        missing_stems = sorted(wanted - {pair.stem for pair in pairs})
        print(
            f"stems-file: {len(pairs)}/{before} pair(s) matched ({len(wanted)} listed)",
            flush=True,
        )
        if missing_stems:
            print(
                f"stems-file: {len(missing_stems)} listed stem(s) not in discover "
                f"(first: {missing_stems[0]!r})",
                flush=True,
            )
    if args.limit and args.limit > 0:
        pairs = pairs[: int(args.limit)]

    log_lock = threading.Lock()
    with log_path.open("a", encoding="utf-8") as log_fp:
        log_write(
            log_fp,
            f"=== batch start {datetime.now(timezone.utc).isoformat()} "
            f"step={args.step} n={len(pairs)} out={out_dir}"
            + (f" stems_file={args.stems_file.resolve()}" if args.stems_file else ""),
        )
        if skipped:
            log_write(log_fp, f"discover: skipped {len(skipped)} slp(s) without video")
            for line in skipped:
                log_write(log_fp, f"  {line}")
        for line in dupes:
            log_write(log_fp, f"discover: {line}")

        print(
            f"discovered {len(pairs)} pair(s)"
            + (f"; skipped {len(skipped)} orphan slp(s)" if skipped else "")
            + f" -> {out_dir}",
            flush=True,
        )
        if skipped:
            print(f"  orphan detail -> {log_path}", flush=True)

        if args.dry_run:
            for pair in pairs[:_DRY_RUN_PREVIEW]:
                print(f"  {pair.stem}  dest={pair.dest}", flush=True)
            if len(pairs) > _DRY_RUN_PREVIEW:
                print(
                    f"  ... +{len(pairs) - _DRY_RUN_PREVIEW} more (full list -> {log_path})",
                    flush=True,
                )
            for pair in pairs:
                log_write(
                    log_fp,
                    f"dry-run {pair.stem}\n  video={pair.video}\n  slp={pair.slp}\n  dest={pair.dest}",
                )
            print(f"dry-run {len(pairs)} pair(s); verbose -> {log_path}", flush=True)
            return 0

        if args.step in ("pose", "all") and not args.fine_tune_pose.resolve().is_file():
            raise FileNotFoundError(
                f"missing pose checkpoint: {args.fine_tune_pose.resolve()} "
                "(copy from lab share into inputs/models/sa_tvm_ladder_d/)"
            )

        # Pose holds a shared GPU/model — never parallelize that step.
        workers = max(1, int(args.workers))
        if args.step in ("pose", "all") and workers > 1:
            log_write(
                log_fp, f"warn: --workers={workers} ignored for step={args.step} (GPU serial)"
            )
            print(
                f"note: --workers={workers} ignored for --step {args.step} (GPU serial)",
                flush=True,
            )
            workers = 1

        if not _HAS_RICH:
            print(
                "rich not installed — stdlib quiet bar. "
                "Prefer: uv add rich   (OEM: also in --extra dev)",
                flush=True,
            )
            log_write(log_fp, "warn: rich missing; stdlib quiet bar")

        results: list[dict] = []
        n_ok = n_skip = n_err = 0
        stop = False

        def tally(row: dict) -> bool:
            nonlocal n_ok, n_skip, n_err
            status = str(row.get("status", ""))
            boxes = str(row.get("boxes", ""))
            pose = str(row.get("pose", ""))
            if status == "error":
                n_err += 1
                print(f"FAIL {row.get('stem')}: {row.get('error')}", flush=True)
                return bool(args.fail_fast)
            if boxes.startswith("skip") or pose.startswith("skip"):
                n_skip += 1
            else:
                n_ok += 1
            return False

        def run_one(pair: Pair) -> dict:
            try:
                return _process_pair(pair, args, log_fp, log_lock)
            except Exception as exc:  # noqa: BLE001 — batch continues unless fail-fast
                log_write(
                    log_fp, f"FAIL {pair.stem}: {type(exc).__name__}: {exc}", lock=log_lock
                )
                log_write(log_fp, traceback.format_exc(), lock=log_lock)
                return {
                    "stem": pair.stem,
                    "video": str(pair.video),
                    "slp": str(pair.slp),
                    "dest": str(pair.dest),
                    "status": "error",
                    "error": f"{type(exc).__name__}: {exc}",
                }

        if _HAS_RICH:
            columns = (
                TextColumn("[progress.description]{task.description}"),
                BarColumn(),
                MofNCompleteColumn(),
                TaskProgressColumn(),
                TimeElapsedColumn(),
                TimeRemainingColumn(),
            )
            with Progress(*columns) as progress:
                task_id = progress.add_task(args.step, total=len(pairs))
                if workers == 1:
                    for pair in pairs:
                        progress.update(task_id, description=pair.stem[:40])
                        row = run_one(pair)
                        results.append(row)
                        stop = tally(row)
                        progress.advance(task_id)
                        if stop:
                            break
                else:
                    with ThreadPoolExecutor(max_workers=workers) as pool:
                        futures = {pool.submit(run_one, pair): pair for pair in pairs}
                        for fut in as_completed(futures):
                            pair = futures[fut]
                            progress.update(task_id, description=pair.stem[:40])
                            row = fut.result()
                            results.append(row)
                            stop = tally(row)
                            progress.advance(task_id)
                            if stop:
                                for pending in futures:
                                    pending.cancel()
                                break
        else:
            for i, pair in enumerate(pairs, start=1):
                sys.stdout.write(f"\r[{i}/{len(pairs)}] {pair.stem[:50]}".ljust(80))
                sys.stdout.flush()
                row = run_one(pair)
                results.append(row)
                stop = tally(row)
                if stop:
                    break
            sys.stdout.write("\n")

        summary = {
            "created_utc": datetime.now(timezone.utc).isoformat(),
            "data_dir": str(args.data_dir.resolve()),
            "out": str(out_dir),
            "step": args.step,
            "n_pairs": len(pairs),
            "n_ok": n_ok,
            "n_skip": n_skip,
            "n_error": n_err,
            "workers": workers,
            "fail_fast": bool(args.fail_fast),
            "log": str(log_path),
            "results": results,
        }
        summary_path = out_dir / f"batch_summary_{args.step}.json"
        summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
        line = (
            f"done ok={n_ok} skip={n_skip} fail={n_err}/{len(pairs)} "
            f"summary={summary_path} log={log_path}"
        )
        print(line, flush=True)
        log_write(log_fp, line)
        return 1 if n_err else 0


if __name__ == "__main__":
    raise SystemExit(main())
