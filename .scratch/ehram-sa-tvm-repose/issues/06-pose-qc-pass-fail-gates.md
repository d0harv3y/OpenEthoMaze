# Pose QC pass/fail gates

Type: grilling  
Status: resolved  
Blocked by: 04  

Parent: [EHRAM SA-TVM re-pose map](../map.md)

## Question

What quantitative and visual gates decide that SA-TVM smoke pose on masked EHRAM video is **good enough** to proceed (or to escalate fine-tune / manual labels)?

Include: per-keypoint likelihood floors, frame-drop / gap rules, spot stability, overlay checklist vs old SLEAP, and any mask-failure signatures (detector on cables/LED). Informed by [Zero-shot vs video_adapt vs transfer for top-down rat maze](03-zero-shot-vs-adapt-vs-transfer-rat-maze.md) and [Spot definition under SA-TVM](04-spot-definition-under-sa-tvm.md).

## Comments

- 2026-03-09 (HITL): Q1 **A** (spot-chain + short anatomy likelihood floors). Q2 overlays of **new** SA estimates suffice — no required side-by-side vs old SLEAP unless escalating to manual HITL labels for fine-tune keypoints. Q3 **A** (prefer remapped-SLEAP fine-tune C before video_adapt / manual D).

## Answer

**Verdict:** Smoke pass/fail = quantitative likelihood floors on the **spot chain** (`head_midpoint` → fallbacks) **plus** a short anatomy set (`nose`, `neck`, `tail_base` at minimum) — report median and % frames below floor — **and** a visual overlay of the **new** SA estimates (spot near head; no cable/LED sticky detections; mask not clipping the animal on hub/arms).

**Not required for smoke sign-off:** side-by-side / overlay vs legacy SLEAP. Revisit SLEAP comparison only if we escalate to **manual HITL labeling** of additional keypoints for fine-tune (ladder D / dirty remapped limbs).

**Escalate on fail:** prefer remapped-SLEAP fine-tune (**C**) before `video_adapt` or manual **D** (locked in ticket 03).

**Still open (numeric thresholds):** exact likelihood floors and frame-gap / spot-stability cutoffs — set when smoke numbers exist (or under [Pick smoke video set](05-pick-smoke-video-set.md) / runbook), not invented here.
