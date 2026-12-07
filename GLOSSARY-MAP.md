# Glossary Map

OpenEthoMaze has more than one language context. Skills and agents: read this map, then only the glossary/`CONTEXT.md` files relevant to the topic.

| Context | Path | About |
|---------|------|--------|
| **Bhvr fleet** | [deploy/GLOSSARY.md](deploy/GLOSSARY.md) | Kiosk, NVR, cams, operating modes, backhaul |
| **Analysis / stats** | [docs/vocab/](docs/vocab/) | Composition, strata, D vs I, formula tokens (`CONTEXT.md`, `STATS.md`, `FORMULAS.md`, `INTERPRET.md`, `PROTOCOL-STRATA.md`) |
| **Dwell averaging** | [CONTEXT.md](CONTEXT.md) | Pooling RUN-phase dwell heatmaps across animals and trial blocks in the legacy VAST database |
| **Behavior ethogram** | [maze/kpms/behavior_ethogram/CONTEXT.md](maze/kpms/behavior_ethogram/CONTEXT.md) | kpMS pose syllables → interpretable, task-portable behavior sequence (the ethogram) |

System-wide ADRs: [docs/adr/](docs/adr/). Context-scoped ADRs may also live under that context's tree (e.g. ethogram / archival pilots).

## Relationships

- **Dwell + ethogram → TrialManifest**: every context keys on the same `TrialManifest` / trial keys `(animal_id, session, trial)`; ethogram bout/behavior tables join to ambulation trial CSVs on those keys.
- **Ethogram → dwell**: shares the legacy VAST H5 (RUN-phase XY, `trial_state`) as a source of held-out kinematics for evaluation, but owns its own label artifacts.
- **Fleet ↔ analysis**: fleet terms are ops/hardware; analysis/stats nouns stay in `docs/vocab/` — do not conflate.
