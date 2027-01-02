# %% [markdown]
# # <NN-name>
# **Overview:** one sentence describing the decision/question investigated or built (from spec).
# **Spec:** specs/<NN-name>.md · **Split & quarantine:** discovery vs. validation/holdout scope
# **Outcome:** *(filled post-run during review — zero pre-baked findings)*

# %%
import sys
from pathlib import Path

# Optional for standalone sharing outside `uv`:
# # %pip install -q pandas numpy matplotlib

ROOT = next(
    (p for p in [Path.cwd(), *Path.cwd().parents] if (p / "pyproject.toml").exists()),
    Path.cwd(),
)
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Add third-party and `src.*` imports needed for this notebook

# %% [markdown]
# ## Config
# Paths, split boundaries, and locked parameters. Change values here only.

# %%
NAME = "<NN-name>"  # matches specs/<NN-name>.md
DATA = ROOT / "data"
FIGURES = ROOT / "docs" / "figures"
# MODELS = ROOT / "models"
# SEED = 42
# FIGURES.mkdir(parents=True, exist_ok=True)
# MODELS.mkdir(parents=True, exist_ok=True)  # always use MODELS / ..., never "models/..."

# %% [markdown]
# ## 1. <Question from spec>
# **Question (`H#`):** State the concrete question, split scope, denominator, and what signal or
# failure mode to inspect once executed. Keep zero pre-baked conclusions before run.

# %%
# One logical step (~10–35 lines). Use real-data tripwire asserts only where silent failure is
# possible; put reusable logic and perturbation/edge-case tests in `src/` + `tests/` (`pytest`).
# Save any figure to `FIGURES / f"{NAME}_<what>.png"` before `plt.show()`.

# %% [markdown]
# ## Summary & Persisted Outputs
# Side-by-side results with raw counts and denominators. Verified interpretations belong post-run
# (in chat, markdown-only annotation, or `report`).

# %%
# Build rounded summary DataFrame, call display(...), and persist outputs
