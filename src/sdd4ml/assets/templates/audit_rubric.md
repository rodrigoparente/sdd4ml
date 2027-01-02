# SDD4ML Project Audit Rubric

## Judge Instructions

You are auditing a real Data Science / ML project using **only** the evidence inside this dossier.

- Do **not** invent metrics, files, commits, or behaviors that do not appear below. Cite exact filenames, line numbers, specs, slide numbers, or commit hashes.
- Separate **project-specific feedback** (fixing this DS repo) from **framework feedback** (improving `sdd4ml` skills, `ml-playbook`, hooks, or templates).
- Raw `.png` chart pixels are **not** embedded in this Markdown file. Do not critique visual aesthetics of saved figures unless you are in the project workspace and inspect the images directly.
- Mark an axis **`N/A`** (rather than penalizing it) when no corresponding artifact exists yet (e.g., an EDA-only project with no report or deck).
- Prefer minimal, low-friction prompt or skill refinements over extra ceremony, new mandatory skills, or brittle hooks unless a rule failed repeatedly across runs.

---

## 4-Axis Rubric (Score 1–5 or `N/A`)

### 1. Experimental Rigor
- **Falsifiable framing:** Hypotheses (`H#`) or acceptance criteria (`AC#`) are concrete, testable, and risk-ordered.
- **Leakage & split hygiene:** Discovery, validation, and untouched holdout boundaries are explicit; retrospective holdouts are labeled honestly.
- **Baseline ladder:** Naive/heuristic or simple baselines are tested before adding model complexity or tuning.
- **Evidence & uncertainty:** Rates and lifts include raw counts, exact denominators, and uncertainty/CIs (noting CIs crossing zero).
- **Error analysis:** Slices, worst cohorts, paired win/loss flips, or concrete failure examples are inspected before iterating.

### 2. Notebook Readability
- **Linear narrative:** Notebooks read cleanly top to bottom without out-of-order execution or dead-end clutter.
- **Cell discipline:** One logical step per cell; non-trivial reusable logic lives in `src/` with tests in `tests/`.
- **Clean outputs & figures:** Tables and plots replace noisy `print()` dumps; saved `docs/figures/` exist with clear naming (vs. inline-only images).
- **Durable takeaways:** Post-run verified findings and a short TL;DR are recorded in Markdown so conclusions survive `nbstripout` in Git.

### 3. Report & Presentation Quality
- **30-second BLUF / SCQA:** The opening states the decision, counterfactual/status quo, headline evidence, main caveat, and who signs off.
- **Horizontal Title Test (decks):** Reading *only* the slide titles in sequence forms a complete, logical argument without gaps or vague topic labels.
- **Operational framing:** Metrics are translated into concrete operational counts (e.g., per 100 or 1,000 cases) or business consequences when costs are unavailable.
- **Honest caveats & ownership:** Limitations, retrospective caveats, and open validations carry equal weight to wins and name clear owners.

### 4. Workflow Fit & Friction
- **Right-sized specs:** Specs carry real decisions without bloated boilerplate or abandoned stale drafts.
- **Smooth cadence:** Work flows cleanly through `spec → code → run → review → closeout` without chronic spec-bypass commits or excessive churn.
- **Rule compliance:** Applicable `ml-playbook` and skill rules actually show up in artifacts (flag rules that existed on paper yet were silently skipped).

---

## Required Output Format

1. **`## Scorecard`** — Markdown table: `| Axis | Score | One-line verdict |`
2. **`## Evidence & Project Findings`** — Concrete observations citing exact specs, notebooks, code lines, reports, slides, or commits.
3. **`## Framework Diagnosis`** — Bullet lists for **`Helped`**, **`Missed`** (rules on paper that were skipped), and **`Added Friction`** (ceremony, bypasses, or rework).
4. **`## Top 3 Next Actions`** — Split cleanly into:
   - **For this DS project**
   - **For `sdd4ml`** (trace each suggestion to the specific skill, playbook card, template, or hook)
