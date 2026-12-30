#!/usr/bin/env python3
"""Convert Markdown report(s) to styled Word (.docx) documents using Pandoc.

Usage:
  uv run --no-sync python <agent-dir>/skills/report/scripts/to_docx.py \
    docs/reports/<NN-name>.md [...] [--reference-doc PATH] [--strict]
Requires `pypandoc-binary` (installed via `uv sync --group docs`).
"""

from __future__ import annotations

import argparse
import io
import os
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

_FENCE_RE = re.compile(r"^(?:```|~~~).*?^(?:```|~~~)", flags=re.M | re.S)
_IMAGE_RE = re.compile(r"!\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
_PANDOC_FORMAT = "markdown+pipe_tables+strikeout+task_lists+lists_without_preceding_blankline"
_W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_W = "{" + _W_NS + "}"
_HEADING_COLORS = {
    "Title": "18181B",
    "Heading1": "18181B",
    "Heading2": "18181B",
    "Heading3": "18181B",
    "Heading4": "18181B",
    "Subtitle": "B84A24",
}
_QUOTE_STYLES = {"Quote", "BlockText"}
_CODE_STYLES = {"SourceCode", "VerbatimChar"}


def _detect_project_root(md_path: Path) -> Path:
    resolved = md_path.resolve()
    for parent in [resolved.parent, *resolved.parent.parents]:
        if (parent / "pyproject.toml").exists() or (parent / ".git").exists():
            return parent
    return resolved.parent


def _resource_dirs(md_path: Path) -> list[Path]:
    dirs = [md_path.resolve().parent]
    root = _detect_project_root(md_path)
    if root not in dirs:
        dirs.append(root)
    return dirs


def find_missing_images(md_text: str, search_dirs: list[Path]) -> list[str]:
    """Return sorted unique local Markdown image paths that do not exist in `search_dirs`."""
    stripped = _FENCE_RE.sub("", md_text)
    missing: set[str] = set()
    for raw_target in _IMAGE_RE.findall(stripped):
        target = raw_target.strip("<>")
        if not target or target.startswith(("http://", "https://", "data:", "#")):
            continue
        p = Path(target)
        if p.is_absolute():
            if not p.is_file():
                missing.add(target)
            continue
        if not any((base / p).is_file() for base in search_dirs):
            missing.add(target)
    return sorted(missing)


def _register_xml_namespaces(xml_bytes: bytes) -> None:
    try:
        for _, (prefix, uri) in ET.iterparse(io.BytesIO(xml_bytes), events=("start-ns",)):
            ET.register_namespace(prefix, uri)
    except ET.ParseError:
        ET.register_namespace("w", _W_NS)


def _set_style_color(style_el: ET.Element, hex_color: str) -> None:
    rpr = style_el.find(f"{_W}rPr")
    if rpr is None:
        rpr = ET.SubElement(style_el, f"{_W}rPr")
    color = rpr.find(f"{_W}color")
    if color is None:
        color = ET.SubElement(rpr, f"{_W}color")
    color.set(f"{_W}val", hex_color)
    for theme_attr in (f"{_W}themeColor", f"{_W}themeShade", f"{_W}themeTint"):
        if theme_attr in color.attrib:
            del color.attrib[theme_attr]


def _set_code_font(style_el: ET.Element) -> None:
    rpr = style_el.find(f"{_W}rPr")
    if rpr is None:
        return
    rfonts = rpr.find(f"{_W}rFonts")
    if rfonts is None:
        return
    for attr in ("ascii", "hAnsi", "cs"):
        rfonts.set(f"{_W}{attr}", "Consolas")


def _set_quote_border(style_el: ET.Element) -> None:
    ppr = style_el.find(f"{_W}pPr")
    if ppr is None:
        return
    pbdr = ppr.find(f"{_W}pBdr")
    if pbdr is None:
        return
    left = pbdr.find(f"{_W}left")
    if left is not None:
        left.set(f"{_W}color", "B84A24")


def patch_reference_docx_styles(xml_bytes: bytes) -> bytes:
    """Restyle default Pandoc WordprocessingML `styles.xml` with clean editorial colors."""
    _register_xml_namespaces(xml_bytes)
    root = ET.fromstring(xml_bytes)
    for style_el in root.findall(f"{_W}style"):
        sid = style_el.get(f"{_W}styleId", "")
        if sid in _HEADING_COLORS:
            _set_style_color(style_el, _HEADING_COLORS[sid])
        elif sid in _QUOTE_STYLES:
            _set_quote_border(style_el)
        elif sid in _CODE_STYLES:
            _set_code_font(style_el)
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def _build_default_reference_docx(pandoc_exe: str, tmp_dir: Path) -> Path | None:
    try:
        proc = subprocess.run(
            [pandoc_exe, "--print-default-data-file", "reference.docx"],
            capture_output=True,
            check=False,
            timeout=15,
        )
        if proc.returncode != 0 or not proc.stdout:
            return None
        out_path = tmp_dir / "reference.docx"
        with (
            zipfile.ZipFile(io.BytesIO(proc.stdout), "r") as zin,
            zipfile.ZipFile(out_path, "w", compression=zipfile.ZIP_DEFLATED) as zout,
        ):
            for info in zin.infolist():
                data = zin.read(info.filename)
                if info.filename == "word/styles.xml":
                    data = patch_reference_docx_styles(data)
                zout.writestr(info, data)
        return out_path
    except (OSError, subprocess.SubprocessError, zipfile.BadZipFile, ET.ParseError):
        return None


def _resolve_reference_doc(
    md_path: Path, explicit: str | None, default_ref: Path | None
) -> Path | None:
    if explicit:
        return Path(explicit).resolve()
    local_ref = md_path.parent / "reference.docx"
    if local_ref.is_file():
        return local_ref
    return default_ref


def _convert_one(
    pypandoc: object,
    arg: str,
    *,
    reference_doc: str | None,
    default_ref: Path | None,
    strict: bool,
) -> bool:
    md_path = Path(arg).resolve()
    if not md_path.is_file():
        print(f"File not found: {arg}", file=sys.stderr)
        return False
    if md_path.suffix.lower() != ".md":
        print(f"Expected a .md file, got: {arg}", file=sys.stderr)
        return False
    search_dirs = _resource_dirs(md_path)
    try:
        md_text = md_path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        print(f"Failed to read {arg}: {exc}", file=sys.stderr)
        return False
    missing = find_missing_images(md_text, search_dirs)
    for img in missing:
        print(f"WARNING: {arg}: missing image {img}", file=sys.stderr)
    if strict and missing:
        return False

    resource_path = os.pathsep.join(str(d) for d in search_dirs)
    extra_args = [f"--resource-path={resource_path}"]
    ref_doc = _resolve_reference_doc(md_path, reference_doc, default_ref)
    if ref_doc is not None and ref_doc.is_file():
        extra_args.append(f"--reference-doc={ref_doc}")
    out_path = md_path.with_suffix(".docx")
    try:
        pypandoc.convert_file(  # type: ignore[attr-defined]
            str(md_path),
            "docx",
            format=_PANDOC_FORMAT,
            outputfile=str(out_path),
            extra_args=extra_args,
        )
    except (RuntimeError, OSError) as exc:
        print(f"Failed to convert {arg}: {exc}", file=sys.stderr)
        return False
    print(f"Exported: {out_path}")
    return True


def convert_reports(
    paths: list[str], *, reference_doc: str | None = None, strict: bool = False
) -> int:
    try:
        import pypandoc
    except ImportError:
        agent_dir = Path(__file__).resolve().parents[3].name
        print(
            "pypandoc-binary is not installed. Ask the user to run `uv sync --group docs` first, "
            f"then run `uv run --no-sync python {agent_dir}/skills/report/scripts/to_docx.py ...`.",
            file=sys.stderr,
        )
        return 1

    if reference_doc and not Path(reference_doc).is_file():
        print(f"Reference doc not found: {reference_doc}", file=sys.stderr)
        return 1

    failed = False
    with tempfile.TemporaryDirectory() as tmp:
        default_ref = (
            None
            if reference_doc
            else _build_default_reference_docx(pypandoc.get_pandoc_path(), Path(tmp))
        )
        for arg in paths:
            if not _convert_one(
                pypandoc,
                arg,
                reference_doc=reference_doc,
                default_ref=default_ref,
                strict=strict,
            ):
                failed = True
    return 1 if failed else 0


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description="Convert Markdown report(s) to styled Word (.docx) using Pandoc."
    )
    parser.add_argument("paths", nargs="+", help="Markdown report path(s) (.md)")
    parser.add_argument(
        "--reference-doc",
        default=None,
        help="Optional custom Pandoc .docx reference template (defaults to docs/reports/reference.docx or styled built-in).",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit non-zero if any referenced local image is missing.",
    )
    args = parser.parse_args(argv)
    sys.exit(convert_reports(args.paths, reference_doc=args.reference_doc, strict=args.strict))


if __name__ == "__main__":
    main()
