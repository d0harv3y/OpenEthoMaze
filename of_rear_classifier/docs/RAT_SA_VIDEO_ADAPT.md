# Rat maze / RAM / VAST → Sturman-faithful SuperAnimal pose

**Goal:** get **SuperAnimal TopViewMouse** (SA-TVM) 27-keypoint pose on rat
top-down videos so the existing Sturman rearing MLP path
(`parts_map.SA_TVM_PARTS` → 22-D skeleton → MLP) stays recipe-faithful —
**without** new hand labels.

**Pose factory:** DeepLabCut on the GPU box.  
**Runner:** [`DeepLabCut/scratch/rat_sa_video_adapt_infer.py`](../../../DeepLabCut/scratch/rat_sa_video_adapt_infer.py)  
**Example configs:** `rat_sa_ehram.example.yaml`, `rat_sa_ele.example.yaml` (same folder).

Acronyms: **SA** = SuperAnimal; **TVM** = TopViewMouse; **DLC** = DeepLabCut;
**EHRAM** = elevated / radial-arm style assay tree under `sack/.../ehram`;
**ELE** / **VAST** = vibration-maze cohort under `sack/.../vibration maze/ELE data`;
**OF** = open field (frailty set).

## Why not `combo_mazes_1`?

Existing `.predictions.slp` on EHRAM / ELE use the 8-node SLEAP skeleton
(`nose, tail, neck, hindL, foreL, foreR, hindR, spine`). Sturman features need
ears, midsides, hips, head midpoint, and a 3-point tail chain. Remapping the 8
nodes is a different claim — not Sturman-faithful.

## Video adapt (no clicks)

DLC **video adapt** (`video_adapt=True`): zero-shot → high-confidence **pseudo
labels** → short detector + pose train on **one** video → re-infer. Ye et al.
2024: one video is enough for videos that look similar. EHRAM vs ELE / VAST
should get **separate** adapt runs (arena / FOV / mask differ).

| Knob | Start | Note |
|------|-------|------|
| `pose_epochs` / `detector_epochs` | 4 | Raise if train logs still climbing |
| `pseudo_threshold` | **0.3** | Stricter than DLC default 0.1 for rat/maze junk |
| `bbox_threshold` | 0.9 | Detector pseudo gate |
| `max_individuals` | 1 | Raise + geometry pick only if FOV bleed |
| `cropping` | null or `[x1,x2,y1,y2]` | Same AABB for every video in that run |

Adapted weights land beside the adapt clip:

```text
<adapt_video_parent>/pseudo_<stem>/checkpoints/
  snapshot-hrnet_w32-….pt
  snapshot-fasterrcnn_resnet50_fpn_v2-….pt
```

Copy a **short local** adapt seed under `dest` so `pseudo_*` does not write into
the raw `sack/` tree.

## Masks / FOV (important gap)

**OF frailty** (documented in OEM `docs/roadmap.md`): per-video floor
quadrilateral → corner-masked mp4 → SA zero-shot. Diamond pose zone; SA
`cropping` cannot express that polygon.

**EHRAM / ELE:** top-down, **larger arenas** → more extreme edge foreshortening
than the frailty OF set. OEM has RAM `global_template` / VAST arena geometry for
**overlay / metrics**, not an SA pose-zone mask pipeline like OF. Do **not**
assume frailty corner-masks transfer.

Until assay-specific masks exist:

1. Smoke **raw** (or whatever preprocess you already use) with labeled overlays.
2. If detector steals walls/cables → AABB `cropping` per camera setup, or build
   a maze pose-zone mask (future OEM CLI; not required to start smoke).

## Ladder on the GPU box (PowerShell)

DeepLabCut env (user runs sync/install). From the DeepLabCut repo root:

```powershell
copy scratch\rat_sa_ehram.example.yaml scratch\rat_sa_ehram.yaml
# edit videos_dir / dest / adapt_video on that machine

# A) zero-shot smoke (1 clip) — QC overlay before trusting adapt
python scratch\rat_sa_video_adapt_infer.py --config scratch\rat_sa_ehram.yaml --mode zero-shot --limit 1

# B) adapt smoke on a short LOCAL seed (pseudo_* lands next to that file)
python scratch\rat_sa_video_adapt_infer.py --config scratch\rat_sa_ehram.yaml --mode adapt --limit 1

# C) overnight batch — resume-friendly: reuse adapted checkpoints, no retrain
#    (DLC names these products *_before_adapt even though weights are adapted)
python scratch\rat_sa_video_adapt_infer.py --config scratch\rat_sa_ehram.yaml --mode infer `
  --no-labeled-video `
  --customized-pose-checkpoint "D:\work\rat_sa\ehram\pseudo_SEED\checkpoints\snapshot-hrnet_w32-XXX.pt" `
  --customized-detector-checkpoint "D:\work\rat_sa\ehram\pseudo_SEED\checkpoints\snapshot-fasterrcnn_….pt"
```

Alternate: one `mode=adapt` call with the full video list adapts on video[0] then
writes `*_after_adapt` for all — fine if the job will not be interrupted; less
nice to resume than `infer`.

ELE: same ladder with `rat_sa_ele.example.yaml` (`recursive: true`, `*.avi`).

Gate before overnight: ears / hips / midsides anatomically plausible on the
adapt seed **after_adapt** labeled video; not glued to maze walls.

## Into rearing MLP (OEM)

Once `*_after_adapt*.h5` (or scorer-named SA h5) exists, the Sturman feature
path is the same as Davis OF:

- `of_rear_classifier.sa_features.load_sa_video_features`
- existing transfer / fine-tune runners

P1/P2 in-arena flags need a floor/pose polygon CSV per assay if you want them;
otherwise leave arena flags off for a first rearing pass.

## Do not

- Mix EHRAM-adapted weights onto ELE (or the reverse) without a fresh smoke.
- Call geometric 8→13 synthesis from `combo_mazes_1` “Sturman-faithful.”
- Put lab drive letters as defaults inside `maze/` package code.
