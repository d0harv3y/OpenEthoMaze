# EHRAM mask vs OF floor-quad

Type: research  
Status: resolved  
Blocked by:  

Parent: [EHRAM SA-TVM re-pose map](../map.md)

## Question

What did open-field frailty masking teach (corner/diamond floor-quad, AABB limits of SuperAnimal `cropping=`, derived masked video, keypoints in original frame — see `docs/roadmap.md` / SuperAnimal OF handoff), and **why** radial **EHRAM** cannot reuse that diamond?

Inventory OEM assets we can build an EHRAM mask from instead: RAM template polygons, calib (`template_center`, rotation, `px_per_cm`), hole, tracking-mask margins in `maze/controller/acquisition/radial_arm/` and related pipeline geometry I/O.

## Comments

## Answer

**OF (open-field) frailty taught a preprocess pattern, not a reusable polygon.** SuperAnimal TopViewMouse (**SA-TVM**) `cropping=` is **AABB**-only, so the diamond floor cannot be expressed as a crop. OEM fits a **per-video** floor quadrilateral (`maze-of-floor-quad`: Hough crease seed → outward snap), writes a **derived masked video** with outside pixels zeroed (default pose zone = quad × 1.8), keeps frame size so keypoints stay in the original camera frame, then runs SA with `cropping=None`. One shared diamond for a cohort is wrong even for OF.

**EHRAM cannot reuse that diamond** because the walkable arena is a **hub + eight arms** (star-like), not a convex 4-gon; OF crease fitting is tuned for OF geometry; and the map already excludes reusing OF floor-quads. Running the OF fitter on radial video would either keep inter-arm clutter or cut arms.

**Build an EHRAM mask from OEM RAM assets instead:** parametric `regions_cm` + calib (`template_center_*`, `template_rotation_deg`, `px_per_cm` / `apothem_px`) via `geometry.projected_region_polygons_px`; live pattern already in `ram_preview_mask.ram_walkable_mask_crop` (union minus holes + `tracking_mask_margin_px`); persist/read via `task_data/radial_arm` geometry tree; for archival EHRAM H5, `/metadata/global_template` or `LEGACY_RAM_TEMPLATE` (`center_poly_xy`, `arms_table`, `escape_holes`). Exact blackout set → [EHRAM mask contract](10-ehram-mask-contract.md).

Full write-up: [research/09-ehram-mask-vs-of-floor-quad.md](../research/09-ehram-mask-vs-of-floor-quad.md).
