# Domain Docs

How the engineering skills should consume this repo's domain documentation when exploring the codebase.

## Before exploring, read these

- **`GLOSSARY-MAP.md`** at the repo root: it points at one glossary / `CONTEXT.md` per bounded context. Read each one relevant to the topic.
- **`docs/adr/`**: read ADRs that touch the area you're about to work in. Also check context-scoped `docs/adr/` trees when the map or topic points there.

If any of these files don't exist, **proceed silently**. Don't flag their absence; don't suggest creating them upfront. The `/domain-modeling` skill (reached via `/grill-with-docs` and `/improve-codebase-architecture`) creates them lazily when terms or decisions actually get resolved.

## File structure

Multi-context repo (this repo — presence of `GLOSSARY-MAP.md` at the root):

```
/
├── GLOSSARY-MAP.md
├── CONTEXT.md                         ← dwell averaging
├── docs/adr/                          ← system-wide decisions
├── docs/vocab/                        ← analysis / stats (CONTEXT.md, STATS.md, …)
├── deploy/GLOSSARY.md                 ← Bhvr fleet
└── maze/kpms/behavior_ethogram/
    └── CONTEXT.md                     ← ethogram
```

## Use the glossary's vocabulary

When your output names a domain concept (in an issue title, a refactor proposal, a hypothesis, a test name), use the term as defined in the **relevant context's** glossary/`CONTEXT.md`. Don't drift to synonyms that glossary explicitly avoids. Don't borrow fleet ops words for analysis claims (or vice versa) without checking the map.

If the concept you need isn't in the glossary yet, that's a signal: either you're inventing language the project doesn't use (reconsider) or there's a real gap (note it for `/domain-modeling`).

## Flag ADR conflicts

If your output contradicts an existing ADR, surface it explicitly rather than silently overriding:

> _Contradicts ADR-0007 (…), but worth reopening because…_
