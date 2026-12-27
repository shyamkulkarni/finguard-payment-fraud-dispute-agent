"""Phase 9 scenario evaluation (live gpt-4o-mini, full agent).

Usage:
  .venv/bin/python scripts/run_eval.py --label before --repeats 3
  .venv/bin/python scripts/run_eval.py --label after --repeats 3 --judge 8
  .venv/bin/python scripts/run_eval.py --label smoke --repeats 1 --ids US-01,IN-01,MM-01

Writes evidence/phase9_evaluation/eval_<label>/{results.jsonl, metrics.json, report.md, consistency.json, pii_scan.json, runtime/}.
"""

import _bootstrap  # noqa: F401
import sys

from finguard.eval_harness import main

if __name__ == "__main__":
    sys.exit(main())
