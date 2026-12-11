# Analysis pipe demotion surface area

Type: research  
Status: resolved  
Blocked by:  

Parent: [EHRAM SA batch pipe map](../map.md)

## Question

Where does the OEM analysis / kpMS / export / GUI stack still treat **blob**, **fused**, and **`spot_hybrid`** as peer products — and what is the minimal touch list to make **`tracking/pose`** the sole primary stream while still writing `tracking/blob` as fallback?

## Answer

Peer surfaces: kpMS stream selectors (`heading_idxs`, `preprocess`, fit/apply CLIs + GUI dialogs), ensemble sweeps, hybrid-primary exports (`csv_trials`, `halfbins`, …), and schema/`tracking_io`. Minimal fix is **not** string-delete: one `tracking/pose` R/W compat seam (read old `anatomical`), one **H5-pose→analysis** seam (Analyze still doesn’t prefer dense H5 pose), one fixed pose kpMS path, drop blob/fused product selectors, shared primary-ambulation resolver. Keep blob writers; fused out as product; `spot_hybrid` read-compat only. List: [research/03-analysis-pipe-demotion-surface-area.md](../research/03-analysis-pipe-demotion-surface-area.md).

## Comments

- 2026-12-10: Research by [Research pipe demotion surface](64abf4c6-a351-41a6-8fdc-0b1121718528).
