"""Zero-shot SA-TVM on one masked EHRAM video (DLC from-source env).

Run from DeepLabCut checkout with that venv, e.g. PowerShell::

    cd C:\\Users\\d0harv3y\\Code\\DeepLabCut
    .\\.venv\\Scripts\\python.exe C:\\Users\\d0harv3y\\Code\\OpenEthoMaze\\ehram_sa_tvm_repose\\scripts\\smoke_zero_shot.py
"""

from __future__ import annotations

import argparse
from pathlib import Path

import deeplabcut


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument(
        "--video",
        type=Path,
        default=Path(r"C:\Users\d0harv3y\Code\OpenEthoMaze\ehram_sa_tvm_repose\out\Test1_masked.mp4"),
    )
    p.add_argument(
        "--dest",
        type=Path,
        default=Path(r"C:\Users\d0harv3y\Code\OpenEthoMaze\ehram_sa_tvm_repose\out\zero_shot"),
    )
    args = p.parse_args()
    video = args.video.resolve()
    dest = args.dest.resolve()
    if not video.is_file():
        raise FileNotFoundError(video)
    dest.mkdir(parents=True, exist_ok=True)
    print(f"video={video}")
    print(f"dest={dest}")
    deeplabcut.video_inference_superanimal(
        [str(video)],
        "superanimal_topviewmouse",
        model_name="hrnet_w32",
        detector_name="fasterrcnn_resnet50_fpn_v2",
        max_individuals=1,
        video_adapt=False,
        cropping=None,
        dest_folder=str(dest),
    )
    print("done")


if __name__ == "__main__":
    main()
