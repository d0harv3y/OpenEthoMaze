# Runbook structure and handoff

Type: grilling  
Status: resolved  
Blocked by: 07  

Parent: [EHRAM SA-TVM re-pose map](../map.md)

## Question

What is the final **runbook outline** (sections + where smoke evidence links live) for:

- This machine (contract lock + smoke)
- Other-machine full-cohort SA-TVM + metrics regen
- **Mouse plug-in** (zero-shot default under same mask/spot/SA-TVM contract)

This ticket closes the map destination when the outline is agreed and the runbook stub path is named (e.g. under `docs/deliverables/ehram/`).

## Comments

- 2026-03-09 (HITL): Q1 outline **yes**. Q2 **A** (outline + path now; smoke links TBD until 07). Q3 frailty SA was **DLC from source** (`Code\DeepLabCut`); do **not** put runbook under untracked `docs/deliverables/` — sister root like `of_rear_classifier`.

## Answer

**Stub path:** [`ehram_sa_tvm_repose/docs/SA-TVM-repose-runbook.md`](../../../ehram_sa_tvm_repose/docs/SA-TVM-repose-runbook.md)  
(pilot root [`ehram_sa_tvm_repose/`](../../../ehram_sa_tvm_repose/README.md) — tracked sister to `of_rear_classifier/`, not `docs/deliverables/ehram/`).

**Sections:** (1) Destination / acronyms (2) Locked contracts (3) This machine smoke + evidence links (4) Other-machine cohort + metrics/Δt (5) Mouse plug-in zero-shot (6) Out of scope / escalation.

**Smoke evidence:** leave TBD in §3 until [Run smoke: zero-shot + tiny fine-tune](07-run-smoke-zero-shot-and-tiny-fine-tune.md). Map destination = agreed outline + named stub (this ticket); full smoke fill is 07.

**Factory note:** OF frailty used `deeplabcut.video_inference_superanimal` from the DeepLabCut checkout (`scratch/smoke0.py` / prior `moseq-mountain/smoke0.py`); EHRAM smoke should reuse that env, not invent a second installer path inside OEM alone.
