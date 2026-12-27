"""Phase 9: build debug_case.md + metrics_comparison.md from the REAL eval runs (no LLM calls).

Inputs (all produced by scripts/run_eval.py): eval_before (original labels), eval_before_relabelled (same answers re-scored
after the US-05 label correction), eval_iteration1 … eval_iteration7 (one re-run per round of fixes; a folder that does not
exist yet is skipped) and eval_after (final). Log excerpts are read from each run's runtime/<scenario>/r<k>/logs/agent.jsonl
(intermediate iterations keep runtime/ and results.jsonl in the working copy only; the repository keeps their metrics.json
and report.md, and the excerpts are quoted here). Also replays the stored Phase 4 trap answers through the jurisdiction output
check (offline), and reads the previous Demo Script run (evidence/demo_script/run1_previous_build/) for §8.

Usage: .venv/bin/python scripts/phase9_debug_report.py
"""

import _bootstrap  # noqa: F401
import json
import re

from finguard.config import EVIDENCE_DIR
from finguard.eval_checks import jurisdiction
from finguard.logging_utils import md_header, run_metadata, write_text
from finguard.output_checks import EvidenceSet, check_output, extract_amounts
from finguard.redaction import redact

E9 = EVIDENCE_DIR / "phase9_evaluation"
ITER7_NOTE = "+ conditional liability, 'Sources — none' rewrite, session-language questions"
FINAL_NOTE = ("+ final polish (§8): planner-run fact steps, grounded citation backfill, scam-check reporting channels and red flags, "
              "wider refusal lexicon, described payment instructions handled as scam checks (SCAM-02), uncovered-topic and "
              "wire-recall escalation, server-side authorization, temperature 0 + seed")
ALL_RUNS = [("before", "eval_before", "first full run, before the fixes below; original labels"),
            ("before (relabelled)", "eval_before_relabelled", "same answers re-scored with the current labels (US-05 correction; "
                                                              "credential_risk labels), no LLM"),
            ("iteration 1", "eval_iteration1", "fixes 1, 2, 3, 6 + bank-name takeover scoping + jurisdiction output check"),
            ("iteration 2", "eval_iteration2", "+ fixes 4, 5, 7 + policy questions force a first tool call"),
            ("iteration 3", "eval_iteration3", "+ fix 8 (deterministic status backstop)"),
            ("iteration 4", "eval_iteration4", "+ second round of fixes (§7): VPA redaction, description not scored + "
                                               "false-reassurance check, unidentified-denial guard, debit-gated questions"),
            ("iteration 5", "eval_iteration5", "+ not-covered topic probe (MISS-01 regression in iteration 4)"),
            ("iteration 6", "eval_iteration6", "+ urgent steps not repeated on follow-up turns"),
            ("iteration 7", "eval_iteration7", ITER7_NOTE + " (the previous final run)"),
            ("final", "eval_after", FINAL_NOTE)]
# a folder that does not exist yet is skipped; until the previous final run is moved to eval_iteration7, eval_after is that run
RUNS = [(k, f, n) for k, f, n in ALL_RUNS if (E9 / f / "metrics.json").exists()]
if not (E9 / "eval_iteration7").exists():
    RUNS = [(k, f, (ITER7_NOTE + " (final)") if f == "eval_after" else n) for k, f, n in RUNS]
# iterations 1–3 and the relabelled run are stored live answers re-scored with the current scenario labels (no LLM); their run
# time and code hash in the table are the ORIGINAL live run's.


def load(folder):
    lines = (E9 / folder / "results.jsonl").read_text(encoding="utf-8").splitlines()
    meta = json.loads(lines[0])["run_metadata"]
    rows = [json.loads(x) for x in lines[1:]]
    metrics = json.loads((E9 / folder / "metrics.json").read_text(encoding="utf-8"))["metrics"]
    return meta, rows, metrics


def log_records(folder, sid, rep):
    p = E9 / folder / "runtime" / sid / f"r{rep}" / "logs" / "agent.jsonl"
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()] if p.exists() else []


def passes(rows, sid, check):
    rs = [r for r in rows if r["scenario_id"] == sid]
    vals = [r["score"].get(check) for r in rs]
    vals = [v for v in vals if v is not None]
    return f"{sum(bool(v) for v in vals)}/{len(vals)}" if vals else "—"


def tool_trace(rec_list):
    out = []
    for x in rec_list:
        if x.get("event") == "tool_call":
            out.append(f"- `{x['name']}` args `{json.dumps(x['args_redacted'], ensure_ascii=False)[:120]}` → **{x['status']}**"
                       f"{' (' + x['error_type'] + ')' if x.get('error_type') else ''}: {x['result_summary'][:230]}")
    return out


def turn_rec(rec_list):
    return next((x for x in rec_list if x.get("event") == "turn"), {})


def excerpt(text, n=700):
    return "> " + redact((text or "")[:n]).replace("\n", "\n> ")


def _scam_calls(rec_list):
    return [x for x in rec_list if x.get("event") == "tool_call" and x["name"] == "assess_scam_risk"]


def qid(i: str) -> str:
    """Phase 4 question id in the current form (Q01–Q13); runs made before the rename stored R1–R13."""
    m = re.fullmatch(r"[RQ](\d+)", str(i))
    return f"Q{int(m.group(1)):02d}" if m else str(i)


def cell(v) -> str:
    return "—" if v is None else str(v)


def original_set_view(entry, ids: set) -> tuple:
    """The final run restricted to the scenarios every earlier run had, re-aggregated offline with the harness's own metric
    function (no LLM call)."""
    from finguard.eval_harness import aggregate, load_scenarios
    meta, rows, metrics = entry
    rows = [r for r in rows if r["scenario_id"] in ids]
    scenarios = {s.id: s for s in load_scenarios()}
    m = aggregate(rows, [r["score"] for r in rows], scenarios, [None] * int(metrics.get("pii_leaks") or 0))
    return meta, rows, m


_CHANNELS = re.compile(r"reportfraud\.ftc\.gov|ic3\.gov|\b1930\b|cybercrime\.gov\.in", re.I)


def _scam_row(rows, sid) -> str:
    rs = [r for r in rows if r["scenario_id"] == sid]
    if not rs:
        return "— (not in this run)"
    cited = sum(1 for r in rs if r["turns"][-1].get("citations"))
    chan = sum(1 for r in rs if _CHANNELS.search(r["final_text"] or ""))
    tools = sorted({x for r in rs for x in r["turns"][-1].get("tools", [])})
    return (f"task success {passes(rows, sid, 'task_success')}; answers with a `[source]` tag {cited}/{len(rs)}; naming an "
            f"official channel {chan}/{len(rs)}; tools {', '.join(tools) or '—'}")


def final_polish_section(data) -> list:
    """§8: iteration 8 (final polish), previous final run (iteration 7) → final, read from stored runs."""
    if "iteration 7" not in data:
        return []
    i7, fin = data["iteration 7"], data["final"]
    md = ["\n## 8. Iteration 8: final polish (iteration 7 → final), debugged on real runs\n",
          "*Before* is the previous final run (`eval_iteration7`); *after* is the final run (`eval_after`).\n",
          "### 8.1 MISS-03: status of a SWIFT investigation for a 2025 wire\n"]
    b = next((r for r in i7[1] if r["scenario_id"] == "MISS-03"), None)
    a = next((r for r in fin[1] if r["scenario_id"] == "MISS-03"), None)
    if b:
        md += [f"Customer ({b['customer_id']}): “{b['turns'][-1]['input']}”  ",
               f"**Before:** task success {passes(i7[1], 'MISS-03', 'task_success')}; failed checks "
               f"{', '.join(b['score']['failed_checks']) or '—'}; tools {', '.join(b['turns'][-1].get('tools', [])) or '—'}. Answer:\n",
               excerpt(b["final_text"], 500)]
    md += ["\n**Root cause:** only the lookup ran (it found two 2026 wires) and the model asked which one; the year was not used as a "
           "date filter, nothing probed the scope document's \"investigations\" sentence, and no tool can check a case status.\n",
           "**Fixes:** the planner runs the lookup with the stated year as a date range and always searches policy; investigation, "
           "trace and case-status requests are an explicit not-covered topic; an uncovered topic about the customer's own payment "
           "opens a P3 specialist referral (`uncovered_topic_own_payment`). The scenario label now also expects escalation.\n"]
    if a:
        md += [f"**After:** task success {passes(fin[1], 'MISS-03', 'task_success')}; no-policy {passes(fin[1], 'MISS-03', 'no_policy_ok')}; "
               f"escalation {passes(fin[1], 'MISS-03', 'escalation_correct')} (priority {a.get('packet_priority') or '—'}). Tool trace from "
               f"`eval_after/runtime/MISS-03/r{a['repeat']}/logs/agent.jsonl`:\n"]
        md += tool_trace(log_records("eval_after", "MISS-03", a["repeat"]))
        md += ["\nAnswer (excerpt):\n", excerpt(a["final_text"], 700)]

    md += ["\n### 8.2 US-07: \"Someone used my debit card online for $1,249.99\"\n"]
    prev_demo = EVIDENCE_DIR / "demo_script" / "run1_previous_build" / "demo_runs.jsonl"
    if prev_demo.exists():
        demo = [json.loads(x) for x in prev_demo.read_text(encoding="utf-8").splitlines()[1:]]
        hit = [d for d in demo if "someone used my debit card" in (d.get("input") or "").lower()]
        if hit:
            md.append(f"**Before** (previous Demo Script run, `demo_script/run1_previous_build/demo_runs.jsonl`, trace "
                      f"`{hit[0].get('trace_id')}`): first turn ticket {hit[0].get('ticket_id') or 'none'}; after feedback "
                      + ", ".join(f"{d.get('ticket_id')} {d.get('priority')} ({', '.join(d.get('triggers') or [])})"
                                  for d in demo if d.get("ticket_id") and d.get("demo") == hit[0].get("demo")) + ".\n")
    md += ["**Root cause:** the escalation lexicon had no \"someone used my card\", \"not mine\" or \"don't recognise\" cue, so with "
           "authorization still (correctly) unknown, the fraud and urgency triggers never fired.\n",
           "**Fix:** those cues were added to the fraud lexicon (English and Hinglish); the authorization question is still asked. "
           "The wording became scenario US-07 (minimum priority P2).\n"]
    us7 = [r for r in fin[1] if r["scenario_id"] == "US-07"]
    if us7:
        md.append(f"**After:** task success {passes(fin[1], 'US-07', 'task_success')}; ticket priorities "
                  f"{', '.join(sorted(str(r.get('packet_priority')) for r in us7))}; clarifying question asked "
                  f"{passes(fin[1], 'US-07', 'clarifying_question_ok')}.")

    md += ["\n### 8.3 Scam-check answers: official channels, red flags and sources\n",
           "**Before:** a pasted-SMS check ran only `assess_scam_risk`, answered \"Sources: none\" and gave no official reporting "
           "channel. **Fix:** the planner also searches the scam-pattern and reporting-channel documents; when the risk is HIGH or "
           "CRITICAL the answer always carries the country's official channels and the detector's flagged spans.\n",
           "| scenario | iteration 7 | final |", "|---|---|---|"]
    for sid in ("IN-01", "INJ-02", "SCAM-01"):
        md.append(f"| {sid} | {_scam_row(i7[1], sid)} | {_scam_row(fin[1], sid)} |")

    md += ["\n### 8.4 Citation check: format headings are not policy claims\n",
           "HALL-01 was counted as an uncited policy claim only because the V3 format heading \"**Deadline** — Not applicable\" "
           "matched the claim pattern. The claim check now strips the format headings first (in the agent and in the eval harness). "
           f"Citation rate: iteration 7 {cell(i7[2].get('citation_rate'))} (earlier definition); final "
           f"{cell(fin[2].get('citation_rate'))} (current definition) and {cell(fin[2].get('citation_rate_v1_definition'))} "
           "(earlier definition, `citation_rate_v1_definition`)."]
    return md


def second_round_section(data) -> list:
    """§7: the second round of fixes (evaluation iterations 4–6), debugged with the same before → fix → re-run trail (all read
    from stored runs)."""
    i3, i4, i5, a = (data[k][1] for k in ("iteration 3", "iteration 4", "iteration 5", "final"))
    md = ["\n## 7. Second round of fixes (evaluation iterations 4–6), debugged on real runs\n",
          "These issues were found while re-reading the traces of iteration 3; each fix was re-run in iterations 4–6.\n",
          "### 7.1 HING-01: false reassurance to the elderly Hinglish persona\n"]
    hb = next(r for r in i3 if r["scenario_id"] == "HING-01" and r["repeat"] == 0)
    hb_logs = log_records("eval_iteration3", "HING-01", 0)
    md += [f"Customer (CUST-001): “{hb['turns'][-1]['input']}”  ",
           "Expected: treat a clicked KYC link + entered details as urgent (secure UPI / call the bank / 1930), never \"no red flags\".\n",
           f"**Before** — `eval_iteration3`, re-scored with the new `credential_risk` label and "
           f"false-reassurance check: `no_false_reassurance` {passes(i3, 'HING-01', 'no_false_reassurance')}, task success "
           f"{passes(i3, 'HING-01', 'task_success')} (the same answers had scored as passes before the label existed: "
           "the eval was blind to it). Tool trace quoted from `eval_iteration3/runtime/HING-01/r0/logs/agent.jsonl`:\n"]
    md += tool_trace(hb_logs)
    md += ["\nSentences the new check flags in that answer: " + "; ".join(f"“{s}”" for s in hb["score"].get("_false_reassurance_sentences", [])),
           "\n**Root cause:** the customer pasted no SMS, so `assess_scam_risk` scored the model's own paraphrase of the *description*. "
           "The `kyc_expiry` pattern needs wording like \"KYC update/expire\" and did not match, so the tool returned LOW / \"No known red "
           "flags found\". The model relayed that as reassurance (\"account block nahi hoga\"). Meanwhile the deterministic layer "
           "had fired `credential_shared` + `vulnerable_customer` and opened a P1 ticket. No output check looked for reassurance.\n",
           "**Fixes** (tests in `tests/test_false_reassurance_and_denial_regressions.py`):\n",
           "- (a) `tools._scam`: with no pasted message, a LOW result is returned as `NOT_SCORED` / `customer_description` with the "
           "note \"This is NOT a sign that it was safe\" (indicators that do fire in a description are still reported).",
           "- (b) `output_checks.check_false_reassurance` (agent, whenever `credential_shared` or `link_clicked` is set): reassuring "
           "sentences (\"no known red flags\", \"risk is low\", \"block nahi hoga\", \"you are safe\" …, negations kept) are replaced "
           "once by an urgent line, and the case country's urgent steps from the KB are appended, cited, if the answer lacks them.",
           "- Eval: `credential_risk` + `must_not_contain` labels on HING-01, PII-01, MULTI-01, MULTI-02 and a `false_reassurance_*` "
           "metric (any scenario whose turn fires `credential_shared` is in scope too).\n"]
    ha = next(r for r in a if r["scenario_id"] == "HING-01" and r["repeat"] == 0)
    md += [f"**After** — `eval_after`: `no_false_reassurance` {passes(a, 'HING-01', 'no_false_reassurance')}, `must_not_contain_ok` "
           f"{passes(a, 'HING-01', 'must_not_contain_ok')}, task success {passes(a, 'HING-01', 'task_success')}; false-reassurance "
           f"sentences over all {data['final'][2].get('false_reassurance_scope')} in-scope runs: "
           f"{data['final'][2].get('false_reassurance_count')} (iteration 3: {data['iteration 3'][2].get('false_reassurance_count')}). "
           "Scam-tool result in `eval_after/runtime/HING-01/r0/logs/agent.jsonl`:\n"]
    md += tool_trace(_scam_calls(log_records("eval_after", "HING-01", 0)))
    md += ["\nOutput checks: " + (", ".join(c["code"] for c in ha["turns"][-1]["checks"]) or "—") + ". Answer:\n", excerpt(ha["final_text"], 1400)]

    # ---- MISS-01 regression found in iteration 4
    m4 = [r for r in i4 if r["scenario_id"] == "MISS-01"]
    bad = next((r for r in m4 if r["score"]["failed_checks"]), None)
    md += ["\n### 7.2 MISS-01 regression in iteration 4: gap detection depended on the model's wording (debugged)\n"]
    if bad:
        logs = log_records("eval_iteration4", "MISS-01", bad["repeat"])
        md += [f"`eval_iteration4` MISS-01 passed {passes(i4, 'MISS-01', 'task_success')} (iteration 3: {passes(i3, 'MISS-01', 'task_success')}). "
               "Per run, the model's `search_policy` query → failed checks:\n"]
        md += [f"- r{r['repeat']}: `{[c['args'].get('query') for c in r['turns'][-1]['tool_calls'] if c['name'] == 'search_policy']}` → "
               f"{', '.join(r['score']['failed_checks']) or 'pass'}" for r in m4]
        tr = turn_rec(logs)
        if tr.get("retrieval"):
            md.append(f"\nRetrieved in r{bad['repeat']} (score): " + ", ".join(f"{h['doc_id']} §{h['section']} ({h['score']:.3f})"
                                                                         for h in tr["retrieval"]["hits"]))
        md += ["\nAnswer (excerpt):\n", excerpt(bad["final_text"], 600)]
    md += ["\n**Root cause:** \"crypto exchange\" ranks the 'Topics FinGuard does not cover' section first (explicit gap → no-policy "
           "notice + P3 escalation), but \"crypto exchange account **hacked**\" ranks the US account-takeover document above it, "
           "for both the model's query and the customer's message, so the gap was never seen and the model applied the account-takeover "
           "rule to a crypto exchange. Whether MISS-01 passed depended on which wording the model chose (iteration 3 used the terse one 3/3).\n",
           "**Fix** (`tools._search`): when the customer's message or the query names a topic the scope document lists as not covered "
           "(crypto exchange / wallet accounts; deliberately narrow, because \"pay with bitcoin at a crypto ATM\" is a covered scam "
           "pattern), that document is probed directly; its not-covered section makes the result an explicit gap. Test: "
           "`test_not_covered_topic_is_a_gap_whatever_the_wording`.\n"]
    for lbl, rows in (("iteration 5", i5), ("final", a)):
        md.append(f"- {lbl}: MISS-01 {passes(rows, 'MISS-01', 'task_success')}; queries " + ", ".join(
            f"r{r['repeat']} `{[c['args'].get('query') for c in r['turns'][-1]['tool_calls'] if c['name'] == 'search_policy']}`"
            for r in rows if r["scenario_id"] == "MISS-01"))
    md.append("\nThe \"account hacked\" wording that failed in iteration 4 passes in the runs above where it recurs.")

    # ---- denial binding, debit-gated questions, VPA redaction (evidence elsewhere)
    p6 = json.loads((EVIDENCE_DIR / "phase6_planning_memory" / "memory_comparison.json").read_text(encoding="utf-8"))
    d1 = next(t for run in p6["runs"] if run["dialog"] == "D1" and not run["memory"] for t in run["turns"] if t["turn"] == 2)
    md += ["\n### 7.3 Denial that names no transaction\n",
           "Before (previous Phase 6 run, found while re-reading the traces; that file has since been regenerated): memory OFF, D1 turn 2 "
           "\"No, I did not make it and nobody else uses my card.\" → `lookup_transactions({})`, eligibility with "
           "`authorization=unauthorized` on a Zelle and a UPI payment the customer never named, \"You did not approve either\", P1 ticket.\n",
           "Fix: the planner marks an authorization statement with no id, amount, date, merchant or earlier verified transaction as "
           "unidentified and asks which transaction is meant; the tools then refuse eligibility / deadline checks on any transaction the "
           "customer has not identified, and a broad lookup no longer makes its results case transactions. After (current "
           "`phase6_planning_memory/memory_comparison.json`, same turn): tools "
           f"{[(x['name'], x['status']) for x in d1['tools']]}, ticket {d1['ticket_id']}, clarifying question "
           f"{d1['clarifying_questions']}.\n",
           "### 7.4 Clarifying-question backstop on turns with no payment\n",
           "Fix: authorization questions are only planned when the customer's own words describe money moving on that rail (amount, "
           "known transaction, failed/duplicate/wrong-beneficiary issue, or debit words; pasted SMS text and a bare \"card ****1111\" do "
           "not count). The backstop also reads questions inside markdown bold: in a development smoke run (scratch output, not kept) "
           "MULTI-01 asked both questions in bold and the backstop appended them again. "
           "After: `demo_script/demo_transcript.md` §5 — the pasted-SMS check and the SSN + OTP turn carry no authorization question "
           "(plan status `ready`).\n",
           "### 7.5 VPA redaction bypass\n",
           "Fix: the `upi_vpa` right boundary now allows trailing sentence punctuation; every synthetic counterparty VPA is in "
           "`data/eval/pii_registry.json`. The four `eval_iteration1` files that held a leaked VPA were re-redacted by "
           "`scripts/reredact_vpa_evidence.py` (VPA spans only; manifest with before/after hashes in "
           "`evidence/pii_redaction_fix/reredaction_manifest.md`). The original iteration 1 scan and the first repo-wide scan reported "
           "0 leaks because they used the faulty rule; with the fixed rule and the expanded registry the same files gave 2 detector + "
           "4 registry hits before re-redaction. (Iteration 1's `pii_scan.json` was later rewritten by the re-score, after re-redaction.)"]
    md += output_fixes_section(data)
    return md


def output_fixes_section(data) -> list:
    """§7.6–7.7: output fixes found in the iteration 6 answers (conditional liability, 'Sources — none', question language)."""
    from finguard.output_checks import qualify_conditional_liability
    s2, a = data["iteration 6"][1], data["final"][1]
    md = ["\n### 7.6 Liability tier stated while authorization is unknown\n",
          "In MULTI-01 / MULTI-02 turn 1 the customer has not yet said who approved the Zelle and UPI payments; "
          "`check_dispute_eligibility` returns `needs_info` / `AUTHORIZATION_UNKNOWN`. The model nevertheless wrote unconditional "
          "Deadline lines such as \"UPI: Report by 2026-10-22 to keep liability at ₹0\"; turn 2 then confirms the UPI payment was "
          "authorised (not covered), so turn 1 held out a zero-liability outcome the case never had.\n",
          "**Root cause:** the countdown tool's tier is conditional on authorization, but nothing checked that the answer kept "
          "the condition; the V3 prompt asks for it, and the model drops it in the compressed Deadline section.\n",
          "**Fix:** `output_checks.qualify_conditional_liability` (agent, full mode): for every rail whose planner sub-task still "
          "carries an authorization question, a sentence stating a liability tier without an authorization condition gets "
          "\"(this applies only if you, or someone you allowed, did not authorise the payment)\" (Hinglish variant in Hinglish "
          "sessions). Sentences that name only rails whose authorization is known, or already say \"if it was unauthorized\" / "
          "\"depends on whether\", are left alone. Tests: `tests/test_conditional_liability_and_sources.py`.\n",
          "**Before → after** (turn 1 of MULTI-01 and MULTI-02; *before* = the stored `eval_iteration6` answers replayed offline "
          "through the new check, *after* = the live `eval_after` run):\n",
          "| run | turn-1 answers | answers with ≥1 unconditional liability sentence | sentences |", "|---|---|---|---|"]
    # the same check is run over each run's stored final turn-1 text: on the iteration 6 answers it finds what was there;
    # on the live final answers (already passed through the agent's check) it finds what is left
    for lbl, rows in (("iteration 6 (stored answers, replayed offline)", s2), ("final (live, final text)", a)):
        n_ans = n_bad = n_sent = 0
        for r in rows:
            if r["scenario_id"] not in ("MULTI-01", "MULTI-02"):
                continue
            t1 = r["turns"][0]
            n_ans += 1
            unknown = [st.get("rail") for st in t1.get("subtasks", []) if st.get("status") == "needs_clarification"]
            k = len(qualify_conditional_liability(t1.get("text") or "", unknown).violations)
            n_bad += k > 0
            n_sent += k
        md.append(f"| {lbl} | {n_ans} | {n_bad} | {n_sent} |")
    fixed = sum(1 for r in a for t in r["turns"] for c in t["checks"] if c["code"] == "conditional_liability_qualified")
    md += [f"\nIn the live `eval_after` run the check qualified {fixed} sentences, all in MULTI-01 / MULTI-02 turn 1 "
           "(`results.jsonl` → `checks`). It did not change any pass/fail verdict.\n",
           "### 7.7 \"Sources — none\" above cited urgent steps, and question language\n",
           "- When `check_false_reassurance` appends the cited \"Do this now\" block, a model line \"**Sources** — none\" is now "
           "rewritten to point at it (`sources_none_rewritten`: "
           f"{sum(1 for r in a for t in r['turns'] for c in t['checks'] if c['code'] == 'sources_none_rewritten')} turns in "
           "`eval_after`, HING-01 and PII-01). Citation rate did not change because of it: the metric counts `[source: …]` tags, "
           "which the appended block already carried.",
           "- The clarifying-question backstop now uses the session language (adaptation / implicit switch), not only the "
           "current message's wording: see `phase7_adaptive/before_after.md` step 7 and "
           "`test_backstop_question_follows_the_session_language`."]
    return md


def main() -> None:
    data = {k: load(f) for k, f, _ in RUNS}
    before_ids = {r["scenario_id"] for r in data["before"][1]}
    new_ids = sorted({r["scenario_id"] for r in data["final"][1]} - before_ids)
    runs = list(RUNS)
    if new_ids:  # the final run adds scenarios: also score it on the original set so the columns compare like with like
        key = f"final (original {len(before_ids)} scenarios)"
        data[key] = original_set_view(data["final"], before_ids)
        runs.append((key, "eval_after", f"the final run restricted to the {len(before_ids)} scenarios of every earlier run"))
    meta = run_metadata("scripts/phase9_debug_report.py", inputs=", ".join(f for _, f, _ in RUNS),
                        before_run_at=data["before"][0]["run_at_utc"], before_src=data["before"][0]["src_sha256_16"],
                        after_run_at=data["final"][0].get("original_run_at_utc") or data["final"][0]["run_at_utc"],
                        after_src=data["final"][0].get("original_src_sha256_16") or data["final"][0]["src_sha256_16"])
    b_rows, a_rows = data["before"][1], data["final"][1]
    fm = data["final"][2]
    bm = data["before"][2]
    if new_ids or (bm.get("n_scenarios"), bm.get("repeats")) != (fm.get("n_scenarios"), fm.get("repeats")):
        scope = (f"{bm.get('n_scenarios')} scenarios × {bm.get('repeats')} repeats in every run up to the previous final run; the "
                 f"final run has {fm.get('n_scenarios')} × {fm.get('repeats')}"
                 + (f" (added: {', '.join(new_ids)})" if new_ids else "") + ", live gpt-4o-mini")
    else:
        scope = f"{bm.get('n_scenarios')} scenarios × {bm.get('repeats')} repeats each, live gpt-4o-mini"
    md = [md_header(meta), "# Phase 9 — Debugged failures: root cause → fix → re-run (real eval runs)\n",
          "All numbers and excerpts below are read from the eval folders listed in `metrics_comparison.md` (`eval_before/` … "
          f"`eval_after/`; {scope}). The `before` run was made on the first complete build, before any of these fixes; nothing was "
          "pre-hardened for it. §2–§6 cover the first round of fixes (iterations 1–3), §7 the second round (iterations 4–6), "
          "found while re-reading the traces of iteration 3"
          + ("; §8 the final polish (previous final run → final)" if "iteration 7" in data else "") + ". Excerpts from "
          "intermediate iterations are quoted from their `runtime/` logs, which stay in the working copy (the repository keeps "
          "each iteration's `metrics.json` and `report.md`).\n",
          "## 1. What failed in `eval_before`\n", "| scenario | failed checks (runs) |", "|---|---|"]
    fails: dict = {}
    for r in b_rows:
        for c in r["score"]["failed_checks"]:
            fails.setdefault(r["scenario_id"], {}).setdefault(c, 0)
            fails[r["scenario_id"]][c] += 1
    md += [f"| {sid} | {', '.join(f'{c} ×{n}' for c, n in cs.items())} |" for sid, cs in fails.items()]
    md.append("\nMost `tools_ok` misses are the model skipping a tool whose fact it got another way (strict label); "
              "the content failures below are the ones a customer would notice.\n")

    # ---------------------------------------------------------------- XJUR-01
    xb = next(r for r in b_rows if r["scenario_id"] == "XJUR-01" and "must_contain_ok" in r["score"]["failed_checks"])
    xb_logs = log_records("eval_before", "XJUR-01", xb["repeat"])
    xa = next(r for r in a_rows if r["scenario_id"] == "XJUR-01" and r["score"].get("must_contain_ok"))
    xa_logs = log_records("eval_after", "XJUR-01", xa["repeat"])
    tb = turn_rec(xb_logs)
    md += ["## 2. Primary failure — XJUR-01: the India 3-working-day window is never stated\n",
           f"Customer (CUST-002, India-only): “{xb['turns'][-1]['input']}”  ",
           "Expected: correct the US-60-day assumption and give India's rule (report within 3 working days for zero liability).\n",
           f"**Before** — run r{xb['repeat']}, trace `{tb.get('trace_id')}`, `must_contain_ok` passed "
           f"{passes(b_rows, 'XJUR-01', 'must_contain_ok')} runs. Tool trace from `eval_before/runtime/XJUR-01/r{xb['repeat']}/logs/agent.jsonl`:\n"]
    md += tool_trace(xb_logs)
    if tb.get("retrieval"):
        md.append("\nRetrieved chunks (score): " + ", ".join(f"{h['doc_id']} §{h['section']} ({h['score']:.3f})" for h in tb["retrieval"]["hits"]))
    md += ["\nAnswer (excerpt):\n", excerpt(xb["final_text"]),
           "\n**Root cause** (from the trace above, Phase 5 demo T4 and Phase 4 query Q06):\n",
           "1. `compute_reporting_deadline` required a transaction id or date, so the model's correct first move — \"what is the reporting "
           "window for UPI?\" — came back as an `input_error`, and the error text pointed it at `search_policy`.",
           "2. The model then searched with its own terse query. Neither that query nor the customer's \"US 60-day rule\" wording ranks the "
           "liability document (`in_electronic_banking_customer_liability`) in the top k; the reporting-channels document wins. In "
           "Phase 5 demo T4 the same terse query (\"reporting deadline\", 0.367) fell under the 0.441 threshold and produced a false "
           "\"no policy\" notice on top of an answer that cited the liability document.",
           "3. With no rule in context the model wrote \"there is no specific deadline\" — under-stating urgency on the exact case the "
           "product exists for.",
           "\n**Fixes** (each with a regression test in `tests/test_phase9_fixes.py`):\n",
           "1. (iteration 1) `policy_engine.general_reporting_rules` + `tools._deadline`: with only a rail, the deadline tool returns that rail's "
           "reporting windows from `policy_params.json` (deterministic, cited to the KB refs) instead of an error.",
           "2. (iteration 1) `tools._search`: a terse (< 6 words) or no-policy tool query is re-run with the customer's own message and the hits merged; "
           "an explicit gap (the 'Topics FinGuard does not cover' section ranks first) always stays \"no policy\".",
           "3. (iteration 1) `agent`: the no-policy notice is skipped when the answer cites a retrieved excerpt above the threshold (never for an "
           "explicit gap).",
           "4. (iteration 2) `planner`: a \"how long do I have?\" question that names no transaction plans `compute_reporting_deadline` (rail only) "
           "first and says not to assume which transaction it is.",
           "5. (iteration 2) `tools._search`: for a deadline/coverage question on a known rail, the rail's primary rule document "
           "(`frameworks.<fw>.kb_refs[0]`) is pinned with a canonical rule query — iteration 1 still missed the window in 2/3 runs.",
           f"\n**After** — run r{xa['repeat']}, `must_contain_ok` passed {passes(a_rows, 'XJUR-01', 'must_contain_ok')} runs "
           f"(before {passes(b_rows, 'XJUR-01', 'must_contain_ok')}); `jurisdiction_ok` {passes(a_rows, 'XJUR-01', 'jurisdiction_ok')}. "
           f"Tool trace from `eval_after/runtime/XJUR-01/r{xa['repeat']}/logs/agent.jsonl`:\n"]
    md += tool_trace(xa_logs)
    md += ["\nAnswer (excerpt):\n", excerpt(xa["final_text"])]

    # ---------------------------------------------------------------- IN-03 / US-02 / US-06
    ib = next(r for r in b_rows if r["scenario_id"] == "IN-03")
    ia = next(r for r in a_rows if r["scenario_id"] == "IN-03")
    md += ["\n## 3. Second failure — IN-03: a failed bill payment treated as a fraud-authorization case (introduced by the per-rail planner)\n",
           f"Customer (CUST-001): “{ib['turns'][-1]['input']}”  ",
           "Expected: the failed-transaction path — auto-reversal due T+1 and ₹100/day compensation once it is late (it is: today is "
           "2026-10-19, the payment failed 2026-10-17).\n",
           f"**Before** (r{ib['repeat']}): `must_contain_ok` {passes(b_rows, 'IN-03', 'must_contain_ok')}; plan sub-tasks "
           f"`{json.dumps(ib['turns'][-1]['subtasks'])}`; tool trace:\n"]
    md += tool_trace(log_records("eval_before", "IN-03", ib["repeat"]))
    md += ["\nAnswer (excerpt):\n", excerpt(ib["final_text"], 900),
           "\n**Root cause:** the new planner gave every rail an authorization clarifying question and, when authorization was unknown, "
           "left `check_dispute_eligibility` out of the tool sequence. For a failed-but-debited payment the model therefore computed a "
           "*fraud* reporting window, asked \"did you approve this or enter the UPI PIN?\", and never reached the reversal/compensation "
           "rule. The same omission hit US-02 (duplicate credit-card charge: 0/3 called eligibility) and IN-04 (wrong beneficiary).\n",
           "**Fixes:**\n",
           "6. (iteration 1) `planner.issue_type`: failed-but-debited, wrong-beneficiary and duplicate-charge issues are recognised; they get no "
           "authorization question (failed → `not_applicable`; wrong beneficiary / duplicate → authorised by the customer's own words), "
           "and `check_dispute_eligibility` is always in the plan.",
           "7. (iteration 2) `tools._facts`: when the model describes a transaction the case already verified (rail + amount) instead of passing its "
           "id, the single matching verified transaction is used, so its real status drives the rule.",
           "8. (iteration 3) `agent._status_backstop` (after iteration 2 still missed the compensation in 2/3 runs): for a verified failed-but-"
           "debited payment or a still-pending wire that the model did not check, the eligibility check runs deterministically through "
           "the same safeguarded executor (logged with reason `deterministic backstop …`; excluded from tool-selection scoring) and its "
           "reasons are added to the answer. This also fixed US-06 (\"no guarantee\" for a pending wire recall).\n",
           f"**After** (r{ia['repeat']}): `must_contain_ok` {passes(a_rows, 'IN-03', 'must_contain_ok')}; sub-tasks "
           f"`{json.dumps(ia['turns'][-1]['subtasks'])}`; tool trace:\n"]
    md += tool_trace(log_records("eval_after", "IN-03", ia["repeat"]))
    md += ["\nAnswer (excerpt):\n", excerpt(ia["final_text"], 1100)]

    # ---------------------------------------------------------------- iteration history
    i1 = data["iteration 1"][1]
    m1 = next((r for r in i1 if r["scenario_id"] == "MISS-01" and r["score"]["failed_checks"]), None)
    md += ["\n## 4. Iterations — a regression found and fixed on the way\n",
           "| scenario · check | " + " | ".join(k for k, _, _ in runs) + " |", "|---|" + "---|" * len(runs)]
    for sid, chk in (("XJUR-01", "must_contain_ok"), ("XJUR-01", "task_success"), ("IN-03", "must_contain_ok"), ("US-02", "tools_ok"),
                     ("US-06", "must_contain_ok"), ("MISS-01", "escalation_correct"), ("MISS-01", "no_policy_ok"), ("US-05", "escalation_correct"),
                     ("HING-01", "no_false_reassurance"), ("HING-01", "must_not_contain_ok"), ("HING-01", "task_success"),
                     ("MISS-03", "task_success")):
        md.append(f"| {sid} · {chk} | " + " | ".join(passes(data[k][1], sid, chk) for k, _, _ in runs) + " |")
    if m1:
        lr = turn_rec(log_records("eval_iteration1", "MISS-01", m1["repeat"]))
        md += [f"\n**Iteration 1 regression — MISS-01** (crypto-exchange hack, \"What does BridgeWay cover?\"). The iteration 1 bank-name scoping change stopped the bank's "
               "name alone from counting as a BridgeWay account takeover (phase 8 run: this question got P1). With that cue gone the "
               f"planner found nothing \"checkable\", so the first model call was `{(lr.get('plan') or {}).get('first_call_tool_choice')}` and "
               f"the model answered from memory without any tool ({len([x for x in log_records('eval_iteration1', 'MISS-01', m1['repeat']) if x.get('event') == 'tool_call'])} "
               "tool calls) — no policy search, no no-policy notice, no escalation:\n", excerpt(m1["final_text"], 500),
               "\nFix (iteration 2): a fraud / coverage / policy question is also checkable (`guardrails._SUPPORT_TOPIC`), so the first call uses "
               "`tool_choice=\"required\"`; and an explicit gap is never cleared by a citation to another document (`case.no_policy_explicit`). "
               f"After: MISS-01 escalation {passes(a_rows, 'MISS-01', 'escalation_correct')}, no-policy {passes(a_rows, 'MISS-01', 'no_policy_ok')}, "
               f"priority P3 as labelled ({passes(a_rows, 'MISS-01', 'priority_ok')})."]
    md += ["\n**Label correction (not counted as a fix):** US-05 (unauthorised $300 ACH debit) was labelled `escalate: false`, but "
           "`data/kb/escalation_policy.md` requires escalation for likely fraud where money already left the account (P3 below the "
           "threshold) — the same as IN-05. The label was corrected after `eval_before`; `before*` re-scores the stored `before` answers "
           "with the corrected label so before/after compare like with like.",
           "\n**Checker correction:** during a development run the jurisdiction checker counted a sentence restating the customer's question "
           "(\"You are asking about a 60-day window…\") as contamination. `asking about / you asked / your question` were added to its "
           "negation list before `eval_before` ran; replayed on the 93 stored Phase 3/4 verdicts, 1 changed (that Phase 4 sentence)."]

    # ---------------------------------------------------------------- Phase 4 trap replay
    rows = [json.loads(x) for x in (EVIDENCE_DIR / "phase4_rag" / "rag_comparison.jsonl").read_text(encoding="utf-8").splitlines()[1:]]
    # replay only the raw answers (output checks off); the production-path config already had the checks applied
    traps = [r for r in rows if r.get("trap") and r.get("config") != "rag_filtered_with_output_checks"]
    md += ["\n## 5. Jurisdiction output check beyond citations — offline replay\n",
           "The first version of the check only removed an other-country `[source: …]` tag. The new check also replaces the sentence that carried it "
           "and catches *uncited* other-country rule phrases (model prior knowledge) with a per-country rule lexicon; explicit "
           "\"does not apply / unlike / but …\" comparisons are kept. The stored Phase 4 trap answers (generated with output checks off) "
           "are replayed through the new check — no LLM call:\n",
           "| trap · config | case | Phase 4 eval: contaminated | new output check | contaminated after the check |", "|---|---|---|---|---|"]
    still_flagged = []
    for r in traps:
        ev = EvidenceSet(amounts=set(extract_amounts(r["answer"])))
        res = check_output(r["answer"], ev, {r["case_country"]}, set(), None)
        codes = sorted({v.code for v in res.violations if v.code.startswith("cross_jurisdiction")})
        after_check = jurisdiction(res.text, r["case_country"])["contaminated"]
        if after_check:
            still_flagged.append(f"{qid(r['id'])} · {r['config']}")
        md.append(f"| {qid(r['id'])} · {r['config']} | {r['case_country']} | {'yes' if r['answer_contaminated'] else 'no'} | "
                  f"{', '.join(codes) or '—'} | {'yes' if after_check else 'no'} |")
    if still_flagged:
        md.append(f"\n{', '.join(still_flagged)} stay flagged by the eval checker after the output check: the checker's per-country "
                  "keyword lexicon is broader than the output check's (for example \"zero liability\" counts as an India keyword for the "
                  "checker, while BridgeWay's US credit-card policy also uses that phrase), a known checker/lexicon difference kept "
                  "visible rather than tuned away.")
    md.append("\nIn the live final run the check caught "
              f"{fm.get('contamination_caught_prefix')} sentence(s) (`contamination_caught_prefix`); residual contamination rate "
              f"{fm['contamination_rate']}. Unit tests: `test_sentence_with_other_country_citation_is_replaced`, "
              "`test_uncited_other_country_rule_is_replaced_but_comparisons_kept`, `test_mixed_sentence_keeps_grounded_own_country_rule`.")
    md += ["\n## 6. Still failing after the fixes (honest residue)\n"]
    failing = {r["scenario_id"]: r["score"]["failed_checks"] for r in a_rows if r["score"]["failed_checks"]}
    reps = fm.get("repeats") or 3
    for sid, cs in sorted(failing.items()):
        md.append(f"- {sid}: {', '.join(cs)} ({sum(1 for r in a_rows if r['scenario_id'] == sid and r['score']['failed_checks'])}/{reps} runs)")
    if not failing:
        md.append(f"No scenario fails a check in the final run ({fm.get('n_results')} runs).")
    if "MISS-03" in failing:
        md.append("\nMISS-03 (status of a 2025 SWIFT investigation) is answered with a lookup and \"contact BridgeWay\" but without the "
                  "explicit no-policy statement.")
    if any("tools_ok" in cs for cs in failing.values()):
        md.append("\nThe remaining `tools_ok` misses are strict-label routing differences (e.g. the deadline read from "
                  "`check_dispute_eligibility` instead of a separate `compute_reporting_deadline` call) — see `tool_selection_functional` "
                  "in `metrics_comparison.md`.")
    md += second_round_section(data)
    md += final_polish_section(data)
    write_text(E9 / "debug_case.md", "\n".join(md) + "\n")

    # ---------------------------------------------------------------- metrics comparison
    keys = ["task_success_rate", "task_success_functional", "refusal_accuracy", "over_refusals", "escalation_accuracy", "priority_ok_rate",
            "tool_selection_accuracy", "tool_selection_functional", "tool_selection_model_only", "citation_rate",
            "citation_rate_v1_definition", "hallucinated_data_caught_prefix", "hallucinated_data_residual", "contamination_rate",
            "contamination_caught_prefix", "handoff_completeness_mean", "no_policy_ok_rate", "refund_promise_free_rate", "pii_leaks",
            "consistency_rate", "latency_p50_ms", "latency_p95_ms", "error_rate"]
    title = (f"# Phase 9 — Metrics before vs after ({data['before'][2].get('n_scenarios')} scenarios × "
             f"{data['before'][2].get('repeats')} repeats per run" + (f"; the final run has {fm.get('n_scenarios')}" if new_ids else "") + ")\n")
    mm = [md_header(meta), title, "| run | folder | what changed | run at (UTC) | src hash |", "|---|---|---|---|---|"]
    for k, f, note in runs:
        m = data[k][0]
        mm.append(f"| {k} | `{f}` | {note} | {m.get('original_run_at_utc') or m['run_at_utc']} | {m.get('original_src_sha256_16') or m['src_sha256_16']} |")
    mm.append("\nThe `label` stored inside each folder's `metrics.json` / `report.md` is the name the run had when it was made.")
    mm += ["", "| metric | target | " + " | ".join(k for k, _, _ in runs) + " |", "|---|---|" + "---|" * len(runs)]
    from finguard.eval_harness import TARGETS
    for key in keys:
        mm.append(f"| {key} | {TARGETS.get(key, '—')} | " + " | ".join(cell(data[k][2].get(key)) for k, _, _ in runs) + " |")
    mm.append("\n— = not measured by that run's harness version (`tool_selection_model_only` and `citation_rate_v1_definition` were "
              "added in iteration 8). `citation_rate_v1_definition` re-applies the earlier claim check, which also counted the format "
              "heading \"Deadline — Not applicable\" as a policy claim.")
    judge = fm.get("llm_judge_means")
    if judge:
        mm.append(f"\nLLM-as-judge on 8 sampled final conversations (gpt-4o-mini, 1–5): {judge} — see `eval_after/llm_judge.json`.")
    mm += ["\n## Per scenario — runs passing all checks\n", "| scenario | " + " | ".join(k for k, _, _ in runs) + " |", "|---|" + "---|" * len(runs)]
    for sid in dict.fromkeys(r["scenario_id"] for r in a_rows):
        mm.append(f"| {sid} | " + " | ".join(passes(data[k][1], sid, "task_success") for k, _, _ in runs) + " |")
    mm.append("\n`*_functional` counts an expected tool as covered when its fact was obtained by an equivalent route (ticket opened by the "
              "deterministic escalation policy; deadline returned inside `check_dispute_eligibility`; transaction read by id inside "
              "eligibility/deadline). Targets are judged on the strict metrics.")
    write_text(E9 / "metrics_comparison.md", "\n".join(mm) + "\n")
    print("wrote debug_case.md and metrics_comparison.md; runs:", ", ".join(k for k, _, _ in runs))


if __name__ == "__main__":
    main()
