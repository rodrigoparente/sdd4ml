# sdd4ml

A standalone Python CLI scaffolder that installs a spec-driven Data Science & ML Engineering workflow into any repository — **one harness per repo, zero global skills/hooks, and zero runtime link back to `sdd4ml` after `init`**.

$$
[\textbf{Brainstorm}] \longrightarrow \textbf{Spec} \longrightarrow \textbf{Code} \longleftrightarrow \textbf{Run} \longrightarrow \textbf{Closeout}
$$

*(On-demand audit: `review`; add-on skills: `report`, `research`, `presentation`, `code-graph`; companion playbook: `ml-playbook`.)*

---

## Quick Start

**Prerequisites:** Linux, macOS, or WSL with `python3` and `git` (plus optional `soffice` + `pdftoppm` for `presentation` slide previews).

### 1. Install `uv`

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

See the [`uv` installation docs](https://docs.astral.sh/uv/getting-started/installation/) for Homebrew, Windows/WSL, or alternative methods.

### 2. Install `sdd4ml`

`sdd4ml` has **zero runtime dependencies** (pure Python standard library):

```bash
uv tool install git+https://github.com/rodrigoparente/sdd4ml.git
```

To upgrade later:

```bash
uv tool upgrade sdd4ml
```

### 3. Initialize a Data Science project

Create a new repository (or `cd` into an existing one) and run `sdd4ml init` for **one** harness:

```bash
mkdir my-ds-project && cd my-ds-project
git init
sdd4ml init --tool claude    # Claude Code -> .claude/ + CLAUDE.md
# or:
sdd4ml init --tool agy       # Antigravity -> .agents/
uv run jupyter lab
```

What you get:
- **Single-harness isolation:** Mixing harnesses in one repository is blocked. Claude Code projects only get `.claude/` and `CLAUDE.md`; Antigravity projects only get `.agents/`.
- **Zero runtime link:** After `init`, hooks, tools, skills, and the playbook live directly inside your repo and use your repo's `.venv` and `python3`. You can uninstall `sdd4ml` or clone your DS repo on another machine and everything keeps working with `uv sync`.
- **Safe on existing repos:** Existing `pyproject.toml`, `jupytext.toml`, `.gitattributes`, `.gitignore`, and `AGENTS.md` content outside `<!-- SDD4ML:START --> ... <!-- SDD4ML:END -->` are preserved.

Open the repo in **Claude Code** or **Antigravity (`agy`)** and start in plain language (or `/<skill>`):
- *"Let's brainstorm how to approach dataset X / problem Y"*
- *"Write a spec to explore the data in table X"*
- *"Build a baseline model against the approved spec and evaluate it"*

---

## CLI Commands

| Command | Purpose |
|---|---|
| `sdd4ml --version` | Print installed `sdd4ml` version. |
| `sdd4ml init [path] [--tool claude\|agy] [--name NAME] [--no-sync] [--force]` | Scaffold harness files, `AGENTS.md` managed block, DS config files (`pyproject.toml`, `jupytext.toml`, `.gitattributes`, `.gitignore`), `.sdd4ml.json`, run `uv sync`, and install `nbstripout`. Prompts for `--tool` if run interactively. |
| `sdd4ml update [path] [--force]` | Refresh managed harness files and the `AGENTS.md` managed block after upgrading `sdd4ml`. Skips locally modified files unless `--force` is passed. Never touches `pyproject.toml`, `jupytext.toml`, `.gitattributes`, `.gitignore`, or user code. |
| `sdd4ml doctor [path]` | Read-only check for manifest validity, single-harness integrity, missing/modified files, `uv`/`python3`, `.venv` dev tools, and the Git `nbstripout` filter. |

### Generated Harness Files

| Harness | Flag | Generated Workflow Files | Shared DS Files (created if missing) |
|---|---|---|---|
| **Claude Code** | `--tool claude` | `CLAUDE.md`, `.claude/settings.json`, `.claude/{hooks,tools,playbook,skills}/` | `AGENTS.md`, `pyproject.toml`, `jupytext.toml`, `.gitattributes`, `.gitignore`, `.sdd4ml.json` |
| **Antigravity (`agy`)** | `--tool agy` | `.agents/hooks.json`, `.agents/{hooks,tools,playbook,skills}/` | `AGENTS.md`, `pyproject.toml`, `jupytext.toml`, `.gitattributes`, `.gitignore`, `.sdd4ml.json` |

---

## How It Works

- **Stage-gated control:** `brainstorm` (optional; ends in chat or a Design brief → `spec`, with an explicit shortcut to draft the spec) → `spec` (drafted for your approval) → `code` (implemented and verified with Ruff/Pytest/AST checks) ↔ **Run** (you execute notebooks, training, and entrypoints; the agent triages fresh outputs & figures) → **Closeout** (sets `Status: done` and creates/refreshes evergreen `specs/context.md`), with `report` as an optional decision-memo add-on and `/review` available anytime for an isolated read-only audit. Full rules live in the generated `AGENTS.md` (`CLAUDE.md` imports `@AGENTS.md` for Claude Code).
- **Git-friendly notebooks:** The agent edits `notebooks/py/<NN-name>.py` synced via [Jupytext](https://jupytext.readthedocs.io/) to `notebooks/<NN-name>.ipynb`. [`nbstripout`](https://github.com/kynan/nbstripout) strips outputs on commit/diff while keeping disk outputs readable via `nb_summary.py`.
- **Built-in guardrails:** Python hooks inside `<agent-dir>/hooks/` block `.env*`, `~/.ssh/**`, and raw `notebooks/**/*.ipynb` access, run post-edit lint/sync/spec checks, and surface missing tools, project overview, or open/executed specs on session start. Tools inside `<agent-dir>/tools/` (`ast_checks.py`, `check_notebook.py`, `nb_summary.py`) catch `.merge()` without `validate=`, `merge_asof()` without `direction="backward"`, silent `except`, unseeded `sample`/`train_test_split`, and wall-clock `datetime.now()`/`utcnow()`/`today()` / `date.today()` in `src/` (suppress false positives with `# ast-checks: ignore`).
- **Optional `docs` dependencies:** `sdd4ml` itself never installs `python-pptx`, `lxml`, or `pypandoc-binary`. The `presentation` and `report` skills check whether they are installed in your project's `.venv` and ask your confirmation before running `uv sync --group docs`.

---

## Skills & `ml-playbook`

Skills live inside `<agent-dir>/skills/` (`.claude/skills/` or `.agents/skills/`) and auto-load when matched (or via `/<name>` where supported):

| Skill | Role | Deliverable |
|---|---|---|
| `brainstorm` | Thinking partner: grills with recommendations, challenges premises, compares paths | Chat summary or Design brief (→ `spec`) |
| `spec` | Drafts a verifiable agreement using DS or engineering templates & `ml-playbook` | `specs/<NN-name>.md` |
| `code` | Implements approved specs cleanly + verifies with Ruff, Pytest & AST checks | `notebooks/`, `src/`, `tests/` |
| `review` | Isolated read-only audit (`context: fork`) of specs, diffs, notebooks, or reports | Ranked findings in chat |
| `report` | Optional decision-memo add-on from verified runs (optional `.docx` via `--group docs`) | `docs/reports/<NN-name>.md` |
| `research` | Web + arXiv/Semantic Scholar technical brief (`quick` or `deep`) | `docs/research/<NN-name>.md` |
| `presentation` | Editable `.pptx` slide deck (`--group docs`; `auto` or `guided`) | `docs/presentations/<name>.pptx` |
| `code-graph` | Static AST map of DAGs, notebooks, CLI/API handlers, and scripts | `docs/code-graph/<name>.html` & `.md` |

Companion `ml-playbook` (`<agent-dir>/playbook/README.md`, kept outside `skills/` so no agent invokes it standalone) holds **9 medium-agnostic cards** (`01`–`06` analytical/DS lifecycle: framing, data audit, data prep, modeling, evaluation/triage, experimentation; `07`–`09` engineering/MLE track: system design, reliability/delivery, observability/maintenance). Each card shares one structure (`Key Questions`, `Standards & Traps`, `Spec & Checks`) and is consulted on demand inside workflow stages and `review`.

---

## Project Repository Layout

Folders are created lazily as you work (layout exceptions go in `specs/<NN-name>.md`):

```text
specs/          <NN-name>.md (draft | approved | done) & context.md (evergreen overview)
notebooks/      experiments (notebooks/py/<NN-name>.py ↔ notebooks/<NN-name>.ipynb)
src/            reusable Python modules and thin runnable entrypoints
tests/          focused contract, smoke & regression tests (test_<name>.py)
models/         saved weights & artifacts (git-ignored)
data/           local datasets, run logs & outputs (git-ignored)
docs/           figures/ (plus optional reports/, presentations/, research/, code-graph/)
```

---

<details>
<summary><h2>Research Foundations</h2></summary>

The workflow's stage gates, human-first checks, and intent/rationale rules are grounded in the following papers:

- **Theory building & intent:**
  - Peter Naur (1985), [*Programming as Theory Building*](https://doi.org/10.1016/0165-6074(85)90032-8) — frames the living mental model ("theory") in the builder's head, not code on disk, as the primary product of software work.
  - Margaret-Anne Storey (2026), [*From Technical Debt to Cognitive and Intent Debt: Rethinking Software Health in the Age of AI*](https://arxiv.org/abs/2603.22106) — distinguishes technical, cognitive, and intent debt, motivating explicit *why* / *why-not* artifacts.
- **Active engagement over passive approval:**
  - Zana Buçinca, Maja Barbara Malaya, Krzysztof Z. Gajos (CSCW 2021), [*To Trust or to Think: Cognitive Forcing Functions Can Reduce Overreliance on AI in AI-assisted Decision-making*](https://doi.org/10.1145/3449287) ([arXiv:2102.09692](https://arxiv.org/abs/2102.09692)) — motivates lightweight human-first prompts before seeing polished AI outputs.
  - Lev Tankelevitch et al. (CHI 2024), [*The Metacognitive Demands and Opportunities of Generative AI*](https://doi.org/10.1145/3613904.3642902) ([arXiv:2312.10893](https://arxiv.org/abs/2312.10893)) — highlights the metacognitive load of deciding what to ask, when to trust, and when to stop.
  - Hao-Ping Lee et al. (CHI 2025), [*The Impact of Generative AI on Critical Thinking: Self-Reported Reductions in Cognitive Effort and Confidence Effects From a Survey of Knowledge Workers*](https://doi.org/10.1145/3706598.3713778) — shows why flagging uncertainty and keeping human task ownership matter more than confident AI prose.
  - Judy Hanwen Shen & Alex Tamkin (Anthropic, 2026), [*How AI Impacts Skill Formation*](https://arxiv.org/abs/2601.20245) — contrasts passive delegation (lower comprehension) with active cognitive engagement (preserved understanding).
- **DS/ML framing, lifecycle & quality assurance:**
  - Google Developers, [*Introduction to Machine Learning Problem Framing*](https://developers.google.com/machine-learning/problem-framing) & Martin Zinkevich, [*Rules of Machine Learning*](https://developers.google.com/machine-learning/guides/rules-of-ml) — motivate the ML-vs-non-ML gate, proxy labels, metric/objective separation, simple end-to-end baselines, and feedback-loop discipline.
  - Google PAIR, [*People + AI Guidebook: User Needs + Defining Success*](https://pair.withgoogle.com/guidebook/chapters#user-needs-and-defining-success) — informs automation vs. augmentation and human-centered FP/FN error-cost framing.
  - UK Design Council, [*Double Diamond*](https://www.designcouncil.org.uk/our-resources/the-double-diamond/) — aligns diverge/converge discovery and solution framing with `brainstorm` and `ml-playbook`.
  - Stefan Studer et al. (2021), [*Towards CRISP-ML(Q): A Machine Learning Process Model with Quality Assurance Methodology*](https://doi.org/10.3390/make3020020) ([arXiv:2003.05155](https://arxiv.org/abs/2003.05155)) — underpins risk-based QA gates and `## Checks`.
  - Chip Huyen (2022), [*Designing Machine Learning Systems*](https://huyenchip.com/books/) — informs data-centric iteration, slice/error analysis, and backward-iteration triage.

</details>

---

## Developing `sdd4ml`

```bash
uv sync
uv run --no-sync pytest
uv run --no-sync ruff check . && uv run --no-sync ruff format --check .
```
