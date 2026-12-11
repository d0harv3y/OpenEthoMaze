"""Install multi-cohort frames into an existing ladder-D DLC project + seed.

Does **not** overwrite an existing CollectedData_*.h5 (keeps your Test1 labels).
Copies new stem PNGs into labeled-data/, seeds SLEAP→SA for new stems only,
registers video paths in config.yaml video_sets.

OEM env::

    uv run python ehram_sa_tvm_repose/scripts/install_diverse_label_pack.py
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from seed_dlc_collected_data import build_collected  # noqa: E402


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--manifest",
        type=Path,
        default=Path(
            r"C:\Users\d0harv3y\Code\OpenEthoMaze\ehram_sa_tvm_repose\out\ladder_d"
            r"\frame_manifest_diverse.json"
        ),
    )
    p.add_argument(
        "--project",
        type=Path,
        default=Path(
            r"C:\Users\d0harv3y\Code\OpenEthoMaze\ehram_sa_tvm_repose\out\ladder_d"
            r"\ehram_sa_tvm_D-oem-2026-12-09"
        ),
    )
    p.add_argument("--scorer", type=str, default="oem")
    p.add_argument("--sleap-score-min", type=float, default=0.35)
    p.add_argument("--force-reseed", action="store_true", help="Overwrite existing seeds")
    args = p.parse_args()

    manifest = json.loads(args.manifest.resolve().read_text(encoding="utf-8"))
    project = args.project.resolve()
    cfg_path = project / "config.yaml"
    if not cfg_path.is_file():
        raise FileNotFoundError(cfg_path)

    with cfg_path.open(encoding="utf-8") as f:
        cfg = yaml.safe_load(f)

    video_sets = cfg.get("video_sets") or {}
    if not isinstance(video_sets, dict):
        video_sets = {}

    frames_root = args.manifest.resolve().parent / "frames"
    labeled_root = project / "labeled-data"
    videos_dir = project / "videos"
    videos_dir.mkdir(parents=True, exist_ok=True)

    installed: list[dict] = []
    for block in manifest.get("videos", []):
        stem = block["video_stem"]
        src = frames_root / stem
        if not src.is_dir():
            print(f"skip missing frames {src}")
            continue
        dst = labeled_root / stem
        dst.mkdir(parents=True, exist_ok=True)
        n_png = 0
        for png in sorted(src.glob("img*.png")):
            shutil.copy2(png, dst / png.name)
            n_png += 1

        h5_out = dst / f"CollectedData_{args.scorer}.h5"
        if h5_out.is_file() and not args.force_reseed:
            print(f"keep existing labels {stem} ({n_png} pngs, seed present)")
            installed.append({"stem": stem, "n_png": n_png, "seeded": False, "kept": True})
        else:
            df = build_collected(
                labeled_dir=dst,
                slp=Path(block["slp"]),
                sa_h5=None,  # multi-cohort: SLEAP-8 only; you fill the rest
                scorer=args.scorer,
                sleap_score_min=args.sleap_score_min,
                sa_lik_min=0.15,
                synthesize_head_midpoint=True,
            )
            df.to_hdf(h5_out, key="df_with_missing", mode="w")
            df.to_csv(dst / f"CollectedData_{args.scorer}.csv")
            print(f"seeded {stem}: {n_png} pngs -> {h5_out.name}")
            installed.append({"stem": stem, "n_png": n_png, "seeded": True, "kept": False})

        # Register a stub video path for DLC (frames are what matter for labeling)
        src_video = Path(block["video"])
        stub = videos_dir / f"{stem}.mp4"
        if src_video.is_file() and not stub.is_file():
            # symlink if possible, else skip copy of huge files — DLC mainly needs the key
            try:
                stub.symlink_to(src_video)
            except OSError:
                # Windows without symlink privilege: just point config at source
                stub = src_video
        video_key = str(stub if stub.is_file() else src_video)
        if video_key not in video_sets:
            video_sets[video_key] = {"crop": [0, 0, 0, 0]}

    cfg["video_sets"] = video_sets
    with cfg_path.open("w", encoding="utf-8") as f:
        yaml.safe_dump(cfg, f, sort_keys=False)

    summary = {
        "project": str(project),
        "installed": installed,
        "n_stems": len(installed),
        "n_png_total": sum(x["n_png"] for x in installed),
    }
    out = project / "diverse_pack_install.json"
    out.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))
    print(f"wrote {out}")
    print("Next: launch_label_gui.py and label each new stem (Test1 already done).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
