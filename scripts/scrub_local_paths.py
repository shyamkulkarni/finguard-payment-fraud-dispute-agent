"""Deterministic scrub of this machine's identifiers from evidence that is not regenerated (and the notebook outputs).

Applies `_bootstrap.sanitize_local` (project root → `<project_root>`, home directory → `~`, OS username → `<user>`) to every
text file under evidence/ and to the notebook. Only those strings change: the script asserts that the sequence of numbers in
each file is identical before and after, so no metric, count, latency or hash can move. Generators that capture subprocess
output (pytest, lsof, server logs) already sanitize at write time; this script covers files written before that.
Idempotent. Prints file names and replacement counts only.

Usage: .venv/bin/python scripts/scrub_local_paths.py [--check]
  --check  report what would change, write nothing (exit 1 if anything would change)
"""

import argparse
import re
import sys

from _bootstrap import ROOT, sanitize_local

TEXT = (".md", ".json", ".jsonl", ".csv", ".txt", ".log", ".ipynb")
_NUM = re.compile(r"\d+(?:\.\d+)?")


def targets() -> list:
    files = [p for p in sorted((ROOT / "evidence").rglob("*")) if p.is_file() and p.suffix in TEXT]
    nb = ROOT / "Capstone_Project_ShyamSunderKulkarni.ipynb"
    return files + ([nb] if nb.exists() else [])


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args(argv)
    changed = []
    for p in targets():
        old = p.read_text(encoding="utf-8", errors="surrogateescape")
        new = sanitize_local(old)
        if new == old:
            continue
        # only path / username strings may change: every number in the file stays in place (fail-safe: if an identifier
        # itself contains digits, the file is refused rather than written)
        if _NUM.findall(old) != _NUM.findall(new):
            raise SystemExit(f"refusing to write {p.relative_to(ROOT)}: numbers would change")
        n_lines = sum(1 for x, y in zip(old.splitlines(), new.splitlines()) if x != y)
        changed.append((p.relative_to(ROOT).as_posix(), n_lines))
        if not a.check:
            p.write_text(new, encoding="utf-8", errors="surrogateescape")
    verb = "would change" if a.check else "scrubbed"
    print(f"{verb}: {len(changed)} files")
    for rel, n in changed:
        print(f"   {rel} ({n} lines)")
    return 1 if (a.check and changed) else 0


if __name__ == "__main__":
    sys.exit(main())
