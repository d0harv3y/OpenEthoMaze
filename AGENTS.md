# Agent guide — OpenEthoMaze

Concise map for Cursor agents working on this repo. Master plan: [docs/rescue_plan.md](docs/rescue_plan.md). Phase prompts: [docs/phase_c_agent_prompt.md](docs/phase_c_agent_prompt.md), [docs/phase_d_agent_prompt.md](docs/phase_d_agent_prompt.md). **Tracking v2 + multi-stream kpMS:** [docs/tracking_kpms_master_plan.md](docs/tracking_kpms_master_plan.md), [docs/phase_t_agent_prompt.md](docs/phase_t_agent_prompt.md), [docs/phase_wsl_agent_prompt.md](docs/phase_wsl_agent_prompt.md). **Analysis vocab / stats cheat-sheet:** [docs/vocab/](docs/vocab/) (`CONTEXT.md`, `STATS.md`, `FORMULAS.md`, `INTERPRET.md`, `PROTOCOL-STRATA.md`). **NOR IMPRESS claim map:** [docs/vocab/NOR-IMPRESS-OVERVIEW.md](docs/vocab/NOR-IMPRESS-OVERVIEW.md); Obsidian vault [docs/vaults/openethomaze/](docs/vaults/openethomaze/) (NOR hub: `assays/nor-impress/NOR IMPRESS Index.md`; Bases: `Claims.base` / `Verdicts.base`).

## Install (uv)

From repo root. Do not `pip install` ad hoc — declare extras in `pyproject.toml` and `uv sync`.

| Goal | Command |
|------|---------|
| Lean core (HDF5, pipeline, CLI) | `uv sync` |
| Lab workstation (GUI + SLEAP + kpMS) | `uv sync --extra gui --extra sleap --extra kpms` |
| YOLO detector only (no llama.cpp) | `uv sync --extra yolo` |
| Local ORM HTTP service | `uv sync --extra local-service` |
| Development / CI | `uv sync --extra dev` |
| Everything | `uv sync --extra lab` (meta: gui, sleap, local-service, kpms, dev) |

After dependency changes: `uv lock` then `uv sync`.

**OpenCV / `cv2` gotcha:** core Windows uses `opencv-python`; `--extra kpms` pulls `vidio` → `opencv-python-headless`. Both unpack into the same `cv2/` folder (same lock version). Coexistence under `--extra lab` is OK; shrinking the env (uninstalling headless) can delete `cv2/` while leaving `opencv-python` metadata → `ModuleNotFoundError: cv2`. Prefer a stable lab sync; repair with `uv sync --extra gui --reinstall-package opencv-python` (not unconstrained `uv pip install`). Details: [readme.md](readme.md) § OpenCV / `cv2`.

## Paths (portable defaults)

- **Library defaults:** [maze/pipeline/paths.py](maze/pipeline/paths.py) — repo-relative; no lab drive letters in `maze/` code.
- **Per machine:** copy [maze/pipeline/paths_local.example.py](maze/pipeline/paths_local.example.py) → `maze/pipeline/paths_local.py` (gitignored). Set `DATA_DIR` / `DATA_DIRS`, optional `OUTPUT_H5`, optional `DISCOVERY_PROFILE`.
- **Env (local service):** `MAZE_LLM_GGUF`, `MAZE_YOLO_WEIGHTS`, `MAZE_YOLO_WEIGHTS_DIR` — see [readme.md](readme.md).
- **Do not** add `E:\`, IMPRESS, or other lab-specific paths as defaults in `maze/` (Phase D2).

## Acquisition GUI

Entry: `uv run maze-daq` (needs `--extra gui`). Composition root: [maze/controller/acquisition/gui/main_window.py](maze/controller/acquisition/gui/main_window.py) (~2600 lines; Phase D4 splits into `gui/*_*.py` helpers).

| Area | Module |
|------|--------|
| Menus / actions wiring | [menus.py](maze/controller/acquisition/gui/menus.py) |
| Legacy virtual exit seed (H5 heuristics) | [legacy_exit_seed.py](maze/controller/acquisition/gui/legacy_exit_seed.py) |
| Camera preview event filter | [preview_events.py](maze/controller/acquisition/gui/preview_events.py) |
| Profile / pipeline menu handlers | [profile_menu_actions.py](maze/controller/acquisition/gui/profile_menu_actions.py), [pipeline_menu_actions.py](maze/controller/acquisition/gui/pipeline_menu_actions.py) |
| Status + config↔UI sync | [status_and_config_sync.py](maze/controller/acquisition/gui/status_and_config_sync.py) |
| Main window layout | [window_layout.py](maze/controller/acquisition/gui/window_layout.py) |
| Camera preview loop | [camera_loop.py](maze/controller/acquisition/gui/camera_loop.py) |
| Trial run / session | [trial_run_actions.py](maze/controller/acquisition/gui/trial_run_actions.py) |
| Pipeline dialogs (discovery, virtual acq, analyze) | [pipeline_dialogs.py](maze/controller/acquisition/gui/pipeline_dialogs.py) |
| kpMS fit / apply | [kpms_fit_dialog.py](maze/controller/acquisition/gui/kpms_fit_dialog.py), [kpms_apply_dialog.py](maze/controller/acquisition/gui/kpms_apply_dialog.py) |
| QC summary, overlay render | [qc_summary_dialog.py](maze/controller/acquisition/gui/qc_summary_dialog.py), [overlay_dialog.py](maze/controller/acquisition/gui/overlay_dialog.py) |
| File / H5 / h5web | [file_actions.py](maze/controller/acquisition/gui/file_actions.py) |

**Local service:** File → Start local ORM service… spawns `maze-local-service` subprocess (`--extra local-service`). LLM/YOLO stay out of the Qt process.

**Out of scope in GUI:** DeepLabCut backend, SLEAP trace-quality tab, in-process LLM/YOLO (see rescue_plan).

## Pipeline menu ↔ behavior

| Menu | `prefilter_mode` / notes |
|------|--------------------------|
| **Analyze…** | `controller` (GUI default) — [trial_filters.py](maze/pipeline/trial_filters.py) `GUI_DEFAULT_PREFILTER_MODE` |
| **Virtual acquisition…** | SLEAP-NN batch; skip-existing when pose sidecar already present |
| **Discovery…** | Scans output folder; `condition_labels.csv` editor (not HTTP discover) |
| Legacy batch CLI | `uv run maze-legacy-db run` uses `prefilter_mode=legacy` |

Modes: `controller` (no legacy frame-diff / mistrial gates), `legacy` (strict), `auto` (infer from manifest). Details: [readme.md](readme.md) § Analyze prefilter modes.

## Testing & lint

```bash
uv sync --extra dev
uv run ruff check maze tests
uv run black --check .
uv run pytest tests/ -q
```

- `pythonpath = ["tests", "."]` in `pyproject.toml`.
- Controller HTTP fixtures: `pytest_plugins = ["controller.local_service.fixtures"]` in tests that need them — **not** `tests.*` (site-packages may shadow `tests/`).
- Focused run: `uv run pytest tests/test_foo.py -q`
- Optional integration markers: `llm_integration`, `yolo_integration` (need local-service extra + env).

Run `uv run pytest tests/ -q` **before and after** each Phase D4 `main_window` extraction; no scientific behavior changes when moving GUI code.

## CLI & scripts

- Implement batch tools in [maze/cli/](maze/cli/); expose via `[project.scripts]` in `pyproject.toml`.
- [scripts/README.md](scripts/README.md) — console commands and maintained / promoted / archive classification.
- Prefer `uv run maze-<name>` over `uv run python scripts/<name>.py` (shims delegate to `maze.cli`).

## Pilot / archival roots (not `maze/`)

| Path | Role |
|------|------|
| [`of_rear_classifier/`](of_rear_classifier/) | OF rearing MLP pilot (Sturman/SA); thin imports of `maze.pipeline.open_field.dlc_h5` / floor-quad only. Seed for future extractable OF frailty — do **not** put rearing MLP into `maze/`. Dict: [INFO_of_rear_classifier.md](docs/data_dictionaries/INFO_of_rear_classifier.md). |
| [`ehram_sa_tvm_repose/`](ehram_sa_tvm_repose/) | EHRAM SA-TVM re-pose pilot (runbook + smoke scripts); DLC-from-source pose factory like OF frailty. Do **not** put manuscript notes here that belong in untracked `docs/deliverables/`. Wayfinder: `.scratch/ehram-sa-tvm-repose/`. |
| [`moseq-mountain/`](moseq-mountain/) | Former `scratch/` — archival MoSeq/NOR/kpMS pilots; mine later, do not grow silent campaigns. |

## What not to edit

| Path | Reason |
|------|--------|
| `scripts/archive/**` | Frozen legacy; ruff/black excluded — no new features |
| `moseq-mountain/**` | Archival pilots; prefer vault / promote deliberately |
| `maze/pipeline/paths_local.py` | Gitignored per-machine; use example + env/CLI |
| Phase E ethogram GUI | [docs/ethogram_scope.md](docs/ethogram_scope.md) — parallel track |
| Tracking v2 + H5 pose/blob | [docs/h5_tracking_contract.md](docs/h5_tracking_contract.md) — agent slices T0–T5 in [docs/phase_t_agent_prompt.md](docs/phase_t_agent_prompt.md) |
| WSL2 GPU kpMS fit | [docs/wsl_kpms_setup.md](docs/wsl_kpms_setup.md) — Windows DAQ + WSL fit; see [docs/phase_wsl_agent_prompt.md](docs/phase_wsl_agent_prompt.md) |

## Phase status (short)

- **A–C:** Shipped (tests, paths, CI, `maze-local-service`, pipeline menus, kpMS/QC/overlay).
- **D (in progress):** D1–D5 ✓ (scripts/CLI hygiene, `main_window` split) → optional shim retirement; Phase D complete prompt when regressions clear.
- **D follow-up (UX):** Settings dialog Apply/dirty-state — see `my_todo.txt` § Settings Apply.
- **E:** Ethogram materialize/fit — library path can start without GUI.

Commit only when the user asks.

## Agent skills

### Issue tracker

Local markdown under `.scratch/<feature>/` (maps, specs, tickets). See `docs/agents/issue-tracker.md`.

### Triage labels

Default five-role vocabulary (`needs-triage` … `wontfix`). See `docs/agents/triage-labels.md`.

### Domain docs

Multi-context: root `GLOSSARY-MAP.md` → per-context glossaries/`CONTEXT.md` + `docs/adr/`. See `docs/agents/domain.md`.
