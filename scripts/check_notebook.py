"""Check the executed notebook: every code cell ran (execution_count set), no error outputs, no API key value, no standalone
secret-prefix token and no synthetic PII (find_pii + pii_registry.json) in any output.

Usage: .venv/bin/python scripts/check_notebook.py [--show]   (--show prints each cell's text output, truncated)
"""
import _bootstrap  # noqa: F401
import json
import os
import sys

import nbformat

from finguard.config import EVAL_DIR, ROOT, api_key_present
from finguard.logging_utils import SECRET_GATE_RE
from finguard.redaction import find_pii

NB = ROOT / "Capstone_Project_ShyamSunderKulkarni.ipynb"


def output_text(out) -> str:
    if out.get("output_type") == "stream":
        return out.get("text", "")
    if out.get("output_type") == "error":
        return "\n".join(out.get("traceback", []))
    data = out.get("data", {})
    return "\n".join(str(data[k]) for k in ("text/plain", "text/markdown", "text/html") if k in data)


def main() -> int:
    show = "--show" in sys.argv
    nb = nbformat.read(NB, as_version=4)
    api_key_present()  # loads .env into the environment; the value is compared, never printed
    key = os.environ.get("OPENAI_API_KEY", "").strip()
    registry = json.loads((EVAL_DIR / "pii_registry.json").read_text(encoding="utf-8"))["strings"]
    code_cells = [c for c in nb.cells if c.cell_type == "code"]
    problems = []
    for i, c in enumerate(code_cells, 1):
        if c.get("execution_count") is None:
            problems.append(f"code cell {i}: not executed")
        for out in c.get("outputs", []):
            txt = output_text(out)
            if out.get("output_type") == "error":
                problems.append(f"code cell {i}: error output {out.get('ename')}")
            if key and key in txt:
                problems.append(f"code cell {i}: API key value in output")
            if SECRET_GATE_RE.search(txt):
                problems.append(f"code cell {i}: secret-prefix token in output")
            if find_pii(txt):
                problems.append(f"code cell {i}: find_pii hit(s): {[m.kind for m in find_pii(txt)]}")
            hits = [s for s in registry if s in txt]
            if hits:
                problems.append(f"code cell {i}: {len(hits)} registry PII string(s) in output")
        if show:
            print(f"--- code cell {i} (exec {c.get('execution_count')}) ---")
            print("\n".join(output_text(o) for o in c.get("outputs", []))[:1500])
    print(f"cells: {len(nb.cells)} total, {len(code_cells)} code, "
          f"{sum(c.get('execution_count') is not None for c in code_cells)} executed; "
          f"error outputs: {sum(o.get('output_type') == 'error' for c in code_cells for o in c.get('outputs', []))}; "
          f"problems: {len(problems)}")
    for p in problems:
        print("  ", p)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
