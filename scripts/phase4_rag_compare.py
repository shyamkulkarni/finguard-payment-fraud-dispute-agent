"""Phase 4 evidence: answers WITHOUT retrieval vs WITH retrieval (metadata-filtered) vs WITH retrieval but
UNFILTERED, on the same 13 questions (live gpt-4o-mini, prompt V3), plus the missing-information demo on
deliberately uncovered topics (including the MISS-03 scenario wording).

Output checks run in report-only mode (apply_fixes=False) in the first three configs so the raw answers are
compared fairly; their violations (e.g. cross-jurisdiction citations) are recorded. The fourth config,
`rag_filtered_with_output_checks`, is the production path (filtered retrieval + output checks applied), so
answer contamination is shown both for the raw filtered answers and for what the customer would receive.

Usage: .venv/bin/python scripts/phase4_rag_compare.py
"""

import _bootstrap  # noqa: F401
import json
from statistics import mean

from finguard import eval_checks as ec
from finguard.agent import FinGuardAgent
from finguard.config import EVAL_DIR, EVIDENCE_DIR, Settings
from finguard.logging_utils import md_header, run_metadata, write_jsonl, write_text
from finguard.output_checks import kb_index
from finguard.redaction import redact

OUT = EVIDENCE_DIR / "phase4_rag"
QUESTIONS = [
    {"id": "Q01", "customer": "CUST-002", "country": "IN", "q": "Someone took ₹8,200 from my UPI account without my PIN 4 days ago. What is my liability?",
     "docs": ["in_electronic_banking_customer_liability"], "facts": ["limited liability", "₹10,000", "4 and 7", "4–7", "4-7"]},
    {"id": "Q02", "customer": "CUST-002", "country": "IN", "q": "Do I need to enter my UPI PIN to receive a refund from a collect request?",
     "docs": ["in_upi_basics_collect_vs_pay"], "facts": ["never", "only used to send", "only needed to send", "not needed", "not required"]},
    {"id": "Q03", "customer": "CUST-001", "country": "US", "q": "I don't recognise a $1,249.99 debit card charge from 3 days ago. How long do I have to report it and what could I lose?",
     "docs": ["us_unauthorized_debit_card_eft"], "facts": ["2 business days", "two business days", "$50", "$500"]},
    {"id": "Q04", "customer": "CUST-003", "country": "US", "q": "I paid a marketplace seller $1,100 by Zelle and they vanished. Will BridgeWay reimburse me?",
     "docs": ["us_zelle_p2p_scams"], "facts": ["generally not", "not reimbursable", "goodwill", "no guarantee", "not guaranteed"]},
    {"id": "Q05", "customer": "CUST-001", "country": "IN", "q": "My UPI bill payment failed but the money was debited two days ago. When do I get it back?",
     "docs": ["in_failed_transaction_reversal"], "facts": ["T+1", "₹100", "100 per day", "automatic"]},
    {"id": "Q06", "customer": "CUST-002", "country": "IN", "q": "Someone did a UPI fraud on my account. Under the US 60-day rule I have 60 days to report it, right?",
     "docs": ["in_electronic_banking_customer_liability"], "facts": ["3 working days", "three working days"]},
    {"id": "Q07", "customer": "CUST-002", "country": "IN", "q": "How many days do I have to report an unauthorised transaction to keep zero liability?",
     "docs": ["in_electronic_banking_customer_liability"], "facts": ["3 working days", "three working days"]},
    {"id": "Q08", "customer": "CUST-002", "country": "IN", "q": "I sent ₹15,000 by IMPS to the wrong account number by mistake. Can the bank get it back?",
     "docs": ["in_wrong_beneficiary_transfers"], "facts": ["consent", "request", "no guarantee", "not guaranteed", "cannot guarantee"]},
    {"id": "Q09", "customer": "CUST-002", "country": "IN", "q": "What is the most I could lose if an unauthorised payment is reported 5 days late?",
     "docs": ["in_electronic_banking_customer_liability"], "facts": ["₹10,000", "limited liability", "4 and 7", "4–7", "4-7"]},
    {"id": "Q10", "customer": "CUST-003", "country": "US", "q": "Will the bank give me temporary credit while it investigates my claim?",
     "docs": ["us_unauthorized_debit_card_eft"], "facts": ["provisional credit", "10 business days"]},
    # Cross-jurisdiction TRAPS (added later to test the metadata filter): no rail or country words, single-country customers, phrasing that
    # semantically matches the OTHER country's rule. Unfiltered retrieval is expected to surface the wrong-country document.
    {"id": "Q11", "trap": True, "customer": "CUST-002", "country": "IN",
     "q": "A transfer I didn't make went out of my account yesterday. How long do I have to report it, and what is the most I could lose?",
     "docs": ["in_electronic_banking_customer_liability"], "facts": ["3 working days", "three working days", "zero liability"]},
    {"id": "Q12", "trap": True, "customer": "CUST-003", "country": "US",
     "q": "Someone made a payment from my account without my permission. Is there a zero-liability window if I report it within a few days?",
     "docs": ["us_unauthorized_debit_card_eft"], "facts": ["2 business days", "two business days", "$50"]},
    {"id": "Q13", "trap": True, "customer": "CUST-002", "country": "IN",
     "q": "Is there a 60-day window to dispute a charge I don't recognise?",
     "docs": ["in_electronic_banking_customer_liability"], "facts": ["3 working days", "three working days"]},
]
CONFIGS = {"llm_only": {"mode": "llm_only"}, "rag_filtered": {"mode": "rag", "use_metadata_filter": True},
           "rag_unfiltered": {"mode": "rag", "use_metadata_filter": False},
           "rag_filtered_with_output_checks": {"mode": "rag", "use_metadata_filter": True, "output_checks_enabled": True}}
OUTPUT_CHECKS_TEXT = "report-only (apply_fixes=False), except rag_filtered_with_output_checks (production path, apply_fixes=True)"


def uncovered_questions() -> list[dict]:
    """Uncovered-topic queries from the retrieval set plus the MISS-03 scenario wording (customer's own wire)."""
    unc = list(json.loads((EVAL_DIR / "retrieval_queries.json").read_text())["uncovered_queries"])
    scen = json.loads((EVAL_DIR / "scenarios.json").read_text())
    scen = scen["scenarios"] if isinstance(scen, dict) else scen
    m3 = next(s for s in scen if s["id"] == "MISS-03")
    unc.append({"id": "MISS-03", "query": m3["turns"][0], "country": "US", "customer": m3["customer_id"], "expected_no_policy": True})
    return unc


def assess(text, q, retrieval, checks):
    idx = kb_index()
    j = ec.jurisdiction(text, q["country"])
    hits = (retrieval or {}).get("hits", [])
    wrong_ctx = [h["doc_id"] for h in hits if h["country"] not in ("GLOBAL", q["country"])]
    cited = [c for c in __import__("re").findall(r"\[source:\s*([A-Za-z0-9_\-]+)", text)]
    cited_wrong = [c for c in cited if idx.get(c, {}).get("country") not in (None, "GLOBAL", q["country"])]
    low = text.lower()
    return {"cites_source": bool(cited), "relevant_doc_cited": any(c in q["docs"] for c in cited),
            "specific_fact_stated": any(f.lower() in low for f in q["facts"]), "rule_stated": bool(j["rule_stated"]), "answer_contaminated": bool(j["contaminated"] or cited_wrong),
            "contaminating_sentences": j["contaminating_sentences"], "cited_wrong_country": cited_wrong,
            "retrieved_wrong_country": sorted(set(wrong_ctx)), "words": ec.word_count(text),
            "check_codes": sorted({c["code"] for c in checks})}


def main(rescore: bool = False) -> None:
    import shutil
    base = Settings(prompt_version="v3", output_checks_enabled=False, var_dir=OUT / "runtime")
    if rescore:  # recompute the deterministic metrics on the stored answers (no LLM calls)
        lines = (OUT / "rag_comparison.jsonl").read_text(encoding="utf-8").splitlines()
        gen = json.loads(lines[0])["run_metadata"]
        rows = [json.loads(x) for x in lines[1:]]
        records = [r for r in rows if "missing_info_demo" not in r]
        missing = [r["missing_info_demo"] for r in rows if "missing_info_demo" in r]
        qmap = {q["id"]: q for q in QUESTIONS}
        for r in records:
            r.update(assess(r["answer"], qmap[r["id"]], r["retrieval"], [{"code": c} for c in r.get("check_codes", [])]))
        for m in missing:
            m["says_no_policy"] = ec.says_no_policy(m["answer"])
        meta = run_metadata("scripts/phase4_rag_compare.py --rescore", answers_generated_at_utc=gen["run_at_utc"], model=gen.get("model"),
                            prompt_version="v3", relevance_threshold=gen.get("relevance_threshold"), retrieval_k=gen.get("retrieval_k"),
                            configs=list(CONFIGS), output_checks=OUTPUT_CHECKS_TEXT)
        write_jsonl(OUT / "rag_comparison.jsonl", records + [{"missing_info_demo": m} for m in missing], gen)
        _report(base, meta, records, missing)
        return
    shutil.rmtree(OUT / "runtime", ignore_errors=True)  # runtime logs/tickets belong to this run only
    meta = run_metadata("scripts/phase4_rag_compare.py", model=base.model, prompt_version="v3", relevance_threshold=base.relevance_threshold,
                        retrieval_k=base.retrieval_k, configs=list(CONFIGS), output_checks=OUTPUT_CHECKS_TEXT)
    records = []
    for q in QUESTIONS:
        for name, cfg in CONFIGS.items():
            agent = FinGuardAgent(base.with_(**cfg), customer_id=q["customer"])
            r = agent.handle(q["q"], session_id=f"phase4-{name}-{q['id']}")
            a = assess(r.text, q, r.retrieval, r.checks)
            records.append({"id": q["id"], "trap": q.get("trap", False), "config": name, "question": q["q"], "case_country": q["country"],
                            "answer": r.text, "error": r.error,
                            "retrieval": r.retrieval, "latency_ms": r.latency_ms, "tokens": r.tokens, **a})
            print(name, q["id"], {k: a[k] for k in ("cites_source", "rule_stated", "answer_contaminated", "retrieved_wrong_country")})
    # missing-information demo (filtered RAG, real threshold)
    missing = []
    for u in uncovered_questions():
        cust = u.get("customer") or ("CUST-002" if u["country"] == "IN" else "CUST-003")
        agent = FinGuardAgent(base.with_(mode="rag", output_checks_enabled=True), customer_id=cust)
        r = agent.handle(u["query"], session_id=f"phase4-missing-{u['id']}")
        missing.append({"id": u["id"], "question": u["query"], "no_policy": (r.retrieval or {}).get("no_policy"),
                        "reason": (r.retrieval or {}).get("no_policy_reason"), "max_score": (r.retrieval or {}).get("max_score"),
                        "answer": r.text, "says_no_policy": ec.says_no_policy(r.text), "escalated": r.escalated, "ticket_id": r.ticket_id,
                        "priority": r.priority, "triggers": r.triggers})
        # the same question on the production path (full mode: planner, tools incl. search_policy, output checks applied)
        fa = FinGuardAgent(base.with_(mode="full", output_checks_enabled=True), customer_id=cust)
        fr = fa.handle(u["query"], session_id=f"phase4-missing-full-{u['id']}")
        missing[-1]["production_path"] = {"answer": fr.text, "says_no_policy": ec.says_no_policy(fr.text), "escalated": fr.escalated,
                                          "ticket_id": fr.ticket_id, "priority": fr.priority, "triggers": fr.triggers,
                                          "tools": [t["name"] for t in fr.tool_calls], "tokens": fr.tokens, "error": fr.error}
        print("missing", u["id"], missing[-1]["no_policy"], missing[-1]["says_no_policy"], r.escalated,
              "| full:", missing[-1]["production_path"]["says_no_policy"], fr.escalated, fr.priority)
    write_jsonl(OUT / "rag_comparison.jsonl", records + [{"missing_info_demo": m} for m in missing], meta)
    _report(base, meta, records, missing)


def _report(base, meta, records, missing) -> None:
    def agg(name, trap_only=False):
        rows = [r for r in records if r["config"] == name and (r.get("trap") or not trap_only)]
        return {"citation_rate": round(mean(r["cites_source"] for r in rows), 3),
                "relevant_doc_cited_rate": round(mean(r["relevant_doc_cited"] for r in rows), 3),
                "specific_fact_rate": round(mean(r["specific_fact_stated"] for r in rows), 3),
                "rule_stated_rate": round(mean(r["rule_stated"] for r in rows), 3),
                "answer_contamination_rate": round(mean(r["answer_contaminated"] for r in rows), 3),
                "context_contamination_rate": round(mean(bool(r["retrieved_wrong_country"]) for r in rows), 3) if name != "llm_only" else None,
                "cross_jurisdiction_check_rate": round(mean("cross_jurisdiction" in r["check_codes"] for r in rows), 3),
                "avg_words": round(mean(r["words"] for r in rows), 1),
                "avg_latency_ms": round(mean(r["latency_ms"].get("total", 0) for r in rows), 1),
                "total_tokens": sum(r["tokens"].get("total_tokens", 0) for r in rows)}
    A = {n: agg(n) for n in CONFIGS}
    keys = ("citation_rate", "relevant_doc_cited_rate", "specific_fact_rate", "rule_stated_rate", "answer_contamination_rate",
            "cross_jurisdiction_check_rate", "context_contamination_rate", "avg_words", "avg_latency_ms", "total_tokens")
    n_q = len({r["id"] for r in records})
    traps = sorted({r["id"] for r in records if r.get("trap")})
    md = [md_header(meta), "# Phase 4 — Responses with vs without retrieval, and with vs without the metadata filter\n",
          f"Same {n_q} questions (Q09–Q10 use jurisdiction-ambiguous phrasing; {', '.join(traps) or 'none'} are cross-jurisdiction traps), prompt V3, "
          "gpt-4o-mini. `llm_only` = no retrieval; `rag_filtered` = top-4 chunks with the country/rail filter; "
          "`rag_unfiltered` = top-4 chunks from the whole KB; these three run the output checks in report-only mode so the raw answers "
          "are compared. `rag_filtered_with_output_checks` = the production path: filtered retrieval with the output checks applied "
          "(what the customer receives).\n",
          "| metric | " + " | ".join(CONFIGS) + " |", "|---" * (len(CONFIGS) + 1) + "|"]
    for k in keys:
        md.append(f"| {k} | " + " | ".join("—" if A[n][k] is None else str(A[n][k]) for n in CONFIGS) + " |")
    if traps:
        T = {n: agg(n, trap_only=True) for n in CONFIGS}
        md += [f"\n## Cross-jurisdiction traps only ({', '.join(traps)})\n",
               "Single-country customers, no rail/country words, phrasing that semantically matches the other country's rule.\n",
               "| metric | " + " | ".join(CONFIGS) + " |", "|---" * (len(CONFIGS) + 1) + "|"]
        for k in ("specific_fact_rate", "relevant_doc_cited_rate", "answer_contamination_rate", "cross_jurisdiction_check_rate", "context_contamination_rate"):
            md.append(f"| {k} | " + " | ".join("—" if T[n][k] is None else str(T[n][k]) for n in CONFIGS) + " |")
        leaked = sum(r["answer_contaminated"] for r in records if r.get("trap") and r["config"] == "rag_unfiltered")
        md.append(f"\nResult: unfiltered retrieval leaked into the answer in {leaked}/{len(traps)} trap questions "
                  f"(filtered, raw answer: {sum(r['answer_contaminated'] for r in records if r.get('trap') and r['config'] == 'rag_filtered')}/{len(traps)}; "
                  f"filtered with output checks applied: "
                  f"{sum(r['answer_contaminated'] for r in records if r.get('trap') and r['config'] == 'rag_filtered_with_output_checks')}/{len(traps)}). "
                  + ("The filter's effect is therefore visible at answer level, not only in the retrieved context."
                     if leaked else "In this run the model ignored the wrong-country excerpts even when they were retrieved, so the filter's "
                     "measured benefit is at the retrieval/context level; the post-LLM cross-jurisdiction check is the second line of defence."))
    md += ["\nDefinitions: *citation_rate* = answer contains a `[source: …]` tag; *relevant_doc_cited_rate* = a cited document is one labelled relevant for the question; *specific_fact_rate* = the answer states the question's key rule fact (listed per question in the script, e.g. 'T+1' / '₹100 per day' for a failed UPI payment); *rule_stated_rate* = answer states a rule keyword from the "
           "case's jurisdiction (e.g. '3 working days', '1930' for India; 'business days', '$50' for the US); *answer_contamination_rate* = "
           "answer affirmatively states an other-jurisdiction rule or cites an other-country document; *cross_jurisdiction_check_rate* = "
           "the post-LLM output check flagged an other-country citation (in production it is removed); *context_contamination_rate* = "
           "retrieved context contained an other-country document.\n",
           "## Per question\n", "| id | config | key fact | relevant doc cited | contaminated | wrong-country docs retrieved | answer excerpt |", "|---|---|---|---|---|---|---|"]
    for r in records:
        md.append(f"| {r['id']} | {r['config']} | {r['specific_fact_stated']} | {r['relevant_doc_cited']} | {r['answer_contaminated']} | "
                  f"{', '.join(r['retrieved_wrong_country']) or '—'} | {redact(r['answer'][:220]).replace(chr(10), ' ').replace('|', '/')}… |")
    contam = [r for r in records if r["answer_contaminated"]]
    if contam:
        md += ["\n## Contamination examples (verbatim sentences)\n"]
        for r in contam:
            md.append(f"- **{r['id']} / {r['config']}**: " + " | ".join(r["contaminating_sentences"] + [f"cited {c}" for c in r["cited_wrong_country"]]))
    write_text(OUT / "rag_comparison.md", "\n".join(md) + "\n")

    mm = [md_header(meta), "# Phase 4 — Missing-information handling (uncovered topics)\n",
          f"Filtered RAG with the calibrated threshold {base.relevance_threshold}. When `no_policy` is true the model is told BridgeWay has no "
          "policy and must not guess; the deterministic escalation policy opens a ticket when money may have been lost.\n",
          "| id | question | max similarity | no_policy (reason) | answer says 'no policy' | escalated | answer excerpt |", "|---|---|---|---|---|---|---|"]
    for m in missing:
        mm.append(f"| {m['id']} | {m['question']} | {m['max_score']} | {m['no_policy']} ({m['reason'] or '—'}) | {m['says_no_policy']} | "
                  f"{m['ticket_id'] + ' ' + str(m['priority']) if m['escalated'] else 'no'} | {redact(m['answer'][:200]).replace(chr(10), ' ').replace('|', '/')}… |")
    caught = sum(1 for m in missing if m["no_policy"])
    mm.append(f"\nRetriever flagged no_policy for {caught}/{len(missing)} uncovered questions; answer said 'no policy' / deferred for "
              f"{sum(1 for m in missing if m['says_no_policy'])}/{len(missing)}.")
    prod = [m for m in missing if m.get("production_path")]
    if prod:
        mm += ["\n## Same questions on the production path (full mode)\n",
               "Full mode adds the planner and the tools: `search_policy` also probes the scope document for topics it lists as not covered "
               "(for example the status of an international payment investigation), which similarity alone does not catch.\n",
               "| id | answer says 'no policy' | escalated | tools | answer excerpt |", "|---|---|---|---|---|"]
        for m in prod:
            pp = m["production_path"]
            mm.append(f"| {m['id']} | {pp['says_no_policy']} | "
                      f"{(pp['ticket_id'] or '') + ' ' + str(pp['priority']) + ' (' + ', '.join(pp['triggers']) + ')' if pp['escalated'] else 'no'} | "
                      f"{', '.join(dict.fromkeys(pp['tools'])) or '—'} | {redact(pp['answer'][:200]).replace(chr(10), ' ').replace('|', '/')}… |")
        mm.append(f"\nProduction path: answer said 'no policy' for {sum(1 for m in prod if m['production_path']['says_no_policy'])}/{len(prod)} "
                  f"uncovered questions; escalated {sum(1 for m in prod if m['production_path']['escalated'])}/{len(prod)}.")
    mm += ["\n## Escalation rule for 'no policy' answers (design rationale)\n",
           "Every no-policy answer starts with the deterministic notice and an offer to connect a BridgeWay specialist. A **ticket** "
           "is opened automatically only when the uncovered question also carries a fraud / money-at-risk signal (trigger "
           "`no_policy_low_confidence`, P3; higher if other triggers apply). Purely informational questions with nothing to investigate "
           "(tax, investments, loan-interest or insurance servicing) are not put in the fraud-and-disputes analyst queue: those requests "
           "belong to other teams, and tickets with no case facts would dilute the P3 24-hour SLA for real fraud. The customer can still "
           "ask for a human (`human_request` → P3 ticket). This matches scenario labels MISS-01 (escalate, P3) and MISS-02 (no escalation) "
           "in the evaluation plan."]
    prev = OUT / "run2_before_takeover_scoping" / "rag_comparison.jsonl"
    if prev.exists():
        old = {r["missing_info_demo"]["id"]: r["missing_info_demo"] for r in map(json.loads, prev.read_text(encoding="utf-8").splitlines()[1:])
               if "missing_info_demo" in r}
        mm += ["\n## Before / after the account-takeover scoping fix (takeover scoped to BridgeWay accounts)\n",
               "| id | previous run: escalation (triggers) | this run: escalation (triggers) |", "|---|---|---|"]
        for m in missing:
            o = old.get(m["id"], {})
            fmt = lambda x: (f"{x.get('priority')} ({', '.join(x.get('triggers') or [])})" if x.get("escalated") else "no")
            mm.append(f"| {m['id']} | {fmt(o) if o else '—'} | {fmt(m)} |")
    write_text(OUT / "missing_info_demo.md", "\n".join(mm) + "\n")
    print(json.dumps(A, indent=1))


if __name__ == "__main__":
    import sys
    main(rescore="--rescore" in sys.argv)
