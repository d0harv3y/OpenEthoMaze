# Package SA repose scripts for other-machine handoff

Type: task  
Status: resolved  
Blocked by: 04, 06  

Parent: [EHRAM SA batch pipe map](../map.md)

## Question

Nothing to decide — **do**: add/trim `ehram_sa_tvm_repose` scripts + runbook so the other machine can run detect/box → mask(optional) → ladder-D pose → sidecar/H5 land without tribal knowledge. Record paths and one smoke command sequence.

## Answer

Packaged for push/pull handoff:

1. **`inputs/models/sa_tvm_ladder_d/`** — `pytorch_config.yaml` + README in git; **`snapshot-best-050.pt` via lab share** (not git — exceeds GitHub 100 MB). Optional HF later.
2. **`inputs/models/README.md`** — index of SLEAP legacy + ladder D + pending `detector_<winner>/`; documents lab-share weight handoff.
3. **`ehram_sa_tvm_repose/scripts/README.md`** — day-1 vs train-only script table + smoke commands.
4. **`ehram_sa_tvm_repose/docs/SA-TVM-repose-runbook.md`** — other-machine install, Windows compute policy, ordered pipeline, PowerShell smoke (§5).
5. **`smoke_sleap_bbox_pose.py`** — default `--fine-tune-pose` → `inputs/models/sa_tvm_ladder_d/snapshot-best-050.pt` (repo-relative); video/bboxes/dest under pilot `out/` without hard-coded `C:\Users\...`.

Detector train/export scripts **not** added yet (await spike 04 winner). Day-1 box path = SLEAP fixed-130 → same `bboxes.npz` contract. H5 `tracking/pose` land + Analyze + kpMS remain tickets **08–09**.
