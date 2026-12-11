# Research — Legacy 8-node → SA-TVM alias map

Ticket: [`../issues/01-legacy-8-node-to-sa-tvm-alias-map.md`](../issues/01-legacy-8-node-to-sa-tvm-alias-map.md)  
Status: resolved  
Date: 2026-03-09

Acronyms: **OEM** = OpenEthoMaze; **SA-TVM** = SuperAnimal–TopViewMouse; **SLEAP** = Social LEAP Estimates Animal Poses; **DLC** = DeepLabCut; **EHRAM** = elevated / radial-arm maze cohort on this machine; **QC** = quality control.

## Question

Exact name/index alias map from OEM/SLEAP 8-node skeleton to SA-TVM 27 bodyparts, and which SA nodes replace legacy “paw” nodes that tracked sides/haunches.

## Method

- Read `maze/core/anatomy.py` (`STANDARD_NODE_NAMES`, edges, spot set).
- Parse SLEAP metadata + point order from `IMPRESS_ehram_standard format/.../Test 1.h5.slp` and `Test 1.predictions.slp`.
- Take SA-TVM 27 names/order from DLC Model Zoo `superanimal_topviewmouse` project config and OEM frailty research notes.
- Cross-check roadmap / SuperAnimal OF handoff (no paws) and DLC `conversion_table_topview.csv` / Sturman map for analogues only.

## Findings

### Legacy point order = anatomy order

EHRAM SLEAP skeleton **point** order is:

`nose, tail, neck, hindL, foreL, foreR, hindR, spine`

That equals `STANDARD_NODE_NAMES`. The SLEAP `metadata.nodes` **array** is a different permutation; always index by skeleton point order or by name → `FALLBACK_NODE_INDEX`.

Edges imply semantics:

- `neck → foreL/foreR` (cranial lateral / shoulder girdle)
- `tail → hindL/hindR` (caudal lateral / haunch)
- axial `nose–neck–spine–tail`

### SA-TVM has no paws

Official 27 bodyparts (DLC order 0…26):

`nose, left_ear, right_ear, left_ear_tip, right_ear_tip, left_eye, right_eye, neck, mid_back, mouse_center, mid_backend, mid_backend2, mid_backend3, tail_base, tail1, tail2, tail3, tail4, tail5, left_shoulder, left_midside, left_hip, right_shoulder, right_midside, right_hip, tail_end, head_midpoint`

Lateral contour = shoulders, midsides, hips only. Roadmap: shoulders/hips are not paws.

### Canonical 8 → SA map

| Legacy | → SA primary | Alt | Confidence |
|--------|--------------|-----|------------|
| `nose` | `nose` | — | high |
| `neck` | `neck` | — | high |
| `spine` | `mouse_center` | `mid_back` | high / med |
| `tail` | `tail_base` | — | high |
| `foreL` | `left_shoulder` | `left_midside` | med–high |
| `foreR` | `right_shoulder` | `right_midside` | med–high |
| `hindL` | `left_hip` | — | high |
| `hindR` | `right_hip` | — | high |

### Paw / side / haunch replacement

| Legacy | Replace with | Rationale |
|--------|--------------|-----------|
| `foreL`/`foreR` | `left_shoulder`/`right_shoulder` (or `*_midside` if flanks) | No SA paws; neck-attached “fore” ≈ shoulder or side |
| `hindL`/`hindR` | `left_hip`/`right_hip` | Tail-attached “hind” ≈ haunch |

### Downstream notes

- **QC overlays:** primary map first; flip fore* to midsides only after visual review; lock one choice for the cohort.
- **Pseudo-label fine-tune:** fill only these 8 SA parts; leave 19 unlabeled; do not fabricate paws.
- **Spot (`SPOT_NODE_NAMES` = nose, neck, foreL, foreR):** under SA becomes nose, neck, + shoulder (or midside) pair — separate ticket for spot contract.
- **Sturman OF map** (`of_rear_classifier/parts_map.py`) is a richer 13-part recipe; overlapping names agree (`nose`, `neck`, `mouse_center`, hips, `tail_base`) but is not this 8-node EHRAM alias.

## Sources

1. `maze/core/anatomy.py`
2. `docs/research/rodent_frailty_index_features.md` §4
3. `docs/roadmap.md` § Open-field frailty
4. `docs/handoffs/2026-10-29-superanimal-of-frailty.md`
5. Desktop EHRAM `Test 1.h5.slp` / `Test 1.predictions.slp`
6. `C:\Users\d0harv3y\Code\DeepLabCut\deeplabcut\modelzoo\project_configs\superanimal_topviewmouse.yaml`
7. `...\conversion_tables\conversion_table_topview.csv`
8. `of_rear_classifier/of_rear_classifier/parts_map.py` (adjacent only)
