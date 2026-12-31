# ML Playbook

Single canonical source of DS and MLE standards consulted inside active workflow stages (`brainstorm`, `spec`, `code`, `review`, `report`). It lives outside `skills/` so no agent invokes it standalone.

Consult whichever cards apply to the live task (typically 1–3; skip cards that don't fit). Use each card's `## Spec & Checks` as a risk-proportional blind-spot checklist — select the load-bearing invariants whose silent failure would invalidate the current stage, skip redundant checks already enforced by libraries or tests, and add task-specific domain checks as needed. Never run standalone, replace a workflow skill, add a handoff, or override `specs/<NN-name>.md` or execution boundaries. Each card follows the same three sections: `Key Questions` (`brainstorm`), `Standards & Traps` (`code`/`review`/`report`), and `Spec & Checks` (`spec`).

| Card | Load when working on… |
|---|---|
| **Analytical / DS Track** | |
| `references/01-problem-framing.md` | Decision served, ML vs. non-ML gate, unit/scope, proxy/exposure bias, error costs, ownership |
| `references/02-data-audit.md` | Discovery quarantine, grain/joins, point-in-time provenance, Simpson's paradox, nulls, tails |
| `references/03-data-preparation.md` | Structure splits, future-target perturbation, scope-before-transform, cold-start priors, scaling |
| `references/04-modeling.md` | Baseline ladder, info vs. complexity isolation, tuning skepticism, ablations, policy guardrails |
| `references/05-evaluation-triage.md` | Paired block CIs, slice/error decomposition, behavioral QA, calibration, backward triage |
| `references/06-experimentation.md` | Online A/B, randomization/interference, ITT denominators, power/MDE, SRM, rollout bar |
| **Engineering / MLE Track** | |
| `references/07-system-design.md` | Consumers, contracts, simplest architecture, thin entrypoints, config/secrets, failure policy |
| `references/08-reliability-delivery.md` | Re-run safety, idempotency, backfills, train/serve parity, versioned bundles, rollback, smoke checks |
| `references/09-observability-maintenance.md` | Layered health/freshness/drift checks, structural shift vs. decay, audit logs, retrain QA gates |

## Cross-Cutting Principles

- **Earn ML & earn complexity:** Test rules, heuristics, or existing mechanisms before ML or new infrastructure; isolate *information value* from *algorithm complexity* on matched feature sets.
- **Forensic skepticism & epistemic honesty:** Verify temporal provenance before trusting labels or historical fields, quarantine holdouts, pair every rate with raw counts and explicit denominators, and separate offline association from causal lift.
- **Proportional engineering & risk-based QA:** Keep engineering sized to the consumer and risk; pair every modeling or system decision with its top failure modes and executable checks (`assert`, `pytest`, or `user run`) in `specs/<NN-name>.md`.
- **Data-centric backward iteration:** When evaluation, diagnostics, or monitoring misses a gate, inspect error slices and isolate failures to route back to the responsible upstream card before tuning models or rewriting pipelines.
