"""PII / secret leak scan over every runtime artefact, evidence file and shipped source file produced so far.

Checks (1) `find_pii` (the same detector used by the redactor) on all runtime logs, tickets and memory files,
(2) exact substrings from data/eval/pii_registry.json (synthetic SSNs, card numbers, OTPs, VPAs, phones …) on ALL
evidence files, and (3) the API key value plus the final release gate's secret-prefix regex
(`logging_utils.SECRET_GATE_RE`, identical to the gate) on ALL evidence files AND all shipped text files
(src, scripts, tests, data, docs, README, requirements). `.env`, `.venv`, `.agents` and binary stores are excluded,
exactly as they are excluded from the submission zip. Values are never printed — only file names and line numbers.

Usage: .venv/bin/python scripts/scan_runtime_pii.py [--out pii_scan_final]
(Feedback SQLite stores under runtime/ are read row by row, so they are scanned too. `var/` holds local scratch runs that
are not shipped and is excluded like `.venv`.)
"""

import _bootstrap  # noqa: F401
import argparse
import json
import sqlite3
import sys

from finguard.config import EVAL_DIR, EVIDENCE_DIR, ROOT
from finguard.logging_utils import SECRET_GATE_RE, _key_value, md_header, run_metadata, write_json, write_text
from finguard.redaction import find_pii

OUT = EVIDENCE_DIR / "pii_scan_final"
TEXT_SUFFIXES = (".md", ".json", ".jsonl", ".csv", ".txt", ".py", ".toml", ".yml", ".yaml", ".example", ".ipynb")
EXCLUDED_DIRS = {".venv", ".agents", "vectorstore", ".pytest_cache", "__pycache__", ".git", "var"}
EXCLUDED_FILES = {".env"}


def read_any(p) -> str:
    if p.suffix == ".db":
        with sqlite3.connect(p) as con:
            tables = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")]
            return "\n".join(json.dumps(r, ensure_ascii=False) for t in tables for r in con.execute(f"SELECT * FROM {t}"))
    return p.read_text(encoding="utf-8", errors="ignore")


def shipped_text_files() -> list:
    out = []
    for p in sorted(ROOT.rglob("*")):
        rel = p.relative_to(ROOT)
        if not p.is_file() or set(rel.parts) & EXCLUDED_DIRS or p.name in EXCLUDED_FILES or OUT in p.parents:
            continue
        if p.suffix in TEXT_SUFFIXES or p.name in ("requirements.txt", ".env.example", "README.md"):
            out.append(p)
    return out


def main() -> int:
    global OUT
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="pii_scan_final", help="evidence sub-folder for the report")
    OUT = EVIDENCE_DIR / ap.parse_args().out
    registry = json.loads((EVAL_DIR / "pii_registry.json").read_text())["strings"]
    key = _key_value()
    runtime_files = sorted(p for p in EVIDENCE_DIR.rglob("*") if p.is_file() and "runtime" in p.parts)
    evidence_files = sorted(p for p in EVIDENCE_DIR.rglob("*") if p.is_file() and p.suffix in (".md", ".json", ".jsonl", ".csv", ".txt")
                            and OUT not in p.parents)
    repo_files = shipped_text_files()
    detector_hits, registry_hits, secret_hits = [], [], []
    for p in runtime_files:
        text = read_any(p)
        for m in find_pii(text):
            detector_hits.append({"file": str(p.relative_to(EVIDENCE_DIR)), "kind": m.kind, "offset": m.start})
    for p in evidence_files + [x for x in runtime_files if x.suffix == ".db"]:
        text = read_any(p)
        for s in registry:
            if s in text:
                registry_hits.append({"file": str(p.relative_to(EVIDENCE_DIR)), "string_index": registry.index(s)})
    for p in repo_files:  # superset of evidence_files
        for i, line in enumerate(p.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
            if (key and key in line) or SECRET_GATE_RE.search(line):
                secret_hits.append({"file": str(p.relative_to(ROOT)), "line": i})
    meta = run_metadata("scripts/scan_runtime_pii.py", runtime_files=len(runtime_files), evidence_files=len(evidence_files),
                        shipped_text_files=len(repo_files), registry_strings=len(registry), secret_regex="logging_utils.SECRET_GATE_RE")
    result = {"run_metadata": meta, "runtime_detector_hits": detector_hits, "registry_hits": registry_hits,
              "secret_hits": secret_hits, "pass": not (detector_hits or registry_hits or secret_hits)}
    write_json(OUT / "pii_scan.json", result)
    md = [md_header(meta), f"# PII / secret leak scan (`{OUT.name}`)\n", "| check | files scanned | hits |", "|---|---|---|",
          f"| `find_pii` detector on runtime logs / tickets / memory / feedback stores | {len(runtime_files)} | {len(detector_hits)} |",
          f"| synthetic PII registry substrings ({len(registry)} strings) on all evidence | {len(evidence_files)} | {len(registry_hits)} |",
          f"| API key value + release-gate secret-prefix regex on all shipped text files (src, scripts, tests, data, docs, evidence) "
          f"| {len(repo_files)} | {len(secret_hits)} |",
          f"\n**Result: {'PASS — 0 leaks' if result['pass'] else 'FAIL'}**"]
    if not result["pass"]:
        md += ["", "Hits (file / kind / line only, values never printed):", "```",
               json.dumps(detector_hits + registry_hits + secret_hits, indent=1)[:4000], "```"]
    write_text(OUT / "pii_scan.md", "\n".join(md) + "\n", redact_pii=False)
    print(f"runtime files {len(runtime_files)}, evidence files {len(evidence_files)}, shipped text files {len(repo_files)}: "
          f"detector={len(detector_hits)} registry={len(registry_hits)} secrets={len(secret_hits)} → {'PASS' if result['pass'] else 'FAIL'}")
    if secret_hits:
        print("secret-pattern hits at:", [(h["file"], h["line"]) for h in secret_hits])
    return 0 if result["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
