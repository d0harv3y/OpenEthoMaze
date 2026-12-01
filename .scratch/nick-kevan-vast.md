```mermaid
---
config:
  layout: dagre
---
stateDiagram-v2
  [*] --> ITI: start trial / re-center
  ITI --> Run: animal out of center,<br/>iti flag drops
  Run --> ITI: Hab/initiate only:<br/>animal returns to center
  Run --> Success: VAST/LAST:<br/>enter exit zone
  Run --> Timeout: max duration
  Success --> [*]
  Timeout --> [*]

  note right of ITI
    Logged as iti=1
    M≈0 in most trials
    Observed length:
    Kevan VAST ~10 s
    Nick VAST ~5–10 s med~6.5
    Nick LAST ~5 s
    Hab/initiate ~10 s
  end note

  note right of Run
    Hab/initiate: M=25(Nick)|40(Kevan)
    VAST: M(25-80) scales with position
    LAST: M flat ~25; Light varies
  end note
```