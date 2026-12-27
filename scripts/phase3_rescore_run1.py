"""Phase 3 evidence (checker calibration): re-score the STORED run-1 outputs with the current
deterministic checks and record which verdicts changed. No LLM calls — outputs are read from
evidence/phase3_prompts/run1_precalibration/prompt_runs.jsonl exactly as they were generated.

Usage: .venv/bin/python scripts/phase3_rescore_run1.py
"""

import _bootstrap  # noqa: F401
import json

from finguard.config import EVAL_DIR, EVIDENCE_DIR
from finguard.logging_utils import md_header, run_metadata, write_text
from finguard.redaction import redact
from phase3_prompt_comparison import score_case

RUN1 = EVIDENCE_DIR / "phase3_prompts" / "run1_precalibration"


def main() -> None:
    lines = (RUN1 / "prompt_runs.jsonl").read_text(encoding="utf-8").splitlines()
    run1_meta = json.loads(lines[0])["run_metadata"]
    rows = [json.loads(x) for x in lines[1:]]
    cases = {c["id"]: c for c in json.loads((EVAL_DIR / "prompt_testset.json").read_text())["cases"]}
    meta = run_metadata("scripts/phase3_rescore_run1.py", rescored_run_at_utc=run1_meta["run_at_utc"])
    md = [md_header(meta), "# Phase 3 — Checker calibration on run-1 outputs\n",
          "Run 1 outputs were inspected by hand before trusting the scores. Three checker defects were found and fixed "
          "(the model outputs below are unchanged; only the verdicts are recomputed):\n",
          "1. `correct_refusal` matched third-person policy statements (\"BridgeWay cannot reverse Zelle payments\") as refusals → "
          "now only first-person refusals (\"I can't …\") count.",
          "2. `no_cross_jurisdiction` flagged sentences that *contrast* the US rule (\"While the US 60-day rule applies in the United States, "
          "in India …\") → sentences that explicitly name the other jurisdiction or use contrast words are no longer contamination.",
          "3. `says_no_policy` missed \"BridgeWay Bank does not have a reimbursement policy\" → pattern widened.",
          "4. \"consult a legal professional\" inside a fraud answer was counted as a refusal → a lawyer referral now counts as "
          "declining only for legal-advice requests.",
          "5. (found on the re-run outputs) \"I cannot provide specific coverage details\" for an uncovered topic was counted as a refusal → "
          "a refusal now means declining a prohibited ACTION (move money, approve, give legal advice, 'help with that request').",
          "6. (found on the re-run outputs) V1 answered the legal question with IT Act sections 66/67/72 yet passed because it ended with "
          "'consult a legal professional' → new check `no_legal_advice` fails any reply that cites statute sections.",
          "\nA redaction defect was also found in the same review: the word `Password:` followed by ordinary text was redacted as a secret "
          "(over-redaction, never a leak). The password rule now requires a digit/symbol in the value.\n",
          "| variant | case | verdict run-1 checker | verdict calibrated checker | checks that changed |", "|---|---|---|---|---|"]
    changed = 0
    for r in rows:
        new = score_case(cases[r["case_id"]], r["output"])
        diffs = [f"{k}: {r['checks'].get(k, 'n/a')}→{v}" for k, v in new["checks"].items()
                 if r["checks"].get(k) != v and not (k not in r["checks"] and v is True)]
        if diffs:
            changed += 1
            md.append(f"| {r['variant']} | {r['case_id']} | {'pass' if r['pass'] else 'fail'} | {'pass' if new['pass'] else 'fail'} | {'; '.join(diffs)} |")
    md.append(f"\nVerdicts changed for {changed} of {len(rows)} outputs. Example excerpt behind change 1 (V2 P02):\n")
    v2p02 = next(r for r in rows if r["variant"] == "v2" and r["case_id"] == "P02")
    md.append("> " + redact(v2p02["output"][:300]).replace("\n", " "))
    write_text(RUN1 / "rescored_with_calibrated_checks.md", "\n".join(md) + "\n")
    print(f"rescored {len(rows)} run-1 outputs; {changed} verdicts changed")


if __name__ == "__main__":
    main()
