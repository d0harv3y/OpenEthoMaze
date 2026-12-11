# Research: SLEAP → SuperAnimal fine-tune path

Ticket: [SLEAP-to-SA fine-tune path](../issues/02-sleap-to-sa-fine-tune-path.md)  
Date: 2026-12-09  
Scope: tooling / APIs only (no product implementation).

Acronyms: **SA** = SuperAnimal; **SA-TVM** = SuperAnimal–TopViewMouse (27 nodes); **DLC** = DeepLabCut; **EHRAM** = elevated radial-arm maze cohort under `Desktop/ehram`; **COCO** = Common Objects in Context annotation JSON used by DLC’s PyTorch adapt path; **OEM** = OpenEthoMaze.

## Verdict

There is **no first-party “import SLEAP → SuperAnimal” API**. The viable path that matches the map’s preference (pseudo-labels over `video_adapt`) is:

1. Read EHRAM `.h5.slp` / `.predictions.slp` (OEM `load_slp_file` or SLEAP).
2. Remap 8-node → sparse SA-TVM 27 (alias table from ticket 01).
3. Emit the **same COCO layout** DLC already builds for video adaptation (`pseudo_<stem>/images` + `annotations/train.json` + `test.json`).
4. Call **`adaptation_train`** from stock SA-TVM snapshots (`hrnet_w32` + `fasterrcnn_resnet50_fpn_v2`), then re-infer with those checkpoints.

A parallel **DLC project + `build_weight_init` / `create_training_dataset` / `train_network`** path exists for labeled transfer/fine-tune, but is heavier for a smoke. Prefer the COCO/`adaptation_train` fork of the video-adapt pipeline with **SLEAP-sourced** labels instead of SA zero-shot pseudo-labels.

## Source inventory (primary)

| Source | Role |
|--------|------|
| `DeepLabCut/deeplabcut/modelzoo/video_inference.py` | PyTorch `video_adapt` orchestration: zero-shot → frames → COCO → `adaptation_train` → re-infer |
| `DeepLabCut/deeplabcut/utils/pseudo_label.py` (`dlc3predictions_2_annotation_from_video`, `video_to_frames`) | COCO shape, confidence gates, **every-10th-frame** subsample |
| `DeepLabCut/deeplabcut/pose_estimation_pytorch/modelzoo/train_from_coco.py` (`adaptation_train`) | Short detector + pose train on COCO folder |
| `DeepLabCut/docs/ModelZoo.md` | Official transfer vs fine-tune wording; SA-TVM = 27 kpts |
| `DeepLabCut/deeplabcut/modelzoo/weight_initialization.py` (`build_weight_init`) | `with_decoder` / `memory_replay` for project-based SA init |
| `DeepLabCut/deeplabcut/modelzoo/utils.py` (`create_conversion_table`) | Project bodypart ↔ SA bodypart table |
| `DeepLabCut/docs/recipes/external_data_import.md` | Import non-DLC labels via `CollectedData_*.csv` → `convertcsv2h5` |
| `DeepLabCut/docs/beginner-guides/labeling.md` | Frame-count diversity guidance |
| OEM `docs/handoffs/2026-10-29-superanimal-of-frailty.md` | Locked OF facts: `video_adapt` knobs; `adapt_iterations` ignored on hrnet; AABB crop only |
| OEM `of_rear_classifier/docs/RAT_SA_VIDEO_ADAPT.md` | Rat maze ladder; warns 8→Sturman remap is **not** Sturman-faithful |
| OEM `maze/pipeline/io/sleap_loader.py` + `maze/core/anatomy.py` | Local SLEAP read; 8-node alphabet |
| Local EHRAM sample `Test 1.h5.slp` | 8 nodes, 2645 frames; score median ~0.75 |

Web fetch of upstream Model Zoo HTML was unavailable in this agent session; Model Zoo claims below are from the **local DeepLabCut checkout** docs/source (same repo the lab uses).

## Two DLC “fine-tune” families (do not conflate)

| Ladder step | What it trains on | Keeps SA-TVM 27 head? | Uses SLEAP? |
|-------------|-------------------|------------------------|-------------|
| **A. `video_adapt=True`** | High-confidence **SA zero-shot** predictions on one video | Yes | No |
| **B. SLEAP pseudo COCO + `adaptation_train`** (preferred here) | Remapped SLEAP → COCO in adapt folder shape | Yes (sparse supervision) | Yes |
| **C. DLC project fine-tune** (`with_decoder=True` + conversion table) | Hand / imported labels in `labeled-data` | Yes if project has SA names / memory replay | Via CSV/H5 import |
| **D. DLC project transfer** (`with_decoder=False` / `superanimal_transfer_learning=True`) | Your bodypart set (e.g. 8) | **No** — new decoder | Via CSV/H5 import |

Model Zoo wording (`docs/ModelZoo.md`): `superanimal_transfer_learning=True` → **new** decoding layer (any keypoint count); `False` → fine-tune and dataset must match SA keypoint count (TVM = **27**). PyTorch `WeightInitialization`: `with_decoder=True` keeps decoder weights and needs a conversion array; `memory_replay=True` requires `with_decoder=True` and trains toward **full** SA bodyparts.

DLC-notes vault (`Transfer vs Fine-tune.md`): same split — transfer = new head; fine-tune = continue on zoo 27-kpt head; video adapt = pseudo, same skeleton, no clicks.

## Recommended smoke path (B): SLEAP → COCO → `adaptation_train`

Mirror DLC’s adapt folder contract from `video_inference_superanimal` when `video_adapt=True`:

```text
pseudo_<stem>/
  images/frame_XXXXX.png
  annotations/train.json
  annotations/test.json
  checkpoints/          # written by adaptation_train
```

### 1. Read SLEAP

- Prefer **`.h5.slp`** with OEM `maze.pipeline.io.sleap_loader.load_slp_file` (h5py; no full SLEAP install). Returns 8-node `TraceData` with per-node `x/y/score`.
- `.predictions.slp` is the native SLEAP Labels file (`sleap.load_file` / `sleap_nn` products). Same skeleton on EHRAM: `nose, tail, neck, hindL, foreL, foreR, hindR, spine` (`anatomy.STANDARD_NODE_NAMES`).
- Sample check (`Test 1.h5.slp`): **2645** frames; score median ≈ **0.75**; ≈79% of node-scores ≥ 0.5.

### 2. Remap 8 → sparse 27

Depends on [Legacy 8-node to SA-TVM alias map](../issues/01-legacy-8-node-to-sa-tvm-alias-map.md) (still open at research time).

SA-TVM bodyparts (order from `deeplabcut/modelzoo/project_configs/superanimal_topviewmouse.yaml`):

`nose, left_ear, right_ear, left_ear_tip, right_ear_tip, left_eye, right_eye, neck, mid_back, mouse_center, mid_backend, mid_backend2, mid_backend3, tail_base, tail1..tail5, left_shoulder, left_midside, left_hip, right_shoulder, right_midside, right_hip, tail_end, head_midpoint`

For each selected frame, build a `(27, 3)` array `(x, y, v)`:

- Mapped nodes: coords from SLEAP; visibility `v=2` if above confidence gate, else zeroed (same trick as `dlc3predictions_2_annotation_from_video`: low-conf → 0 then force visible flag on kept pts).
- Unmapped SA nodes: zeros (invisible / ignored for loss when all-zero).

**Honest limit (OEM `RAT_SA_VIDEO_ADAPT.md`):** remapping 8 maze nodes cannot invent ears / midsides / multi-point tail for Sturman-faithful features. Ladder C can still help **domain + detector + aliased landmarks**; if smoke QC fails on ears/hips/midsides, escalate to manual SA labels (map ladder D), not more SLEAP epochs.

### 3. Frame sampling + confidence

DLC video-adapt defaults (`pseudo_label.py` + `video_inference.py`):

| Knob | DLC default | Rat/maze note (OEM RAT_SA) |
|------|-------------|----------------------------|
| Subsample | **every 10th** frame after extract | For smoke, prefer **diverse** subset (k-means / stratified poses), not only stride |
| `pseudo_threshold` | 0.1 | Start **0.3–0.5** on SLEAP scores (stricter) |
| `bbox_threshold` | 0.9 | N/A for SLEAP; synthesize bbox instead |
| `pose_epochs` / `detector_epochs` | 4 | Same for smoke; raise if logs still climbing |
| `adapt_iterations` | TF/`dlcrnet` | **Ignored** on hrnet path (OEM handoff) |

**BBox:** top-down `adaptation_train` expects COCO `bbox` `[x,y,w,h]` per instance. Derive from visible remapped keypoints + margin (e.g. 10–20% pad); drop frames with &lt;3 confident mapped nodes (OEM `TraceData.get_confidence_mask` pattern).

**Masking:** SA `cropping=` is AABB-only (handoff). Prefer extracting frames from a **pre-masked** smoke mp4 so pseudo training does not teach wall/LED boxes.

### 4. COCO annotation shape

Reuse the structure written by `dlc3predictions_2_annotation_from_video`:

- `categories[0].keypoints` = SA-TVM 27 names; `name` = `topviewmouse`
- Each annotation: `keypoints` length 81 (`27×3`), `bbox`, `num_keypoints`, `image_id`, …
- `test.json` can be first ~10 images (DLC does this; not a real holdout)

Then call:

```python
from deeplabcut.pose_estimation_pytorch.modelzoo.train_from_coco import adaptation_train
from deeplabcut.pose_estimation_pytorch.config import PoseConfig
from deeplabcut.pose_estimation_pytorch.modelzoo.utils import get_super_animal_snapshot_path

# Build PoseConfig like video_inference_superanimal, write pytorch_config.yaml under checkpoints/
adaptation_train(
    project_root=pseudo_dataset_folder,
    model_folder=pseudo_dataset_folder / "checkpoints",
    train_file="train.json",
    test_file="test.json",
    model_config_path=...,
    device="cuda",
    epochs=4,
    detector_epochs=4,
    snapshot_path=get_super_animal_snapshot_path("superanimal_topviewmouse", "hrnet_w32"),
    detector_path=get_super_animal_snapshot_path("superanimal_topviewmouse", "fasterrcnn_resnet50_fpn_v2"),
    batch_size=8,
)
```

Re-infer with `deeplabcut.video_inference_superanimal(..., customized_pose_checkpoint=..., customized_detector_checkpoint=..., video_adapt=False)` — same pattern as `scratch/rat_sa_video_adapt_infer.py` mode `infer`.

### 5. Alternate: full DLC project (C/D)

From `docs/recipes/external_data_import.md` + `docs/ModelZoo.md`:

1. `create_new_project` with **SA-TVM bodypart names** (for fine-tune) or the 8 OEM names (for transfer).
2. Dump remapped coords into `labeled-data/<video>/CollectedData_<scorer>.csv` (demo layout).
3. `deeplabcut.convertcsv2h5(config, scorer=...)`.
4. Fine-tune same skeleton: `create_conversion_table` + `build_weight_init(..., with_decoder=True)` (+ optional `memory_replay=True`) → `create_training_dataset` → `train_network`.
5. Transfer new head: `build_weight_init(..., with_decoder=False)` and train with transfer flags — **abandons live 27-node contract**; only if the runbook accepts an 8-node product.

Heavier than path B for ticket 07 smoke; keep as fallback if COCO adapt tooling fights you.

## Min viable labeled-frame count (tiny smoke)

No DLC API hard-minimum. Empirical floors from primary docs + local adapt code:

| Purpose | Suggested count | Basis |
|---------|-----------------|--------|
| **Pipeline smoke** (weights write + re-infer runs) | **~50–100** frames from **1** short masked clip | video_adapt uses stride-10 of one video; DLC example shortens to **1 s** (`examples/testscript_superanimal_adaptation.py`); epochs=4 |
| **Bare wire check** | **~20–50** | Default DLC extract is **20**/video (`labeling.md`) |
| **Useful diversity** (still tiny) | **≥10 frames × ≥3 videos** | “10 frames from several videos ≫ 100 from one” (`labeling.md`, `UseOverviewGuide.md`) |
| Full video_adapt on `Test 1` scale | ~260 frames after `::10` on 2645 | Not required for smoke |

**Recommendation for ticket 07:** start with **one** masked smoke video, **~80 frames** (diverse sample or every *N*th after confidence filter), `pose_epochs=detector_epochs=4`, `batch_size=8`. If train.json ends empty (all filtered), lower score gate before adding frames. Do **not** treat smoke success as cohort-ready.

## Pitfalls (skeleton mismatch + process)

1. **Sparse 27 supervision** — unmapped channels stay zero; fine-tuning can **hurt** ears/eyes/midsides relative to zero-shot if you train hard. Keep epochs small; compare overlays to zero-shot baseline.
2. **Wrong paw semantics** — EHRAM `foreL/R`, `hindL/R` often track sides/haunches, not paws (map + frailty `Paw Gap`). Alias map must not write them onto SA “true paw” names that TVM does not even have.
3. **Transfer vs fine-tune mix-up** — `with_decoder=False` / `superanimal_transfer_learning=True` yields a **non-27** head; breaks Sturman/SA-TVM contract.
4. **`video_adapt` is not SLEAP** — it only self-labels from SA; do not expect it to consume `.slp`.
5. **Detector vs pose** — top-down path needs plausible boxes; junk bboxes → junk crops even with good keypoints.
6. **Empty train.json** — DLC aborts adapt if no annotations after thresholds (`video_inference.py`).
7. **Writing into `sack/` / IMPRESS tree** — keep `pseudo_*` under a local work `dest` (RAT_SA runbook).
8. **Assay FOV** — EHRAM ≠ OF diamond mask; do not reuse frailty corner masks blindly (map + RAT_SA).
9. **Engine split** — use **PyTorch hrnet** path (`pose_epochs`); ignore TF `adapt_iterations` for this smoke.
10. **Sturman claim risk** — OEM already documents that geometric 8→13/27 synthesis is not Sturman-faithful; smoke QC must say so.

## Relation to `video_adapt` (why prefer B)

| | A `video_adapt` | B SLEAP pseudo |
|--|-----------------|----------------|
| Label source | SA zero-shot on rats (often weak) | Existing EHRAM SLEAP (domain-matched) |
| Skeleton | Full 27 (noisy) | Sparse aliased 27 |
| API | One-call `video_adapt=True` | Custom COCO builder + `adaptation_train` |
| When A after B fails | Lighting/jitter still bad but aliases look right | — |

Ye et al. 2024 / Model Zoo: **one** similar video is enough for adaptation to generalize to similar clips — still true for B if the smoke clip is representative.

## Open dependency

Exact 8→27 name/index table: ticket **01**. This ticket’s tooling answer does not need that table to be closed, but any smoke implementation does.

## Sentiment (context completeness)

~0.82 — local DLC source + OEM handoffs cover the APIs; upstream web docs unreachable here; alias map and real train run still open, so smoke frame counts remain engineering heuristics, not published SA minima.
