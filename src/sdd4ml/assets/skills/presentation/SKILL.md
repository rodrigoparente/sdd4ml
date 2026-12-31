---
name: presentation
description: "Builds an editable .pptx slide deck with optional presenter or study notes from project files, research, or a topic. Use when asked for slides, a deck, or a talk. Not for written reports (use report)."
user-invocable: true
argument-hint: "[source or topic]"
---

# Presentation

Build `docs/presentations/<name>.pptx` via `scripts/deck.py` in `auto` (you draft the outline) or `guided` (the user leads it) mode.

## Process

1. **Gather sources.** Check which repo files (reports, specs, research briefs, `docs/figures/`, or notebooks via `notebooks/py/<NN-name>.py` + `uv run --no-sync python {{AGENT_DIR}}/tools/nb_summary.py notebooks/<NN-name>.ipynb`) or user-provided notes/topics to use. If multiple candidate sources exist and the selection is unclear, ask via your interactive multiple-choice prompt tool if available (or concise plain text; multi-select when combining) before proceeding; note key concepts, numbers, tables, caveats, figure paths, and useful code snippets.

2. **Setup (interactive, not a text list).** Ask only for what isn't already stated (use your interactive multiple-choice prompt tool if available, or concise plain text, putting a recommended option first only when a clear default exists; split across turns if needed, deferring theme/deck name to outline confirmation if needed):
   - **Mode:** `auto` (agent drafts outline) or `guided` (user leads slide selection) — never default silently.
   - **Goal & style:** `project update`, `technical deep-dive`, `executive decision`, `study / teaching`, or `paper walkthrough` (or custom audience/tone).
   - **Size:** `short (~5–8 slides / ~10 min)`, `standard (~10–15 slides / ~20 min)`, or `deep (~15–25 slides / ~30+ min)`.
   - **Notes:** `study notes` (default), `spoken script`, or `none`.
   - **Theme & deck name:** `paper` (default), `swiss`, or `forest` (optional accent); for `docs/presentations/<name>.pptx` (never auto-name; JSON goes in `docs/presentations/json/<name>.json`), offer 1–2 topic-derived slug options. Match the source/request language automatically unless stated otherwise.

3. **Outline & build gate.** Read `references/story.md` first.
   - `auto`: propose an arc suited to the goal following `references/story.md` (varied layouts, pacing beats, scannable visuals and points over prose walls) and share the full numbered outline (`Slide # · Title · Layout/evidence + figure path · Focus`). For `executive decision` and `project update` decks, run the **Horizontal Title Test** during outline confirmation — list slide titles alone in sequence so the user can verify they form a complete SCQA storyline before building. Wait for explicit confirmation before building (re-confirm after outline edits).
   - `guided` (**strict two-turn flow**):
     1. **Inventory only — do NOT suggest slides yet:** share a compact brief of available material (core topics/concepts, key numbers, figure paths, code snippets, caveats) and ask how the user wants to structure or select the slides. Stop and wait for their reply.
     2. **After the user replies:** if they give a high-level direction (e.g., focus areas or loose blocks), map it into a numbered outline (`Slide # · Title · Layout/evidence + figure path · Focus`) for a quick confirmation before building. If they already listed the slides in detail or asked to build right away, go straight to Step 4.

4. **Build.** Create `docs/presentations/json/` if needed and write `<name>.json` following `references/story.md`, `references/schema.md`, and `assets/example.json`, keeping slides visually scannable and putting the fluid *how/why* explanation into `notes`. Reference existing figures in place (e.g., `docs/figures/<NN-name>_<what>.png`); don't copy them. If a raw exploratory figure hides the main takeaway (cluttered series or unhighlighted focal finding), offer to polish those 1–2 headline charts rather than forcing reuse as-is. Run `uv run --no-sync python {{AGENT_DIR}}/skills/presentation/scripts/deck.py docs/presentations/json/<name>.json [out.pptx] --strict` (add `--check` to validate without building) and fix every `WARNING`. Before building `.pptx`, verify that `python-pptx` and `lxml` are installed in the project `.venv` (e.g., `uv run --no-sync python -c "import pptx, lxml"`); if missing, ask the user for confirmation before running `uv sync --group docs`.

5. **Visual self-check & iterate.** Render previews in an isolated temp directory:
   ```bash
   OUT=$(mktemp -d)
   soffice --headless --convert-to pdf --outdir "$OUT" docs/presentations/<name>.pptx
   pdftoppm -png -r 120 "$OUT/<name>.pdf" "$OUT/slide"
   ```
   Inspect every slide for cut-off text, overlaps, crowding, and chart/axis legibility at slide scale (if LibreOffice isn't installed, say so and review the JSON carefully). Remove `"$OUT"` (`rm -f "$OUT"/*.pdf "$OUT"/slide*.png && rmdir "$OUT"`) when done, share `docs/presentations/<name>.pptx`, and iterate on requested edits until approved.

## Handoff

Share the final `docs/presentations/<name>.pptx` path plus a **2-bullet Skeptical Reader Check** (top 2 tough audience questions, noting which slide answers them or where a gap remains) and stop. Mention optional PDF export—or run `soffice --headless --convert-to pdf --outdir docs/presentations docs/presentations/<name>.pptx` right away if the user already asked for PDF.
