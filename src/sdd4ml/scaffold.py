"""Project scaffolding, updates, and diagnostics for sdd4ml."""

from __future__ import annotations

import hashlib
import json
import os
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
SCHEMA_VERSION = 1
MANAGED_START = "<!-- SDD4ML:START -->"
MANAGED_END = "<!-- SDD4ML:END -->"

CORE_SKILLS = (
    "brainstorm",
    "code",
    "code-graph",
    "presentation",
    "report",
    "research",
    "review",
    "spec",
)
CORE_HOOKS = ("common.py", "pre_tool.py", "post_edit.py", "session_start.py")
CORE_TOOLS = ("ast_checks.py", "check_notebook.py", "nb_summary.py")
VENV_TOOLS = ("ruff", "jupytext", "pytest", "nbstripout")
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
    instructions_file: str = ""
    created: list[str] = field(default_factory=list)
    updated: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    env_status: list[str] = field(default_factory=list)


@dataclass
class DoctorReport:
    tool: str | None
    ok: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    @property
    def healthy(self) -> bool:
        return not self.errors


def _assets_root() -> Traversable:
    return files("sdd4ml").joinpath("assets")


def _read_template(name: str) -> str:
    return _assets_root().joinpath("templates", name).read_text(encoding="utf-8")


def sanitize_project_name(name: str) -> str:
    """Convert an arbitrary directory or user-supplied name into a clean package slug."""
    slug = re.sub(r"[^a-z0-9]+", "-", name.strip().lower()).strip("-")
    return slug or "ds-project"


def render_template(text: str, replacements: dict[str, str]) -> str:
    """Replace `{{KEY}}` placeholders using `replacements`."""
    out = text
    for key, value in replacements.items():
        out = out.replace(f"{{{{{key}}}}}", value)
    return out


def sha256_bytes(data: bytes) -> str:
    """Return a prefixed SHA-256 digest string for `data`."""
    return "sha256:" + hashlib.sha256(data).hexdigest()


def _extract_managed_block(text: str, filename: str = "AGENTS.md") -> tuple[int, int] | None:
    """Return `(start, end)` character offsets of the managed block, or None if absent."""
    has_start = MANAGED_START in text
    has_end = MANAGED_END in text
    if not has_start and not has_end:
        return None
    if has_start != has_end:
        raise ScaffoldError(
            f"{filename} has an incomplete sdd4ml managed block marker "
            f"(expected both `{MANAGED_START}` and `{MANAGED_END}`). Fix it before retrying."
        )
    start = text.index(MANAGED_START)
    end = text.index(MANAGED_END)
    if end < start:
        raise ScaffoldError(
            f"{filename} has `{MANAGED_END}` before `{MANAGED_START}`. Fix it before retrying."
        )
    return (start, end + len(MANAGED_END))


def merge_managed_block(
    existing: str | None, managed_body: str, *, filename: str = "AGENTS.md"
) -> str:
    """Insert or replace the `SDD4ML` managed block while preserving surrounding text."""
    wrapped = f"{MANAGED_START}\n{managed_body.rstrip()}\n{MANAGED_END}"
    if not existing:
        return wrapped + "\n"
    span = _extract_managed_block(existing, filename=filename)
    if span is None:
        base = existing.rstrip("\n")
        return f"{base}\n\n{wrapped}\n"
    start, end = span
    return existing[:start] + wrapped + existing[end:]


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


def _render_instructions_body(adapter: HarnessAdapter) -> str:
    return render_template(
        _read_template("INSTRUCTIONS.md.tmpl"),
        {"AGENT_DIR": adapter.agent_dir, "INSTRUCTIONS_FILE": adapter.instructions_file},
    )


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

    return dict(sorted(managed.items()))


def _write_managed_file(target: Path, rel: str, content: bytes, agent_dir: str) -> None:
    dest = target / rel
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(content)
    prefix = f"{agent_dir}/"
    if rel.startswith(prefix) and rel.removeprefix(prefix) in EXECUTABLE_SUFFIXES:
        dest.chmod(0o755)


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
    if not isinstance(data.get("managed_files", {}), dict):
        raise ScaffoldError(f"Invalid {MANIFEST_NAME}: 'managed_files' must be a JSON object.")
    return data


def _write_manifest(
    target: Path,
    adapter: HarnessAdapter,
    instructions_block_hash: str,
    file_hashes: dict[str, str],
) -> None:
    payload = {
        "schema_version": SCHEMA_VERSION,
        "sdd4ml_version": __version__,
        "tool": adapter.name,
        "agent_dir": adapter.agent_dir,
        "instructions_file": adapter.instructions_file,
        "instructions_block_hash": instructions_block_hash,
        "managed_files": dict(sorted(file_hashes.items())),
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


def _update_instructions_file(
    target: Path,
    adapter: HarnessAdapter,
    *,
    previous_block_hash: str | None,
    force: bool,
    result: ActionResult,
) -> str:
    filename = adapter.instructions_file
    instructions_path = target / filename
    body = _render_instructions_body(adapter)
    wrapped = f"{MANAGED_START}\n{body.rstrip()}\n{MANAGED_END}"
    new_block_hash = sha256_bytes(wrapped.encode("utf-8"))

    if not instructions_path.exists():
        instructions_path.write_text(wrapped + "\n", encoding="utf-8")
        result.created.append(filename)
        return new_block_hash

    existing = instructions_path.read_text(encoding="utf-8")
    span = _extract_managed_block(existing, filename=filename)

    if filename == "CLAUDE.md" and span is None and existing.strip() == "@AGENTS.md":
        instructions_path.write_text(wrapped + "\n", encoding="utf-8")
        result.updated.append(filename)
        if (target / "AGENTS.md").exists():
            result.warnings.append(
                "CLAUDE.md now holds the sdd4ml instructions directly; "
                "legacy AGENTS.md can be removed if no longer needed."
            )
        return new_block_hash

    if span is not None and previous_block_hash is not None and not force:
        current_block = existing[span[0] : span[1]]
        if sha256_bytes(current_block.encode("utf-8")) != previous_block_hash:
            result.skipped.append(filename)
            result.warnings.append(
                f"Skipped {filename}: managed block was modified locally "
                "(pass --force to overwrite)."
            )
            return previous_block_hash

    merged = merge_managed_block(existing, body, filename=filename)
    if merged == existing:
        result.skipped.append(filename)
    else:
        instructions_path.write_text(merged, encoding="utf-8")
        result.updated.append(filename)
    return new_block_hash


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
    project_name: str | None = None,
    sync: bool = True,
    force: bool = False,
    on_status: Callable[[str], None] | None = None,
) -> ActionResult:
    """Initialize a DS project workspace in `target` for a single harness `tool`."""
    adapter = get_adapter(tool)
    target = target.resolve()
    target.mkdir(parents=True, exist_ok=True)

    if conflict := detect_conflicting_harness(target, adapter):
        raise ScaffoldError(conflict)

    manifest_path = target / MANIFEST_NAME
    if manifest_path.exists() and not force:
        raise ScaffoldError(
            f"Repository is already initialized for '{adapter.name}' (found {MANIFEST_NAME}). "
            "Run `sdd4ml update` to refresh managed files, or pass `--force` to re-initialize."
        )

    result = ActionResult(
        tool=adapter.name,
        agent_dir=adapter.agent_dir,
        instructions_file=adapter.instructions_file,
    )
    desired = collect_managed_files(adapter)
    file_hashes: dict[str, str] = {}

    for rel, content in desired.items():
        dest = target / rel
        existed = dest.exists()
        old_bytes = dest.read_bytes() if existed else None
        if not existed:
            _write_managed_file(target, rel, content, adapter.agent_dir)
            result.created.append(rel)
        elif old_bytes == content:
            result.skipped.append(rel)
        else:
            _write_managed_file(target, rel, content, adapter.agent_dir)
            result.updated.append(rel)
        file_hashes[rel] = sha256_bytes(content)

    instructions_block_hash = _update_instructions_file(
        target,
        adapter,
        previous_block_hash=None,
        force=force,
        result=result,
    )

    slug = sanitize_project_name(project_name or target.name)
    _scaffold_ds_files(target, adapter, slug, result)
    manifest_existed = manifest_path.exists()
    _write_manifest(target, adapter, instructions_block_hash, file_hashes)
    if manifest_existed:
        result.updated.append(MANIFEST_NAME)
    else:
        result.created.append(MANIFEST_NAME)

    if sync:
        _run_env_setup(target, result, on_status=on_status)
    else:
        result.env_status.append("skipped (--no-sync)")

    return result


def update_project(target: Path, *, force: bool = False) -> ActionResult:
    """Refresh managed harness files and instructions block without clobbering user edits."""
    target = target.resolve()
    manifest = _load_manifest(target)
    adapter = get_adapter(str(manifest["tool"]))

    if conflict := detect_conflicting_harness(target, adapter):
        raise ScaffoldError(conflict)

    old_hashes_raw = manifest.get("managed_files", {})
    old_hashes: dict[str, str] = (
        {str(k): str(v) for k, v in old_hashes_raw.items()}
        if isinstance(old_hashes_raw, dict)
        else {}
    )
    raw_prev_hash = manifest.get("instructions_block_hash") or manifest.get("agents_md_block_hash")
    prev_block_hash = str(raw_prev_hash) if isinstance(raw_prev_hash, str) else None

    result = ActionResult(
        tool=adapter.name,
        agent_dir=adapter.agent_dir,
        instructions_file=adapter.instructions_file,
    )
    desired = collect_managed_files(adapter)
    new_hashes: dict[str, str] = {}

    for rel, content in desired.items():
        dest = target / rel
        if not dest.exists():
            _write_managed_file(target, rel, content, adapter.agent_dir)
            result.created.append(rel)
            new_hashes[rel] = sha256_bytes(content)
            continue

        disk_bytes = dest.read_bytes()
        disk_hash = sha256_bytes(disk_bytes)
        if disk_bytes == content:
            result.skipped.append(rel)
            new_hashes[rel] = disk_hash
            continue

        if rel in old_hashes:
            if disk_hash != old_hashes[rel] and not force:
                result.skipped.append(rel)
                result.warnings.append(
                    f"Skipped locally modified file: {rel} (pass --force to overwrite)."
                )
                new_hashes[rel] = old_hashes[rel]
                continue
        elif not force:
            result.skipped.append(rel)
            result.warnings.append(
                f"Skipped unmanaged existing file: {rel} (pass --force to overwrite)."
            )
            continue

        _write_managed_file(target, rel, content, adapter.agent_dir)
        result.updated.append(rel)
        new_hashes[rel] = sha256_bytes(content)

    for rel, recorded_hash in sorted(old_hashes.items()):
        if rel in desired or rel == adapter.instructions_file:
            continue
        dest = target / rel
        if not dest.exists():
            continue
        disk_hash = sha256_bytes(dest.read_bytes())
        if disk_hash != recorded_hash and not force:
            result.warnings.append(
                f"Kept obsolete locally modified file: {rel} (pass --force to remove)."
            )
            new_hashes[rel] = recorded_hash
            continue
        dest.unlink()
        result.removed.append(rel)

    instructions_block_hash = _update_instructions_file(
        target,
        adapter,
        previous_block_hash=prev_block_hash,
        force=force,
        result=result,
    )
    _write_manifest(target, adapter, instructions_block_hash, new_hashes)
    return result


def _has_nbstripout_filter(target: Path) -> bool:
    git_exe = shutil.which("git")
    if not git_exe:
        return False
    proc = subprocess.run(
        [git_exe, "config", "--get", "filter.nbstripout.clean"],
        cwd=target,
        capture_output=True,
        text=True,
        check=False,
        timeout=5,
    )
    return proc.returncode == 0 and bool(proc.stdout.strip())


def _check_venv_tools(target: Path, report: DoctorReport) -> None:
    venv_bin = target / ".venv" / "bin"
    if not venv_bin.is_dir():
        report.warnings.append("Project `.venv` not found; run `uv sync`.")
        return
    missing = [
        tool
        for tool in VENV_TOOLS
        if not ((venv_bin / tool).is_file() and os.access(venv_bin / tool, os.X_OK))
    ]
    if missing:
        report.warnings.append(f"Missing `.venv` tools ({', '.join(missing)}); run `uv sync`.")
    else:
        report.ok.append(f"Project `.venv` tools present: {', '.join(VENV_TOOLS)}")


def _check_managed_integrity(
    target: Path, manifest: dict[str, object], adapter: HarnessAdapter, report: DoctorReport
) -> None:
    required_paths = [
        adapter.instructions_file,
        "pyproject.toml",
        "jupytext.toml",
        ".gitattributes",
        adapter.hook_config_rel,
        f"{adapter.agent_dir}/playbook/README.md",
        *(f"{adapter.agent_dir}/hooks/{h}" for h in CORE_HOOKS),
        *(f"{adapter.agent_dir}/tools/{t}" for t in CORE_TOOLS),
        *(f"{adapter.agent_dir}/skills/{s}/SKILL.md" for s in CORE_SKILLS),
    ]
    missing = [rel for rel in required_paths if not (target / rel).exists()]
    if missing:
        report.errors.append(f"Missing required files: {', '.join(missing)}")
    else:
        report.ok.append(f"Core {adapter.display_name} and DS workspace files present.")

    old_hashes_raw = manifest.get("managed_files", {})
    if isinstance(old_hashes_raw, dict):
        modified = [
            rel
            for rel, expected in sorted(old_hashes_raw.items())
            if (target / str(rel)).is_file()
            and sha256_bytes((target / str(rel)).read_bytes()) != str(expected)
        ]
        if modified:
            listed = ", ".join(modified[:5])
            extra = f" (+{len(modified) - 5} more)" if len(modified) > 5 else ""
            report.warnings.append(f"Locally modified managed files: {listed}{extra}")


def doctor_project(target: Path) -> DoctorReport:
    """Run read-only health checks on an sdd4ml-initialized repository."""
    target = target.resolve()
    try:
        manifest = _load_manifest(target)
    except ScaffoldError as exc:
        return DoctorReport(tool=None, errors=[str(exc)])

    try:
        adapter = get_adapter(str(manifest["tool"]))
    except ValueError as exc:
        return DoctorReport(tool=None, errors=[str(exc)])

    report = DoctorReport(tool=adapter.name)
    report.ok.append(f"Manifest valid: tool={adapter.name} ({adapter.agent_dir}/)")

    installed_ver = manifest.get("sdd4ml_version")
    if installed_ver != __version__:
        report.warnings.append(
            f"Project initialized with sdd4ml {installed_ver} (installed CLI is {__version__}); "
            "run `sdd4ml update` to refresh managed files."
        )

    if conflict := detect_conflicting_harness(target, adapter):
        report.errors.append(conflict)
    else:
        report.ok.append("Single-harness layout verified (no conflicting harness files).")

    _check_managed_integrity(target, manifest, adapter, report)

    for cmd in ("uv", "python3"):
        if shutil.which(cmd) is None:
            report.errors.append(f"Required system command not found on PATH: {cmd}")
        else:
            report.ok.append(f"System command available: {cmd}")

    _check_venv_tools(target, report)

    if (target / ".git").exists():
        if _has_nbstripout_filter(target):
            report.ok.append("Git nbstripout filter is configured.")
        else:
            report.warnings.append(
                "`nbstripout` git filter is not configured; run "
                "`uv run --no-sync nbstripout --install --attributes .gitattributes`."
            )
    else:
        report.warnings.append("Not a git repository yet; run `git init` to enable nbstripout.")

    return report
