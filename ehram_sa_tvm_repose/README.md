# ehram_sa_tvm_repose

Rat-first **SuperAnimal–TopViewMouse (SA-TVM)** re-pose pilot for **EHRAM / RAM**
(escape-hole radial-arm maze). Sister to [`of_rear_classifier/`](../of_rear_classifier/) —
contract + runbook + smoke scripts live **here**, not under
`docs/deliverables/` (manuscript / untracked) and not inside `maze/` until promoted.

Wayfinder working map (scratch): [`.scratch/ehram-sa-tvm-repose/map.md`](../.scratch/ehram-sa-tvm-repose/map.md).

## Isolation contract

| May import / call | Must not |
|-------------------|----------|
| Thin OEM geometry / H5 readers needed for RAM mask + pose land | Grow full DAQ GUI / batch into `maze/` without a promote decision |
| DeepLabCut **from source** (`C:\Users\d0harv3y\Code\DeepLabCut`) as pose factory | Put lab drive letters as defaults in `maze/` |
| Remapped legacy SLEAP 8-node as pseudo-label source | Treat old 8-node as the live skeleton |

## Pose factory (same as OF frailty)

OF frailty smoke used **DLC from source**, not OEM `uv` alone:

- API: `deeplabcut.video_inference_superanimal(...)`
- Model: `superanimal_topviewmouse` + `hrnet_w32` + `fasterrcnn_resnet50_fpn_v2`
- `video_adapt=False`, `max_individuals=1`, `cropping=None` after a **pre-masked** video
- Pattern script (DLC tree): `DeepLabCut/scratch/smoke0.py` (handoff also cites older `moseq-mountain/smoke0.py`)
- Handoff: [`docs/handoffs/2026-10-29-superanimal-of-frailty.md`](../docs/handoffs/2026-10-29-superanimal-of-frailty.md)

EHRAM differs: **projected hub+8-arm mask** (not OF floor-quad), rats prefer
**SLEAP→SA fine-tune (ladder C)** after a zero-shot baseline, spot = `head_midpoint`.

## Layout

```text
ehram_sa_tvm_repose/
  README.md
  docs/
    SA-TVM-repose-runbook.md   # destination runbook stub
  scripts/                     # smoke CLIs later
```

## Docs

- Runbook: [`docs/SA-TVM-repose-runbook.md`](docs/SA-TVM-repose-runbook.md)
- **Ladder D** (manual SA labels): [`docs/LADDER_D.md`](docs/LADDER_D.md)
- Rat SA ladder note (OF rear tree): [`of_rear_classifier/docs/RAT_SA_VIDEO_ADAPT.md`](../of_rear_classifier/docs/RAT_SA_VIDEO_ADAPT.md)

## Ladder D quick path

```powershell
# OEM
uv run python ehram_sa_tvm_repose/scripts/select_label_frames.py
# DLC venv
.\.venv\Scripts\python.exe ehram_sa_tvm_repose\scripts\init_dlc_sa_project.py
# OEM — seed CollectedData
uv run python ehram_sa_tvm_repose/scripts/seed_dlc_collected_data.py
# DLC — you correct labels
deeplabcut.label_frames(<config.yaml>)
```
