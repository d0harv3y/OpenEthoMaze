# Analysis pipe demotion surface area

Research ticket: 03  
Date: 2026-12-10  
Scope: OpenEthoMaze (OEM) analysis, keypoint-MoSeq (kpMS), exports, and acquisition graphical user interface (GUI)

## Executive finding

OEM currently has two independent peer-product models:

1. kpMS exposes `anatomical`, `blob`, and `fused` as equal fit/apply streams, with separate project trees and GUI choices.
2. Ambulation analysis writes `spot`, `centroid`, `in-range`, and `spot_hybrid`, but then unconditionally promotes `spot_hybrid` to the primary trajectory. Core exports and some visualizations read that group directly rather than resolving the recorded primary.

The desired destination is not achieved by renaming one HDF5 (Hierarchical Data Format version 5) group. `process_trial` does not currently read dense H5 pose at all: it reloads a SLEAP sidecar, or falls back to controller ambulation point tables. Therefore `tracking/pose` cannot become the sole analysis source until `process_trial` gets an H5-pose-to-`TraceData` path.

The smallest coherent change is:

- write new primary pose to `tracking/pose`;
- read `tracking/pose` first and legacy `tracking/anatomical` second;
- keep writing and reading `tracking/blob` only as fallback storage and as an optional auxiliary scalar source;
- make kpMS fit/apply fixed to pose, with one `pose/` project tree;
- stop advertising or scheduling blob/fused kpMS jobs;
- make ambulation/export primary resolution use the pose-derived `spot` trajectory, while retaining `spot_hybrid` only as a legacy compatibility dataset during a transition.

## Primary-source evidence

### 1. The governing docs still define three peer kpMS products

- `docs/tracking_kpms_master_plan.md` defines A=`anatomical`, B=`blob`, C=`fused`, three project directories, three fit/apply/materialize passes, and `--pose-stream`.
- `docs/h5_tracking_contract.md` defines `tracking/anatomical` and `tracking/blob`, and allows ethogram streams `anatomical | blob | fused`.
- `docs/ethogram_scope.md` E6 calls blob and combined streams “optional additional ethogram streams,” each with its own checkpoint, results H5, and bout comma-separated values (CSV) export.

These are now superseded for this wayfinder by `.scratch/ehram-sa-batch-pipe/map.md`, which states:

- primary H5 group is `tracking/pose`;
- blob remains `tracking/blob` as fallback storage only;
- kpMS is anatomical/pose-only;
- kpMS `fused` and ambulation `spot_hybrid` are different concepts.

The three key docs must be updated together or future agents will correctly reconstruct the old three-product architecture.

### 2. kpMS peer-stream surface

#### Public stream vocabulary and project layout

- `maze/kpms/heading_idxs.py`
  - `PoseStream = Literal["anatomical", "blob", "fused"]`.
  - Contains separate heading logic for blob and fused tensors.
- `maze/kpms/project_paths.py`
  - `POSE_STREAM_CHOICES` publishes all three values.
  - `resolve_kpms_project_dir()` creates `<kpms_root>/<pose_stream>/`.
- `maze/kpms/fit_config.py` and `maze/kpms/apply_run_config.py`
  - Persist `pose_stream` as a first-class job setting.

#### Preprocessing

- `maze/kpms/preprocess.py`
  - `_bodyparts_for_stream()` returns anatomical, blob, or concatenated bodyparts.
  - `_load_pose_for_manifest()` dispatches to three independent products.
  - `_load_blob_for_manifest()` makes `tracking/blob` a standalone kpMS input.
  - `_load_fused_for_manifest()` and `_fuse_anatomical_blob_tensors()` construct the A∥B product.
  - `KpmsPreprocessConfig.pose_stream` carries the selection through fit, apply, alignment, summaries, and downstream behavior tooling.
- `maze/kpms/h5_pose.py`
  - Canonical-file resolution accepts either `pose_stream="anatomical"` or `"blob"`.
  - Blob load support is also used legitimately by bout feature compilation; it should not be deleted wholesale.

#### Fit/apply command-line interfaces

- `maze/kpms/fit.py` (`maze-kpms-fit`)
  - Public `--pose-stream` choices are all three products.
  - Stream selects output directory, input tensors, heading indices, and provenance.
- `maze/kpms/apply.py` (`maze-kpms-apply`)
  - Same public choice and stream-specific project resolution.
  - Error/help text describes matching a fitted stream.
- `maze/cli/kpms_cpu_ensemble_sweep.py` (`maze-kpms-cpu-ensemble-sweep`)
  - Most explicit peer-product orchestrator: defaults to anatomical × blob × fused across seeds.
  - Stream is part of every job identity, path, log, fit command, and apply command.
- `maze/cli/kpms_param_sweep.py` and `maze/cli/kpms_per_animal_param_sweep.py`
  - Already anatomical-only, but hard-code the old directory/value name; they need a naming migration to `pose`.

#### Downstream kpMS/behavior paths

- `maze/kpms/behavior_ethogram/paths.py`
  - Resolves and discovers `anatomical/seed_*/results_apply.h5`.
- `maze/kpms/behavior_ethogram/producer_option_d.py`
  - Builds the same anatomical path directly.
- `maze/cli/compile_bout_features.py`
  - User-facing text and default result discovery name `anatomical/seed_*`.
- `maze/kpms/apply_summary.py`
  - Rehydrates arbitrary `pose_stream` values from summaries and discovers tracking H5 files by `tracking/anatomical`.
- `maze/kpms/frame_alignment.py`, `maze/kpms/behavior_ethogram/producer_option_a.py`, `producer_option_d.py`, and `token_grid_render.py`
  - Propagate `pose_stream`; once fit/apply is fixed to pose this is unnecessary product selection.

`maze/kpms/behavior_ethogram/compile.py` is an important exception: it compiles anatomical/pose kpMS bouts and reads `tracking/blob` only to add blob-area scalars. That is auxiliary fallback/shape evidence, not a peer kpMS stream, and should remain.

### 3. GUI peer-stream surface

- `maze/controller/acquisition/gui/kpms_fit_dialog.py`
  - Presents a “Pose stream” combo populated from `POSE_STREAM_CHOICES`.
  - Help text explicitly advertises anatomical, blob, and fused fits and per-stream output trees.
- `maze/controller/acquisition/gui/kpms_apply_dialog.py`
  - Presents the same combo and requires users to match fit stream.

The rest of the backup-tracking GUI is not a peer-product surface:

- `settings_dialog.py` enables/configures backup tracking;
- `camera_loop.py` records oriented blob polygons;
- `overlay_helpers.py` displays blob and can use it for fallback exit success.

Those controls implement acquisition fallback and should remain. Only kpMS stream selection should disappear.

### 4. Analysis promotes `spot_hybrid`

- `maze/pipeline/defaults.py`
  - Defines `HYBRID_POINT_NAME = "spot_hybrid"`.
  - Includes it as one of four `AMBIULATION_POINT_NAMES`.
- `maze/pipeline/process_trial.py`
  - Builds `spot_hybrid` by filling long invalid pose-spot runs with `in-range`.
  - Computes/writes a full XY table, movement bouts, and summary for every point.
  - Uses the hybrid trajectory for radial-arm task metrics regardless of loop point.
  - Unconditionally writes `primary_trajectory = "spot_hybrid"`.
  - Uses hybrid for quality-control (QC) trajectory overlays.

More importantly, `process_trial` currently loads:

1. SLEAP sidecar if present;
2. otherwise controller-written `ambulation_metrics/spot` and `centroid`;
3. `in-range` from output or legacy input H5.

It does not load `tracking/anatomical`, and therefore does not yet have a path to load the proposed `tracking/pose`. Persisting pose into H5 before analysis does not make analysis H5-pose-first by itself.

### 5. Exports treat `spot_hybrid` as canonical rather than merely compatible

Core publication exports:

- `maze/pipeline/exports/csv_trials.py`
  - Defaults `trajectory_source` to `spot_hybrid`.
  - Directly reads `ambulation_metrics/spot_hybrid/summary`.
  - Calls hybrid-specific to-exit and meander helpers.
- `maze/pipeline/exports/halfbins.py`
  - Directly reads `spot_hybrid/xy` for half-bin and meander metrics.
  - Defaults output provenance to hybrid.
- `maze/pipeline/metrics/to_exit_truncation.py`
  - Directly reads `spot_hybrid/xy`.
- `maze/pipeline/exports/trial_summary_dictionary.py`
  - Documents hybrid as the default primary source and hard-codes hybrid semantics in the data dictionary.

Task/legacy exporters and visualizations:

- `maze/pipeline/viz/block_dwell_average.py` directly requires `spot_hybrid/xy`.
- `maze/controller/acquisition/gui/analysis_preview_model.py` prefers `spot_hybrid`, then `spot`.
- `maze/kpms/behavior_ethogram/anchor_legacy.py` prefers `spot_hybrid`.
- `maze/cli/block_ethogram_exports.py` and `maze/cli/export_ram_trial_manifest_csv.py` probe `spot_hybrid`.
- `maze/pipeline/viz/unified_overlay.py` uses `primary_trajectory` but defaults it to `spot_hybrid`.
- `maze/kpms/behavior_ethogram/token_grid_render.py` does the same.
- `maze/pipeline/viz/ehram_memory_hud.py` searches several point groups; this is compatibility probing, not strong peer-product promotion.
- `maze/pipeline/db/feedback_align.py` defaults to `spot` and only falls back through `spot_hybrid`, `spot`, and `centroid`; it is already close to the desired priority.

`maze/pipeline/exports/ehram_trial_summary.py` is also already close: its default point is `spot`, not `spot_hybrid`.

### 6. H5 storage and fallback surfaces that should remain

These write/read blob as fallback data and should not be removed:

- `maze/core/schema.py`: `TRACKING_BLOB_GROUP`.
- `maze/pipeline/tracking_io.py`: blob buffer and round-trip I/O.
- `maze/controller/acquisition/recording.py` and `gui/camera_loop.py`: live pose/blob recording.
- `maze/pipeline/offline_tracking.py`: offline blob reconstruction.
- `maze/pipeline/build_tracking_h5.py`: optional blob materialization.
- `maze/cli/legacy_db.py materialize-blob`: explicit fallback backfill command.
- `maze/kpms/behavior_ethogram/compile.py`: optional blob-area scalar enrichment.

Blob can remain in the file and remain available for QC, recovery, exit fallback, and scalar enrichment without being a kpMS model family.

## Minimal touch list

### A. Contract and compatibility seam

Touch:

- `docs/h5_tracking_contract.md`
- `docs/tracking_kpms_master_plan.md`
- `docs/ethogram_scope.md`
- `maze/core/schema.py`
- `maze/pipeline/tracking_io.py`
- `maze/kpms/h5_pose.py`
- `maze/pipeline/persist_pose.py`
- `maze/pipeline/pose_status.py`

Change:

1. New writes use `tracking/pose`.
2. Readers try `tracking/pose`, then legacy `tracking/anatomical`.
3. Add `superanimal_topviewmouse` to accepted `pose_source`.
4. Keep compatibility function aliases if needed, but make generic names (`PoseTrackingData`, `read_pose_tracking`, `has_pose_tracking`) canonical.
5. Continue writing `tracking/blob` unchanged.

Do not silently migrate or delete existing `tracking/anatomical`; read compatibility is sufficient for old files.

### B. Make analysis genuinely H5-pose-first

Touch:

- `maze/pipeline/process_trial.py`
- one conversion helper, preferably in `maze/pipeline/tracking_io.py` or a small pose-loading module
- `maze/pipeline/defaults.py`

Change:

1. Load canonical `tracking/pose` into `TraceData` before considering sidecars.
2. Sidecar remains legacy import/backfill, not the runtime dependency.
3. Compute pose-derived `spot` as the primary ambulation trajectory.
4. Write `primary_trajectory="spot"` (or a new stable semantic name if ticket 05 chooses one).
5. Keep `spot_hybrid` writes temporarily for old consumers, but do not use it as task/QC/export primary.
6. Keep `tracking/blob` independent. If later used to fill pose gaps, record that with explicit per-frame provenance; do not resurrect a `fused` kpMS stream.

This is the critical functional seam. Renaming storage without this loader leaves “Analyze” sidecar-dependent.

### C. Collapse kpMS to one pose product

Touch:

- `maze/kpms/heading_idxs.py`
- `maze/kpms/project_paths.py`
- `maze/kpms/preprocess.py`
- `maze/kpms/fit.py`
- `maze/kpms/apply.py`
- `maze/kpms/fit_config.py`
- `maze/kpms/apply_run_config.py`
- `maze/kpms/apply_summary.py`
- `maze/kpms/frame_alignment.py`

Change:

1. Fixed input is pose; remove blob/fused preprocessing branches from fit/apply reachability.
2. Fixed project tree is `<kpms_root>/pose/<model_name>/`.
3. Remove `--pose-stream` from normal fit/apply interfaces, or keep a deprecated hidden compatibility argument that accepts only `pose` for one release.
4. Keep summary provenance as `input_stream: "pose"` if useful, but not as a selectable product dimension.
5. Keep low-level blob H5 loading only where fallback/QC/scalar features use it.

### D. Remove stream choice from orchestration and GUI

Touch:

- `maze/cli/kpms_cpu_ensemble_sweep.py`
- `maze/cli/kpms_param_sweep.py`
- `maze/cli/kpms_per_animal_param_sweep.py`
- `maze/controller/acquisition/gui/kpms_fit_dialog.py`
- `maze/controller/acquisition/gui/kpms_apply_dialog.py`

Change:

1. Ensemble jobs vary by seed only, not stream × seed.
2. Rename hard-coded `anatomical/` paths to `pose/`.
3. Remove the GUI stream combo and change explanatory text to pose-only.

The console scripts remain `maze-kpms-fit`, `maze-kpms-apply`, and `maze-kpms-cpu-ensemble-sweep`; only their product dimension changes.

### E. Point current exports at resolved pose-primary ambulation

Touch first:

- `maze/pipeline/exports/csv_trials.py`
- `maze/pipeline/exports/halfbins.py`
- `maze/pipeline/metrics/to_exit_truncation.py`
- `maze/pipeline/exports/trial_summary_dictionary.py`

Preferred small design:

- add one resolver for the primary ambulation point: recorded `primary_trajectory`, then pose-derived `spot`, then legacy `spot_hybrid`, then `centroid`;
- make summary, XY, to-exit, meander, and half-bin readers use that resolver;
- report the actual resolved key in `trajectory_source`.

Then update secondary consumers:

- `maze/pipeline/viz/block_dwell_average.py`
- `maze/controller/acquisition/gui/analysis_preview_model.py`
- `maze/pipeline/viz/unified_overlay.py`
- `maze/kpms/behavior_ethogram/token_grid_render.py`
- `maze/kpms/behavior_ethogram/anchor_legacy.py`
- `maze/cli/block_ethogram_exports.py`
- `maze/cli/export_ram_trial_manifest_csv.py`

Legacy readers may retain `spot_hybrid` as a fallback probe. The important demotion is that no new trial defaults to or is documented as hybrid-primary.

### F. Rename downstream pose product paths

Touch:

- `maze/kpms/behavior_ethogram/paths.py`
- `maze/kpms/behavior_ethogram/producer_option_d.py`
- `maze/cli/compile_bout_features.py`
- user-facing help in related grammar/labeling CLIs that says `anatomical/seed_*`

Change:

- discover `pose/seed_*/results_apply.h5` first;
- optionally read `anatomical/seed_*` as a legacy result-tree fallback;
- rename `discover_anatomical_seeds` to a generic pose name, with a compatibility alias if external callers matter.

## What is not required for demotion

- Do not remove blob acquisition, blob I/O, offline blob materialization, blob overlays, or fallback exit checks.
- Do not remove blob-area bout features merely because their name contains “blob”; they enrich pose-derived bouts and do not create a blob kpMS product.
- Do not delete old `spot_hybrid` datasets from existing H5 files.
- Do not rewrite archived scripts or `moseq-mountain`.
- Do not make kpMS fit part of per-trial Analyze; pose-filled H5 is sufficient for fit once preprocess is H5-pose-first.

## Tests implicated

At minimum, update/add focused coverage in:

- `tests/test_tracking_io.py`: new-write `tracking/pose`, old-read `tracking/anatomical`, blob unchanged.
- `tests/test_kpms_h5_pose.py`: pose-first canonical resolution and legacy group fallback.
- `tests/test_kpms_preprocess.py`: pose-only inputs; no reachable blob/fused product.
- `tests/test_kpms_project_paths.py`: one `pose/` layout.
- `tests/test_kpms_fit_config.py`: no peer stream setting.
- process-trial tests: H5 pose works with no SLEAP sidecar and writes pose-primary trajectory.
- export tests: primary resolver prefers pose-derived `spot` and can still read old hybrid-only files.
- GUI dialog tests, if present: no stream selector.
- retain `tests/controller/test_recording_blob.py`, `test_tracking_blob_fallback.py`, and blob polygon tests unchanged except for pose-group naming compatibility.

## Answer

Concrete peer-product modules and command-line interfaces (CLIs):

- kpMS product selection: `maze/kpms/heading_idxs.py`, `project_paths.py`, `preprocess.py`, `fit_config.py`, `apply_run_config.py`, `fit.py`, `apply.py`, `apply_summary.py`, `frame_alignment.py`.
- Multi-stream orchestration: `maze/cli/kpms_cpu_ensemble_sweep.py` (`maze-kpms-cpu-ensemble-sweep`).
- Old-name pose-only sweep paths: `maze/cli/kpms_param_sweep.py`, `maze/cli/kpms_per_animal_param_sweep.py`.
- GUI peer selection: `maze/controller/acquisition/gui/kpms_fit_dialog.py`, `kpms_apply_dialog.py`.
- Downstream per-stream result paths: `maze/kpms/behavior_ethogram/paths.py`, `producer_option_d.py`, `maze/cli/compile_bout_features.py`.
- Hybrid-primary analysis: `maze/pipeline/defaults.py`, `maze/pipeline/process_trial.py`.
- Hybrid-primary exports: `maze/pipeline/exports/csv_trials.py`, `halfbins.py`, `trial_summary_dictionary.py`, and `maze/pipeline/metrics/to_exit_truncation.py`.
- Secondary hybrid consumers: `maze/pipeline/viz/block_dwell_average.py`, `unified_overlay.py`, `maze/controller/acquisition/gui/analysis_preview_model.py`, `maze/kpms/behavior_ethogram/anchor_legacy.py`, `token_grid_render.py`, `maze/cli/block_ethogram_exports.py`, and `maze/cli/export_ram_trial_manifest_csv.py`.
- Contract rename/compatibility seam: `maze/core/schema.py`, `maze/pipeline/tracking_io.py`, `maze/kpms/h5_pose.py`, `maze/pipeline/persist_pose.py`, `maze/pipeline/pose_status.py`.
- Blob fallback writers to retain: `maze/controller/acquisition/recording.py`, `maze/controller/acquisition/gui/camera_loop.py`, `maze/pipeline/offline_tracking.py`, `maze/pipeline/build_tracking_h5.py`, and `maze-legacy-db materialize-blob` in `maze/cli/legacy_db.py`.

The minimum safe implementation is not “delete blob and fused strings.” It is one compatibility-aware `tracking/pose` reader/writer seam, one H5-pose-to-analysis seam, one fixed pose kpMS path, removal of two GUI/CLI selectors, and one shared primary-ambulation resolver. Blob remains written as fallback; fused ceases to be a product; `spot_hybrid` remains read-only compatibility rather than the default scientific trajectory.
