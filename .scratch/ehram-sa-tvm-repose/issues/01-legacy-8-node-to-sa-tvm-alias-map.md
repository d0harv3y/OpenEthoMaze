# Legacy 8-node to SA-TVM alias map

Type: research  
Status: resolved  
Blocked by:  

Parent: [EHRAM SA-TVM re-pose map](../map.md)

## Question

What is the exact name/index alias map from the OEM/SLEAP EHRAM **8-node** skeleton (`nose`, `neck`, `spine`, `tail`, `foreL`, `foreR`, `hindL`, `hindR` in `maze/core/anatomy.py` / existing `.h5.slp`) to **SuperAnimal–TopViewMouse**’s **27** bodyparts?

Which SA-TVM nodes best replace the old “paw” nodes that in practice tracked **sides/haunches** more than true paws? Produce a table usable for (1) QC overlays vs old SLEAP and (2) pseudo-label transfer into an SA fine-tune set.

## Comments

## Answer

**Verdict:** Map the legacy 8 by **name** (not by the unordered SLEAP `metadata.nodes` list). Point order in EHRAM `.h5.slp` / `.predictions.slp` matches OEM `STANDARD_NODE_NAMES`. The four “paw” names have **no paw targets** in SA-TVM; replace them with **shoulders (fore*)** and **hips (hind*)**. Optional flank alts for fore* if QC shows side-tracking.

### Index tables

**Legacy OEM / SLEAP 8** (`maze/core/anatomy.py` `STANDARD_NODE_NAMES`; verified `Test 1.h5.slp` / `Test 1.predictions.slp` skeleton point order):

| Idx | Legacy name |
|----:|-------------|
| 0 | `nose` |
| 1 | `tail` |
| 2 | `neck` |
| 3 | `hindL` |
| 4 | `foreL` |
| 5 | `foreR` |
| 6 | `hindR` |
| 7 | `spine` |

**SA-TVM 27** (official DLC Model Zoo `superanimal_topviewmouse` `bodyparts` order; also listed in `docs/research/rodent_frailty_index_features.md`):

| Idx | SA-TVM name | Idx | SA-TVM name |
|----:|-------------|----:|-------------|
| 0 | `nose` | 14 | `tail1` |
| 1 | `left_ear` | 15 | `tail2` |
| 2 | `right_ear` | 16 | `tail3` |
| 3 | `left_ear_tip` | 17 | `tail4` |
| 4 | `right_ear_tip` | 18 | `tail5` |
| 5 | `left_eye` | 19 | `left_shoulder` |
| 6 | `right_eye` | 20 | `left_midside` |
| 7 | `neck` | 21 | `left_hip` |
| 8 | `mid_back` | 22 | `right_shoulder` |
| 9 | `mouse_center` | 23 | `right_midside` |
| 10 | `mid_backend` | 24 | `right_hip` |
| 11 | `mid_backend2` | 25 | `tail_end` |
| 12 | `mid_backend3` | 26 | `head_midpoint` |
| 13 | `tail_base` | | |

### Canonical alias map (8 → SA)

| Legacy idx | Legacy | SA idx | SA-TVM primary | Alt (QC / practice) | Confidence | Why |
|-----------:|--------|-------:|----------------|---------------------|------------|-----|
| 0 | `nose` | 0 | `nose` | — | **high** | Exact name |
| 2 | `neck` | 7 | `neck` | — | **high** | Exact name |
| 7 | `spine` | 9 | `mouse_center` | `mid_back` (8) | **high** / med | Single trunk node between neck–tail; OEM frailty + DLC conversion use `mouse_center` for body-centre/centroid; `mid_back` if you want the more cranial axial joint |
| 1 | `tail` | 13 | `tail_base` | — | **high** | Edges `spine–tail` and `tail–hind*`; not tip (`tail_end`) |
| 4 | `foreL` | 19 | `left_shoulder` | `left_midside` (20) | **med–high** | Edges `neck–foreL`; SA has **no paws**. Shoulder = topology match; midside = flank/“side” if labels sat on the ribcage |
| 5 | `foreR` | 22 | `right_shoulder` | `right_midside` (23) | **med–high** | Same as foreL |
| 3 | `hindL` | 21 | `left_hip` | — | **high** | Edges `tail–hindL`; haunch analogue. Not a paw |
| 6 | `hindR` | 24 | `right_hip` | — | **high** | Same as hindL |

### “Paw” → sides / haunches (explicit)

SA-TVM (**SuperAnimal–TopViewMouse**) has **zero paw keypoints** (`docs/roadmap.md`, handoff 2026-10-29). Do **not** invent paw aliases.

| Legacy “paw” | Practice meaning | SA replacement | Do not use |
|--------------|------------------|----------------|------------|
| `foreL` / `foreR` | Near neck / shoulders; sometimes flanks | **`left_shoulder` / `right_shoulder`** (primary); **`left_midside` / `right_midside`** if overlays show side-tracking | Any paw / digit name; SA-Quadruped limbs |
| `hindL` / `hindR` | Haunches near tail base | **`left_hip` / `right_hip`** | Paws; `tail_*` chain |

Roadmap wording to keep: shoulders and hips are **not** paws — they are the correct **side/haunch** stand-ins for this 8-node skeleton.

### Use for QC overlays vs old SLEAP

Draw legacy 8 vs the **primary** SA column above. Expect spatial disagreement on fore* if old labels sat mid-flank (`*_midside`) rather than shoulder girdle — switch alt only after overlay review, keep one choice cohort-wide.

### Use for SLEAP → SA fine-tune pseudo-labels

1. Remap only these **8** SA bodyparts; leave the other **19** unlabeled (do not copy or invent coords).
2. Prefer **primary** names for transfer (shoulders + hips + `mouse_center` + `tail_base`) so the transfer set speaks SA topology, not the old paw fiction.
3. Filter low-confidence SLEAP points before writing SA COCO/DLC labels (threshold belongs in the fine-tune-path ticket).
4. Sturman OF map in `of_rear_classifier/parts_map.py` is a **different** 13-part recipe (ears, midsides, `tail2`, …); do not conflate it with this 8-node EHRAM alias — hips/`mouse_center`/`tail_base`/`nose`/`neck` agree where they overlap.

### Sources

- `maze/core/anatomy.py` — `STANDARD_NODE_NAMES`, `SKELETON_EDGES`, `SPOT_NODE_NAMES`
- EHRAM sample: `Desktop/ehram/IMPRESS_ehram_standard format/.../Test 1.h5.slp` (+ `.predictions.slp`) — point order = anatomy order
- `docs/research/rodent_frailty_index_features.md` §4 — SA-TVM 27 topology
- `docs/roadmap.md` § Open-field frailty — no paws; shoulders/hips ≠ paws; alias map required for kpMS
- DLC Model Zoo `superanimal_topviewmouse.yaml` bodyparts order + `conversion_table_topview.csv`
- `docs/handoffs/2026-10-29-superanimal-of-frailty.md` — Paw Gap
- Adjacent (not this map): `of_rear_classifier` Sturman↔SA-TVM

Research copy: [`../research/01-legacy-8-node-to-sa-tvm-alias-map.md`](../research/01-legacy-8-node-to-sa-tvm-alias-map.md)
