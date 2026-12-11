# kpMS pose-only runs on the new H5

Type: grilling  
Status: resolved  
Blocked by: 05, 08  

Parent: [EHRAM SA batch pipe map](../map.md)

## Question

Lock the **kpMS plan** for the new file: single stream `pose` (no blob/fused projects), project dir layout, seeds, and whether fit waits for a full analyze pass or can start from pose-filled H5 alone.

## Answer

### Product

- Single kpMS product: **`pose`**.
- No blob/fused fit/apply/GUI/ensemble streams. Blob H5 may remain for QC scalars only.
- Deprecate public `--pose-stream`; optional hidden compat that maps legacy `anatomical` → `pose` for one release.

### Project layout

- `<kpms_root>/pose/<model_name>/` (e.g. one folder for this runner).
- Migrate hard-coded `anatomical/` paths in sweeps / ethogram helpers to `pose/`.
- Existing `anatomical/` trees are legacy read-only if discovered.

### Runs / hyperparameters (this campaign)

- **One** param combo, **one** seed — no seed×stream ensemble day one.
- Starter (upstream-ish, adjust for SA-TVM 27; not OEM’s old 8-node FitConfig as gospel):

| Dial | Starter |
|------|---------|
| `latent_dim` | From PCA variance curve; start band **~8–10** |
| `nlags` | **3** |
| `num_states` | **100** |
| `conf_threshold` | **0.5** |
| Stage1 / Stage2 κ | **1e7** → Stage2 **~1e4–1e6**, then κ-scan toward ~**400 ms** median syllable (account for rat fps) |
| `alpha` / `gamma` | **5.7** / **1e3** (OEM/config default) unless diagnostics force change |
| Stage iters | Stage1 **50**, Stage2 **200** to start; float64 |

Reference: OEM `FitConfig` vs upstream defaults differ (`latent_dim` 5 vs 10, `nlags` 5 vs 3, `conf` 0.2 vs 0.5) — prefer upstream/paper for this SA-TVM runner, then tune κ.

### Skeleton / heading

- Use **all 27** SA-TVM `node_names` from `tracking/pose` attrs (not `STANDARD_NODE_NAMES` 8).
- Heading pair: **`nose` → `tail_base`** (fallback `tail` if present).
- Ambulation spot / `head_midpoint` stays Analyze-side — not the kpMS heading anterior.

### Gating & input

- Fit may start once the dated H5 has **`tracking/pose`** for the trial set. Full Analyze is **not** a hard prerequisite (prefer it for task QC in parallel).
- Input file: same **`ehram_results_sa_tvm_<YYYYMMDD>.h5`** (rats-only first per ticket 08). Readers: `pose` → legacy `anatomical`.
- Compute: **CPU** kpMS with high parallelism (SOP 06); WSL GPU out of scope.

### Impl note

Collapse preprocess/fit/apply/GUI per research 03 §C–D when coding; update heading helper for SA-TVM names.
