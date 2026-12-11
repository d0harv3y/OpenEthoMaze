# tracking/pose H5 contract (rename + blob fallback)

Type: grilling  
Status: resolved  
Blocked by: 03  

Parent: [EHRAM SA batch pipe map](../map.md)

## Question

Lock the H5 contract: rename primary group to **`tracking/pose`** (attrs, `pose_source` including `superanimal_topviewmouse`), keep **`tracking/blob`** as non-stream fallback, reader compat for old `tracking/anatomical`, and what happens to ambulation `spot_hybrid` naming in exports.

## Answer

### Primary group

- **New writes** use **`tracking/pose`** only (same dense layout as today’s anatomical: `frame_index`, `xy` `(T,K,2)`, `score`, optional `valid`, attrs `node_names` / `fps` / `pose_model_path`).
- Do **not** write new `tracking/anatomical`.

### Readers (compat)

One shared resolve helper, used by analyze / overlay / kpMS / exports:

1. `tracking/pose`
2. else legacy `tracking/anatomical`
3. else sidecar / miss

Archival H5s stay readable; new dated `ehram_results_sa_tvm_*` files are pose-clean. No mandatory in-place rename of archival groups.

### `pose_source`

Extend the enum / vocabulary:

- keep: `sleap_live` | `sleap_import` | `dlc_import`
- add: **`superanimal_topviewmouse`** (offline SA-TVM land into H5)

Detector / box provenance lives on box-track attrs (or equivalent), not stuffed into `pose_source`, unless a later need forces a composite tag.

### `tracking/blob`

- Keep writing and reading as **storage** and optional **gap-fill / QC scalars**.
- **Not** a kpMS or ethogram peer stream.
- **No `fused` product.** If blob fills a pose hole, record per-frame provenance; do not resurrect stream B/C as products.

### Ambulation / exports

- New analyze: primary trajectory = **pose-derived `spot`** with `primary_trajectory="spot"`.
- Still **write** `spot_hybrid` during a transition so old CSV/viz consumers don’t break.
- Do **not** rename the `spot_hybrid` dataset in this contract.
- Export / QC / viz resolve via one helper: recorded `primary_trajectory` → pose-derived `spot` → legacy `spot_hybrid` → `centroid`; report the resolved key in `trajectory_source`.

### Docs / code (downstream)

Update `docs/h5_tracking_contract.md` and demotion touch-list (research 03 / tickets 08–09) to match this contract when implementing. This ticket only locks the schema semantics.
