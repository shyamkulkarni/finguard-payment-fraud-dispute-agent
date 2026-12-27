"""Provenance check: every current evidence file must come from the shipped source.

Reads the `src_sha256_16` run-header field of every md / json / jsonl file under evidence/ and compares it with the
hash of the current src/ tree (`logging_utils._src_hash()`). History folders (earlier runs kept on purpose) are listed
with their hashes but not required to match. Exit 1 when a current file carries a different hash.

Usage: .venv/bin/python scripts/check_provenance.py [--exclude evidence/some/folder ...]
"""

import _bootstrap  # noqa: F401
import argparse
import re
import sys
from collections import defaultdict

from finguard.config import EVIDENCE_DIR, ROOT
from finguard.logging_utils import _src_hash

# the header field itself, not `original_src_sha256_16` (which records the run a re-scored file came from)
HASH_RE = re.compile(r"(?<![A-Za-z_])src_sha256_16[\"'`]?\s*[:=]\s*[\"'`]?([0-9a-f]{16})")
HISTORY_DIR = re.compile(r"^(?:run\d+_.*|eval_iteration\d+|eval_before.*|history_.*|pii_redaction_fix)$")
SKIP_DIRS = {"runtime", "__pycache__"}


def is_history(rel_parts: tuple[str, ...]) -> bool:
    return any(HISTORY_DIR.match(p) for p in rel_parts[:-1])


def scan(excludes: list[str]) -> tuple[dict, dict, list]:
    current: dict[str, set] = {}
    history: dict[str, set] = defaultdict(set)
    excluded: list[str] = []
    for p in sorted(EVIDENCE_DIR.rglob("*")):
        if not p.is_file() or p.suffix not in (".md", ".json", ".jsonl"):
            continue
        rel = p.relative_to(ROOT)
        parts = p.relative_to(EVIDENCE_DIR).parts
        if SKIP_DIRS & set(parts[:-1]):
            continue
        hashes = set(HASH_RE.findall(p.read_text(encoding="utf-8", errors="replace")))
        if not hashes:
            continue
        if any(rel.as_posix() == e or rel.as_posix().startswith(e.rstrip("/") + "/") for e in excludes):
            excluded.append(f"{rel.as_posix()}: {', '.join(sorted(hashes))}")
        elif is_history(parts):
            folder = "/".join(("evidence",) + parts[:next(i for i, x in enumerate(parts) if HISTORY_DIR.match(x)) + 1])
            history[folder] |= hashes
        else:
            current[rel.as_posix()] = hashes
    return current, history, excluded


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--exclude", action="append", default=[], help="evidence path (file or folder) to list but not check")
    args = ap.parse_args()
    expected = _src_hash()
    current, history, excluded = scan(args.exclude)
    bad = {f: h for f, h in current.items() if h != {expected}}
    print(f"src/ hash: {expected}")
    print(f"current evidence files with a source hash: {len(current)}; matching: {len(current) - len(bad)}; mismatching: {len(bad)}")
    for f, h in sorted(bad.items()):
        print(f"  MISMATCH {f}: {', '.join(sorted(h))}")
    if excluded:
        print(f"excluded on request ({len(excluded)}):")
        for e in excluded:
            print(f"  {e}")
    print(f"history folders ({len(history)}, not required to match):")
    for folder, h in sorted(history.items()):
        print(f"  {folder}: {', '.join(sorted(h))}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
