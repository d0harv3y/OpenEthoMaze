"""Regression tests for kpMS use_bodyparts subsetting and all-NaN keypoint fill."""

from __future__ import annotations

from pathlib import Path

import h5py
import numpy as np

from maze.kpms.preprocess import (
    KpmsPreprocessConfig,
    _fill_remaining_nan_keypoints,
    build_kpms_inputs,
)
from maze.pipeline.io.file_discovery import TrialManifest
from maze.pipeline.tracking_io import write_pose_tracking


def test_fill_remaining_nan_keypoints_uses_centroid_and_zeros_conf() -> None:
    coords = np.array(
        [
            [[10.0, 20.0], [30.0, 40.0], [np.nan, np.nan]],
            [[20.0, 40.0], [40.0, 60.0], [np.nan, np.nan]],
        ],
        dtype=np.float32,
    )
    conf = np.array([[0.9, 0.8, 0.15], [0.9, 0.7, 0.12]], dtype=np.float32)
    out_xy, out_c = _fill_remaining_nan_keypoints(coords, conf)
    assert np.isfinite(out_xy).all()
    np.testing.assert_allclose(out_xy[0, 2], [20.0, 30.0])
    np.testing.assert_allclose(out_xy[1, 2], [30.0, 50.0])
    assert out_c[0, 2] == 0.0 and out_c[1, 2] == 0.0
    assert out_c[0, 0] == np.float32(0.9)


def test_build_kpms_inputs_respects_use_bodyparts(tmp_path: Path) -> None:
    h5_path = tmp_path / "mouse_smoke.h5"
    nodes = ("nose", "left_ear", "right_ear", "tail_base", "tail4")
    t = 25
    xy = np.zeros((t, len(nodes), 2), dtype=np.float32)
    for k in range(len(nodes)):
        xy[:, k, 0] = 100.0 + k * 5.0
        xy[:, k, 1] = 200.0 + k * 5.0
    score = np.full((t, len(nodes)), 0.9, dtype=np.float32)
    score[:, -1] = 0.05  # dead tail4
    valid = (score > 0.2).astype(np.uint8)

    with h5py.File(h5_path, "w") as h5:
        g = h5.require_group("Coh4_A/RECOV/T01")
        write_pose_tracking(
            g,
            frame_index=np.arange(t, dtype=np.uint32),
            x=xy[:, :, 0],
            y=xy[:, :, 1],
            score=score,
            valid=valid,
            node_names=nodes,
            pose_source="superanimal_topviewmouse",
            fps=20.0,
            h5=h5,
        )

    m = TrialManifest(
        animal_id="Coh4_A",
        session="RECOV",
        trial="T01",
        input_h5_path=h5_path,
        video_path=None,
        sleap_path=None,
        has_tracking_pose=True,
    )
    wanted = ("nose", "left_ear", "right_ear", "tail_base")
    cfg = KpmsPreprocessConfig(pose_stream="pose", db_path=h5_path, use_bodyparts=wanted)
    coords, confs, bps, skipped = build_kpms_inputs([m], cfg)
    assert skipped == []
    assert bps == list(wanted)
    assert len(coords) == 1
    arr = next(iter(coords.values()))
    assert arr.shape[1:] == (4, 2)
    assert np.isfinite(arr).all()
