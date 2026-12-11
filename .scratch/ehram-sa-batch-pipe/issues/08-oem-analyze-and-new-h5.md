# OEM analyze-on-SA + new dated H5

Type: grilling  
Status: resolved  
Blocked by: 05  

Parent: [EHRAM SA batch pipe map](../map.md)

## Question

Lock how OEM **analyze / legacy-db / discovery** consumes SA `tracking/pose` and writes **`ehram_results_sa_tvm_<YYYYMMDD>.h5`** (profile name, paths_local, rat+mouse discovery roots) without touching archival `ehram_results.h5`.

## Answer

### Output file

- Other machine sets **gitignored** `maze/pipeline/paths_local.py`:
  - `OUTPUT_H5 = <data_root>/ehram_results_sa_tvm_<YYYYMMDD>.h5` (date = batch day).
- Document the pattern in `paths_local.example.py` comments + SA runbook; do **not** hardcode the dated name inside `maze/pipeline/paths.py`.
- GUI Analyze browse / CLI `--db-path` must target that same file.

### Archival safety

- Archival `ehram_results.h5` is **read-only reference** — never the Analyze write target.
- Build a **new** dated H5 from discovery + SA pose land; do **not** copy-mutate archival as the starting point.
- Optional later guard: refuse Analyze when basename is exactly `ehram_results.h5` unless an explicit override flag.

### Order of operations

1. Discover / create trial skeleton in the dated H5.
2. Land **`tracking/pose`** from SA-TVM outputs (`pose_source=superanimal_topviewmouse`).
3. Run **Analyze** H5-pose-first (contract 05): no `.slp` dependency when pose is present.
4. Primary ambulation = pose-derived **`spot`**; still write `spot_hybrid` transitionally.

### Species / discovery

- **Rats only** for this dated H5 / first campaign.
- Mice wait until folder/`animal_id` conventions are ready; then a **later** dated H5 (or campaign), not mixed into this first file by default.

### Implementation seam (coding follow-on; not kpMS)

Minimal demotion from research 03 §A–B:

- Writers → `tracking/pose` (no new `tracking/anatomical`).
- Shared reader: `pose` → legacy `anatomical` → sidecar.
- `process_trial` loads H5 pose into `TraceData` first; `primary_trajectory="spot"`.
- Keep blob writers; no fused product here.

Full kpMS pose-only collapse = ticket **09**.
