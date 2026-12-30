# sdd4ml

**Spec-Driven Development for Data Science & Machine Learning.**

`sdd4ml` is a stage-gated workflow framework for AI coding agents (**Claude Code** and **Antigravity**). It keeps problem framing, data contracts, and acceptance checks in human-approved specs, enforces DS/ML guardrails through lifecycle hooks and static checks, keeps notebooks Git-friendly, and guides decisions with a 9-card `ml-playbook`.

$$
[\textbf{Brainstorm}] \longrightarrow \textbf{Spec} \longrightarrow \textbf{Code} \longleftrightarrow \textbf{Run} \longrightarrow \textbf{Closeout}
$$

The `sdd4ml` Python package is only how you deliver the framework into a repository. Once initialized, every skill, hook, tool, and config file lives inside your project — **one harness per repo, no global skills or hooks, and no runtime dependency on `sdd4ml`**.

---

## Quick Start

**Prerequisites:** Linux, macOS, or WSL with `python3` and `git` (plus optional `soffice` and `pdftoppm` for slide previews).

### 1. Install `uv`

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

See the [`uv` docs](https://docs.astral.sh/uv/getting-started/installation/) for Homebrew, WSL, or other install methods.

### 2. Install `sdd4ml`

```bash
uv tool install git+https://github.com/rodrigoparente/sdd4ml.git
```

### 3. Initialize a project

```bash
mkdir my-ds-project && cd my-ds-project
git init
sdd4ml init --tool claude    # Claude Code -> .claude/ + CLAUDE.md
# or:
sdd4ml init --tool agy       # Antigravity -> .agents/
uv run jupyter lab
```

Open the repo in **Claude Code** or **Antigravity** and start in plain language (or `/<skill>`):
- *"Let's brainstorm how to approach dataset X / problem Y"*
- *"Write a spec to explore the data in table X"*
- *"Build a baseline model against the approved spec and evaluate it"*

---

## Commands & Options

### `sdd4ml init [path]`

Installs the framework for **one** harness and sets up the DS workspace (`AGENTS.md`, `pyproject.toml`, `jupytext.toml`, `.gitattributes`, `.gitignore`, `.venv`, and `nbstripout`). Safe on existing repos: preserves your existing `pyproject.toml`, `.gitignore`, and custom notes in `AGENTS.md`.

| Option | What it does |
|---|---|
| `path` | Target directory (defaults to `.`). |
| `--tool claude \| agy` | Which agent harness to install (`claude` → `.claude/` + `CLAUDE.md`; `agy` → `.agents/`). Prompts interactively if omitted. Mixing harnesses in one repo is blocked. |
| `--name NAME` | Project name written into `[project].name` in a newly created `pyproject.toml` (defaults to the folder name; ignored if `pyproject.toml` already exists). |
| `--no-sync` | Write the files without running `uv sync` or `nbstripout --install`. |
| `--force` | Re-initialize a repo that already uses the same harness, overwriting managed framework files. |

### `sdd4ml update [path]`

Refreshes a repo's framework files (skills, playbook, hooks, tools, and the managed section of `AGENTS.md`) from your **currently installed** `sdd4ml` version. Does **not** upgrade the `sdd4ml` package itself and never touches `pyproject.toml`, `specs/`, `src/`, or `notebooks/`.

| Option | What it does |
|---|---|
| `path` | Target directory (defaults to `.`). |
| `--force` | Overwrite framework files you edited locally (by default, locally modified files are skipped with a warning). |

### `sdd4ml doctor [path]`

Read-only check verifying framework files, single-harness integrity, `uv`/`python3`, `.venv` tools, and Git `nbstripout`.

### Upgrading `sdd4ml` itself

Updating the CLI package and updating an existing project are two separate steps:

```bash
# 1. Upgrade the installed sdd4ml package from GitHub
uv tool upgrade sdd4ml --reinstall

# 2. (Optional) Refresh an existing project's framework files
cd my-ds-project
sdd4ml update
```

Developing `sdd4ml` locally? Install in editable mode so edits take effect immediately without reinstalling:

```bash
uv tool install --editable /path/to/sdd4ml
```

---

## Inside the Framework

- **Stage-gated workflow (`AGENTS.md`):** Optional `brainstorm` → human-approved `spec` → scoped `code` ↔ user-executed **Run** (agent inspects fresh outputs and figures) → `closeout` (updates evergreen `specs/context.md`).
- **Git-friendly notebooks:** Agents edit percent-format Python files in `notebooks/py/<NN-name>.py`, synced via [Jupytext](https://jupytext.readthedocs.io/) to `notebooks/<NN-name>.ipynb`. [`nbstripout`](https://github.com/kynan/nbstripout) strips outputs on commit while keeping executed outputs readable via `nb_summary.py`.
- **Built-in guardrails:** Hooks block `.env*`, `~/.ssh`, and raw `.ipynb` edits, run Ruff/Jupytext/spec checks after edits, and surface open specs on session start. Static AST checks catch `.merge()` without `validate=`, `merge_asof()` without `direction="backward"`, silent `except`, unseeded `sample`/`train_test_split`, and wall-clock calls in `src/`.

### Skills & `ml-playbook`

| Skill | Role | Deliverable |
|---|---|---|
| `brainstorm` | Thinking partner: challenges premises, compares paths with recommendations | Chat summary or Design brief (→ `spec`) |
| `spec` | Drafts a verifiable agreement using DS or engineering templates | `specs/<NN-name>.md` |
| `code` | Implements an approved spec + verifies with Ruff, Pytest & AST checks | `notebooks/`, `src/`, `tests/` |
| `review` | Isolated read-only audit of specs, diffs, notebooks, or reports | Ranked findings in chat |
| `report` | Decision-first memo from verified runs (optional `.docx` export) | `docs/reports/<NN-name>.md` |
| `research` | Technical brief from web, arXiv & Semantic Scholar (`quick` or `deep`) | `docs/research/<NN-name>.md` |
| `presentation` | Editable `.pptx` slide deck (`auto` or `guided`) | `docs/presentations/<name>.pptx` |
| `code-graph` | Static AST map of DAGs, notebooks, CLI/API handlers & scripts | `docs/code-graph/<name>.html` & `.md` |

All workflow stages draw on **`ml-playbook`** (9 cards: `01`–`06` analytical/DS lifecycle; `07`–`09` system design, reliability, and observability). Optional document export packages (`python-pptx`, `lxml`, `pypandoc-binary`) are never installed automatically — `presentation` and `report` check your project's `.venv` and ask before running `uv sync --group docs`.

### Project Layout

Created lazily as you work:

```text
specs/          <NN-name>.md (draft | approved | done) & context.md
notebooks/      notebooks/py/<NN-name>.py ↔ notebooks/<NN-name>.ipynb
src/            reusable Python modules and thin entrypoints
tests/          focused contract, smoke & regression tests
models/         saved weights & artifacts (git-ignored)
data/           local datasets, run logs & outputs (git-ignored)
docs/           figures/ (plus optional reports/, presentations/, research/, code-graph/)
```

---

<details>
<summary><h2>Research Foundations</h2></summary>

The workflow's stage gates, human-first checks, and intent/rationale rules are grounded in:

- **Theory building & intent:** Peter Naur (1985), [*Programming as Theory Building*](https://doi.org/10.1016/0165-6074(85)90032-8); Margaret-Anne Storey (2026), [*From Technical Debt to Cognitive and Intent Debt*](https://arxiv.org/abs/2603.22106).
- **Active engagement over passive approval:** Buçinca et al. (CSCW 2021), [*To Trust or to Think*](https://doi.org/10.1145/3449287) ([arXiv:2102.09692](https://arxiv.org/abs/2102.09692)); Tankelevitch et al. (CHI 2024), [*Metacognitive Demands and Opportunities of Generative AI*](https://doi.org/10.1145/3613904.3642902); Lee et al. (CHI 2025), [*Impact of Generative AI on Critical Thinking*](https://doi.org/10.1145/3706598.3713778); Shen & Tamkin (Anthropic, 2026), [*How AI Impacts Skill Formation*](https://arxiv.org/abs/2601.20245).
- **DS/ML framing, lifecycle & QA:** Google Developers, [*ML Problem Framing*](https://developers.google.com/machine-learning/problem-framing) & Martin Zinkevich, [*Rules of ML*](https://developers.google.com/machine-learning/guides/rules-of-ml); Google PAIR, [*People + AI Guidebook*](https://pair.withgoogle.com/guidebook/chapters#user-needs-and-defining-success); UK Design Council, [*Double Diamond*](https://www.designcouncil.org.uk/our-resources/the-double-diamond/); Studer et al. (2021), [*CRISP-ML(Q)*](https://doi.org/10.3390/make3020020) ([arXiv:2003.05155](https://arxiv.org/abs/2003.05155)); Chip Huyen (2022), [*Designing Machine Learning Systems*](https://huyenchip.com/books/).

</details>

---

## Developing `sdd4ml`

```bash
uv sync
uv run --no-sync pytest
uv run --no-sync ruff check . && uv run --no-sync ruff format --check .
```
