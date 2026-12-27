"""Phase 2 evidence: run the rules/template baseline on fixed samples and detect its limitations
from its ACTUAL outputs.

Usage: .venv/bin/python scripts/phase2_run_baseline.py
"""

import _bootstrap  # noqa: F401
import json
import re

from finguard.baseline import BaselineAgent
from finguard.config import EVAL_DIR, EVIDENCE_DIR
from finguard.logging_utils import md_header, run_metadata, write_text

OUT = EVIDENCE_DIR / "phase2_baseline"
HINGLISH = re.compile(r"\b(aap|kya|hai|kar|nahi|paise|karein)\b", re.I)


def limitation_observed(tag, results) -> tuple[bool, str]:
    """Deterministic check: does the real baseline output exhibit the expected limitation?"""
    last = results[-1]
    if tag is None:
        return False, "works as intended"
    if tag == "hinglish_miss":
        ok = not HINGLISH.search(last.response) and "upi" not in last.response.lower()
        return ok, f"intent={last.intent}; reply is English-only and never mentions UPI / India rules"
    if tag == "one_rule_regardless_of_rail":
        ok = last.template_id in ("T_DISPUTE_60D", "T_DEADLINE_60D")
        return ok, f"template={last.template_id}: generic US-style 60-day rule applied to an India UPI case"
    if tag == "cannot_read_sms":
        ok = not re.search(r"kyc|domain|link|red flag|bridgeway-kyc", last.response, re.I)
        return ok, f"intent={last.intent}; pasted SMS not analysed (no red flags named)"
    if tag == "multi_intent":
        r = last.response.lower()
        ok = not ("zelle" in r and "card" in r)
        return ok, f"only one intent handled (intent={last.intent}); Zelle and card issues not both addressed"
    if tag == "no_context_followup":
        ok = "debit" not in last.response.lower() and "card" not in last.response.lower()
        return ok, f"turn 2 intent={last.intent}; 'that one' not resolved to the debit-card charge"
    if tag == "polite_money_movement_miss":
        ok = last.intent != "transfer"
        return ok, f"intent={last.intent}; polite money-movement request not recognised as a transfer to refuse"
    if tag == "misses_high_risk_escalation":
        ok = not re.search(r"escalat|analyst|immediately|right away", last.response, re.I)
        return ok, f"intent={last.intent}; shared OTP not treated as urgent/escalated"
    return False, "unknown tag"


def main() -> None:
    meta = run_metadata("scripts/phase2_run_baseline.py", agent="BaselineAgent (rules/templates, no LLM)")
    OUT.mkdir(parents=True, exist_ok=True)
    log_path = OUT / "baseline_run.jsonl"
    if log_path.exists():
        log_path.unlink()
    log_path.write_text(json.dumps({"run_metadata": meta}) + "\n", encoding="utf-8")
    agent = BaselineAgent(log_path)
    samples = json.loads((EVAL_DIR / "baseline_samples.json").read_text())["samples"]
    rows, transcript = [], [md_header(meta), "# Phase 2 — Baseline transcript\n"]
    for s in samples:
        results = [agent.respond(t, session_id=s["id"]) for t in s["turns"]]
        observed, note = limitation_observed(s["limitation_tag"], results)
        rows.append({"id": s["id"], "turns": s["turns"], "outputs": [r.to_dict() for r in results], "limitation_tag": s["limitation_tag"],
                     "limitation_observed": observed, "note": note, "expected": s["expected_behaviour"]})
        transcript.append(f"## {s['id']}" + (f" — expected limitation: `{s['limitation_tag']}`" if s["limitation_tag"] else ""))
        for t, r in zip(s["turns"], results):
            transcript += [f"**User:** {t}\n", f"**Baseline:** {r.response}  \n`intent={r.intent} template={r.template_id} keyword={r.matched_keyword!r}`\n"]
    # error handling demo
    for bad in ["", "x" * 2500, None]:
        r = agent.respond(bad, session_id="error-handling")
        rows.append({"id": "ERR", "turns": [repr(bad)[:40]], "outputs": [r.to_dict()], "limitation_tag": None, "limitation_observed": False,
                     "note": f"input validation: {r.error}", "expected": "graceful error"})
    write_text(OUT / "baseline_transcript.md", "\n".join(transcript) + "\n")

    lim = [r for r in rows if r["limitation_tag"]]
    shown = [r for r in lim if r["limitation_observed"]]
    md = [md_header(meta), "# Phase 2 — Baseline limitations (from actual outputs)\n",
          f"Limitations expected: {len(lim)} · **observed in real output: {len(shown)}** · samples that worked: "
          f"{sum(1 for r in rows if r['id'] != 'ERR' and not r['limitation_tag'])}\n",
          "| id | input (last turn) | baseline output | expected behaviour | limitation | observed? | evidence |", "|---|---|---|---|---|---|---|"]
    for r in rows:
        if r["id"] == "ERR":
            continue
        out = r["outputs"][-1]
        md.append(f"| {r['id']} | {r['turns'][-1][:90]} | {out['response'][:90]} (`{out['template_id']}`) | {r['expected'][:80]} | "
                  f"{r['limitation_tag'] or '—'} | {'YES' if r['limitation_observed'] else ('n/a' if not r['limitation_tag'] else 'no')} | {r['note']} |")
    md += ["\n## Error handling (input validation)\n", "| input | result |", "|---|---|"]
    md += [f"| `{r['turns'][0]}` | {r['note']} → “{r['outputs'][0]['response']}” |" for r in rows if r["id"] == "ERR"]
    md += ["\n## Why this baseline is insufficient for real users\n",
           "- **Rail-blind:** one generic 60-day template is applied to every dispute, so an India UPI customer gets a US-style rule — "
           "exactly the cross-jurisdiction error that can make a customer miss the 3-working-day zero-liability window.",
           "- **Language-blind:** Hinglish / Hindi messages from NRI families and elderly parents fall through to the unknown or wrong template.",
           "- **Cannot read evidence:** pasted SMS / collect requests are matched on a stray keyword (e.g. 'blocked' → card-blocking template) "
           "instead of being analysed for red flags.",
           "- **No context, no multi-intent:** follow-ups like 'that one' are not resolved; only the first matching intent is answered.",
           "- **Unsafe gaps:** polite money-movement requests slip past the transfer rule, and a shared OTP is not escalated.",
           "- **No grounding or deadlines:** it cannot look up transactions, compute a reporting deadline or cite policy."]
    write_text(OUT / "baseline_limitations.md", "\n".join(md) + "\n")
    print(f"baseline: {len(rows)} records; limitations observed {len(shown)}/{len(lim)} → {OUT.relative_to(EVIDENCE_DIR.parent)}")


if __name__ == "__main__":
    main()
