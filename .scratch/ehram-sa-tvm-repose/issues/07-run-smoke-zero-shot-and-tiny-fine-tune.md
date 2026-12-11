# Run smoke: zero-shot + tiny fine-tune

Type: task  
Status: claimed  
Blocked by: 01, 02, 05, 06, 10  

Parent: [EHRAM SA-TVM re-pose map](../map.md)

## Question

Execute on **this** machine (masked smoke videos from [Pick smoke video set](05-pick-smoke-video-set.md)):

1. Zero-shot SA-TVM baseline  
2. A **tiny** fine-tune from remapped SLEAP pseudo-labels (ladder C), then re-infer  

Link artifacts (sidecars, overlays, short notes). Apply [Pose QC pass/fail gates](06-pose-qc-pass-fail-gates.md). Record what passed/failed — do not expand to full cohort.

## Comments

- 2026-03-09 (claimed): User confirms DLC-from-source env unchanged since OF frailty SA; proceed with **Test 1** minimum.
- 2026-03-09: **BLOCKED** briefly — agent `uv run` wiped `.venv`; user re-synced. Confirmed: `torch 2.6.0+cu124`, `cuda=True`, device_count=1.
- 2026-03-09: Unblocked — starting **Test 1** mask → zero-shot.
- 2026-03-09: Zero-shot **done** (holes cut). QC fail. Escalate C. Remask **without** hole cutouts → `Test1_masked_noholes.mp4`; re-zero-shot + SLEAP→COCO fine-tune C on that mask.
- 2026-03-09: Noholes zero-shot **done** — still FAIL (worse: 4/1267 frames any lik&gt;0). Fine-tune C started (`smoke_fine_tune_c.py`).
- 2026-03-09: Fine-tune C **done** (~3.3 h). Artifacts `out/fine_tune_c/`. Spot-chain OK @0.5 ≈ **6.7%** (better than ZS, still FAIL). `head_midpoint` untrained (absent from 8-node remap) — next: synthesize head_midpoint in COCO or lean on nose.
- 2026-03-09: SLEAP-bbox pose-only (skip detector) — export 2383/2645 boxes; smoke **stock + finetune** running (`smoke_sleap_bbox_pose.py`).
- 2026-03-09: SLEAP-bbox smoke **done**. Fills crops (~100% cells&gt;0) but spot @0.5 still FAIL (stock 0.3% / FT 0.2%). Detector was the empty-frame issue; pose confidence remains rat/domain. See `out/sleap_bbox/QC_NOTE.md`.
