---
name: report
description: "Turns verified run outputs and inspected figures into a decision-first memo in docs/reports/<NN-name>.md and closes out the spec on confirmation. Use for decision memos. Not for unrun code or drafting specs."
user-invocable: true
argument-hint: "[NN-name]"
---

# Report

Write a focused, decision-first memo from verified outputs in `docs/reports/<NN-name>.md` as an optional add-on before closeout whenever a run drives a decision, rollout gate, or stakeholder readout (skip for bug fixes, refactors, or intermediate EDA). Never report unrun code, uninspected figures, or numbers from memory.

## Process

1. **Inspect observed outputs, figures & audience.** Read `specs/<NN-name>.md`, check `models/` / `data/` artifacts, and gather fresh evidence:
   - **Notebooks:** run `uv run --no-sync python {{AGENT_DIR}}/tools/nb_summary.py notebooks/<NN-name>.ipynb`. If unrun or unsaved (`Ctrl+S`), stop and ask the user to run/save it first.
   - **`src/` modules, scripts, or apps:** run `uv run --no-sync pytest` (if `tests/` exists) and inspect user-shared outputs and `data/` logs.
   - **Visual figure inspection (mandatory):** visually inspect every saved `docs/figures/<NN-name>_*.png` referenced or produced by the run before interpreting it.
   - **Audience mode:** infer `technical` (DS/MLE peer review) vs. `stakeholder` (executive/product decision memo) from the spec's `Objective`/consumer; confirm briefly alongside the human-first question only if genuinely ambiguous.
   - Consult `{{AGENT_DIR}}/playbook/README.md` for whichever cards apply (e.g., `05` for evaluation/triage, `01`/`06` for framing or experiments, `07`–`09` for rollout/delivery).
   - **Human-first check:** if the user went straight to `/report` without sharing observations yet (skip if they already discussed findings in this thread, e.g., during triage, or asked to draft right away), ask one brief question (*"What stood out, surprised you, or felt off when you ran it?"*) and stop before drafting.

2. **Draft `docs/reports/<NN-name>.md`** from `assets/report-template.md` (~1–2 pages, no padding; adapt or omit sections to fit the work):
   - **Lead with the decision (`## TL;DR`):** clear verdict (`Deploy`, `Shadow / Parallel`, `Iterate`, `Do Not Deploy`, or `Shipped`), status quo / counterfactual, main caveat, and who signs off on what.
   - **Match structure to audience:**
     - `technical`: `TL;DR` → `Setup, Quarantine & Evaluation Ruler` → `Results & Decomposition` → `Behavioral Checks, Caveats & Epistemic Limits` → `Open Validations` → `Reproduce`.
     - `stakeholder`: Pyramid/memo flow — `TL;DR` → `Context & Why Now` → `Key Findings & Business Impact` (translating metrics and FP/FN errors into decision consequences) → `Risks, Limitations & Trade-offs` → `Next Steps & Open Decisions` → compact `Appendix: Methodology, Split Hygiene & Reproducibility`.
   - **Narrative & chart discipline:** open each section with a 1–2 sentence takeaway, use short connected paragraphs for reasoning instead of naked bullet dumps, and apply a **"So what?" gate** — embed only figures that directly justify or qualify the verdict (never every exploratory plot).
   - **Rigor invariants (both modes):** label any touched holdout as *retrospective verification*; pair every rate/lift with raw counts, exact denominators, and cluster-aware CIs (noting when CIs cross zero); when dollar/business costs are unavailable, express metric trade-offs in **concrete operational counts per 100 or 1,000 cases** alongside raw ML metrics; include slice/error decomposition (and paired decision flips when comparing policies), reproducible non-cherry-picked examples, equal-weight caveats, and **Open Validations** by owner.

3. **Verify every claim.** Tie every number, lift, and figure takeaway to evidence inspected this turn (`nb_summary.py`, `data/` log, `pytest`, or inspected PNG) and strip anything unsupported. Confirm page 1 / `## TL;DR` passes a **30-second decision clarity check** (decision, counterfactual, concrete count impact, and top caveat). (For high-stakes launch or stakeholder reports, note that `/review` is available on demand.)

4. **Optional `.docx` export** (only if requested): check if `pypandoc-binary` is installed in the project `.venv` (e.g., `uv run --no-sync python -c "import pypandoc"`); if missing, ask the user for confirmation before running `uv sync --group docs`. Then run `uv run --no-sync python {{AGENT_DIR}}/skills/report/scripts/to_docx.py docs/reports/<NN-name>.md`. The script validates embedded figure paths across the report directory and project root and applies clean heading styling automatically (pass `--reference-doc PATH` or place `docs/reports/reference.docx` to override). Markdown remains the source of truth.

## Handoff

Share the TL;DR verdict, key observations, report path, and a **2-bullet Skeptical Reader Check** (top 2 tough questions a skeptical stakeholder or peer would ask, noting whether the draft answers them or leaves a gap). Note that `.docx` export is available on request. Ask whether to iterate or close out; close out per `{{INSTRUCTIONS_FILE}}` only once the user confirms the spec is finished, then stop.
