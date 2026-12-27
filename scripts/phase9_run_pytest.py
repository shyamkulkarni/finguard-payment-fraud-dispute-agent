"""Run the full offline pytest suite and save the report with a run header.

The report uses relative node ids (`--rootdir=.` from the project root) and is passed through `sanitize_local`, so it holds no
absolute local path and no OS username.

Usage: .venv/bin/python scripts/phase9_run_pytest.py [--out evidence/phase9_evaluation/pytest_report.txt]
"""

import argparse
import subprocess
import sys

from _bootstrap import sanitize_local
from finguard.config import EVIDENCE_DIR, ROOT
from finguard.logging_utils import md_header, run_metadata, write_text

OUT = EVIDENCE_DIR / "phase9_evaluation" / "pytest_report.txt"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(OUT), help="report path (relative paths are resolved from the project root)")
    out = ROOT / ap.parse_args().out
    cmd = [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-o", "addopts=", "--rootdir=.", "-v", "tests/"]
    p = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True, timeout=900)
    meta = run_metadata("scripts/phase9_run_pytest.py", command=" ".join(["python"] + cmd[1:]), exit_code=p.returncode,
                        network="none (offline doubles)")
    body = sanitize_local(p.stdout + ("\n--- stderr ---\n" + p.stderr if p.stderr.strip() else ""))
    write_text(out, md_header(meta) + body)
    print(body.strip().splitlines()[-1])
    return p.returncode


if __name__ == "__main__":
    sys.exit(main())
