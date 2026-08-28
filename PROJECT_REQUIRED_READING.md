# AlphaHive V3 required reading

Every agent must complete this reading before inspecting code, selecting work, writing an artifact, or changing the repository. Read the task-specific instruction only **after** the shared material.

1. [`CURRENT.md`](CURRENT.md) — live daily loop (108/109/143). Read this first; July ARC / PaperPlan / 01–08 are not the paper path.
2. [`AGENTS.md`](AGENTS.md) — this entrypoint.
3. [`PROJECT_CONSTITUTION.md`](PROJECT_CONSTITUTION.md) — system purpose and non-negotiable safety boundaries.
4. [`GRAVEYARD.md`](GRAVEYARD.md) — directions that must not be revived without new auditable evidence and an Owner decision.
5. [`EDGE_LEDGER.md`](EDGE_LEDGER.md) — edge lifecycle; do not copy state into other docs.
6. [`AGENT_ORCHESTRATION_PROTOCOL.md`](AGENT_ORCHESTRATION_PROTOCOL.md) — writers, reviewers, tiers, packaging, and approval boundaries.
7. [`PROJECT_OPERATING_PLAYBOOK.md`](PROJECT_OPERATING_PLAYBOOK.md) — persistent task-dispatch (July F21 语境；日链以 CURRENT 为准).
8. [`KARPATHY_GUIDELINES.md`](KARPATHY_GUIDELINES.md) — think first, minimum scope, surgical changes, and verifiable completion.
9. [`NEAT_FREAK_SKILL.md`](NEAT_FREAK_SKILL.md) — knowledge hygiene, documentation ownership, and rule-audit workflow.
10. [`KNOWN_LIMITATIONS.md`](KNOWN_LIMITATIONS.md) — current evidence gaps. `OWNER_DECISIONS_NEEDED.md` 大量停在 2026-07（CoinGlass→Binance PARK 已过时）。
11. [`OWNER_APPROVALS.md`](OWNER_APPROVALS.md) — only after the preceding boundaries, to identify narrowly granted exceptions.

For external/isolated agents, then read [`agent_tasks/README.md`](agent_tasks/README.md) and only the exact task file named in the dispatch message. Do not infer a task from a directory, plan, or another agent's output.

## Interpretation rules

- [`CURRENT.md`](CURRENT.md), the Constitution, Graveyard, and explicit Owner decisions override convenience or a task's implied direction.
- The current `AGENT_ORCHESTRATION_PROTOCOL.md` v1 is the Owner-confirmed governance equivalent of the Charter's named v2 protocol for this Autonomous Arc batch. This does not relax any T3 approval requirement.
- `KARPATHY_GUIDELINES.md` and `NEAT_FREAK_SKILL.md` add engineering and knowledge-hygiene discipline; they do not authorize changes outside the Constitution or the task tier.
- Only Codex writes `AlphaHive_V3/`. Other agents produce read-only findings or isolated Desktop artifacts unless an Owner explicitly changes that boundary.
