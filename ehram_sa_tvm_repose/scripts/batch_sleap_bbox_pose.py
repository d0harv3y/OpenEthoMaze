"""Batch SLEAP-130 boxes → ladder-D SA-TVM pose (whole dataset).

Discovers ``*.h5.slp`` / ``*.slp`` under ``--data-dir``, pairs each with a
sibling ``.mp4``, and writes per-stem folders under ``--out``::

    <out>/<stem>/bboxes.npz
    <out>/<stem>/bboxes.json
    <out>/<stem>/finetune/*.h5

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
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]
_SCRIPTS = Path(__file__).resolve().parent
_DEFAULT_OUT = _REPO_ROOT / "ehram_sa_tvm_repose" / "out" / "batch_pose"
_DEFAULT_POSE = _REPO_ROOT / "inputs" / "models" / "sa_tvm_ladder_d" / "snapshot-best-050.pt"
_EXPORT = _SCRIPTS / "export_sleap_bboxes.py"
_SMOKE_POSE = _SCRIPTS / "smoke_sleap_bbox_pose.py"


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
    name = path.name
    lower = name.lower()
    if lower.endswith(".h5.slp"):
        return name[: -len(".h5.slp")]
    if lower.endswith(".slp"):
        return name[: -len(".slp")]
    return path.stem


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


def discover_pairs(
    data_dir: Path,
    out_dir: Path,
    *,
    recursive: bool,
) -> list[Pair]:
    data_dir = data_dir.resolve()
    if not data_dir.is_dir():
        raise FileNotFoundError(f"data-dir not found: {data_dir}")
    pattern_iter = data_dir.rglob if recursive else data_dir.glob
    slps = sorted(
        {
            *pattern_iter("*.h5.slp"),
            *pattern_iter("*.slp"),
        }
    )
    # rglob("*.slp") also matches *.h5.slp on some platforms; dedupe by resolve.
    slps = sorted({p.resolve() for p in slps if p.is_file()}, key=lambda p: str(p).lower())
    pairs: list[Pair] = []
    skipped: list[str] = []
    for slp in slps:
        # Skip bare *.slp that is the same inode as an *.h5.slp companion naming —
        # already handled by set. Prefer paths ending in .h5.slp when both exist
        # for the same stem in the same dir.
        stem = stem_from_slp(slp)
        video = find_video(slp.parent, stem)
        if video is None:
            skipped.append(f"{stem}: no mp4 next to {slp}")
            continue
        dest = out_dir / _safe_stem(stem)
        pairs.append(Pair(stem=stem, video=video.resolve(), slp=slp, dest=dest))
    if skipped:
        print(f"discover: skipped {len(skipped)} slp(s) without video", flush=True)
        for line in skipped[:20]:
            print(f"  {line}", flush=True)
        if len(skipped) > 20:
            print(f"  ... +{len(skipped) - 20} more", flush=True)
    # Drop duplicate stems (keep first)
    seen: set[str] = set()
    unique: list[Pair] = []
    for pair in pairs:
        key = pair.dest.name.casefold()
        if key in seen:
            print(f"discover: duplicate stem {pair.stem!r} -> keep first", flush=True)
            continue
        seen.add(key)
        unique.append(pair)
    return unique


def _safe_stem(stem: str) -> str:
    bad = '<>:"/\\|?*'
    out = "".join("_" if c in bad else c for c in stem.strip())
    return out or "unnamed"


def finetune_h5_exists(dest: Path) -> bool:
    finetune = dest / "finetune"
    if not finetune.is_dir():
        return False
    return any(finetune.glob("*.h5"))


def run_boxes(pair: Pair, *, fixed_side: float, force: bool) -> str:
    pair.dest.mkdir(parents=True, exist_ok=True)
    if pair.bboxes_npz.is_file() and not force:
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
    print(f"[boxes] {pair.stem}", flush=True)
    subprocess.run(cmd, check=True)
    return "boxes_ok"


def run_pose(
    pair: Pair,
    *,
    pose_checkpoint: Path,
    batch_size: int,
    labeled: bool,
    min_box_side: float,
    force: bool,
) -> str:
    if not pair.bboxes_npz.is_file():
        raise FileNotFoundError(f"missing {pair.bboxes_npz}; run --step boxes first")
    if finetune_h5_exists(pair.dest) and not force:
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
    print(f"[pose] {pair.stem}", flush=True)
    subprocess.run(cmd, check=True)
    return "pose_ok"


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
    args = p.parse_args(argv)

    out_dir = args.out.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    pairs = discover_pairs(
        args.data_dir.resolve(),
        out_dir,
        recursive=not args.no_recursive,
    )
    if args.limit and args.limit > 0:
        pairs = pairs[: int(args.limit)]
    print(f"discovered {len(pairs)} video/slp pair(s) -> {out_dir}", flush=True)
    if args.dry_run:
        for pair in pairs:
            print(
                f"  {pair.stem}\n    video={pair.video}\n    slp={pair.slp}\n    dest={pair.dest}",
                flush=True,
            )
        return 0

    if args.step in ("pose", "all") and not args.fine_tune_pose.resolve().is_file():
        raise FileNotFoundError(
            f"missing pose checkpoint: {args.fine_tune_pose.resolve()} "
            "(copy from lab share into inputs/models/sa_tvm_ladder_d/)"
        )

    results: list[dict] = []
    n_err = 0
    for pair in pairs:
        row: dict = {
            "stem": pair.stem,
            "video": str(pair.video),
            "slp": str(pair.slp),
            "dest": str(pair.dest),
        }
        try:
            if args.step in ("boxes", "all"):
                row["boxes"] = run_boxes(
                    pair, fixed_side=float(args.fixed_side), force=bool(args.force)
                )
            if args.step in ("pose", "all"):
                row["pose"] = run_pose(
                    pair,
                    pose_checkpoint=args.fine_tune_pose.resolve(),
                    batch_size=int(args.batch_size),
                    labeled=not bool(args.no_labeled),
                    min_box_side=float(args.min_box_side),
                    force=bool(args.force),
                )
            row["status"] = "ok"
        except Exception as exc:  # noqa: BLE001 — batch continues
            n_err += 1
            row["status"] = "error"
            row["error"] = f"{type(exc).__name__}: {exc}"
            print(f"ERROR {pair.stem}: {row['error']}", flush=True)
        results.append(row)

    summary = {
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "data_dir": str(args.data_dir.resolve()),
        "out": str(out_dir),
        "step": args.step,
        "n_pairs": len(pairs),
        "n_error": n_err,
        "results": results,
    }
    summary_path = out_dir / f"batch_summary_{args.step}.json"
    summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"summary -> {summary_path}  errors={n_err}/{len(pairs)}", flush=True)
    return 1 if n_err else 0


if __name__ == "__main__":
    raise SystemExit(main())
