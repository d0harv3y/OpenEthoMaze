# OEM YOLO box train/infer path

Research ticket: `02-oem-yolo-box-train-infer-path`  
Date: 2026-12-10

## Scope and vocabulary

- **OEM** = OpenEthoMaze.
- **YOLO** = You Only Look Once, the Ultralytics object-detection stack used here.
- **SA-TVM** = DeepLabCut SuperAnimal–TopViewMouse.
- **SLEAP** = Social LEAP Estimates Animal Poses.
- **QC** = quality control.
- Box conventions: Ultralytics inference exposes `xyxy = (x1, y1, x2, y2)`; the existing SA-TVM bridge consumes `xywh = (left, top, width, height)`.

This note answers what OEM currently supplies for YOLO training/inference and what must be added for a first rat+mouse batch spike whose detector feeds fixed-size, box-centered, pose-only SA-TVM inference.

## Executive finding

OEM has a small, usable **single-image/single-video-frame inference service** around Ultralytics. It can load a custom `.pt` checkpoint selected by `MAZE_YOLO_WEIGHTS`, return all detections as class/score/`xyxy` JSON, sandbox video paths, and cache the loaded model.

OEM does **not** contain a YOLO animal-training or fine-tuning path, a YOLO-format dataset builder, a full-video/per-frame box exporter, or an adapter from detections to the existing fixed-square `bboxes.npz` contract consumed by pose-only SA-TVM. No YOLO training script was found under `maze/cli/`, `scripts/`, `ehram_sa_tvm_repose/`, or the active service package.

The shortest spike is therefore not a new service API. It is two pilot scripts under `ehram_sa_tvm_repose/scripts/`: (1) build/train a one-class custom rodent detector and (2) run it sequentially over a video and write the already-proven `bboxes.npz` + metadata contract. The local service can consume the resulting checkpoint later, but its request-per-frame HTTP shape is unnecessary overhead for the spike.

## What exists

### 1. Dependency and model selection

- `ultralytics` is in the `local-service` optional dependency group; the lock currently resolves Ultralytics `8.4.50`. The same lock resolves the project CUDA PyTorch build on Windows/Linux. Sources: [`pyproject.toml`](../../../pyproject.toml), [`uv.lock`](../../../uv.lock).
- `MAZE_YOLO_WEIGHTS` must name an existing file. If unset, empty, or invalid, YOLO is considered unconfigured and `/orm/detect` returns HTTP 503. Source: [`maze/controller/local_service/yolo.py`](../../../maze/controller/local_service/yolo.py).
- A request may choose alternate weights with the `weights` query parameter. A relative alternate must resolve below `MAZE_YOLO_WEIGHTS_DIR`; without that directory, only the configured default is allowed. Alternate files must have a `.pt` suffix. Source: [`maze/controller/local_service/yolo.py`](../../../maze/controller/local_service/yolo.py).
- The service lazily constructs `YOLO(str(weights_path))` and caches one model keyed by resolved weight path. Changing weights reloads the singleton cache. Source: [`maze/controller/local_service/yolo.py`](../../../maze/controller/local_service/yolo.py).
- The README documents only the environment variables and service launch; there is no training workflow. Source: [`readme.md`](../../../readme.md).

Implication: `MAZE_YOLO_WEIGHTS` is a **deployment hook for an already-trained PyTorch checkpoint**, not a training configuration.

### 2. Inference surface

`POST /orm/detect` accepts either:

1. multipart field `image`, decoded by OpenCV; or
2. JSON `{"video_path": "...", "frame_index": N}`, where the video must resolve under the configured data root and OpenCV seeks and reads one frame.

The backend calls:

```python
results = model.predict(source=image_bgr, verbose=False)
```

It parses only the first result and emits every returned box as:

```json
{
  "class_id": 0,
  "class_name": "rodent",
  "score": 0.9,
  "box": {"x1": 10.0, "y1": 20.0, "x2": 30.0, "y2": 40.0}
}
```

Sources: [`maze/controller/local_service/yolo.py`](../../../maze/controller/local_service/yolo.py), [`maze/controller/local_service/detect.py`](../../../maze/controller/local_service/detect.py), and [`maze/controller/local_service/routes/detect.py`](../../../maze/controller/local_service/routes/detect.py).

Useful existing behavior:

- sandboxed file access for video requests;
- explicit failures for missing dependency, invalid weights, load failure, and inference failure;
- health flags for configured versus loaded state;
- image and arbitrary-frame inference without loading YOLO into the Qt process.

Sources: [`maze/controller/local_service/routes/health.py`](../../../maze/controller/local_service/routes/health.py), [`maze/controller/local_service_launcher.py`](../../../maze/controller/local_service_launcher.py), and [`docs/rescue_plan.md`](../../../docs/rescue_plan.md).

### 3. Test coverage

The service tests cover:

- 503 when no weights are configured;
- mocked image and video-frame detections;
- video sandbox rejection;
- alternate-weight containment;
- an optional real-weights smoke test on a tiny image.

Continuous integration deliberately does not install Ultralytics or carry a `.pt` checkpoint; most inference is mocked. There is no real-video, sequential-box, custom-class, training, or export-contract test. Sources: [`tests/controller/local_service/test_detect.py`](../../../tests/controller/local_service/test_detect.py) and [`tests/controller/local_service/README.md`](../../../tests/controller/local_service/README.md).

### 4. The downstream box contract already exists

The EHRAM pilot already defines the useful handoff format:

- compressed NumPy file with `bboxes` shaped `(T, 4)` in pixel `xywh`;
- `valid` shaped `(T,)`;
- invalid rows filled with `NaN`;
- frame width, height, and frame count;
- adjacent JSON provenance/QC metadata.

`export_sleap_bboxes.py` establishes a fixed-square policy centered on the animal estimate, clamps the square into the image while retaining its size, and uses `130 × 130` pixels as the proven 640×480 rat default. [`smoke_sleap_bbox_pose.py`](../../../ehram_sa_tvm_repose/scripts/smoke_sleap_bbox_pose.py) turns that file into one bbox context per frame, optionally carries forward the last accepted box, and calls DeepLabCut pose inference with `detector_runner=None`.

Sources:

- [`ehram_sa_tvm_repose/scripts/export_sleap_bboxes.py`](../../../ehram_sa_tvm_repose/scripts/export_sleap_bboxes.py)
- [`ehram_sa_tvm_repose/scripts/smoke_sleap_bbox_pose.py`](../../../ehram_sa_tvm_repose/scripts/smoke_sleap_bbox_pose.py)
- [`ehram_sa_tvm_repose/docs/LADDER_D.md`](../../../ehram_sa_tvm_repose/docs/LADDER_D.md)
- [`ehram_sa_tvm_repose/docs/SA-TVM-repose-runbook.md`](../../../ehram_sa_tvm_repose/docs/SA-TVM-repose-runbook.md)

This is the right compatibility target for a YOLO exporter. The detector’s variable-size `xyxy` should supply a center; the export policy should then construct a configured fixed-size square and write pixel `xywh`.

## What does not exist

### Training/fine-tuning

No OEM code currently:

- creates Ultralytics detection labels (`class cx cy width height`, normalized to image dimensions);
- writes a dataset YAML with image roots and class names;
- makes leakage-safe train/validation splits by source video or animal;
- invokes `YOLO(...).train(...)`;
- records seed, base checkpoint, hyperparameters, package version, split manifest, or best-checkpoint path;
- resumes or compares detector runs;
- exports a trained model to ONNX/TensorRT or another deployment format.

Ultralytics itself supplies these APIs, but OEM has not wrapped them. Primary documentation:

- training: <https://docs.ultralytics.com/modes/train/>
- detection dataset format: <https://docs.ultralytics.com/datasets/detect/>
- model-format export: <https://docs.ultralytics.com/modes/export/>

For the first OEM spike, native `.pt` is sufficient because the shipped loader accepts only `.pt`; model-format export is not needed to export **box tracks**.

### Full-video box-track export

No OEM code currently:

- iterates all video frames through YOLO;
- filters detections by the custom rodent class and score;
- resolves zero or multiple detections to one animal;
- converts `xyxy` to a fixed-size square centered on the detection;
- clamps to frame bounds with an explicit small-frame policy;
- smooths centers, limits implausible frame-to-frame jumps, or carries forward short gaps;
- writes `bboxes.npz`, CSV/Parquet, overlay video, or per-frame QC;
- verifies frame-count alignment between video, boxes, and SA-TVM output.

The service endpoint can be called once per frame, but doing so repeatedly decodes/seeks the video for every HTTP request. A direct sequential OpenCV reader plus one loaded Ultralytics model is simpler and materially more efficient.

### Animal-specific semantics

The service returns all classes and performs no animal selection. Stock COCO weights are not a valid semantic shortcut: COCO’s class named `mouse` denotes the computer input device, not a laboratory mouse, and COCO has no rat class. A custom class such as `rodent` (or deliberately separate `rat` and `lab_mouse` classes) is required. Ultralytics’ COCO dataset definition is the primary class-list source: <https://docs.ultralytics.com/datasets/detect/coco/>.

For this batch, a **single `rodent` class** is the smallest defensible detector task if rat and mouse share the same camera geometry and only one animal appears per frame. Species-specific crop side can come from the trial manifest rather than the detector class. Two detector classes are warranted only if species discrimination is itself needed downstream.

## Minimal first-batch spike

### A. Labels and split

1. Select frames by **clip**, not random adjacent frames, across the rat and mouse appearance/position range: hub, arms/arena edges, blur, shadows, partial occlusion, and any mask boundary.
2. Label one tight animal box per visible animal. Do not label the desired 130-pixel pose crop as the detector target; train the detector on the animal extent, then derive the fixed crop from its center.
3. Use a held-out-video/held-out-animal validation split to avoid near-duplicate frame leakage.
4. Existing SLEAP keypoints can seed rat boxes, but manually inspect them and include manually labeled mouse frames. `build_sleap_bbox_train_map.py` produces pixel `xywh` mappings for DeepLabCut memory replay, not YOLO labels, so a conversion/export step is still required.

Minimum new artifact: a reproducible dataset-builder script that writes:

- extracted images;
- normalized YOLO label text files;
- `dataset.yaml`;
- source video/frame/species manifest;
- train/validation split manifest.

### B. Fine-tune

Add a thin pilot command that:

1. loads an explicitly selected pretrained Ultralytics detection checkpoint;
2. calls `model.train(data=..., project=..., name=..., seed=..., device=...)`;
3. records all arguments and package/runtime versions;
4. exposes the resulting `weights/best.pt` for `MAZE_YOLO_WEIGHTS`.

Do not bury this in `maze-local-service`: training is an offline, long-running workflow with different failure and provenance requirements. Keep the first implementation under `ehram_sa_tvm_repose/scripts/`; promote it into `maze/cli/` only after the spike fixes the contract.

### C. Sequential inference and box export

Add a second script that loads `best.pt` once, reads each video frame sequentially, and for each frame:

1. retain only the configured custom class and confidence threshold;
2. choose one detection using a documented rule:
   - highest confidence when there is one plausible candidate;
   - otherwise prefer continuity with the last accepted center, subject to a maximum jump;
3. derive `(cx, cy)` from detector `xyxy`;
4. make a species/config-specific square centered at `(cx, cy)`;
5. clamp it using the existing `box_fixed`/`_clamp_xywh` semantics;
6. write fresh/invalid status and raw detector confidence;
7. optionally carry forward only short gaps, while recording carried versus fresh frames.

Primary output should match the existing `bboxes.npz` keys so `load_contexts()` can be reused unchanged. Add sidecar metadata for:

- weights path and hash;
- Ultralytics version;
- video path and dimensions;
- class/score threshold;
- fixed side by species;
- temporal-selection and gap policy;
- counts of fresh, carried, missing, multiple-candidate, and rejected-jump frames.

Ultralytics’ prediction API and streaming behavior are documented at <https://docs.ultralytics.com/modes/predict/>.

### D. Spike QC and pass/fail evidence

Before full-batch use, produce:

- detector-box overlay and fixed-square-crop overlay;
- valid/fresh/carried percentages;
- multiple-detection and no-detection rates;
- center-jump distribution;
- box intersection-over-union on held-out manual labels;
- SA-TVM spot-chain QC and overlay using the ladder-D pose checkpoint;
- speed/throughput measured on the target machine.

The detector should be selected on the downstream requirement: the fixed crop must contain the whole animal and keep ladder-D pose stable. Detection intersection-over-union alone is insufficient because a tight box with a stable center can be acceptable even when its extent differs from the annotator’s.

## Integration boundary after the spike

If the spike passes:

1. copy `best.pt` and its provenance manifest to the other machine;
2. set `MAZE_YOLO_WEIGHTS` only for service-based spot checks;
3. use the sequential exporter for batch generation of `bboxes.npz`;
4. feed those files to the existing pose-only DeepLabCut path;
5. land pose later under the separately specified `tracking/pose` HDF5 contract.

The service can subsequently gain batch jobs if interactive remote invocation becomes useful. It should not be the first implementation because its present API is synchronous and frame-at-a-time, has no job/progress/output contract, and only returns transient JSON.

## Important decisions still needed

The workspace does not yet contain enough first-batch detail to lock:

- the actual arriving rat and mouse clip list;
- mouse crop side at the source resolution;
- annotation count/budget and labeling tool;
- detector base checkpoint/size;
- confidence, maximum-jump, and maximum-carry-gap thresholds;
- whether one `rodent` class is sufficient across all camera domains;
- exact detector pass/fail thresholds.

Those belong in ticket 04’s detector spike protocol, informed by first-batch clips. They do not block building the dataset/train/export skeleton.

## Answer

OEM already has Ultralytics installed behind the `local-service` extra, `.pt` checkpoint selection through `MAZE_YOLO_WEIGHTS`, sandboxed single-image or single-video-frame inference, and JSON `xyxy` detections. Separately, the EHRAM pilot already has the desired fixed-square `bboxes.npz` handoff and a proven pose-only SA-TVM consumer.

What is missing is the bridge between them: custom rodent labels and YOLO dataset generation, a reproducible fine-tune command, sequential all-frame inference, one-animal/temporal selection, `xyxy` center to fixed-size `xywh` conversion, box-track export, and detector-to-pose QC. The minimal spike should add offline pilot train/export scripts under `ehram_sa_tvm_repose/scripts/`, keep `.pt` as the model format, write the existing `bboxes.npz` contract, and validate both held-out boxes and downstream ladder-D pose before any service or OEM-core promotion.
