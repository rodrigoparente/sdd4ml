"""Project scaffolding and updates for sdd4ml."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from collections.abc import Callable
from dataclasses import dataclass, field
from importlib.resources import files
from importlib.resources.abc import Traversable
from pathlib import Path

from sdd4ml import __version__
from sdd4ml.adapters import ADAPTERS, HarnessAdapter, get_adapter

MANIFEST_NAME = ".sdd4ml.json"

CORE_SKILLS = (
    "brainstorm",
    "code",
    "code-graph",
    "presentation",
    "report",
    "research",
    "review",
    "spec",
    "teach",
)
CORE_HOOKS = ("common.py", "pre_tool.py", "post_edit.py", "session_start.py")
CORE_TOOLS = ("ast_checks.py", "check_notebook.py", "nb_summary.py")
EXECUTABLE_SUFFIXES = (
    "hooks/pre_tool.py",
    "hooks/post_edit.py",
    "hooks/session_start.py",
    "tools/check_notebook.py",
    "tools/nb_summary.py",
    "skills/code-graph/scripts/cli.py",
    "skills/presentation/scripts/deck.py",
    "skills/report/scripts/to_docx.py",
    "skills/research/scripts/papers.py",
)
BASE_GITIGNORE_LINES = (
    ".venv/",
    "__pycache__/",
    "*.pyc",
    ".ruff_cache/",
    ".pytest_cache/",
    ".ipynb_checkpoints/",
    ".env*",
    "!.env.example",
    "!.env.template",
    ".sdd4ml.json",
    ".sdd4ml-audit.md",
    "data/",
    "models/",
)
_NBSTRIPOUT_LINES = (
    "*.ipynb filter=nbstripout",
    "*.ipynb diff=ipynb",
)


class ScaffoldError(RuntimeError):
    """Raised when init/update encounters an unsafe or invalid project state."""


@dataclass
class ActionResult:
    tool: str
    agent_dir: str
    created: list[str] = field(default_factory=list)
    updated: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    env_status: list[str] = field(default_factory=list)


def _assets_root() -> Traversable:
    return files("sdd4ml").joinpath("assets")


def _read_template(name: str) -> str:
    return _assets_root().joinpath("templates", name).read_text(encoding="utf-8")


def sanitize_project_name(name: str) -> str:
    """Convert an arbitrary directory name into a clean package slug."""
    slug = re.sub(r"[^a-z0-9]+", "-", name.strip().lower()).strip("-")
    return slug or "ds-project"


def render_template(text: str, replacements: dict[str, str]) -> str:
    """Replace `{{KEY}}` placeholders using `replacements`."""
    out = text
    for key, value in replacements.items():
        out = out.replace(f"{{{{{key}}}}}", value)
    return out


def detect_conflicting_harness(target: Path, chosen: HarnessAdapter) -> str | None:
    """Return an error message if another harness is already present in `target`."""
    manifest_path = target / MANIFEST_NAME
    if manifest_path.is_file():
        manifest = _load_manifest(target)
        installed = manifest.get("tool")
        if installed and installed != chosen.name:
            return (
                f"Repository is already initialized for '{installed}' (found {MANIFEST_NAME}). "
                f"Mixing harnesses is not allowed; cannot initialize '{chosen.name}' here."
            )

    for other in ADAPTERS.values():
        if other.name == chosen.name:
            continue
        found = [m for m in other.detection_markers if (target / m).exists()]
        if found:
            listed = ", ".join(found)
            return (
                f"Detected existing {other.display_name} files ({listed}). "
                f"Mixing harnesses is not allowed; cannot initialize '{chosen.name}' in this repo."
            )
    return None


def _walk_traversable(node: Traversable, prefix: str = "") -> list[tuple[str, Traversable]]:
    items: list[tuple[str, Traversable]] = []
    for child in sorted(node.iterdir(), key=lambda c: c.name):
        name = child.name
        if name == "__pycache__" or name.endswith(".pyc"):
            continue
        rel = f"{prefix}/{name}" if prefix else name
        if child.is_dir():
            items.extend(_walk_traversable(child, rel))
        elif child.is_file():
            items.append((rel, child))
    return items


def collect_managed_files(adapter: HarnessAdapter) -> dict[str, bytes]:
    """Build deterministic mapping `{relative_posix_path: content_bytes}` for `adapter`."""
    assets = _assets_root()
    managed: dict[str, bytes] = {}
    agent_dir = adapter.agent_dir
    replacements = {
        "AGENT_DIR": agent_dir,
        "INSTRUCTIONS_FILE": adapter.instructions_file,
    }

    for subdir in ("hooks", "tools"):
        for rel, node in _walk_traversable(assets.joinpath(subdir)):
            managed[f"{agent_dir}/{subdir}/{rel}"] = node.read_bytes()

    for subdir in ("playbook", "skills"):
        for rel, node in _walk_traversable(assets.joinpath(subdir)):
            data = node.read_bytes()
            if rel.endswith(".md"):
                rendered = render_template(data.decode("utf-8"), replacements)
                data = rendered.encode("utf-8")
            managed[f"{agent_dir}/{subdir}/{rel}"] = data

    hook_cfg = render_template(
        _read_template(adapter.hook_config_template),
        replacements,
    )
    managed[adapter.hook_config_rel] = hook_cfg.encode("utf-8")

    instructions = render_template(_read_template("INSTRUCTIONS.md.tmpl"), replacements)
    managed[adapter.instructions_file] = (instructions.rstrip("\n") + "\n").encode("utf-8")

    return dict(sorted(managed.items()))


def _write_managed_file(target: Path, rel: str, content: bytes, agent_dir: str) -> None:
    dest = target / rel
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(content)
    prefix = f"{agent_dir}/"
    if rel.startswith(prefix) and rel.removeprefix(prefix) in EXECUTABLE_SUFFIXES:
        dest.chmod(0o755)


def _prune_empty_parents(directory: Path, *, stop_at: Path) -> None:
    current = directory
    while current != stop_at and current.is_dir():
        try:
            current.rmdir()
        except OSError:
            break
        current = current.parent


def _load_manifest(target: Path) -> dict[str, object]:
    manifest_path = target / MANIFEST_NAME
    if not manifest_path.is_file():
        raise ScaffoldError(
            f"No {MANIFEST_NAME} found in {target}. "
            "Run `sdd4ml init claude` or `sdd4ml init agy` first."
        )
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ScaffoldError(f"Invalid {MANIFEST_NAME}: {exc}") from exc
    if not isinstance(data, dict):
        raise ScaffoldError(f"Invalid {MANIFEST_NAME}: expected a JSON object.")
    if "tool" not in data or not isinstance(data["tool"], str):
        raise ScaffoldError(f"Invalid {MANIFEST_NAME}: missing string field 'tool'.")
    managed = data.get("managed_files", [])
    is_valid_list = isinstance(managed, list) and all(isinstance(item, str) for item in managed)
    is_legacy_dict = isinstance(managed, dict)
    if not (is_valid_list or is_legacy_dict):
        raise ScaffoldError(
            f"Invalid {MANIFEST_NAME}: 'managed_files' must be a list of file paths."
        )
    return data


def _write_manifest(
    target: Path,
    adapter: HarnessAdapter,
    managed_files: list[str],
) -> None:
    payload = {
        "managed_files": sorted(managed_files),
        "sdd4ml_version": __version__,
        "tool": adapter.name,
    }
    (target / MANIFEST_NAME).write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def _scaffold_ds_files(
    target: Path,
    adapter: HarnessAdapter,
    project_name: str,
    result: ActionResult,
) -> None:
    pyproject_path = target / "pyproject.toml"
    if not pyproject_path.exists():
        content = render_template(
            _read_template("pyproject.toml.tmpl"),
            {"PROJECT_NAME": project_name, "AGENT_DIR": adapter.agent_dir},
        )
        pyproject_path.write_text(content, encoding="utf-8")
        result.created.append("pyproject.toml")
    else:
        result.skipped.append("pyproject.toml")
        result.warnings.append(
            "Existing pyproject.toml preserved. Ensure dev tools "
            "(jupyterlab, jupytext, nbstripout, ruff, pytest) and "
            f'`extend-exclude = ["{adapter.agent_dir}"]` under [tool.ruff] are configured.'
        )

    jupytext_path = target / "jupytext.toml"
    if not jupytext_path.exists():
        jupytext_path.write_text(_read_template("jupytext.toml.tmpl"), encoding="utf-8")
        result.created.append("jupytext.toml")
    else:
        result.skipped.append("jupytext.toml")

    gitattributes_path = target / ".gitattributes"
    if not gitattributes_path.exists():
        gitattributes_path.write_text(_read_template("gitattributes.tmpl"), encoding="utf-8")
        result.created.append(".gitattributes")
    else:
        existing_ga = gitattributes_path.read_text(encoding="utf-8")
        if "filter=nbstripout" not in existing_ga:
            sep = "" if (not existing_ga or existing_ga.endswith("\n")) else "\n"
            addition = "\n".join(_NBSTRIPOUT_LINES) + "\n"
            gitattributes_path.write_text(existing_ga + sep + addition, encoding="utf-8")
            result.updated.append(".gitattributes")
        else:
            result.skipped.append(".gitattributes")

    gitignore_path = target / ".gitignore"
    harness_block = "\n" + "\n".join(adapter.gitignore_lines) if adapter.gitignore_lines else ""
    if not gitignore_path.exists():
        content = render_template(
            _read_template("gitignore.tmpl"),
            {"HARNESS_GITIGNORE": harness_block},
        )
        gitignore_path.write_text(content, encoding="utf-8")
        result.created.append(".gitignore")
    else:
        existing_gi = gitignore_path.read_text(encoding="utf-8")
        existing_lines = {line.strip() for line in existing_gi.splitlines()}
        required = [*BASE_GITIGNORE_LINES, *adapter.gitignore_lines]
        missing = [
            line
            for line in required
            if line not in existing_lines
            and (not line.endswith("/") or line.rstrip("/") not in existing_lines)
        ]
        if missing:
            sep = "" if not existing_gi else ("\n" if existing_gi.endswith("\n") else "\n\n")
            block = "# sdd4ml\n" + "\n".join(missing) + "\n"
            gitignore_path.write_text(existing_gi + sep + block, encoding="utf-8")
            result.updated.append(".gitignore")
        else:
            result.skipped.append(".gitignore")


def _run_env_setup(
    target: Path,
    result: ActionResult,
    *,
    on_status: Callable[[str], None] | None = None,
) -> None:
    uv_exe = shutil.which("uv")
    if uv_exe is None:
        result.env_status.append("uv not found (skipped env setup)")
        result.warnings.append(
            "`uv` not found on PATH; run `uv sync` and "
            "`uv run --no-sync nbstripout --install --attributes .gitattributes` manually."
        )
        return

    if on_status is not None:
        on_status("Syncing environment with uv...")

    sync_proc = subprocess.run(
        [uv_exe, "sync"],
        cwd=target,
        capture_output=True,
        text=True,
        check=False,
    )
    if sync_proc.returncode != 0:
        detail = (sync_proc.stderr or sync_proc.stdout).strip()
        result.env_status.append("uv sync failed (see warning)")
        result.warnings.append(f"`uv sync` failed (exit {sync_proc.returncode}): {detail}")
        return
    result.env_status.append(".venv synced via uv")

    if not (target / ".git").exists():
        result.env_status.append("nbstripout skipped (no .git)")
        result.warnings.append(
            "Git repository not detected yet; run "
            "`git init && uv run --no-sync nbstripout --install --attributes .gitattributes`."
        )
        return

    nb_proc = subprocess.run(
        [uv_exe, "run", "--no-sync", "nbstripout", "--install", "--attributes", ".gitattributes"],
        cwd=target,
        capture_output=True,
        text=True,
        check=False,
    )
    if nb_proc.returncode != 0:
        detail = (nb_proc.stderr or nb_proc.stdout).strip()
        result.env_status.append("nbstripout install failed (see warning)")
        result.warnings.append(
            f"`nbstripout --install` failed (exit {nb_proc.returncode}): {detail}"
        )
        return
    result.env_status.append("nbstripout git filter installed")


def init_project(
    target: Path,
    tool: str,
    *,
    sync: bool = True,
    on_status: Callable[[str], None] | None = None,
) -> ActionResult:
    """Initialize a DS project workspace in `target` for a single harness `tool`."""
    adapter = get_adapter(tool)
    target = target.resolve()
    target.mkdir(parents=True, exist_ok=True)

    if conflict := detect_conflicting_harness(target, adapter):
        raise ScaffoldError(conflict)

    manifest_path = target / MANIFEST_NAME
    if manifest_path.exists():
        raise ScaffoldError(
            f"Repository is already initialized for '{adapter.name}' (found {MANIFEST_NAME}). "
            "Run `sdd4ml update` to refresh managed files."
        )

    result = ActionResult(tool=adapter.name, agent_dir=adapter.agent_dir)
    desired = collect_managed_files(adapter)

    for rel, content in desired.items():
        dest = target / rel
        if not dest.exists():
            _write_managed_file(target, rel, content, adapter.agent_dir)
            result.created.append(rel)
        elif dest.read_bytes() == content:
            result.skipped.append(rel)
        else:
            _write_managed_file(target, rel, content, adapter.agent_dir)
            result.updated.append(rel)

    _scaffold_ds_files(target, adapter, sanitize_project_name(target.name), result)
    _write_manifest(target, adapter, list(desired))
    result.created.append(MANIFEST_NAME)

    if sync:
        _run_env_setup(target, result, on_status=on_status)
    else:
        result.env_status.append("skipped")

    return result


def update_project(target: Path) -> ActionResult:
    """Refresh managed harness files and prune obsolete ones."""
    target = target.resolve()
    manifest = _load_manifest(target)
    adapter = get_adapter(str(manifest["tool"]))

    if conflict := detect_conflicting_harness(target, adapter):
        raise ScaffoldError(conflict)

    raw_managed = manifest.get("managed_files", [])
    old_paths: set[str] = (
        {str(k) for k in raw_managed}
        if isinstance(raw_managed, dict)
        else {str(p) for p in raw_managed}
        if isinstance(raw_managed, list)
        else set()
    )

    result = ActionResult(tool=adapter.name, agent_dir=adapter.agent_dir)
    desired = collect_managed_files(adapter)

    for rel, content in desired.items():
        dest = target / rel
        if not dest.exists():
            _write_managed_file(target, rel, content, adapter.agent_dir)
            result.created.append(rel)
        elif dest.read_bytes() == content:
            result.skipped.append(rel)
        else:
            _write_managed_file(target, rel, content, adapter.agent_dir)
            result.updated.append(rel)

    for rel in sorted(old_paths - desired.keys()):
        dest = target / rel
        if dest.is_file() or dest.is_symlink():
            dest.unlink()
            result.removed.append(rel)
            _prune_empty_parents(dest.parent, stop_at=target)

    _write_manifest(target, adapter, list(desired))
    return result
