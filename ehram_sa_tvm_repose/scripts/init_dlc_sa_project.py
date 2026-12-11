"""Create a DeepLabCut project with SA-TVM 27 bodyparts for ladder D.

Run with DeepLabCut venv (PowerShell)::

    cd C:\\Users\\d0harv3y\\Code\\DeepLabCut
    .\\.venv\\Scripts\\python.exe `
      C:\\Users\\d0harv3y\\Code\\OpenEthoMaze\\ehram_sa_tvm_repose\\scripts\\init_dlc_sa_project.py
"""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

# OEM pilot root on path for bodypart list
_OEM = Path(r"C:\Users\d0harv3y\Code\OpenEthoMaze")
if str(_OEM) not in sys.path:
    sys.path.insert(0, str(_OEM))

from ehram_sa_tvm_repose.sa_tvm_parts import SA_TVM_BODYPARTS  # noqa: E402


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--project-path",
        type=Path,
        default=Path(r"C:\Users\d0harv3y\Code\OpenEthoMaze\ehram_sa_tvm_repose\out\ladder_d\dlc_project"),
    )
    p.add_argument("--project-name", type=str, default="ehram_sa_tvm_D")
    p.add_argument("--experimenter", type=str, default="oem")
    p.add_argument(
        "--video",
        type=Path,
        default=Path(r"C:\Users\d0harv3y\Code\OpenEthoMaze\ehram_sa_tvm_repose\out\Test1_masked_noholes.mp4"),
    )
    p.add_argument(
        "--frames-dir",
        type=Path,
        default=Path(
            r"C:\Users\d0harv3y\Code\OpenEthoMaze\ehram_sa_tvm_repose\out\ladder_d\frames\Test1_masked_noholes"
        ),
        help="Extracted PNGs from select_label_frames.py (copied into labeled-data)",
    )
    p.add_argument("--video-stem", type=str, default="Test1_masked_noholes")
    args = p.parse_args()

    import deeplabcut

    project_path = args.project_path.resolve()
    project_path.parent.mkdir(parents=True, exist_ok=True)
    video = args.video.resolve()
    if not video.is_file():
        raise FileNotFoundError(video)

    # create_new_project returns path to config.yaml
    cfg = deeplabcut.create_new_project(
        args.project_name,
        args.experimenter,
        [str(video)],
        working_directory=str(project_path.parent),
        copy_videos=True,
        multianimal=False,
    )
    print(f"project config: {cfg}")

    # Force SA-TVM bodypart list
    edits = {
        "bodyparts": list(SA_TVM_BODYPARTS),
        "skeleton": [
            ["nose", "head_midpoint"],
            ["head_midpoint", "neck"],
            ["neck", "mouse_center"],
            ["mouse_center", "tail_base"],
            ["tail_base", "tail1"],
            ["left_shoulder", "left_hip"],
            ["right_shoulder", "right_hip"],
        ],
        "dotsize": 4,
        "pcutoff": 0.4,
    }
    deeplabcut.auxiliaryfunctions.edit_config(cfg, edits)

    # Install extracted frames into labeled-data/<stem>/
    frames_src = args.frames_dir.resolve()
    if frames_src.is_dir():
        labeled = Path(cfg).parent / "labeled-data" / args.video_stem
        labeled.mkdir(parents=True, exist_ok=True)
        n = 0
        for png in sorted(frames_src.glob("*.png")):
            shutil.copy2(png, labeled / png.name)
            n += 1
        print(f"copied {n} PNGs -> {labeled}")
    else:
        print(f"warning: frames dir missing ({frames_src}); run select_label_frames.py first")

    print("Next: seed_dlc_collected_data.py, then deeplabcut.label_frames(cfg)")
    print(cfg)
    return 0


if __name__ == "__main__":
    sys.exit(main())
