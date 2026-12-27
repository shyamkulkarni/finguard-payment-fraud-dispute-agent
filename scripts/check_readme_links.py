"""Assert that every relative link and every backticked repo path in README.md exists.

Usage: .venv/bin/python scripts/check_readme_links.py
"""
import _bootstrap  # noqa: F401
import re
import sys

from finguard.config import ROOT

TOP = ("src/", "docs/", "evidence/", "data/", "scripts/", "tests/")
# generated at run time / excluded from the zip on purpose (rebuilt by ingest or by running the agent)
RUNTIME_ONLY = ("vectorstore/", "var/", ".env", ".venv/")


def main() -> int:
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    links = set(re.findall(r"\]\(([^)#\s]+)\)", text))
    ticks = {t for t in re.findall(r"`([^`\s]+)`", text) if t.startswith(TOP) and "<" not in t and "*" not in t}
    missing = []
    for rel in sorted(links | ticks):
        if rel.startswith(("http://", "https://")) or rel.startswith(RUNTIME_ONLY):
            continue
        rel_clean = rel.rstrip(".,;:")
        if "eval_<label>" in rel_clean:
            continue
        if not (ROOT / rel_clean).exists():
            missing.append(rel_clean)
    print(f"README paths checked: {len(links | ticks)}; missing: {len(missing)}")
    for m in missing:
        print("  missing:", m)
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main())
