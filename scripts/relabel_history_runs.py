"""Deterministic relabel of the run labels stored in the early evaluation iterations after their folders were renamed.

Iterations 1-3 were re-scored by `run_eval.py --rescore`, which writes `label = <folder name without "eval_">` and
`rescored_from = <folder name>`. The folders were later renamed (`eval_after_iterN` → `eval_iterationN`), so those two
metadata fields (and the report heading / runtime paths built from them) pointed at folders that no longer exist. This
script rewrites only those strings to what the harness writes for the current folder names:
  eval_after_iterN → eval_iterationN,  after_iterN → iterationN.
Every number in each file stays in place: the script asserts that the sequence of numbers is identical before and after,
so no metric, count, latency or hash can move. Idempotent. Prints file names and replacement counts only.

Usage: .venv/bin/python scripts/relabel_history_runs.py [--check]
  --check  report what would change, write nothing (exit 1 if anything would change)
"""

import argparse
import re
import sys

from _bootstrap import ROOT

FOLDERS = [ROOT / "evidence" / "phase9_evaluation" / f"eval_iteration{i}" for i in (1, 2, 3)]
TEXT = (".md", ".json", ".jsonl", ".csv", ".txt", ".log")
_NUM = re.compile(r"\d+(?:\.\d+)?")
_FOLDER = re.compile(r"\beval_after_iter([1-9])\b")
_LABEL = re.compile(r"\bafter_iter([1-9])\b")


def relabel(text: str) -> tuple[str, int]:
    new, n1 = _FOLDER.subn(r"eval_iteration\1", text)
    new, n2 = _LABEL.subn(r"iteration\1", new)
    return new, n1 + n2


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args(argv)
    changed = []
    for folder in FOLDERS:
        for p in sorted(folder.rglob("*")):
            if not p.is_file() or p.suffix not in TEXT:
                continue
            old = p.read_text(encoding="utf-8", errors="surrogateescape")
            new, n = relabel(old)
            if not n:
                continue
            if _NUM.findall(old) != _NUM.findall(new):
                raise SystemExit(f"refusing to write {p.relative_to(ROOT)}: numbers would change")
            changed.append((p.relative_to(ROOT).as_posix(), n))
            if not a.check:
                p.write_text(new, encoding="utf-8", errors="surrogateescape")
    verb = "would change" if a.check else "relabelled"
    print(f"{verb}: {len(changed)} files, {sum(n for _, n in changed)} labels")
    for rel, n in changed[:40]:
        print(f"   {rel} ({n})")
    return 1 if (a.check and changed) else 0


if __name__ == "__main__":
    sys.exit(main())
