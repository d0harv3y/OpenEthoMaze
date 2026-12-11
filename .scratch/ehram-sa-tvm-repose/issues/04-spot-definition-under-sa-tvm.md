# Spot definition under SA-TVM

Type: grilling  
Status: resolved  
Blocked by: 01  

Parent: [EHRAM SA-TVM re-pose map](../map.md)

## Question

Under the native **SA-TVM 27-node** contract, which bodypart(s) define the EHRAM **spot** (body-center proxy for region codes, WME/RME, distal latency) — and optionally **fore** — so rat and mouse appendix metrics share one codepath?

Candidates will be informed by [Legacy 8-node to SA-TVM alias map](01-legacy-8-node-to-sa-tvm-alias-map.md) (e.g. `mouse_center` vs mean of nose/neck/mid-back). Lock names + fallback/likelihood rules.

## Comments

- 2026-03-09 (claimed): Spot’s job = **jitter reduction** + **stay anterior**. Prefer a **single** node: SA-TVM `head_midpoint` (not in old OEM 8-node). Averaging extra keypoints was never clearly shown to help jitter; it made sense when we lacked `head_midpoint`.
- 2026-03-09 (HITL): Q1 yes; Q2 fall back `nose` → `neck` → `mouse_center`, else invalidate; park invalid-frame policy for a later review; Q3 no separate `fore`.

## Answer

**Verdict:** SA EHRAM **spot** = single node **`head_midpoint`** when likelihood is OK. No multi-keypoint average for the live SA contract. No separate **`fore`** unless a later ticket resurrects investigation-style metrics.

**Fallback (anterior-first):** if `head_midpoint` is bad → `nose` → `neck` → `mouse_center` → **invalidate the frame**.

**Open follow-up (not this ticket):** how appendix / region-code / latency codepaths treat **invalid frames** (drop vs carry-forward vs bout rules) — review later; do not invent policy here.
