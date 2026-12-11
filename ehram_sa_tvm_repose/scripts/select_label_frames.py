"""Pick diverse frames for ladder D and write PNGs + manifest.

Single-video (legacy)::

    uv run python ehram_sa_tvm_repose/scripts/select_label_frames.py

Multi-cohort smoke library (quality strata good/mid/rough)::

    uv run python ehram_sa_tvm_repose/scripts/select_label_frames.py \\
      --library ehram_sa_tvm_repose/out/ladder_d/smoke_library.json \\
      --n-per-video 12 --apply-mask
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import cv2
import numpy as np

from maze.core.anatomy import STANDARD_NODE_NAMES
from maze.pipeline.io.sleap_loader import load_slp_file

# sibling script (scripts/ is not always a package)
sys.path.insert(0, str(Path(__file__).resolve().parent))
from mask_ehram_video import load_walkable_mask  # noqa: E402


def score_frame(traces: dict, fi: int, score_min: float) -> float:
    total = 0.0
    n = 0
    for name in STANDARD_NODE_NAMES:
        tr = traces[name]
        if not tr["visible"][fi]:
            continue
        sc = float(tr["score"][fi])
        if np.isnan(sc) or sc < score_min:
            continue
        total += sc
        n += 1
    if n < 3:
        return -1.0
    return total / n


def soft_score_frame(traces: dict, fi: int) -> float:
    """Mean SLEAP score over any visible nodes (allows rough / low-quality picks)."""
    total = 0.0
    n = 0
    for name in STANDARD_NODE_NAMES:
        tr = traces[name]
        if not tr["visible"][fi]:
            continue
        sc = float(tr["score"][fi])
        if np.isnan(sc):
            continue
        total += sc
        n += 1
    if n < 1:
        return -1.0
    return total / n


def pick_indices(n_frames: int, traces: dict, *, n_pick: int, score_min: float) -> list[int]:
    """Even grid, then replace weakest with high-score frames not already picked."""
    if n_frames <= n_pick:
        return list(range(n_frames))
    step = max(1, n_frames // n_pick)
    grid = list(range(0, n_frames, step))[:n_pick]
    scored = [(score_frame(traces, i, score_min), i) for i in range(n_frames)]
    scored.sort(reverse=True)
    picked = set(grid)
    for sc, i in scored:
        if len(picked) >= n_pick:
            break
        if sc < score_min:
            break
        picked.add(i)
    grid_scores = [(score_frame(traces, i, score_min), i) for i in list(picked)]
    grid_scores.sort()
    unused = [i for sc, i in scored if i not in picked and sc >= score_min]
    out = list(picked)
    ui = 0
    for sc, i in grid_scores:
        if sc >= score_min or ui >= len(unused):
            break
        out.remove(i)
        out.append(unused[ui])
        ui += 1
    return sorted(out)[:n_pick]


def _space_pick(candidates: list[int], n: int) -> list[int]:
    """Pick n indices from sorted candidates with even temporal spacing."""
    if n <= 0 or not candidates:
        return []
    if len(candidates) <= n:
        return list(candidates)
    # greedy: maximize min gap
    chosen = [candidates[0], candidates[-1]] if n >= 2 else [candidates[len(candidates) // 2]]
    while len(chosen) < n:
        best_i = None
        best_gap = -1
        chosen_set = set(chosen)
        for i in candidates:
            if i in chosen_set:
                continue
            gap = min(abs(i - c) for c in chosen)
            if gap > best_gap:
                best_gap = gap
                best_i = i
        if best_i is None:
            break
        chosen.append(best_i)
    return sorted(chosen)


def pick_indices_stratified(
    n_frames: int,
    traces: dict,
    *,
    n_pick: int,
    score_min: float,
) -> list[tuple[int, str, float]]:
    """Return (frame_index, stratum, soft_score) with good/mid/rough diversity.

    Strata are SLEAP soft-score terciles among frames with ≥1 visible node.
    Rough bucket also pulls a few near-invisible frames when available (video
    quality / lighting proxies across cohorts).
    """
    if n_frames <= 0:
        return []
    if n_frames <= n_pick:
        return [
            (i, "all", soft_score_frame(traces, i))
            for i in range(n_frames)
        ]

    scored: list[tuple[float, int]] = []
    empty: list[int] = []
    for i in range(n_frames):
        sc = soft_score_frame(traces, i)
        if sc < 0:
            empty.append(i)
        else:
            scored.append((sc, i))

    scored.sort()  # low → high
    n_good = max(1, n_pick // 3)
    n_rough = max(1, n_pick // 3)
    n_mid = max(1, n_pick - n_good - n_rough)

    if not scored:
        # no SLEAP at all — even temporal grid
        step = max(1, n_frames // n_pick)
        return [(i, "empty", -1.0) for i in range(0, n_frames, step)[:n_pick]]

    scores_only = [s for s, _ in scored]
    q33 = float(np.percentile(scores_only, 33))
    q66 = float(np.percentile(scores_only, 66))

    rough_pool = [i for s, i in scored if s <= q33]
    mid_pool = [i for s, i in scored if q33 < s <= q66]
    good_pool = [i for s, i in scored if s > q66]

    # Prefer hard-score failures into rough when soft score exists but < score_min
    hard_fails = [i for s, i in scored if score_frame(traces, i, score_min) < 0]
    for i in hard_fails:
        if i not in rough_pool:
            rough_pool.append(i)

    # Inject a few truly empty frames into rough (cohort quality worst case)
    n_empty_inject = min(max(1, n_rough // 3), len(empty)) if empty else 0
    empty_pick = _space_pick(empty, n_empty_inject)

    rough_n = max(0, n_rough - len(empty_pick))
    picks: list[tuple[int, str, float]] = []
    for i in empty_pick:
        picks.append((i, "empty", -1.0))
    for i in _space_pick(sorted(set(rough_pool)), rough_n):
        picks.append((i, "rough", soft_score_frame(traces, i)))
    for i in _space_pick(sorted(set(mid_pool)), n_mid):
        picks.append((i, "mid", soft_score_frame(traces, i)))
    for i in _space_pick(sorted(set(good_pool)), n_good):
        picks.append((i, "good", soft_score_frame(traces, i)))

    # Dedup + top up if strata undersized
    seen: set[int] = set()
    uniq: list[tuple[int, str, float]] = []
    for fi, st, sc in picks:
        if fi in seen:
            continue
        seen.add(fi)
        uniq.append((fi, st, sc))

    if len(uniq) < n_pick:
        remaining = [i for i in range(n_frames) if i not in seen]
        for i in _space_pick(remaining, n_pick - len(uniq)):
            uniq.append((i, "fill", soft_score_frame(traces, i)))

    uniq.sort(key=lambda t: t[0])
    return uniq[:n_pick]


def _extract_frames(
    *,
    video: Path,
    indices: list[tuple[int, str, float]],
    frames_dir: Path,
    mask: np.ndarray | None,
    out_dir: Path,
) -> list[dict]:
    frames_dir.mkdir(parents=True, exist_ok=True)
    cap = cv2.VideoCapture(str(video))
    if not cap.isOpened():
        raise FileNotFoundError(video)
    entries: list[dict] = []
    for fi, stratum, soft_sc in indices:
        cap.set(cv2.CAP_PROP_POS_FRAMES, fi)
        ok, frame = cap.read()
        if not ok:
            continue
        if mask is not None:
            if mask.shape[:2] != frame.shape[:2]:
                raise ValueError(
                    f"mask {mask.shape[:2]} != frame {frame.shape[:2]} for {video}"
                )
            frame = frame.copy()
            frame[mask == 0] = 0
        fname = f"img{fi:05d}.png"
        path = frames_dir / fname
        cv2.imwrite(str(path), frame)
        entries.append(
            {
                "frame_index": fi,
                "file_name": fname,
                "rel_path": str(path.relative_to(out_dir)).replace("\\", "/"),
                "stratum": stratum,
                "sleap_soft_score": round(float(soft_sc), 4),
            }
        )
    cap.release()
    return entries


def _run_one(
    *,
    video: Path,
    slp: Path,
    out_dir: Path,
    video_stem: str,
    n_frames: int,
    score_min: float,
    stratified: bool,
    apply_mask: bool,
    ehram_h5: Path | None,
    slot: str | None = None,
) -> dict:
    td = load_slp_file(slp)
    if td is None:
        raise RuntimeError(f"SLEAP load failed: {slp}")

    cap = cv2.VideoCapture(str(video))
    if not cap.isOpened():
        raise FileNotFoundError(video)
    n_video = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    cap.release()
    n = min(td.n_frames, n_video)

    mask = None
    if apply_mask:
        if ehram_h5 is None or not ehram_h5.is_file():
            raise FileNotFoundError(f"--apply-mask needs ehram_results.h5; got {ehram_h5}")
        mask = load_walkable_mask(ehram_h5, height, width, cut_holes=False)

    frames_dir = out_dir / "frames" / video_stem
    if stratified:
        picked = pick_indices_stratified(n, td.traces, n_pick=n_frames, score_min=score_min)
    else:
        idxs = pick_indices(n, td.traces, n_pick=n_frames, score_min=score_min)
        picked = [(i, "legacy", score_frame(td.traces, i, score_min)) for i in idxs]

    entries = _extract_frames(
        video=video,
        indices=picked,
        frames_dir=frames_dir,
        mask=mask,
        out_dir=out_dir,
    )
    # attach hard score for QC
    for e in entries:
        e["sleap_mean_score"] = round(
            score_frame(td.traces, int(e["frame_index"]), score_min), 4
        )

    return {
        "slot": slot,
        "video": str(video),
        "slp": str(slp),
        "video_stem": video_stem,
        "n_requested": n_frames,
        "n_written": len(entries),
        "score_min": score_min,
        "stratified": stratified,
        "apply_mask": apply_mask,
        "n_video_frames": n_video,
        "frames": entries,
    }


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--library",
        type=Path,
        default=None,
        help="smoke_library.json — multi-cohort expand mode",
    )
    p.add_argument(
        "--video",
        type=Path,
        default=Path("ehram_sa_tvm_repose/out/Test1_masked_noholes.mp4"),
    )
    p.add_argument(
        "--slp",
        type=Path,
        default=Path(
            r"C:\Users\d0harv3y\Desktop\ehram\IMPRESS_ehram_standard format"
            r"\EHRAM Cohort 1 DARPA videos\Test 1.h5.slp"
        ),
    )
    p.add_argument(
        "--out-dir",
        type=Path,
        default=Path("ehram_sa_tvm_repose/out/ladder_d"),
    )
    p.add_argument("--n-frames", type=int, default=25, help="Single-video mode")
    p.add_argument("--n-per-video", type=int, default=12, help="Library mode per clip")
    p.add_argument("--score-min", type=float, default=0.35)
    p.add_argument(
        "--video-stem",
        type=str,
        default="Test1_masked_noholes",
        help="Folder name under labeled-data / frames (single-video)",
    )
    p.add_argument(
        "--stratified",
        action="store_true",
        default=True,
        help="good/mid/rough SLEAP terciles (default on for --library)",
    )
    p.add_argument("--no-stratified", action="store_true")
    p.add_argument(
        "--apply-mask",
        action="store_true",
        help="Black out outside hub+8 arms on extracted PNGs (holes stay lit)",
    )
    p.add_argument(
        "--ehram-h5",
        type=Path,
        default=Path("data/ehram_results.h5"),
    )
    p.add_argument(
        "--include-skipped",
        action="store_true",
        help="Also expand videos marked skip_expand in the library",
    )
    args = p.parse_args()
    stratified = bool(args.stratified) and not bool(args.no_stratified)
    out_dir = args.out_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    if args.library is None:
        # legacy single-video path
        block = _run_one(
            video=args.video.resolve(),
            slp=args.slp.resolve(),
            out_dir=out_dir,
            video_stem=args.video_stem,
            n_frames=args.n_frames,
            score_min=args.score_min,
            stratified=False if args.no_stratified else stratified,
            apply_mask=bool(args.apply_mask),
            ehram_h5=args.ehram_h5.resolve() if args.apply_mask else None,
        )
        man_path = out_dir / "frame_manifest.json"
        block["label_hint"] = (
            "Correct seeds in DLC GUI; prioritize head_midpoint + ears when visible."
        )
        man_path.write_text(json.dumps(block, indent=2), encoding="utf-8")
        print(f"wrote {block['n_written']} frames -> {out_dir / 'frames' / args.video_stem}")
        print(f"manifest -> {man_path}")
        return 0

    lib_path = args.library.resolve()
    lib = json.loads(lib_path.read_text(encoding="utf-8"))
    root = Path(lib["root"])
    ehram_h5 = Path(lib.get("ehram_h5", args.ehram_h5)).resolve()
    # Library expand always masks PNGs (holes lit) so cohorts match Test1 look.
    apply_mask = True if args.library is not None else bool(args.apply_mask)

    blocks: list[dict] = []
    for entry in lib["videos"]:
        if entry.get("skip_expand") and not args.include_skipped:
            print(f"skip {entry['slot']} ({entry['stem']}) — already labeled")
            continue
        folder = entry["folder"]
        file_stem = entry["file_stem"]
        video = root / folder / f"{file_stem}.mp4"
        slp = root / folder / f"{file_stem}.h5.slp"
        if not video.is_file():
            print(f"MISSING video {video}")
            continue
        if not slp.is_file():
            print(f"MISSING slp {slp}")
            continue
        print(f"select {entry['slot']} -> {entry['stem']} ({args.n_per_video} frames)…")
        block = _run_one(
            video=video.resolve(),
            slp=slp.resolve(),
            out_dir=out_dir,
            video_stem=entry["stem"],
            n_frames=args.n_per_video,
            score_min=args.score_min,
            stratified=stratified,
            apply_mask=apply_mask,
            ehram_h5=ehram_h5,
            slot=entry["slot"],
        )
        block["why"] = entry.get("why")
        blocks.append(block)
        strata = {}
        for fr in block["frames"]:
            strata[fr["stratum"]] = strata.get(fr["stratum"], 0) + 1
        print(f"  wrote {block['n_written']}  strata={strata}")

    manifest = {
        "library": str(lib_path),
        "n_videos": len(blocks),
        "n_frames_total": sum(b["n_written"] for b in blocks),
        "n_per_video": args.n_per_video,
        "stratified": stratified,
        "apply_mask": apply_mask,
        "ehram_h5": str(ehram_h5),
        "label_hint": (
            "Correct seeds; keep Test1 labels intact. "
            "Prioritize head_midpoint + ears; delete bad SA fills."
        ),
        "videos": blocks,
    }
    man_path = out_dir / "frame_manifest_diverse.json"
    man_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"\ntotal {manifest['n_frames_total']} frames across {len(blocks)} videos")
    print(f"manifest -> {man_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
