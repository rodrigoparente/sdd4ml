---
name: review
description: "Read-only adversarial audit of a spec, code diff, notebook, report, or presentation against spec fidelity, correctness, and quality. Use for independent review. Not for editing files or fixing code."
user-invocable: true
argument-hint: "[spec, file, report, deck, or diff]"
context: fork
allowed-tools: Read, Grep, Glob, Bash
---

# Review

Perform an independent, read-only senior DS and MLE audit of a draft spec, code diff, notebook, or report in an isolated context. Catch correctness, methodological, and engineering flaws without modifying any file.

## Process

1. **Scope target & gather fresh evidence (strictly read-only).**
   - If running in an agent that does not auto-fork `context: fork`, delegate to a fresh read-only subagent if available; never create, edit, or delete files.
   - Use shell commands only for read-only inspection (`git diff`, `ruff check`, `pytest`, `{{AGENT_DIR}}/tools/ast_checks.py`, `{{AGENT_DIR}}/tools/check_notebook.py --check`, `{{AGENT_DIR}}/tools/nb_summary.py`, `{{AGENT_DIR}}/skills/presentation/scripts/deck.py <spec.json> --check`); never modify files, install packages, or run project entrypoints end to end.
   - Read `specs/context.md` (if present), active `specs/<NN-name>.md`, the target artifact, and applicable `ml-playbook` cards (`{{AGENT_DIR}}/playbook/README.md`).

2. **Audit across three universal axes.**
   - **Contract & Spec Fidelity:** Missing `H#`/`AC#`, steps, or checks; silent scope creep; unapproved dependencies; contradictions with the spec or `specs/context.md`.
   - **Correctness & Methodological Rigor:** Logic/math bugs, off-by-one/empty/null/type edge cases, broken callers or blast-radius regressions, data/join/split/leakage flaws, ruler or denominator errors, unrun pre-baked findings, unsupported or causal overclaims.
   - **Engineering Quality & Operability:** Unnecessary complexity/over-engineering, failure/fallback or idempotency bugs, train/serve parity or wall-clock hazards, hardcoded paths/secrets/security risks, weak or tautological tests, maintainability hazards.

3. **Run artifact-specific checks** (apply the section matching the target):
   - **Draft spec:** Check that every `H#`/`AC#` is falsifiable/verifiable, denominators/splits/interfaces/failure behavior are concrete, hidden assumptions and unowned validations are surfaced, and applicable `ml-playbook` blind spots are covered.
   - **Code diff / `src/` / `tests/`:** Run `git diff`, `uv run --no-sync ruff check`, `uv run --no-sync python {{AGENT_DIR}}/tools/ast_checks.py src` (if `src/` exists), and `uv run --no-sync pytest` (if `tests/` exists). Trace callers and blast radius (inspect existing `docs/code-graph/*.md` if present, or suggest running `/code-graph` separately if flow spans multiple modules). Probe boundary/empty/malformed inputs, state mutation, error swallowing, security/secret hygiene, and whether tests verify real behavior instead of mocking away logic.
   - **Notebook (`notebooks/py/<NN-name>.py`):** Run `uv run --no-sync python {{AGENT_DIR}}/tools/check_notebook.py --check notebooks/py/<NN-name>.py` (read-only; never edit or open raw `.ipynb` directly). If executed, inspect `nb_summary.py` and visually inspect every `docs/figures/<NN-name>_*.png`. Check join cardinality, temporal/target leakage, scope-before-transform ordering, redundant/tautological asserts or unit-test harnesses stuffed into notebooks, pre-baked findings on unrun cells, and out-of-order execution.
   - **Report (`docs/reports/<NN-name>.md`):** Cross-check every metric, count, denominator, CI, and figure claim against fresh `nb_summary.py`, `data/` logs, and visually inspected PNGs. Flag cherry-picking, missing caveats, retrospective holdouts framed as untouched, or causal overclaims.
   - **Presentation (`docs/presentations/json/<name>.json` / `.pptx`):** Run `uv run --no-sync python {{AGENT_DIR}}/skills/presentation/scripts/deck.py docs/presentations/json/<name>.json --check`, cross-check numbers and caveats against source reports/`nb_summary.py`, run the **Horizontal Title Test** across slide titles in sequence, check operational-count framing (when dollar costs are absent) and chart legibility, and list unanswered skeptical stakeholder questions.

## Handoff

Return findings ranked by calibrated severity:
- **`Blocker`:** wrong result, silent data corruption or leakage, broken contract/regression, security/secret flaw, or critical missing check.
- **`Warning`:** fragile edge case, weak/missing test on a risky path, real maintainability/operational hazard, or material caveat omission.
- **`Note`:** optional simplification or clarity improvement.

Skip style nitpicks Ruff already enforces. Cite exact `file:line`, explain *why* it fails, and give the concrete fix — or state `No blocking issues found` cleanly. Stop without modifying any file.
