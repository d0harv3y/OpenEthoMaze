```mermaid
---
config:
  layout: dagre
  flowchart:
    nodeSpacing: 28
    rankSpacing: 40
    curve: basis
    htmlLabels: true
---
flowchart TD
  Start(( )) -->|start trial / re-center| ITI([ITI])

  ITI -->|animal out of center,<br/>iti flag drops| Run([Run])

  %% return path forced onto its own edge via a side hop
  Run -->|Hab/initiate only:<br/>animal returns to center| Ret([ ])
  Ret --> ITI

  Run -->|VAST/LAST:<br/>enter exit zone| Success([Success])
  Run -->|max duration| Timeout([Timeout])
  Success --> End(( ))
  Timeout --> End

  ITI -.-> ITInote["Logged as iti=1<br/>M≈0 in most trials<br/>Observed length:<br/>Kevan VAST ~10 s<br/>Nick VAST ~5–10 s med~6.5<br/>Nick LAST ~5 s<br/>Hab/initiate ~10 s"]
  Run -.-> Runnote["Hab/initiate: M=25(Nick)|40(Kevan)<br/>VAST: M(25-80) scales with position<br/>LAST: M flat ~25; Light varies"]

  classDef note fill:#3a3a3a,stroke:#888,color:#ddd,text-align:left
  classDef ghost fill:transparent,stroke:transparent,color:transparent,height:1px,width:1px
  class ITInote,Runnote note
  class Ret ghost
```
