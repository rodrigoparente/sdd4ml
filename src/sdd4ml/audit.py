"""Read-only pure-stdlib project audit dossier generator for sdd4ml."""

from __future__ import annotations

import json
import re
import shutil
import statistics
import subprocess
import sys
import time
from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from importlib.resources import files
from pathlib import Path
from typing import Any

DEFAULT_AUDIT_NAME = ".sdd4ml-audit.md"
MANIFEST_NAME = ".sdd4ml.json"
STALE_DRAFT_DAYS = 14
MAX_GIT_COMMITS = 50
MAX_GIT_TABLE_ROWS = 15

MAX_CONTEXT_CHARS = 4000
MAX_SPEC_COUNT = 6
MAX_SPEC_CHARS = 3000
MAX_NB_COUNT = 5
MAX_NB_CHARS = 4000
MAX_REPORT_COUNT = 4
MAX_REPORT_CHARS = 4500
MAX_DECK_COUNT = 3
MAX_DECK_CHARS = 4000

_COMMENT_RE = re.compile(r"<!--.*?-->", flags=re.S)
_OPEN_RE = re.compile(r"\[open(?::|\])", flags=re.IGNORECASE)
_TBD_RE = re.compile(r"\bTBD\b")
_FENCE_RE = re.compile(r"^(?:```|~~~).*?^(?:```|~~~)", flags=re.M | re.S)
_IMAGE_RE = re.compile(r"!\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
_HEADING_RE = re.compile(r"^(#{1,3})\s+(.+)$", flags=re.M)
_UNCHECKED_RE = re.compile(r"^\s*[-*]\s+\[ \]", flags=re.M)
_SKIP_DIRS = {"__pycache__", ".venv", "venv", ".ipynb_checkpoints"}
_IMAGE_MIMES = ("image/png", "image/jpeg", "image/svg+xml")
_POST_RUN_BOILERPLATE = (
    "verified interpretations belong post-run",
    "filled post-run",
    "question (`h#`)",
    "keep zero pre-baked",
)
_EVIDENCE_KEYS = (
    "bullets",
    "numbered",
    "text",
    "statement",
    "callout",
    "compare",
    "grid",
    "flow",
    "stats",
    "bars",
    "table",
    "code",
    "image",
    "images",
    "items",
)


@dataclass
class _Tools:
    common: Any
    ast_checks: Any
    check_notebook: Any
    nb_summary: Any
    deck: Any


@dataclass
class AuditSummary:
    project_name: str
    target_path: str
    harness: str = "not initialized"
    sdd4ml_version: str = "—"
    spec_counts: dict[str, int] = field(default_factory=dict)
    stale_drafts: int = 0
    notebook_count: int = 0
    notebook_warnings: int = 0
    notebook_errors: int = 0
    orphan_notebooks: int = 0
    src_file_count: int = 0
    src_warnings: int = 0
    report_count: int = 0
    deck_count: int = 0
    deck_warnings: int = 0
    git_commits: int = 0
    git_bypass_commits: int = 0


@dataclass
class AuditReport:
    summary: AuditSummary
    markdown: str


@dataclass
class _SpecInfo:
    path: Path
    rel: str
    stem: str
    status: str
    open_count: int
    proposed_count: int
    tbd_count: int
    has_checks: bool
    unchecked_boxes: int
    stale_draft: bool
    age_days: int
    has_notebook: bool
    has_report: bool
    text: str


@dataclass
class _NotebookInfo:
    stem: str
    py_path: Path | None
    ipynb_path: Path | None
    is_orphan: bool
    py_errors: list[str]
    py_warnings: list[str]
    md_cells: int
    code_cells: int
    max_code_lines: int
    median_code_lines: float
    max_consecutive_code: int
    has_post_run_findings: bool
    executed_cells: int
    total_ipynb_code: int
    out_of_order: bool
    error_cells: int
    inline_images: int
    saved_figures: list[str]
    snapshot: str


@dataclass
class _ReportInfo:
    path: Path
    rel: str
    words: int
    headings: list[str]
    image_count: int
    missing_images: list[str]
    text: str


@dataclass
class _DeckInfo:
    path: Path
    rel: str
    warnings: list[str]
    titles: list[str]
    slide_count: int
    digest: str


@dataclass
class _GitCommit:
    sha: str
    date: str
    subject: str
    files: list[str]


@dataclass
class _GitInfo:
    available: bool
    commits: list[_GitCommit] = field(default_factory=list)
    bypass_commits: int = 0
    spec_churn_commits: int = 0
    top_files: list[tuple[str, int]] = field(default_factory=list)
    note: str = ""


def _load_tools() -> _Tools:
    """Import bundled pure-Python helpers from package assets."""
    assets = Path(__file__).resolve().parent / "assets"
    for rel in ("hooks", "tools", "skills/presentation/scripts"):
        p = str(assets / rel)
        if p not in sys.path:
            sys.path.insert(0, p)
    import ast_checks
    import check_notebook
    import common
    import deck
    import nb_summary

    return _Tools(
        common=common,
        ast_checks=ast_checks,
        check_notebook=check_notebook,
        nb_summary=nb_summary,
        deck=deck,
    )


def _read_rubric() -> str:
    return (
        files("sdd4ml")
        .joinpath("assets", "templates", "audit_rubric.md")
        .read_text(encoding="utf-8")
        .strip()
    )


def _safe_read_text(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def _clip(text: str, limit: int) -> str:
    cleaned = text.strip()
    if len(cleaned) <= limit:
        return cleaned
    return f"{cleaned[:limit]}\n... [truncated, {len(cleaned)} chars total]"


def _escape_cell(value: str) -> str:
    return value.replace("|", "\\|").replace("\n", " ").strip()


def _iter_files(directory: Path, pattern: str) -> list[Path]:
    if not directory.is_dir():
        return []
    out: list[Path] = []
    for path in sorted(directory.rglob(pattern)):
        rel_parts = path.relative_to(directory).parts
        if path.is_file() and not any(part in _SKIP_DIRS for part in rel_parts):
            out.append(path)
    return out


def _read_manifest(target: Path) -> tuple[str, str]:
    manifest = target / MANIFEST_NAME
    if not manifest.is_file():
        return ("not initialized", "—")
    raw = _safe_read_text(manifest)
    if raw is None:
        return ("unknown (unreadable)", "—")
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return ("unknown (invalid JSON)", "—")
    if not isinstance(data, dict):
        return ("unknown", "—")
    tool = str(data.get("tool") or "unknown")
    version = str(data.get("sdd4ml_version") or "—")
    return (tool, version)


def _has_nonempty_checks(stripped_text: str) -> bool:
    in_checks = False
    for raw in stripped_text.splitlines():
        line = raw.strip()
        if line.startswith("## "):
            if in_checks:
                return False
            in_checks = line[3:].strip().lower() == "checks"
            continue
        if in_checks and line:
            return True
    return False


def _collect_specs(target: Path, common: Any) -> tuple[str | None, list[_SpecInfo]]:
    context_path = target / "specs" / "context.md"
    context_text = _safe_read_text(context_path) if context_path.is_file() else None
    specs_dir = target / "specs"
    if not specs_dir.is_dir():
        return context_text, []

    now = time.time()
    specs: list[_SpecInfo] = []
    for path in sorted(specs_dir.glob("*.md")):
        if not common.SPEC_FILE_RE.match(path.name):
            continue
        text = _safe_read_text(path)
        if text is None:
            continue
        status = common.parse_spec_status(text) or "missing"
        stripped = _COMMENT_RE.sub("", text)
        age_days = max(0, int((now - path.stat().st_mtime) // 86400))
        stem = path.stem
        has_nb = (target / "notebooks" / "py" / f"{stem}.py").is_file() or (
            target / "notebooks" / f"{stem}.ipynb"
        ).is_file()
        has_report = (target / "docs" / "reports" / f"{stem}.md").is_file()
        specs.append(
            _SpecInfo(
                path=path,
                rel=path.relative_to(target).as_posix(),
                stem=stem,
                status=status,
                open_count=len(_OPEN_RE.findall(stripped)),
                proposed_count=stripped.count("*(proposed)*"),
                tbd_count=len(_TBD_RE.findall(stripped)),
                has_checks=_has_nonempty_checks(stripped),
                unchecked_boxes=len(_UNCHECKED_RE.findall(stripped)),
                stale_draft=(status == "draft" and age_days > STALE_DRAFT_DAYS),
                age_days=age_days,
                has_notebook=has_nb,
                has_report=has_report,
                text=text,
            )
        )
    return context_text, specs


def _is_substantive_post_run_md(lines: list[str]) -> bool:
    raw = "\n".join(ln.lstrip("#").strip() for ln in lines)
    text = raw.strip()
    if len(text) < 40:
        return False
    low = text.lower()
    if any(marker in low for marker in _POST_RUN_BOILERPLATE):
        return False
    return not low.startswith(("**question", "question:"))


def _analyze_py_cells(cells: list[tuple[str, list[str]]]) -> tuple[int, int, int, float, int, bool]:
    md_cells = 0
    code_lengths: list[int] = []
    streak = 0
    max_streak = 0
    seen_code = False
    post_run_md = False

    for kind, lines in cells:
        if kind == "code":
            seen_code = True
            code_lengths.append(len(lines))
            streak += 1
            max_streak = max(max_streak, streak)
        elif kind == "md":
            md_cells += 1
            streak = 0
            if seen_code and _is_substantive_post_run_md(lines):
                post_run_md = True

    max_lines = max(code_lengths, default=0)
    median_lines = float(statistics.median(code_lengths)) if code_lengths else 0.0
    return md_cells, len(code_lengths), max_lines, median_lines, max_streak, post_run_md


def _count_cell_outputs(outputs: list[Any]) -> tuple[int, int]:
    """Return `(error_count, inline_image_count)` for one notebook cell's outputs."""
    errors = inline_images = 0
    for out in outputs:
        if not isinstance(out, dict):
            continue
        if out.get("output_type") == "error":
            errors += 1
        data = out.get("data")
        if isinstance(data, dict) and any(m in data for m in _IMAGE_MIMES):
            inline_images += 1
    return errors, inline_images


def _inspect_ipynb(ipynb_path: Path | None) -> tuple[int, int, bool, int, int]:
    """Return `(executed, total_code, out_of_order, error_cells, inline_images)`."""
    if ipynb_path is None or not ipynb_path.is_file():
        return (0, 0, False, 0, 0)
    raw = _safe_read_text(ipynb_path)
    if raw is None:
        return (0, 0, False, 0, 0)
    try:
        nb = json.loads(raw)
    except json.JSONDecodeError:
        return (0, 0, False, 0, 0)
    cells = nb.get("cells") if isinstance(nb, dict) else None
    if not isinstance(cells, list):
        return (0, 0, False, 0, 0)

    executed = total = errors = inline_images = 0
    counts: list[int] = []
    for cell in cells:
        if not isinstance(cell, dict) or cell.get("cell_type") != "code":
            continue
        total += 1
        ec = cell.get("execution_count")
        outputs = cell.get("outputs") or []
        if ec is not None or outputs:
            executed += 1
        if isinstance(ec, int):
            counts.append(ec)
        c_err, c_img = _count_cell_outputs(outputs)
        errors += c_err
        inline_images += c_img
    out_of_order = bool(counts) and (counts != sorted(counts) or len(set(counts)) != len(counts))
    return (executed, total, out_of_order, errors, inline_images)


def _py_digest(cells: list[tuple[str, list[str]]]) -> str:
    parts: list[str] = []
    for idx, (kind, lines) in enumerate(cells):
        if kind == "md":
            body = "\n".join(ln.removeprefix("# ").removeprefix("#") for ln in lines)
            parts.append(f"[md {idx}]\n{body}")
        elif kind == "code" and lines:
            parts.append(f"[code {idx}] {lines[0]} ... ({len(lines)} lines)")
    return "\n\n".join(parts)


def _collect_notebooks(
    target: Path, spec_stems: set[str], tools: _Tools
) -> tuple[list[_NotebookInfo], list[str]]:
    py_map = {p.stem: p for p in _iter_files(target / "notebooks" / "py", "*.py")}
    ipynb_map = {
        p.stem: p
        for p in _iter_files(target / "notebooks", "*.ipynb")
        if "py" not in p.relative_to(target / "notebooks").parts
    }
    fig_dir = target / "docs" / "figures"
    all_figs = (
        sorted(p.relative_to(target).as_posix() for p in fig_dir.glob("*.png"))
        if fig_dir.is_dir()
        else []
    )
    notebooks: list[_NotebookInfo] = []
    for stem in sorted(set(py_map) | set(ipynb_map)):
        py_path = py_map.get(stem)
        ipynb_path = ipynb_map.get(stem)
        py_errs: list[str] = []
        py_warns: list[str] = []
        cells: list[tuple[str, list[str]]] = []
        if py_path is not None and (py_text := _safe_read_text(py_path)) is not None:
            py_errs, py_warns = tools.check_notebook.problems_in(py_text, str(py_path), root=target)
            cells = tools.check_notebook.parse_cells(py_text)

        md_c, code_c, max_l, med_l, max_stk, post_md = _analyze_py_cells(cells)
        exe_c, tot_c, ooo, err_c, in_img = _inspect_ipynb(ipynb_path)
        saved_figs = [f for f in all_figs if Path(f).name.startswith(f"{stem}_")]
        snapshot = ""
        if ipynb_path is not None:
            try:
                snapshot = tools.nb_summary.summarize_notebook(
                    str(ipynb_path), show_code=False, limit=600
                )
            except (OSError, json.JSONDecodeError, ValueError, UnicodeDecodeError) as exc:
                snapshot = f"(Could not summarize {ipynb_path.name}: {exc})"
        elif cells:
            snapshot = _py_digest(cells)

        notebooks.append(
            _NotebookInfo(
                stem=stem,
                py_path=py_path,
                ipynb_path=ipynb_path,
                is_orphan=(stem not in spec_stems),
                py_errors=py_errs,
                py_warnings=py_warns,
                md_cells=md_c,
                code_cells=code_c,
                max_code_lines=max_l,
                median_code_lines=med_l,
                max_consecutive_code=max_stk,
                has_post_run_findings=post_md,
                executed_cells=exe_c,
                total_ipynb_code=tot_c,
                out_of_order=ooo,
                error_cells=err_c,
                inline_images=in_img,
                saved_figures=saved_figs,
                snapshot=snapshot,
            )
        )
    return notebooks, all_figs


def _collect_src_and_tests(
    target: Path, ast_checks: Any
) -> tuple[list[tuple[str, int]], list[str], list[tuple[str, int]]]:
    src_files: list[tuple[str, int]] = []
    warnings: list[str] = []
    for path in _iter_files(target / "src", "*.py"):
        text = _safe_read_text(path)
        if text is None:
            continue
        rel = path.relative_to(target).as_posix()
        src_files.append((rel, len(text.splitlines())))
        for msg in ast_checks.check_python_source(text, include_src_checks=True):
            warnings.append(f"{rel}: {msg}")

    test_files: list[tuple[str, int]] = []
    for path in _iter_files(target / "tests", "*.py"):
        text = _safe_read_text(path)
        if text is None:
            continue
        test_files.append((path.relative_to(target).as_posix(), len(text.splitlines())))
    return src_files, warnings, test_files


def _find_missing_report_images(md_text: str, search_dirs: list[Path]) -> tuple[int, list[str]]:
    stripped = _FENCE_RE.sub("", md_text)
    total = 0
    missing: set[str] = set()
    for raw_target in _IMAGE_RE.findall(stripped):
        img = raw_target.strip("<>")
        if not img or img.startswith(("http://", "https://", "data:", "#")):
            continue
        total += 1
        p = Path(img)
        if p.is_absolute():
            if not p.is_file():
                missing.add(img)
        elif not any((base / p).is_file() for base in search_dirs):
            missing.add(img)
    return total, sorted(missing)


def _collect_reports(target: Path) -> list[_ReportInfo]:
    reports: list[_ReportInfo] = []
    for path in _iter_files(target / "docs" / "reports", "*.md"):
        text = _safe_read_text(path)
        if text is None:
            continue
        search_dirs = [path.resolve().parent, target]
        img_count, missing = _find_missing_report_images(text, search_dirs)
        headings = [f"{m.group(1)} {m.group(2).strip()}" for m in _HEADING_RE.finditer(text)]
        reports.append(
            _ReportInfo(
                path=path,
                rel=path.relative_to(target).as_posix(),
                words=len(text.split()),
                headings=headings,
                image_count=img_count,
                missing_images=missing,
                text=text,
            )
        )
    return reports


def _summarize_slide_evidence(slide: dict[str, Any]) -> str:
    keys = [k for k in _EVIDENCE_KEYS if k in slide]
    parts: list[str] = []
    if keys:
        parts.append(f"evidence: {', '.join(keys)}")
    if sub := str(slide.get("subtitle") or "").strip():
        parts.append(f"subtitle: {sub}")
    for key in ("bullets", "numbered"):
        items = slide.get(key)
        if isinstance(items, list):
            preview = "; ".join(
                (str(it.get("text", "")) if isinstance(it, dict) else str(it)) for it in items[:4]
            )
            if preview:
                parts.append(f"{key}: {_clip(preview, 220)}")
    if isinstance(txt := slide.get("text"), str) and txt.strip():
        parts.append(f"text: {_clip(txt, 220)}")
    if isinstance(notes := slide.get("notes"), str) and notes.strip():
        parts.append(f"notes: {_clip(notes, 180)}")
    return " | ".join(parts)


def _format_deck_digest(spec: dict[str, Any]) -> tuple[list[str], str]:
    slides = spec.get("slides") if isinstance(spec.get("slides"), list) else []
    cover_title = str(spec.get("title") or "(untitled)")
    titles = [f"1. [cover] {cover_title}"]
    lines = [f"- **Slide 1 (`cover`)**: {cover_title}"]
    if sub := str(spec.get("subtitle") or "").strip():
        lines.append(f"  - subtitle: {sub}")
    for idx, slide in enumerate(slides, 2):
        if not isinstance(slide, dict):
            continue
        stype = str(slide.get("type") or "content")
        title = str(slide.get("title") or f"({stype})")
        titles.append(f"{idx}. [{stype}] {title}")
        detail = _summarize_slide_evidence(slide)
        lines.append(f"- **Slide {idx} (`{stype}`)**: {title}")
        if detail:
            lines.append(f"  - {detail}")
    return titles, "\n".join(lines)


def _collect_decks(target: Path, deck_mod: Any) -> tuple[list[_DeckInfo], list[str]]:
    json_paths = _iter_files(target / "docs" / "presentations" / "json", "*.json")
    pptx_paths = _iter_files(target / "docs" / "presentations", "*.pptx")
    json_stems = {p.stem for p in json_paths}
    unpaired_pptx = [
        p.relative_to(target).as_posix() for p in pptx_paths if p.stem not in json_stems
    ]
    decks: list[_DeckInfo] = []
    for path in json_paths:
        rel = path.relative_to(target).as_posix()
        raw = _safe_read_text(path)
        if raw is None:
            decks.append(_DeckInfo(path, rel, ["Unreadable JSON file"], [], 0, ""))
            continue
        try:
            spec = json.loads(raw)
        except json.JSONDecodeError as exc:
            decks.append(_DeckInfo(path, rel, [f"Invalid JSON: {exc}"], [], 0, ""))
            continue
        if not isinstance(spec, dict):
            decks.append(_DeckInfo(path, rel, ["Expected JSON object at top level"], [], 0, ""))
            continue
        warnings = deck_mod.check(spec, base=path.parent)
        titles, digest = _format_deck_digest(spec)
        decks.append(_DeckInfo(path, rel, warnings, titles, len(titles), digest))
    return decks, unpaired_pptx


def _parse_git_log(stdout: str) -> list[_GitCommit]:
    commits: list[_GitCommit] = []
    current: _GitCommit | None = None
    for raw in stdout.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("COMMIT|"):
            parts = line.split("|", 3)
            if len(parts) == 4:
                current = _GitCommit(sha=parts[1], date=parts[2], subject=parts[3], files=[])
                commits.append(current)
        elif current is not None:
            current.files.append(line)
    return commits


def _collect_git(target: Path) -> _GitInfo:
    if not (target / ".git").exists():
        return _GitInfo(available=False, note="No `.git` repository detected.")
    git_exe = shutil.which("git")
    if git_exe is None:
        return _GitInfo(available=False, note="`git` executable not found on PATH.")
    try:
        proc = subprocess.run(
            [
                git_exe,
                "log",
                f"-n{MAX_GIT_COMMITS}",
                "--name-only",
                "--pretty=format:COMMIT|%h|%cs|%s",
            ],
            cwd=target,
            capture_output=True,
            text=True,
            check=False,
            timeout=10,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return _GitInfo(available=False, note=f"Could not read git log: {exc}")
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout).strip() or "empty repository"
        return _GitInfo(available=False, note=f"Git log unavailable ({detail}).")

    commits = _parse_git_log(proc.stdout)
    file_counts: Counter[str] = Counter()
    spec_touches: Counter[str] = Counter()
    bypass = 0
    for c in commits:
        has_code = any(f.startswith(("notebooks/", "src/")) for f in c.files)
        has_spec = any(f.startswith("specs/") for f in c.files)
        if has_code and not has_spec:
            bypass += 1
        for f in c.files:
            file_counts[f] += 1
            if f.startswith("specs/") and f.endswith(".md"):
                spec_touches[f] += 1
    spec_churn = sum(1 for count in spec_touches.values() if count > 1)
    return _GitInfo(
        available=True,
        commits=commits,
        bypass_commits=bypass,
        spec_churn_commits=spec_churn,
        top_files=file_counts.most_common(5),
    )


def _select_recent(items: list[Any], path_getter: Any, limit: int) -> tuple[list[Any], list[Any]]:
    ranked = sorted(
        items,
        key=lambda item: p.stat().st_mtime if (p := path_getter(item)) and p.exists() else 0.0,
        reverse=True,
    )
    return ranked[:limit], ranked[limit:]


def _touched_areas(files_list: list[str]) -> str:
    areas: list[str] = []
    for prefix, label in (
        ("specs/", "specs"),
        ("notebooks/", "notebooks"),
        ("src/", "src"),
        ("tests/", "tests"),
        ("docs/", "docs"),
    ):
        if any(f.startswith(prefix) for f in files_list):
            areas.append(label)
    return ", ".join(areas) if areas else "other"


def _render_specs_section(specs: list[_SpecInfo]) -> list[str]:
    lines = ["### Specs"]
    if not specs:
        lines.append("No numbered specs found under `specs/`.")
        return lines
    lines.extend(
        [
            "| Spec | Status | Age (d) | Open / Proposed / TBD | Checks | Unchecked `[ ]` | Paired |",
            "|---|---|---:|---|---|---|---|",
        ]
    )
    for s in specs:
        status_label = f"{s.status} (stale)" if s.stale_draft else s.status
        paired = []
        if s.has_notebook:
            paired.append("nb")
        if s.has_report:
            paired.append("report")
        lines.append(
            f"| `{s.rel}` | {status_label} | {s.age_days} | "
            f"{s.open_count} / {s.proposed_count} / {s.tbd_count} | "
            f"{'yes' if s.has_checks else 'missing'} | {s.unchecked_boxes} | "
            f"{', '.join(paired) if paired else '—'} |"
        )
    return lines


def _render_notebooks_section(notebooks: list[_NotebookInfo]) -> list[str]:
    lines = ["### Notebooks"]
    if not notebooks:
        lines.append("No notebooks found under `notebooks/`.")
        return lines
    lines.extend(
        [
            "| Notebook | Orphan | Cells (md/code) | Code len (med/max) | Max code streak | "
            "Post-run md | Run / OOO / Err | Figs (saved/inline) | Checks (err/warn) |",
            "|---|---|---|---|---:|---|---|---|---|",
        ]
    )
    for nb in notebooks:
        run_info = f"{nb.executed_cells}/{nb.total_ipynb_code}" if nb.ipynb_path else "no .ipynb"
        if nb.ipynb_path and nb.out_of_order:
            run_info += " / OOO"
        if nb.ipynb_path and nb.error_cells:
            run_info += f" / {nb.error_cells} err"
        lines.append(
            f"| `{nb.stem}` | {'yes' if nb.is_orphan else 'no'} | "
            f"{nb.md_cells}/{nb.code_cells} | {nb.median_code_lines:.0f}/{nb.max_code_lines} | "
            f"{nb.max_consecutive_code} | {'yes' if nb.has_post_run_findings else 'no'} | "
            f"{run_info} | {len(nb.saved_figures)}/{nb.inline_images} | "
            f"{len(nb.py_errors)}/{len(nb.py_warnings)} |"
        )
    issues: list[str] = []
    for nb in notebooks:
        issues.extend(f"- `{nb.stem}` **ERROR**: {e}" for e in nb.py_errors)
        issues.extend(f"- `{nb.stem}` WARNING: {w}" for w in nb.py_warnings)
    if issues:
        lines.extend(["", "**Notebook check findings:**", *issues])
    return lines


def _render_src_and_comms_checks(
    src_files: list[tuple[str, int]],
    src_warnings: list[str],
    test_files: list[tuple[str, int]],
    reports: list[_ReportInfo],
    decks: list[_DeckInfo],
    unpaired_pptx: list[str],
) -> list[str]:
    lines = ["### Source & Tests"]
    if src_files:
        total_lines = sum(n for _, n in src_files)
        lines.append(f"- `src/`: {len(src_files)} file(s), {total_lines} lines")
    else:
        lines.append("- `src/`: none")
    if test_files:
        test_lines = sum(n for _, n in test_files)
        lines.append(f"- `tests/`: {len(test_files)} file(s), {test_lines} lines")
    else:
        lines.append("- `tests/`: none")
    if src_warnings:
        lines.append("- **AST warnings:**")
        lines.extend(f"  - {w}" for w in src_warnings)
    else:
        lines.append("- AST warnings: 0")

    lines.extend(["", "### Reports & Presentations"])
    if reports:
        for r in reports:
            miss = f" (missing: {', '.join(r.missing_images)})" if r.missing_images else ""
            lines.append(f"- Report `{r.rel}`: {r.words} words, {r.image_count} image ref(s){miss}")
    else:
        lines.append("- Reports: none")
    if decks:
        for d in decks:
            lines.append(f"- Deck `{d.rel}`: {d.slide_count} slides, {len(d.warnings)} warning(s)")
            lines.extend(f"  - {w}" for w in d.warnings[:15])
            if len(d.warnings) > 15:
                lines.append(f"  - ... +{len(d.warnings) - 15} more warnings")
    else:
        lines.append("- JSON decks: none")
    if unpaired_pptx:
        lines.append(
            f"- Unpaired `.pptx` (no JSON source): {', '.join(f'`{p}`' for p in unpaired_pptx)}"
        )
    return lines


def _render_git_section(git_info: _GitInfo) -> list[str]:
    lines = ["### Git Workflow Signals"]
    if not git_info.available:
        lines.append(git_info.note)
        return lines
    lines.append(f"- Commits scanned: {len(git_info.commits)}")
    lines.append(
        f"- Commits touching `notebooks/` or `src/` without `specs/`: {git_info.bypass_commits}"
    )
    lines.append(f"- Specs modified in more than 1 commit: {git_info.spec_churn_commits}")
    if git_info.top_files:
        top = ", ".join(f"`{path}` ({count}×)" for path, count in git_info.top_files)
        lines.append(f"- Most frequently changed files: {top}")
    if git_info.commits:
        lines.extend(["", "| Date | Hash | Areas | Subject |", "|---|---|---|---|"])
        for c in git_info.commits[:MAX_GIT_TABLE_ROWS]:
            lines.append(
                f"| {c.date} | `{c.sha}` | {_touched_areas(c.files)} | {_escape_cell(c.subject)} |"
            )
    return lines


def _render_spec_snapshots(context_text: str | None, specs: list[_SpecInfo]) -> list[str]:
    lines = ["### `specs/context.md`"]
    if context_text is not None:
        lines.extend(["```markdown", _clip(context_text, MAX_CONTEXT_CHARS), "```"])
    else:
        lines.append("_Absent._")
    kept, omitted = _select_recent(specs, lambda s: s.path, MAX_SPEC_COUNT)
    lines.extend(["", "### Specs Snapshots"])
    if not kept:
        lines.append("_None._")
    for s in kept:
        lines.extend(
            [f"#### `{s.rel}` ({s.status})", "```markdown", _clip(s.text, MAX_SPEC_CHARS), "```"]
        )
    if omitted:
        listed = ", ".join(f"`{s.rel}` ({s.status})" for s in omitted)
        lines.append(f"_Omitted older specs ({len(omitted)}): {listed}_")
    return lines


def _render_notebook_snapshots(notebooks: list[_NotebookInfo], all_figs: list[str]) -> list[str]:
    kept, omitted = _select_recent(notebooks, lambda n: n.ipynb_path or n.py_path, MAX_NB_COUNT)
    lines = ["### Notebook Summaries"]
    if not kept:
        lines.append("_None._")
    for nb in kept:
        body = _clip(nb.snapshot, MAX_NB_CHARS) if nb.snapshot else "_No readable content._"
        lines.extend([f"#### `{nb.stem}`", "```text", body, "```"])
    if omitted:
        listed = ", ".join(f"`{n.stem}`" for n in omitted)
        lines.append(f"_Omitted older notebooks ({len(omitted)}): {listed}_")
    if all_figs:
        lines.extend(
            ["", f"**Saved figures (`docs/figures/`, pixels not embedded):** {len(all_figs)}"]
        )
        lines.extend(f"- `{fig}`" for fig in all_figs[:30])
        if len(all_figs) > 30:
            lines.append(f"- ... +{len(all_figs) - 30} more")
    return lines


def _render_report_snapshots(reports: list[_ReportInfo]) -> list[str]:
    kept, omitted = _select_recent(reports, lambda r: r.path, MAX_REPORT_COUNT)
    lines = ["### Report Snapshots"]
    if not kept:
        lines.append("_None._")
    for r in kept:
        lines.extend([f"#### `{r.rel}`", "```markdown", _clip(r.text, MAX_REPORT_CHARS), "```"])
    if omitted:
        listed = ", ".join(f"`{r.rel}`" for r in omitted)
        lines.append(f"_Omitted older reports ({len(omitted)}): {listed}_")
    return lines


def _render_deck_snapshots(decks: list[_DeckInfo]) -> list[str]:
    kept, omitted = _select_recent(decks, lambda d: d.path, MAX_DECK_COUNT)
    lines = ["### Presentation Slide Titles & Digests"]
    if not kept:
        lines.append("_None._")
    for d in kept:
        lines.append(f"#### `{d.rel}`")
        if d.titles:
            lines.append("**Slide titles in sequence (Horizontal Title Test):**")
            lines.extend(f"- {t}" for t in d.titles)
        if d.digest:
            lines.extend(["", _clip(d.digest, MAX_DECK_CHARS)])
    if omitted:
        listed = ", ".join(f"`{d.rel}`" for d in omitted)
        lines.append(f"_Omitted older decks ({len(omitted)}): {listed}_")
    return lines


def _render_artifact_snapshots(
    context_text: str | None,
    specs: list[_SpecInfo],
    notebooks: list[_NotebookInfo],
    all_figs: list[str],
    reports: list[_ReportInfo],
    decks: list[_DeckInfo],
) -> list[str]:
    return [
        "## Artifact Snapshots",
        "",
        *_render_spec_snapshots(context_text, specs),
        "",
        *_render_notebook_snapshots(notebooks, all_figs),
        "",
        *_render_report_snapshots(reports),
        "",
        *_render_deck_snapshots(decks),
    ]


def audit_project(target: Path) -> AuditReport:
    """Collect read-only audit facts and build a self-contained Markdown dossier."""
    resolved = target.resolve()
    if not resolved.is_dir():
        raise FileNotFoundError(f"Audit target is not a directory: {target}")

    tools = _load_tools()
    harness, version = _read_manifest(resolved)
    context_text, specs = _collect_specs(resolved, tools.common)
    spec_stems = {s.stem for s in specs}
    notebooks, all_figs = _collect_notebooks(resolved, spec_stems, tools)
    src_files, src_warnings, test_files = _collect_src_and_tests(resolved, tools.ast_checks)
    reports = _collect_reports(resolved)
    decks, unpaired_pptx = _collect_decks(resolved, tools.deck)
    git_info = _collect_git(resolved)
    research_count = len(_iter_files(resolved / "docs" / "research", "*.md"))

    spec_counts = dict(Counter(s.status for s in specs))
    summary = AuditSummary(
        project_name=resolved.name,
        target_path=str(resolved),
        harness=harness,
        sdd4ml_version=version,
        spec_counts=spec_counts,
        stale_drafts=sum(1 for s in specs if s.stale_draft),
        notebook_count=len(notebooks),
        notebook_warnings=sum(len(n.py_warnings) for n in notebooks),
        notebook_errors=sum(len(n.py_errors) for n in notebooks),
        orphan_notebooks=sum(1 for n in notebooks if n.is_orphan),
        src_file_count=len(src_files),
        src_warnings=len(src_warnings),
        report_count=len(reports),
        deck_count=len(decks),
        deck_warnings=sum(len(d.warnings) for d in decks),
        git_commits=len(git_info.commits),
        git_bypass_commits=git_info.bypass_commits,
    )

    spec_breakdown = ", ".join(f"{k}={v}" for k, v in sorted(spec_counts.items())) or "none"
    parts: list[str] = [
        _read_rubric(),
        "",
        "---",
        "",
        f"# Project Audit Dossier: {resolved.name}",
        "",
        "| Field | Value |",
        "|---|---|",
        f"| Path | `{resolved}` |",
        f"| Audit date | {date.today().isoformat()} |",
        f"| Harness / sdd4ml | {harness} ({version}) |",
        f"| Specs | {len(specs)} ({spec_breakdown}; stale drafts={summary.stale_drafts}) |",
        f"| `specs/context.md` | {'present' if context_text is not None else 'absent'} |",
        f"| Notebooks | {len(notebooks)} (orphans={summary.orphan_notebooks}, errors={summary.notebook_errors}, warnings={summary.notebook_warnings}) |",
        f"| `src/` / `tests/` | {len(src_files)} / {len(test_files)} files (src AST warnings={summary.src_warnings}) |",
        f"| Docs | {len(reports)} report(s), {len(decks)} JSON deck(s), {len(all_figs)} figure(s), {research_count} research brief(s) |",
        "",
        "## Deterministic Checks & Friction Signals",
        "",
        *_render_specs_section(specs),
        "",
        *_render_notebooks_section(notebooks),
        "",
        *_render_src_and_comms_checks(
            src_files, src_warnings, test_files, reports, decks, unpaired_pptx
        ),
        "",
        *_render_git_section(git_info),
        "",
        *_render_artifact_snapshots(context_text, specs, notebooks, all_figs, reports, decks),
        "",
    ]
    return AuditReport(summary=summary, markdown="\n".join(parts))


def write_audit(target: Path, out_path: Path | None = None) -> tuple[AuditReport, Path]:
    """Generate an audit dossier for `target` and write it to `out_path` (or default filename)."""
    report = audit_project(target)
    dest = out_path.resolve() if out_path is not None else target.resolve() / DEFAULT_AUDIT_NAME
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(report.markdown, encoding="utf-8")
    return report, dest
