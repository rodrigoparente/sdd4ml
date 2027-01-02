# sdd4ml — Spec-Driven Development for Machine Learning

AI coding agents are fast, but in data science fast often means quietly wrong: a leaky feature, a join that fans out, a lift quoted without its denominator, a notebook nobody can reproduce.

`sdd4ml` wraps **Claude Code** or **Antigravity** in a lightweight, stage-gated workflow so the agent works like a careful senior data scientist: agree on a spec first, implement against it, let *you* run it, and check the evidence before calling anything done.

```mermaid
flowchart LR
    B["Brainstorm<br/>(optional)"] --> S["Spec<br/>you approve"] --> C["Code"]
    C --> R["Run<br/>you execute"] --> V["Review"]
    V --> C
    V --> D["Closeout"]
```

## Why use it

- **The spec is the contract.** Every piece of work starts as `specs/<NN-name>.md` with falsifiable hypotheses or acceptance criteria, data contracts, and checks. No code is written until you approve it.
- **You control execution.** The agent writes code, runs linters and small tests, and hands you the exact command. You run notebooks, training jobs, and anything that touches real systems; the agent then inspects the fresh outputs and figures before claiming a result.
- **DS rigor is built in.** A 9-card ML playbook (problem framing → observability) and lifecycle hooks guard against the classic silent failures: leakage, join fan-out, unseeded randomness, missing denominators.
- **Notebooks that play well with Git.** The agent edits plain Python files; Jupytext syncs them to `.ipynb`, and nbstripout keeps outputs out of commits.
- **Everything lives in your repo.** `sdd4ml` only installs the framework. After `init`, every skill, hook, and tool is a plain file in your project — no global config and no runtime dependency on `sdd4ml`.

## Quick start

**Prerequisites:** Linux, macOS, or WSL with `python3` and `git`. Optional: `soffice` and `pdftoppm` for slide previews.

```bash
# 1. Install uv (other methods: https://docs.astral.sh/uv/getting-started/installation/)
curl -LsSf https://astral.sh/uv/install.sh | sh

# 2. Install sdd4ml
uv tool install git+https://github.com/rodrigoparente/sdd4ml.git

# 3. Create and initialize a project (pick one harness)
mkdir my-ds-project && cd my-ds-project
git init
sdd4ml init claude    # Claude Code  → .claude/ + CLAUDE.md
sdd4ml init agy       # Antigravity  → .agents/ + AGENTS.md

# 4. Start JupyterLab for running notebooks
uv run jupyter lab
```

Then open the repo in your agent and talk in plain language (or call a skill directly with `/<skill>`):

- *"Let's brainstorm how to predict churn from the events table."*
- *"Write a spec to explore the data in `data/orders.parquet`."*
- *"Approved, implement it."*

> **Claude Code:** the first launch shows a workspace trust prompt, because `.claude/settings.json` registers project hooks. Approve it once to enable the guardrails.

## How a project flows

| Stage | You say | The agent | You get |
|---|---|---|---|
| **Brainstorm** *(optional)* | "Let's brainstorm how to approach X" | Challenges the premise, asks one decision at a time, compares 2–3 paths (including *don't build*) with a recommendation | Decisions in chat, or a design brief for the spec |
| **Spec** | "Write a spec for a churn baseline" | Drafts `specs/01-churn-baseline.md` as `Status: draft` with hypotheses, data contracts, approach, and checks | A spec to review; reply *"approved"* to lock it |
| **Code** | "Implement it" | Works step by step in `notebooks/py/`, `src/`, and `tests/`, running Ruff, pytest, and AST checks as it goes | The changes, each check's status, and the exact command to run |
| **Run** | *(you run the notebook or job)* | Waits for fresh outputs on disk | Executed notebook, logs, or saved artifacts |
| **Review** | "I finished running it, let's review" | Inspects fresh outputs and figures, gives a scorecard vs. baseline plus error and slice diagnosis, annotates clean notebook markdown, and recommends the next move | An evidence-based verdict: iterate, revise the spec, report, or close out |
| **Closeout** | "Close it out" | Confirms every check (and notebook annotations), reconciles minor drift, marks the spec `done`, and refreshes `specs/context.md` | A finished, documented piece of work |

The agent finishes one stage and stops, so nothing runs ahead of your approval. To chain stages, say so explicitly (e.g., *"approved, implement it"*).

## Skills

| Skill | What it does | Output |
|---|---|---|
| `brainstorm` | Thinking partner: challenges premises and compares approaches | Chat summary or design brief |
| `spec` | Drafts a verifiable agreement from DS or engineering templates | `specs/<NN-name>.md` |
| `code` | Implements an approved spec or a bug fix, then verifies it | `notebooks/py/`, `src/`, `tests/` |
| `review` | Post-execution inspection of outputs and figures, error/slice triage, and clean-notebook annotation | Scorecard, diagnosis, and annotated markdown |
| `report` | Decision-first memo from verified results (optional `.docx` export) | `docs/reports/<NN-name>.md` |
| `research` | Cited technical brief from the web, arXiv, and Semantic Scholar | `docs/research/<NN-name>.md` |
| `presentation` | Editable slide deck with presenter or study notes | `docs/presentations/<name>.pptx` |
| `code-graph` | Static map of execution flows across DAGs, notebooks, CLIs/APIs, and scripts | `docs/code-graph/<name>.html` + `.md` |
| `teach` | Interactive Socratic tutor to learn or drill a topic or repo artifact | Skill map & mastery check in chat |

Every stage draws on the **ML playbook**: nine standard cards the agent consults as a blind-spot checklist — `01`–`06` cover the DS lifecycle (framing, data audit, preparation, modeling, evaluation, experimentation) and `07`–`09` cover engineering (system design, reliability, observability).

The packages for exporting documents (`python-pptx`, `lxml`, `pypandoc-binary`) are never installed automatically: `presentation` and `report` ask before running `uv sync --group docs`.

## Guardrails

Hooks run automatically at three points:

| When | What happens |
|---|---|
| **Before a tool runs** | Blocks access to secrets (`.env*`, except `.env.example`/`.env.template`) and `~/.ssh`, direct reads or edits of raw `.ipynb` files, destructive commands (`rm -rf` on project folders, `git push --force`, `git reset --hard`, `git clean -f`), and edits to `done` specs. |
| **After an edit** | Formats and lints Python with Ruff, syncs notebooks with Jupytext, runs AST checks, and lints specs (missing `Status`, leftover `[OPEN]`/`*(proposed)*` in approved specs, empty `## Checks`, `TBD` placeholders). |
| **At session start** | Warns about missing tools or a missing nbstripout filter, and lists open specs plus approved specs whose notebooks have already been executed. |

The AST checks flag `.merge()` without `validate=`, `merge_asof()` without `direction="backward"`, silent `except` blocks, `sample()`/`train_test_split()` without `random_state=`, and wall-clock calls like `datetime.now()` in `src/`.

## Notebooks

The agent never touches `.ipynb` files directly:

1. It edits `notebooks/py/<NN-name>.py` (Jupytext percent format), which Jupytext pairs with `notebooks/<NN-name>.ipynb`.
2. You run the `.ipynb` in JupyterLab.
3. The agent reads the executed outputs through `nb_summary.py` and inspects the saved figures in `docs/figures/`.
4. nbstripout strips outputs on commit, so during review after a clean run the agent writes the verified findings into markdown cells, where they survive in Git.

## Project layout

Folders are created as you need them:

```text
specs/        <NN-name>.md (draft → approved → done) and context.md (project overview)
notebooks/    py/<NN-name>.py ↔ <NN-name>.ipynb
src/          reusable modules and thin entrypoints
tests/        focused contract, smoke, and regression tests
data/         local datasets, run logs, and outputs (git-ignored)
models/       saved models and artifacts (git-ignored)
docs/         figures/, plus optional reports/, research/, presentations/, code-graph/
```

## Commands

### `sdd4ml init [claude|agy]`

Sets up the current directory for **one** agent harness (it prompts if you omit it, and refuses to mix harnesses in one repo):

- Installs the skills, playbook, hooks, tools, and `CLAUDE.md` or `AGENTS.md`.
- Creates `pyproject.toml` (dev tools plus an optional `docs` group), `jupytext.toml`, `.gitattributes`, and `.gitignore`. Files that already exist are preserved; missing `.gitignore` and nbstripout entries are appended.
- Runs `uv sync` and installs the nbstripout Git filter (this step needs a Git repo).

By default the harness files, `.sdd4ml.json`, `data/`, and `models/` are git-ignored so AI tooling stays local. Remove those entries if your team wants to share them.

### `sdd4ml update`

Refreshes the framework files from your **installed** `sdd4ml` version and removes files dropped in newer versions. It never touches `pyproject.toml`, `.gitignore`, `specs/`, `src/`, or `notebooks/`.

### `sdd4ml audit`

Writes `.sdd4ml-audit.md`: a self-contained dossier with a scoring rubric, deterministic checks (AST, notebook, deck validation, Git workflow signals), and size-capped snapshots of your artifacts. It is read-only and never reads `.env*`, `data/`, or `models/`. Ask your agent to analyze the file to get feedback on the project and on the framework itself.

### Upgrading

Upgrading the CLI and refreshing a project are separate steps:

```bash
uv tool upgrade sdd4ml --reinstall   # 1. upgrade the installed package
cd my-ds-project && sdd4ml update    # 2. refresh a project's framework files
```

## Contributing

```bash
uv tool install --editable /path/to/sdd4ml   # local edits take effect immediately
uv sync
uv run --no-sync pytest
uv run --no-sync ruff check . && uv run --no-sync ruff format --check .
```

## License

See [LICENSE](LICENSE).
