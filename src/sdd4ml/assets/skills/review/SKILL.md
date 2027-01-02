---
name: review
description: "Inspects executed run outputs and figures against the spec, triages errors and slices, and annotates clean notebooks. Use after a user run. Not for fixing code (use code) or memos (use report)."
user-invocable: true
argument-hint: "[NN-name]"
---

# Review

Inspect fresh outputs from a user-executed run against `specs/<NN-name>.md`, diagnose errors and slices before iterating, and annotate clean notebooks with verified findings so conclusions survive `nbstripout` in Git.

## Process

1. **Gather fresh execution evidence.**
   - Read `specs/context.md` (if present) and active `specs/<NN-name>.md`.
   - **Notebooks:** run `uv run --no-sync python {{AGENT_DIR}}/tools/nb_summary.py notebooks/<NN-name>.ipynb` and visually inspect every saved `docs/figures/<NN-name>_*.png`. If unrun or unsaved (`Ctrl+S`), stop and ask the user to run/save it first. Flag any out-of-order execution warnings.
   - **`src/` modules, scripts, or apps:** run `uv run --no-sync pytest` (if `tests/` exists) and inspect user-shared outputs, `data/` logs, and `models/` artifacts.
   - Consult `{{AGENT_DIR}}/playbook/references/05-evaluation-triage.md` plus any other applicable cards from `{{AGENT_DIR}}/playbook/README.md`. On errors or failed checks, also load `{{AGENT_DIR}}/skills/brainstorm/references/challenge.md` (*"When something is broken"*).

2. **Evaluate against the spec & diagnose.**
   - Score observed results against every `H#`/`AC#`, baseline/prior run, and `## Checks` item — referencing prior runs, experiment-tracking logs, or earlier spec results when available.
   - Diagnose errors and slices before tuning: worst slices, paired win/loss/tie flips when comparing models/policies, and 5–10 reproducible concrete failure examples bucketed by root cause.
   - Verify split/holdout quarantine (label any touched holdout as *retrospective*), raw counts + explicit denominators + cluster-aware CIs (noting when CIs cross zero), and behavioral sanity checks.

3. **Annotate clean notebooks (markdown-only).**
   - Run this step **only** when the spec has an executed notebook **and** the run is clean (no execution errors, no out-of-order execution issues, checks pass, and triage is not routing straight back to fix or iterate).
   - Confirm first if the user may have edited `notebooks/<NN-name>.ipynb` live in JupyterLab (editing the `.py` file triggers `jupytext --sync` from `.py → .ipynb`, which would overwrite live code edits).
   - Edit **markdown cells only** in `notebooks/py/<NN-name>.py` — never modify or reformat code cells, so Jupytext preserves `.ipynb` outputs — filling the top `**Outcome:**`/TL;DR and 1–2 sentence verified findings with raw counts and explicit denominators under each section so conclusions survive `nbstripout` in Git.
   - Skip annotation when errors or failed checks require iterating in `code`, `spec`, or `brainstorm`.

## Standards

- **Fresh evidence & honest claims:** Cite only outputs, logs, and figures inspected this turn. Pair every rate or lift with raw counts and explicit denominators (e.g., `42/100 cases (42.0%)`), separate offline association from causal/online lift, note exploratory CIs crossing zero, and label revisited holdouts as *retrospective*.
- **Stay in stage:** Never fix `src/`, `tests/`, or notebook code cells (route fixes to `code`). Never flip `Status: done` in `specs/<NN-name>.md` or edit `specs/context.md` — closeout waits for explicit user confirmation.
- **No churn on broken runs:** Do not bake findings into notebook markdown when triage sends the work back to `code`, `spec`, or `brainstorm`.

## Handoff

Reply with four parts, then stop:
1. **Scorecard vs. baseline / spec:** headline metrics with raw counts, denominators, CIs, and status per `H#`/`AC#` and `## Checks` item.
2. **Error & slice diagnosis:** worst slices, paired flips (if comparing models/policies), and 5–10 concrete failure examples bucketed by root cause (or explicit clean pass).
3. **Notebook annotation status:** markdown cells updated (with path), skipped because errors/iteration remain, or not applicable (`src/`-only spec).
4. **Recommended next move:** `code` fix/iterate, `spec` revision, `brainstorm` pivot, `report`, or confirm closeout per `{{INSTRUCTIONS_FILE}}`.
