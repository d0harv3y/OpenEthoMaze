# Research — EHRAM mask vs OF floor-quad

Ticket: [EHRAM mask vs OF floor-quad](../issues/09-ehram-mask-vs-of-floor-quad.md)  
Sources: `docs/roadmap.md` § Open-field frailty; `docs/handoffs/2026-10-29-superanimal-of-frailty.md`; `maze/pipeline/open_field/floor_quad.py`; `maze/cli/of_mask_video.py`; `maze/controller/acquisition/radial_arm/`; `maze/controller/acquisition/ram_preview_mask.py`; `maze/pipeline/db/radial_arm_geometry_io.py`; `maze/pipeline/viz/ram_template_draw.py`; `maze/pipeline/viz/ehram_global_template_draw.py`.

Acronyms: **OF** = open field; **EHRAM** = elevated / IMPRESS radial-arm ethology cohort (this map’s video set); **OEM** = OpenEthoMaze; **RAM** = radial-arm maze; **AABB** = axis-aligned bounding box; **SA-TVM** = SuperAnimal TopViewMouse; **DLC** = DeepLabCut.

## What OF frailty masking taught

### Problem SuperAnimal cannot solve alone

SA-TVM’s `cropping=` is an **AABB only** (`[x1, x2, y1, y2]`). An angled OF floor (diamond / ~45°) leaves four image-corner triangles where cables and adjacent boxes can steal the detector when `max_individuals=1`. The API has no polygon or rotate crop. Locked in the OF handoff and roadmap.

### Corner / diamond floor-quad pipeline

1. **Per-video floor quadrilateral** via `maze-of-floor-quad` (`maze/pipeline/open_field/floor_quad.py`): temporal median frame → inner Hough seed (two nearly parallel crease pairs ≈90° apart, lines closest to image center) → angle lock into a parallelogram → shared outward shift to the dark floor–wall crease (middle of each side so corner posts do not vote). Brightness segmentation was rejected (89/254 clean; 165 grew onto a bright wall).
2. **Do not reuse one polygon for the cohort.** Each video gets its own quad; review images gate status; short files stay flagged.
3. **Derived masked video** (`maze-of-mask-video` / `maze/cli/of_mask_video.py`): pixels **outside** a pose zone are zeroed. Pose zone = floor quad scaled about its center (default `POSE_MASK_SCALE = 1.8`). Frame size unchanged → **keypoints stay in the original camera frame**. Floor diamond remains the geometric ruler; the mask edge is the scaled zone, not the crease itself.
4. **Then** zero-shot SA-TVM with `cropping=None` (mask already is the ROI), `video_adapt=False`, `max_individuals=1`; escalate to `max_individuals=2` + keep-inside-polygon only if steal remains.

### Transferable lessons (not the diamond itself)

| Lesson | Carry to EHRAM |
|--------|----------------|
| AABB crop cannot express non-rect arena | Need a **pre-process derived masked video** (or equivalent), not SA `cropping=` alone |
| Keep frame size → KP in original frame | Same contract for EHRAM sidecars / `tracking/anatomical` |
| Geometry is **per clip** (or at least per calib), reviewed | Do not ship one hard-coded polygon for the whole EHRAM set |
| Mask before detect when FOV has clutter | Same failure mode (cables / LEDs / extra-maze) |

## Why radial EHRAM cannot reuse the OF diamond

1. **Different arena shape.** OF walkable surface is a **convex diamond (4-gon)** filling the middle of a 640×480 top-view. EHRAM / RAM walkable surface is a **hub 16-gon + eight rectangular arms** (plus exit hole disks) — a star-like union with large empty wedges between arms. A 4-vertex diamond either (a) includes inter-arm FOV clutter or (b) chops arms.
2. **Different fitting assumption.** `floor_quad` is tuned for OF: image center on floor, apothem ~110–150 px, four dark wall creases, area bounds 55k–90k px. RAM creases / LEDs / hole edges do not match that model; running `maze-of-floor-quad` on EHRAM video is the wrong estimator.
3. **Map already forbids it.** Charting put “reusing OF frailty floor-quad polygons as-is for EHRAM” in **Out of scope**; lean is **projected RAM template**, not OF crease snap.
4. **OEM already has RAM walkable mask logic** for live tracking (`ram_preview_mask.ram_walkable_mask_crop`): union of projected regions minus holes + AABB crop with margin — the geometric analogue of “mask outside arena,” not a diamond.

## OEM assets for an EHRAM mask

### A. Canonical parametric template (ORM RAM)

| Asset | Where | Role for mask |
|-------|--------|----------------|
| `RadialArmTemplateConfig` | `radial_arm/config.py` | cm dims: hub mid-edge span, arm length/width/split, hole radius / inset |
| `RadialArmCalibrationConfig` | same | `template_center_{x,y}_px`, `template_rotation_deg`, `apothem_px` → derived `px_per_cm`, `tracking_mask_margin_px` |
| `build_template_from_params` → `regions_cm` | `radial_arm/geometry.py` | Polygons: `center`, `arm{0..7}_{front,back}`, `hole` |
| `projected_region_polygons_px` | same | cm → image px via center / rotation / `px_per_cm` |
| `exit_hole_xyr_px` / `exit_hole_center_cm` | same | Hole disk(s) in px |
| `ram_walkable_mask_crop` | `ram_preview_mask.py` | **Ready pattern**: walkable union (all regions except `hole`), subtract **all eight** hole disks, crop AABB with margin (`tracking_mask_margin_px` or auto ~20% of bbox half-extent) |
| Settings UI knob | `gui/settings_dialog.py` | Exposes tracking-mask margin (0 = auto) |

### B. Geometry I/O (trial / pipeline H5)

| Asset | Where | Role |
|-------|--------|------|
| `compute_radial_arm_settings_payloads` / `write_radial_arm_trial_settings` | `h5_writer.py` | Writes trial attrs (`template_center_*`, `template_rotation_deg`, `px_per_cm`, exit hole) + geometry payload |
| `write_radial_arm_geometry_tree` / `read_radial_arm_geometry_tree` | `pipeline/db/radial_arm_geometry_io.py` | Tree under `task_data/radial_arm`: `calibration/`, `template_params/`, `template_regions_cm/` |
| `load_ram_region_polygons_px` | `pipeline/viz/ram_template_draw.py` | Overlay consumer of same calib → px polylines |

**Implication:** for ORM-acquired or imported RAM trials, mask vertices can be **reprojected from stored calib**, not re-fit from pixels (unlike OF floor-quad).

### C. Legacy / EHRAM archival template

| Asset | Where | Role |
|-------|--------|------|
| `LEGACY_RAM_TEMPLATE` | `radial_arm/legacy_template.py` | Fixed px polygons: `center_poly_xy`, `arms_table` (16 half-arm quads), `escape_holes` ×8, `px_per_cm`, `center_px`; `apply_legacy_template_config` seeds controller calib (`template_rotation_deg = -90`) |
| `/metadata/global_template` | `ehram_results.h5` via `ehram_global_template_draw.py` | Same shape as legacy: `center_poly_xy`, `arms_table`, `escape_holes`; trial `escape_arm` selects hole for overlay |

**Implication:** Desktop EHRAM / IMPRESS videos paired with `ehram_results.h5` can mask from **global_template** (session-shared) without inventing a new crease fitter; per-trial rotation/center only if re-calib exists.

### D. What is *not* an EHRAM mask asset

- OF `floor_quads.csv` / `maze-of-floor-quad` / `maze-of-mask-video` diamond path — wrong shape and estimator.
- SA `cropping=` alone — still AABB; star-shaped arena needs fillPoly-style mask (same as OF’s derived video pattern).

## Open choice (handoff to mask-contract ticket)

Reusable **pattern** from OF: derived full-frame masked MP4, KP in original frame, AABB crop optional only as a loose outer bound.  
Reusable **geometry** from OEM RAM: projected hub+arms (+ hole include/exclude), calib from H5 or legacy/`global_template`, margin from `tracking_mask_margin_px`.  
Still undecided (ticket 10): exact blackout set (hub+arms vs bbox; hole in/out; per-trial vs session template). Default lean remains projected RAM template as pre-process mask.
