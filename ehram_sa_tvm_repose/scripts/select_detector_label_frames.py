"""Stratified frame pack for YOLO / detector box labels (no SLEAP required).

Discovers ``*.mp4`` under ``--data-dir``, skips folders named ``bork`` (and
optional extras), picks clips per top-level session folder, writes PNGs +
``manifest.jsonl``.

Spike default (~100 frames)::

    uv run python ehram_sa_tvm_repose/scripts/select_detector_label_frames.py \\
      --data-dir \"C:/Users/.../EHRAM_KesnerLab_Vids_for_DOH\" \\
      --out ehram_sa_tvm_repose/out/detector_labels/kesner_mouse_pack \\
      --clips-per-session 3 --frames-per-clip 10 --species mouse
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from pathlib import Path

import cv2


def _is_under_skipped(path: Path, data_dir: Path, skip_names: set[str]) -> bool:
    try:
        rel = path.resolve().relative_to(data_dir.resolve())
    except ValueError:
        return True
    return any(part.lower() in skip_names for part in rel.parts)


def discover_videos(data_dir: Path, skip_names: set[str]) -> list[Path]:
    vids = sorted(data_dir.rglob("*.mp4"))
    return [p for p in vids if p.is_file() and not _is_under_skipped(p, data_dir, skip_names)]


def session_key(video: Path, data_dir: Path) -> str:
    rel = video.resolve().relative_to(data_dir.resolve())
    return rel.parts[0] if len(rel.parts) > 1 else "_root"


def pick_frame_indices(n_frames: int, n_pick: int, *, seed: int) -> list[int]:
    if n_frames <= 0:
        return []
    if n_frames <= n_pick:
        return list(range(n_frames))
    # Even grid, then jitter with a fixed RNG so re-runs are stable per seed.
    step = max(1, n_frames // n_pick)
    grid = list(range(0, n_frames, step))[:n_pick]
    rng = random.Random(seed)
    # Mild ±jitter (≤2% of length) to avoid identical phase across clips.
    max_j = max(1, n_frames // 50)
    out: list[int] = []
    seen: set[int] = set()
    for i in grid:
        j = i + rng.randint(-max_j, max_j)
        j = min(max(0, j), n_frames - 1)
        if j in seen:
            j = i
        seen.add(j)
        out.append(j)
    while len(out) < n_pick:
        j = rng.randrange(n_frames)
        if j not in seen:
            seen.add(j)
            out.append(j)
    return sorted(out)


def select_clips(
    videos: list[Path],
    data_dir: Path,
    *,
    clips_per_session: int,
    seed: int,
) -> list[Path]:
    by_session: dict[str, list[Path]] = {}
    for v in videos:
        by_session.setdefault(session_key(v, data_dir), []).append(v)
    rng = random.Random(seed)
    chosen: list[Path] = []
    for session in sorted(by_session):
        pool = sorted(by_session[session])
        k = min(clips_per_session, len(pool))
        chosen.extend(rng.sample(pool, k) if k < len(pool) else pool)
    return chosen


def extract_frame(cap: cv2.VideoCapture, fi: int) -> object | None:
    cap.set(cv2.CAP_PROP_POS_FRAMES, fi)
    ok, frame = cap.read()
    return frame if ok else None


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--data-dir", type=Path, required=True)
    p.add_argument(
        "--out",
        type=Path,
        default=Path("ehram_sa_tvm_repose/out/detector_labels/kesner_mouse_pack"),
    )
    p.add_argument("--clips-per-session", type=int, default=3)
    p.add_argument("--frames-per-clip", type=int, default=10)
    p.add_argument("--species", type=str, default="mouse")
    p.add_argument("--seed", type=int, default=42)
    p.add_argument(
        "--skip-dir",
        action="append",
        default=["bork"],
        help="Directory name to skip (repeatable; default includes bork)",
    )
    p.add_argument("--dry-run", action="store_true")
    args = p.parse_args()

    data_dir = args.data_dir.resolve()
    if not data_dir.is_dir():
        print(f"data-dir missing: {data_dir}", file=sys.stderr)
        return 2

    skip_names = {n.lower() for n in args.skip_dir}
    videos = discover_videos(data_dir, skip_names)
    if not videos:
        print("no mp4 found", file=sys.stderr)
        return 2

    clips = select_clips(
        videos,
        data_dir,
        clips_per_session=args.clips_per_session,
        seed=args.seed,
    )
    print(
        f"discovered={len(videos)} sessions={len({session_key(v, data_dir) for v in videos})} "
        f"clips={len(clips)} frames_target={len(clips) * args.frames_per_clip}"
    )

    if args.dry_run:
        for c in clips:
            print(f"  {session_key(c, data_dir)} / {c.name}")
        return 0

    images_dir = args.out / "images"
    images_dir.mkdir(parents=True, exist_ok=True)
    labels_dir = args.out / "labels"
    labels_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = args.out / "manifest.jsonl"

    n_written = 0
    with manifest_path.open("w", encoding="utf-8") as mf:
        for clip_i, video in enumerate(clips):
            cap = cv2.VideoCapture(str(video))
            if not cap.isOpened():
                print(f"skip unreadable: {video}", file=sys.stderr)
                continue
            n_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
            width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
            height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
            fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
            indices = pick_frame_indices(
                n_frames,
                args.frames_per_clip,
                seed=args.seed + clip_i * 17,
            )
            sess = session_key(video, data_dir)
            stem = video.stem
            for fi in indices:
                frame = extract_frame(cap, fi)
                if frame is None:
                    continue
                image_id = f"{sess}__{stem}__f{fi:06d}"
                # Sanitize path separators that can appear in session names.
                image_id = image_id.replace("\\", "_").replace("/", "_")
                png = images_dir / f"{image_id}.png"
                if not cv2.imwrite(str(png), frame):
                    print(f"write failed: {png}", file=sys.stderr)
                    continue
                # Empty label stub — fill via label_yolo_boxes.py
                label_path = labels_dir / f"{image_id}.txt"
                if not label_path.exists():
                    label_path.write_text("", encoding="utf-8")
                rec = {
                    "image_id": image_id,
                    "image": str(png.resolve()),
                    "label": str(label_path.resolve()),
                    "video": str(video.resolve()),
                    "session": sess,
                    "frame_index": fi,
                    "width": width,
                    "height": height,
                    "fps": fps,
                    "species": args.species,
                }
                mf.write(json.dumps(rec) + "\n")
                n_written += 1
            cap.release()

    meta = {
        "data_dir": str(data_dir),
        "out": str(args.out.resolve()),
        "n_videos_discovered": len(videos),
        "n_clips": len(clips),
        "n_frames_written": n_written,
        "clips_per_session": args.clips_per_session,
        "frames_per_clip": args.frames_per_clip,
        "species": args.species,
        "seed": args.seed,
        "skip_dirs": sorted(skip_names),
    }
    (args.out / "pack_meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(json.dumps(meta, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
