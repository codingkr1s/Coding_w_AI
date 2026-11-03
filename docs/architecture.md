# Wingman architecture

## Agents and artefact flow

```mermaid
flowchart TB
    subgraph P1[P1 Requirements]
        D[/Developer's idea/] --> A1[Analyst: clarify]
        A1 -->|questions| Dev1([Developer answers])
        Dev1 --> A1
        A1 --> A2[Analyst: draft]
        A2 --> R[(requirements.json)]
    end
    subgraph P23[P2/P3 Design and refinement]
        R -->|approved| Ar[Architect: design]
        Ar --> M[(design/model.json)]
        M --> Rules[Design rules<br/>deterministic]
        M --> Rev[Reviewer: LLM review]
        Rules & Rev --> F[(review.json)]
        F -->|errors| Ar
        M --> PU[PlantUML renderer] --> V[[use case · class · sequence ·<br/>component · deployment views]]
    end
    R & M --> T[Trace graph]
    Dev2([Developer chat]) --> C[Coordinator] -->|question / change / approve| A2 & Ar
```

| Agent | Owns | LLM calls | Model (default) |
|---|---|---|---|
| Coordinator | message routing | `coordinator.route` | chain default, effort *low* |
| Requirements Analyst | clarifications, requirements | `clarify`, `draft`, `revise`, `answer` | chain default, effort *medium* |
| Software Architect | design model | `design`, `revise`, `explain` | chain default, effort *high* |
| Design Reviewer | review report | `review` (after deterministic rules) | chain default, effort *medium* |

The phase state machine:

```mermaid
stateDiagram-v2
    [*] --> locked
    locked --> active: upstream approved
    active --> review: artefact produced
    review --> approved: developer approves
    review --> review: developer edits / requests change
    approved --> stale: upstream artefact changed
    stale --> review: change propagated
    approved --> review: artefact changed after approval
```

How a requirement change reaches the design (P7, first step):

```mermaid
sequenceDiagram
    actor Dev as Developer
    participant O as Orchestrator
    participant S as Artefact store
    participant Ar as Architect
    participant Rv as Reviewer
    Dev->>O: edit REQ-4 (requirements already approved)
    O->>S: save requirements v3 (author: developer)
    O-->>Dev: design marked stale
    Dev->>O: approve requirements
    O->>S: diff v3 against the version the design was built from
    O->>Ar: revise design for the diff
    Ar-->>O: design v4 + change summary
    O->>S: save design, re-render all diagrams
    O->>Rv: review
    Rv-->>O: findings (errors go back to the Architect once)
    O-->>Dev: changes + review in the chat; design ready for review
```

## Key design decisions

1. **One design model, many views.** The Architect never writes diagram syntax. It produces a structured model, and
   deterministic code renders the PlantUML views. Diagrams cannot contradict each other, their syntax is always valid,
   and every element carries a stable id for tracing. Trade-off: the model limits what can be drawn (no free-form
   activity diagrams yet).
2. **Blackboard instead of agent-to-agent chat.** Agents exchange artefacts, not messages. Every hand-off is
   inspectable (it is a file version with author and reason), and the developer can step in at any gate.
3. **Rules before LLM review.** Coverage, dangling references and sequence-vs-class consistency are checked in code;
   the LLM reviewer is told what the rules found and looks only for problems that need judgement.
4. **Validate and repair structured output.** Schema-constrained output where the provider supports it, Pydantic
   validation always, one repair round with the validation errors, then the next model in the chain.
5. **Human in the loop by default.** Automatic fixing only happens for reviewer errors on agent-made designs. When a
   developer-requested change breaks coverage, Wingman reports it instead of undoing the developer's change.
6. **Stable ids and provenance.** Requirement ids are never reused (checked against the full history); each
   requirement records which clarifying answer or edit it came from.

## Known limitations (to revisit in the report)

- Propagation is one-directional so far (requirements → design). Design changes that imply new requirements are
  flagged by the reviewer (dangling REQ id or uncovered behaviour) but not turned into requirements automatically.
- The Coordinator's routing is an LLM decision and can misroute ambiguous messages; the restated instruction is
  shown in the activity log so misroutes are visible.
- Semantic consistency (e.g. a sequence whose logic contradicts an acceptance criterion) depends on the LLM reviewer
  and is not guaranteed.
- Mock mode returns canned answers for a to-do app regardless of the input; it exists for UI work and tests.
