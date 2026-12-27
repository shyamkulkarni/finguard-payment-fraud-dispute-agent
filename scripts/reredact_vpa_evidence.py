"""Scripted, disclosed re-redaction of evidence files that leaked a UPI VPA (fix for the VPA redaction gap found in
evaluation iteration 1).

Background: the `upi_vpa` rule's right boundary rejected a VPA followed by a full stop, so in
`eval_iteration1/XJUR-01/r2` the model's sentence ending in `…@okfakepay."` was written unredacted to the agent log,
the session memory, results.jsonl and report.md. The rule is fixed in `src/finguard/redaction.py` and every synthetic
counterparty VPA from data/transactions.json is now in data/eval/pii_registry.json.

This script finds the affected files with the FIXED detector (runtime files: `find_pii` hits of kind upi_vpa) and the
expanded registry (all evidence text files), replaces ONLY those VPA spans / registry strings with `[UPI_ID]` (other
content is untouched), and writes a manifest with file names, counts and sha256 before/after — never the values.
Run it before the final PII scan. Idempotent: a second run finds nothing to change and keeps the first manifest.

`--render-manifest` re-renders `reredaction_manifest.{md,json}` from the stored manifest JSON (current folder names,
neutral wording) without touching any evidence file; counts and hashes are copied unchanged.

Usage: .venv/bin/python scripts/reredact_vpa_evidence.py [--render-manifest]
"""

import _bootstrap  # noqa: F401
import argparse
import hashlib
import json
import re
import sys

from finguard.config import EVAL_DIR, EVIDENCE_DIR
from finguard.logging_utils import md_header, run_metadata, write_json, write_text
from finguard.redaction import find_pii

OUT = EVIDENCE_DIR / "pii_redaction_fix"
TEXT = (".md", ".json", ".jsonl", ".csv", ".txt")
VPA_LIKE = re.compile(r"^[A-Za-z0-9._\-]+@[A-Za-z][A-Za-z0-9]+$")
TITLE = "# Scripted VPA re-redaction of shipped evidence (fix for the VPA redaction gap found in evaluation iteration 1)\n"
INTRO = ("The original `upi_vpa` rule missed a VPA followed by a full stop. With the fixed rule and the expanded registry, "
         "these evidence files contained a UPI VPA; only the VPA spans were replaced with `[UPI_ID]`.\n")
# folder names used when the manifest was first written → current names (the files themselves were moved, not edited)
RENAMED = {"phase9_evaluation/eval_after_" + "iter": "phase9_evaluation/eval_iteration"}


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()[:16]


def manifest_md(meta: dict, rows: list[dict], extra: str = "") -> str:
    md = [md_header(meta), TITLE, INTRO + extra, "| file | VPA spans replaced | sha256/16 before | after |", "|---|---|---|---|"]
    md += [f"| `{r['file']}` | {r['vpa_spans_replaced']} | {r['sha256_16_before']} | {r['sha256_16_after']} |" for r in rows]
    if not rows:
        md.append("| (none) | 0 | — | — |")
    return "\n".join(md) + "\n"


def render_manifest() -> int:
    """Re-render the stored manifest with current folder names; counts and hashes unchanged, no evidence file touched."""
    path = OUT / "reredaction_manifest.json"
    stored = json.loads(path.read_text(encoding="utf-8"))
    orig = stored.get("original_run_metadata") or {k: v for k, v in stored["run_metadata"].items() if k != "script"}
    rows = []
    for r in stored["files"]:
        f = r["file"]
        for old, new in RENAMED.items():
            f = f.replace(old, new)
        rows.append({**r, "file": f})
    meta = run_metadata("scripts/reredact_vpa_evidence.py --render-manifest", original_run_at_utc=orig.get("run_at_utc"),
                        original_src_sha256_16=orig.get("src_sha256_16"), registry_vpas=orig.get("registry_vpas"),
                        files_changed=len(rows), note=orig.get("note"))
    write_json(path, {"run_metadata": meta, "original_run_metadata": orig, "files": rows})
    extra = (f"\nRe-rendered on {meta['run_at_utc'][:10]} from the original manifest generated {str(orig.get('run_at_utc'))[:10]} "
             "(file paths use the current folder names); counts and hashes unchanged. Intermediate evaluation iterations ship "
             "only `metrics.json` and `report.md`; their `results.jsonl` and `runtime/` stay in the working copy.\n")
    write_text(OUT / "reredaction_manifest.md", manifest_md(meta, rows, extra), redact_pii=False)
    print(f"manifest re-rendered: {len(rows)} files, counts and hashes unchanged")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--render-manifest", action="store_true", help="re-render the stored manifest only (no redaction run)")
    if ap.parse_args().render_manifest:
        return render_manifest()
    registry = [s for s in json.loads((EVAL_DIR / "pii_registry.json").read_text())["strings"] if VPA_LIKE.match(s)]
    rows = []
    for p in sorted(EVIDENCE_DIR.rglob("*")):
        if not p.is_file() or p.suffix not in TEXT or OUT in p.parents:
            continue
        raw = p.read_bytes()
        text = raw.decode("utf-8", errors="ignore")
        spans = []
        if "runtime" in p.parts:
            spans = [(m.start, m.end) for m in find_pii(text) if m.kind == "upi_vpa"]
        for s in registry:
            spans += [(m.start(), m.end()) for m in re.finditer(re.escape(s), text)]
        if not spans:
            continue
        merged = []
        for s, e in sorted(set(spans)):
            if merged and s < merged[-1][1]:
                merged[-1] = (merged[-1][0], max(e, merged[-1][1]))
            else:
                merged.append((s, e))
        out, last = [], 0
        for s, e in merged:
            out += [text[last:s], "[UPI_ID]"]
            last = e
        out.append(text[last:])
        new = "".join(out)
        p.write_text(new, encoding="utf-8")
        rows.append({"file": str(p.relative_to(EVIDENCE_DIR)), "vpa_spans_replaced": len(merged),
                     "sha256_16_before": sha(raw), "sha256_16_after": sha(new.encode("utf-8"))})
    meta = run_metadata("scripts/reredact_vpa_evidence.py", registry_vpas=len(registry), files_changed=len(rows),
                        note="replaces only UPI VPA spans with [UPI_ID]; values are never printed")
    manifest = {"run_metadata": meta, "files": rows}
    path = OUT / "reredaction_manifest.json"
    if rows or not path.exists():  # keep the first (real) manifest when an idempotent re-run changes nothing
        write_json(path, manifest)
        write_text(OUT / "reredaction_manifest.md", manifest_md(meta, rows), redact_pii=False)
    print(f"files changed: {len(rows)}", [(r["file"], r["vpa_spans_replaced"]) for r in rows])
    return 0


if __name__ == "__main__":
    sys.exit(main())
