"""Fail if shipped content still uses internal build-process labels instead of normal engineering language.

Scans every file the zip would ship (`package_zip.collect()`): text files (md, py, json, jsonl, txt, csv, toml, ipynb, …) and
the extracted text of the docs PDFs and DOCX. A hit is a process label (numbered internal review rounds, numbered review items,
numbered review-fix ids, short iteration labels, old folder names), a planning label ("Part" followed by a letter A–E), or a
reference to the agent tooling or its workflow ids. No evidence file is exempt (the run labels stored in the early
iterations were relabelled to their current folder names by `scripts/relabel_history_runs.py`). Allowed on purpose:
- the tooling folder name only where it is excluded from the package (zip excludes, packaging and scan scripts, the
  shipped-files secret-scan test);
- this checker and the package validator themselves (they hold the patterns).

Usage: .venv/bin/python scripts/check_jargon.py [--authored-only]
  --authored-only  skip generated files (evidence/, the notebook, docs PDF/DOCX), which change only when their generators re-run
Exit 1 on any hit. Prints file, line and pattern only.
"""

import argparse
import re
import sys
from pathlib import Path

import _bootstrap  # noqa: F401
from finguard.config import ROOT

# Detection regex for internal process labels (the same regex used to inventory the tree before the cleanup). Literal words
# are split across adjacent string pieces so this file does not match its own pattern.
JARGON_RE = re.compile(
    r"(?i)\bsta" r"ge[ _-]?[123]\b|sta" r"ge[123]_|review fin" r"ding|non-blocking fin" r"ding|\bfinding [0-9]\b|\bR[1-6]\s*[–-]\s*R[1-6]\b"
    r"|fix(?:es)?\s+R[1-6]\b|\biter[ _-]?[1-9]\b|_iter[1-9]|eval_after_sta" r"ge2|review[_ ]fix|before_rev" r"iew|self-rev" r"iew"
    r"|build sta" r"ge")
# planning labels and agent-tooling references (tool names assembled so this file does not name them)
_TOOL_NAMES = ["Ki" + "ro", "Cla" + "ude"]
EXTRA_RE = re.compile(r"\bPart [A-E]\b|(?<!\w)\.agents\b|\bwf_[0-9a-f]{6,}|" + "|".join(rf"\b{n}\b" for n in _TOOL_NAMES))
TOOLING_RE = re.compile(r"(?<!\w)\.agents\b")

SELF = {"scripts/check_jargon.py", "scripts/validate_package.py"}
TOOLING_EXCLUDE_FILES = {"scripts/zip_excludes.txt", "scripts/package_zip.py", "scripts/scan_runtime_pii.py",
                         "tests/test_escalation_and_output_regressions.py"}
BINARY = (".png", ".jpg", ".jpeg", ".gif", ".db", ".sqlite", ".bin", ".pickle", ".zip")


def is_generated(rel: str) -> bool:
    return rel.startswith("evidence/") or rel.endswith((".ipynb", ".pdf", ".docx"))


def file_text(path: Path) -> str:
    suf = path.suffix.lower()
    if suf == ".pdf":
        from pypdf import PdfReader
        return "\n".join(pg.extract_text() or "" for pg in PdfReader(str(path)).pages)
    if suf == ".docx":
        from docx import Document
        d = Document(str(path))
        return "\n".join([x.text for x in d.paragraphs] + [c.text for t in d.tables for r in t.rows for c in r.cells])
    return path.read_text(encoding="utf-8", errors="replace")


def scan_text(rel: str, text: str) -> list[tuple[int, str]]:
    """(line number, matched text) for every disallowed label in one shipped file (path relative to the package root)."""
    if rel in SELF:
        return []
    hits = []
    for i, line in enumerate(text.splitlines(), 1):
        hits += [(i, m.group(0)) for m in JARGON_RE.finditer(line)]
        for m in EXTRA_RE.finditer(line):
            if TOOLING_RE.fullmatch(m.group(0)) and rel in TOOLING_EXCLUDE_FILES:
                continue
            hits.append((i, m.group(0)))
    return hits


def scan_tree(base: Path, rels: list[str], authored_only: bool = False) -> dict[str, list[tuple[int, str]]]:
    out = {}
    for rel in rels:
        if rel.lower().endswith(BINARY) or (authored_only and is_generated(rel)):
            continue
        try:
            text = file_text(base / rel)
        except Exception as exc:  # noqa: BLE001 - an unreadable file is reported, not skipped silently
            out[rel] = [(0, f"<unreadable: {type(exc).__name__}>")]
            continue
        hits = scan_text(rel, text)
        if hits:
            out[rel] = hits
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--authored-only", action="store_true", help="skip generated files (evidence/, notebook, docs PDF/DOCX)")
    a = ap.parse_args(argv)
    from package_zip import collect
    rels = collect()
    res = scan_tree(ROOT, rels, a.authored_only)
    scanned = sum(1 for r in rels if not r.lower().endswith(BINARY) and not (a.authored_only and is_generated(r)))
    n = sum(len(v) for v in res.values())
    print(f"jargon check ({'authored only' if a.authored_only else 'all shipped files'}): {scanned} files scanned, "
          f"{n} hits in {len(res)} files")
    for rel, hits in sorted(res.items()):
        for i, m in hits[:20]:
            print(f"  {rel}:{i}: {m}")
        if len(hits) > 20:
            print(f"  {rel}: … {len(hits) - 20} more")
    return 1 if res else 0


if __name__ == "__main__":
    sys.exit(main())
