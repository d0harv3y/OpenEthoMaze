# DLC-from-source: fine-tune the SA-TVM Faster R-CNN detector

**Scope.** Concrete path for **DeepLabCut (DLC)** from source to fine-tune the
**SuperAnimal–TopViewMouse (SA-TVM)** Faster Region-based Convolutional Neural
Network (**Faster R-CNN**) on a small manually checked box set, then run
top-down pose with an independently fine-tuned pose snapshot.

## Bottom line

Use the PyTorch COCO (Common Objects in Context) adaptation path already proven
by `ehram_sa_tvm_repose/scripts/smoke_fine_tune_c.py`, but set pose epochs to
zero and detector epochs to a small positive number. Initialize the detector
from the stock SA-TVM detector snapshot and write checkpoints into the COCO
project's `checkpoints/` folder. At inference, pass that detector snapshot and
the Ladder-D pose snapshot separately as
`customized_detector_checkpoint=` and `customized_pose_checkpoint=`.

There is one important constraint: this checkout's `COCOLoader` is **not
box-only**. It requires the category's keypoint names to match the model config,
and removes annotations whose keypoints are all absent. Therefore each manual
box record must also carry a valid 27-keypoint SA-TVM array (manual labels,
trusted seeds, or at least one genuinely valid visible keypoint). Do not use
invented keypoints merely to bypass this check. A genuinely box-only workflow
would require a small loader/API change first.

Sources:

- `Code/DeepLabCut/deeplabcut/pose_estimation_pytorch/data/cocoloader.py`
  (`_validate_against_model_cfg`, `load_data`)
- `Code/DeepLabCut/deeplabcut/pose_estimation_pytorch/modelzoo/train_from_coco.py`
  (`adaptation_train`)
- `Code/OpenEthoMaze/ehram_sa_tvm_repose/scripts/smoke_fine_tune_c.py`

## 1. Dataset shape

Lay out a small COCO project as:

```text
<box_project>/
  images/
    frame_00001.png
  annotations/
    train.json
    test.json
  checkpoints/                  # created/used for model outputs
```

Each JSON object needs `images`, `annotations`, and one `categories` entry.
Use category ID `1`; DLC currently trains only one detector category. Each
annotation needs:

- `bbox: [x, y, width, height]` in pixels (COCO `xywh`, not `xyxy`);
- `category_id: 1`, `image_id`, `id`, `area`, and `iscrowd: 0`;
- `keypoints`: flattened `[x, y, visibility]` triples in the exact 27-part
  SA-TVM order;
- `num_keypoints`.

The category needs `keypoints` equal, in exact order, to
`PoseConfig.build_for_superanimal_inference(...).metadata.bodyparts`. The local
working example is
`ehram_sa_tvm_repose/out/pseudo_Test1_masked_noholes/annotations/train.json`;
its generator is
`ehram_sa_tvm_repose/scripts/build_sleap_coco_pseudo.py`. The generator's
`bbox_from_pose` is suitable only as a seed; replace/check those boxes manually
for a detector-specific set.

Sources:

- `Code/DeepLabCut/deeplabcut/pose_estimation_pytorch/data/cocoloader.py`
- `Code/DeepLabCut/deeplabcut/pose_estimation_pytorch/data/base.py`
- `Code/OpenEthoMaze/ehram_sa_tvm_repose/scripts/build_sleap_coco_pseudo.py`

## 2. Detector-only fine-tune

Build the same inference config as SA-TVM and give detector and pose snapshots
distinct prefixes. Resolve stock weights with
`get_super_animal_snapshot_path`; on this checkout they live at:

```text
C:\Users\d0harv3y\Code\DeepLabCut\deeplabcut\modelzoo\checkpoints\
  superanimal_topviewmouse_fasterrcnn_resnet50_fpn_v2.pt
  superanimal_topviewmouse_hrnet_w32.pt
```

The minimal Python call is:

```python
from deeplabcut.pose_estimation_pytorch.config import PoseConfig
from deeplabcut.pose_estimation_pytorch.modelzoo.train_from_coco import adaptation_train
from deeplabcut.pose_estimation_pytorch.modelzoo.utils import get_super_animal_snapshot_path

sa = "superanimal_topviewmouse"
pose_name = "hrnet_w32"
det_name = "fasterrcnn_resnet50_fpn_v2"
root = r"C:\path\to\box_project"
model_folder = rf"{root}\checkpoints"

cfg = PoseConfig.build_for_superanimal_inference(
    super_animal=sa,
    model_name=pose_name,
    detector_name=det_name,
    max_individuals=1,
    device="cuda",
)
cfg["runner"]["snapshot_prefix"] = f"snapshot-{pose_name}"
cfg["detector"]["runner"]["snapshot_prefix"] = f"snapshot-{det_name}"
cfg.to_yaml(rf"{model_folder}\pytorch_config.yaml", overwrite=True)

adaptation_train(
    project_root=root,
    model_folder=model_folder,
    train_file="train.json",
    test_file="test.json",
    model_config_path=rf"{model_folder}\pytorch_config.yaml",
    device="cuda",
    epochs=0,                    # skip pose optimization
    detector_epochs=4,           # tune this, validate on held-out frames
    detector_save_epochs=1,
    detector_batch_size=4,
    snapshot_path=str(get_super_animal_snapshot_path(sa, pose_name)),
    detector_path=str(get_super_animal_snapshot_path(sa, det_name)),
)
```

`detector_epochs` controls detector epochs; it is not a pose setting. In the
public project API, `deeplabcut.train_network(..., detector_epochs=N,
epochs=0)` has the same detector/pose separation, while
`deeplabcut.create_training_dataset(..., weight_init=...)` is the supported way
to place a `WeightInitialization` into a normal DLC project. The current direct
COCO route is more concrete for this small set because it accepts explicit
boxes.

`WeightInitialization` has separate `snapshot_path` and
`detector_snapshot_path`. Prefer
`deeplabcut.modelzoo.build_weight_init(...)`; the older
`WeightInitialization.build(...)` is deprecated. `with_decoder` and
`memory_replay` concern pose-head transfer, not detector-only tuning.

Sources:

- `Code/DeepLabCut/deeplabcut/pose_estimation_pytorch/modelzoo/train_from_coco.py`
- `Code/DeepLabCut/deeplabcut/pose_estimation_pytorch/apis/training.py`
- `Code/DeepLabCut/deeplabcut/core/weight_init.py`
- `Code/DeepLabCut/deeplabcut/modelzoo/weight_initialization.py`
- `Code/DeepLabCut/examples/testscript_superanimal_transfer_learning.py`

**Target shell: Windows PowerShell.** Run the script with the source checkout's
environment:

```powershell
cd C:\Users\d0harv3y\Code\DeepLabCut
.\.venv\Scripts\python.exe C:\path\to\train_detector.py
```

No installation command is included: the user must manage installs. If the
environment is missing, the useful project-defined setup is `uv sync` in
`Code\DeepLabCut`; GPU training additionally depends on its locked CUDA-enabled
PyTorch build.

## 3. Checkpoints and existing evidence

For the direct COCO route, detector snapshots are written under:

```text
<box_project>\checkpoints\
  snapshot-fasterrcnn_resnet50_fpn_v2-001.pt
  ...
  snapshot-fasterrcnn_resnet50_fpn_v2-best-00N.pt   # when validation selects one
```

An already executed local example exists at:

```text
C:\Users\d0harv3y\Code\OpenEthoMaze\ehram_sa_tvm_repose\out\
  pseudo_Test1_masked_noholes\checkpoints\
    snapshot-fasterrcnn_resnet50_fpn_v2-001.pt
    ...
    snapshot-fasterrcnn_resnet50_fpn_v2-004.pt
```

The currently successful custom pose snapshot is:

```text
C:\Users\d0harv3y\Code\OpenEthoMaze\ehram_sa_tvm_repose\out\ladder_d\
  ehram_sa_tvm_D-oem-2026-12-09\dlc-models-pytorch\iteration-0\
  ehram_sa_tvm_DDec9-trainset95shuffle3\train\snapshot-best-050.pt
```

That Ladder-D run deliberately used `detector_epochs=0`; it trained pose with
memory replay and fixed SLEAP (Social LEAP Estimates Animal Poses) crops. It is
therefore appropriate to pair its pose checkpoint with a separately tuned
detector, but it is not itself detector evidence.

Sources:

- `Code/OpenEthoMaze/ehram_sa_tvm_repose/docs/LADDER_D.md`
- `Code/OpenEthoMaze/ehram_sa_tvm_repose/scripts/train_memory_replay_sleap_boxes.py`
- `Code/OpenEthoMaze/ehram_sa_tvm_repose/out/ladder_d/ehram_sa_tvm_D-oem-2026-12-09/dlc-models-pytorch/iteration-0/ehram_sa_tvm_DDec9-trainset95shuffle3/train/pytorch_config.yaml`

## 4. Top-down inference with both custom snapshots

```python
import deeplabcut

deeplabcut.video_inference_superanimal(
    videos=[r"C:\path\to\masked.mp4"],
    superanimal_name="superanimal_topviewmouse",
    model_name="hrnet_w32",
    detector_name="fasterrcnn_resnet50_fpn_v2",
    max_individuals=1,
    video_adapt=False,
    customized_pose_checkpoint=r"C:\...\snapshot-best-050.pt",
    customized_detector_checkpoint=r"C:\...\snapshot-fasterrcnn_resnet50_fpn_v2-best-004.pt",
    dest_folder=r"C:\path\to\results",
)
```

This is the supported composition point: the two customized checkpoint
arguments independently replace stock pose and detector weights. Keep
`video_adapt=False` for the evaluation run so it tests the frozen manual-box
detector and custom pose model.

Sources:

- `Code/DeepLabCut/deeplabcut/modelzoo/video_inference.py`
- `Code/OpenEthoMaze/ehram_sa_tvm_repose/scripts/smoke_fine_tune_c.py`

## 5. What `video_adapt` does—and does not do

For PyTorch SA-TVM, `video_adapt=True` first runs inference on `videos[0]`,
creates `pseudo_<video-stem>/images` and `annotations/{train,test}.json`, then
calls `adaptation_train` for both `detector_epochs` and `pose_epochs`. Adapted
snapshots land in `pseudo_<video-stem>/checkpoints/`, and inference reruns with
an `_after_adapt` suffix. Only the first video supplies adaptation data.

This is pseudo-label self-training, not manual-box supervised tuning. Use it
only after detector/pose teachers are already reliable enough to generate
clean pseudo-labels. `bbox_threshold` gates detector pseudo-boxes and
`pseudo_threshold` gates pose pseudo-labels. `adapt_iterations` is documented
for the legacy TensorFlow route; the PyTorch HRNet path uses
`detector_epochs`/`pose_epochs`.

Sources:

- `Code/DeepLabCut/deeplabcut/modelzoo/video_inference.py`
- `Code/OpenEthoMaze/docs/handoffs/2026-10-29-superanimal-of-frailty.md`
- `Code/OpenEthoMaze/ehram_sa_tvm_repose/docs/SA-TVM-repose-runbook.md`

## Recommended gate

Hold out frames spanning cohorts, hub/arms, lighting, and animal scale. Select
the detector snapshot by held-out box recall/precision and overlays, then run
the frozen detector + Ladder-D pose pair on Test1 and unseen Test184. Do not
judge detector quality from pose likelihood alone.

## Answer

Use a small COCO project with manually checked `[x, y, width, height]` boxes
and valid 27-keypoint SA-TVM records, initialize from
`superanimal_topviewmouse_fasterrcnn_resnet50_fpn_v2.pt`, and call
`adaptation_train(epochs=0, detector_epochs=N, detector_path=stock_detector)`.
The tuned detector appears under `<project>/checkpoints/snapshot-fasterrcnn...pt`.
Run top-down pose with `video_adapt=False`, passing that file as
`customized_detector_checkpoint` and Ladder-D `snapshot-best-050.pt` as
`customized_pose_checkpoint`. Do not treat `video_adapt` as manual-box
training: it pseudo-labels only `videos[0]` and jointly adapts detector and pose.
