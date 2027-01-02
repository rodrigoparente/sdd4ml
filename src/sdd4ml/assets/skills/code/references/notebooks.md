# Notebook Conventions

Load this reference whenever a spec touches `notebooks/py/<NN-name>.py`.

- **Start from `assets/skeleton.py`.** Edit only `notebooks/py/<NN-name>.py` — never read or edit `notebooks/**/*.ipynb` directly (Jupytext syncs them via `check_notebook.py`).
- **Thin, narrative notebooks:**
  - Keep one logical step per cell (~10–35 lines). Move non-trivial/reusable transforms, scorers, and all logic/perturbation/behavioral tests into `src/` + `tests/` (`pytest`) instead of building helper libraries or test suites inside notebook cells.
  - Don't wrap simple 3–10 line pandas or plotting snippets in single-use helper functions.
  - Pin config, `SEED`, and `ROOT`-anchored paths (`DATA`, `MODELS`, `FIGURES`) at the top.
  - Add `# # %pip install -q ...` in cell 1 *only* if the notebook will be shared standalone outside this `uv` repo (double-hash so Jupytext keeps it commented inside `.ipynb`).
- **Forward-looking, question-driven markdown:**
  - Heading format: `## N. <Question from spec>`.
  - Open each section with the question, a 1-line intuition or mini-case when introducing a formula, the exact denominator and split scope, and what signal or failure mode to inspect.
  - Keep **strictly zero pre-baked findings** before execution. After a clean verified run (during `review`), run a **markdown-only annotation pass** to fill a top TL;DR and 1–2 sentence verified findings with raw counts/denominators under each section so Jupytext preserves outputs and conclusions survive `nbstripout` in Git.
  - Add short markdown transitions between long stretches of code so the notebook scans cleanly top to bottom.
- **Clean outputs & legible, reusable figures:**
  - Prefer `display(df.round(...))` and plots over cramped `print(...)` dumps; skip noisy `print("=" * 60)` or `"✓ Check passed"` banners.
  - Save every figure to `FIGURES / f"{NAME}_<what>.png"` **before** `plt.show()` (`dpi=150, bbox_inches="tight"`).
  - Include denominators or sample size (`n=...`) in titles, labeled units, legends, reference lines, log scales for heavy tails, and matched axes across side-by-side panels.
  - Use legible font sizes (≥11pt labels/ticks so plots stay crisp in slides and reports), mute non-focus series in neutral gray, and highlight the focal series with one accent color.
- **Real-data tripwires only:**
  - Keep only 3–5 concise inline `assert`s strictly on external/real-data assumptions that would fail silently (e.g., primary-key uniqueness before aggregation, `max(dev.ts) < min(val.ts)`, non-empty filtered cohort, finite predictions).
  - Never re-assert what `merge(..., validate=...)` or the line immediately above already guarantees, and never put unit-test harnesses inside notebook cells.
  - Run `uv run --no-sync python {{AGENT_DIR}}/tools/check_notebook.py notebooks/py/<NN-name>.py` — fix all errors and review every `WARNING:` line.
