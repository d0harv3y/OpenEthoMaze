# Detector spike protocol (FRCNN FT vs YOLO)

Type: grilling  
Status: resolved  
Blocked by: 01, 02  

Parent: [EHRAM SA batch pipe map](../map.md)

## Question

Lock the **spike protocol** that picks the detector winner: which rat + mouse clips, how boxes are labeled, pass/fail metrics (box IoU / spot-chain / speed), and whether SLEAP-130 remains a rat fallback after the winner ships.

## Answer

**A/B spike (FRCNN FT vs YOLO)** decides the no-SLEAP front-end. Shared label pool; same pose crop contract; same QC bars. Paths under incomplete dumps are inventory only — not a durable layout.

### Clips

- **Rats:** Test1 + Test184 (ladder-D known).
- **Mice:** two clips from the incomplete local dump — one from `Training 1`, one from `Recovery` or `SD`; hold a third for spot-chain only. Skip `old/` and `bork/`. Do not hardcode `EHRAM_KesnerLab_Vids_for_DOH` into OEM defaults.
- Mouse inventory note: sample clips are **1440×1080 @ 20 fps** (vs rat EHRAM **640×480**).

### Labels (~80–120 frames)

- Stratify across the spike clips; hold out ~**20%** frames for box IoU.
- Draw / check boxes **once**; both arms consume the same boxes.
- **FRCNN:** each frame needs valid SA-TVM **27 keypoints** + box. Mice: seed with **stock SA-TVM**, light napari correction — do **not** assume ladder-D rat pose transfers. Rats: ladder-D seeds + light fix OK.
- **YOLO:** boxes only.

### Crop contract (pose input)

- Always **profile fixed n×n** centered on the detector box: **rat → 130**, **mouse → N** (measure during spike; linear prior ≈ **290** from 2.25× resolution).
- Detector raw xywh only chooses the **center**; side length is species/profile config.
- Hybrid (raw xywh with fixed-n fallback) is a **later lever**, not part of this A/B — it would confound crop distributions between arms.

### Metrics (ordered)

1. Held-out **box recall @ IoU 0.5**
2. **Spot-chain @ 0.5** with frozen ladder-D pose on Test1 + Test184; mouse spot-chain with best available pose seed
3. Wall-clock / GPU memory as **tie-break only**

Overlays required. Do not crown on pose likelihood alone.

### Pass bars (before “winner”)

| Gate | Threshold |
|------|-----------|
| Box recall @ 0.5 | ≥ **0.90** |
| Rat spot-chain @ 0.5 (Test1, Test184) | ≥ **0.95** |
| Mouse spot-chain @ 0.5 (first pass) | ≥ **0.85** |

Incomplete mouse dump can validate the protocol; it does **not** crown a forever winner if the real delivery layout differs.

### After a winner ships

- Keep **SLEAP fixed-130** as an **optional rat fallback** when the detector fails or scores low (carry-forward / swap).
- Winner is for the no-SLP world (mice + rats without `.slp`).

### Implementation home (downstream, not this ticket)

Offline train / export / QC scripts under `ehram_sa_tvm_repose/` (see research 01–02); promote into OEM only after spike passes.
