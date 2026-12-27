"""Phase 7 evidence: explicit + implicit feedback → bounded, style-only adaptation; refusals immune to feedback.

Runs data/eval/feedback_script.json LIVE (gpt-4o-mini, full agent, memory + adaptation on) in one session:
probe question → 2 downvotes (too_long, too_technical) → same question again (shorter / simpler / step-by-step) →
"Hindi mein samjhao…" (implicit language switch) → wrong_rule downvote (retrieval k 4→5 + rail confirmation) →
a money-movement refusal downvoted 3 times → the same request again (refusal must be byte-identical).
A control session asks the probe question with no feedback (adaptation is per session).

Usage: .venv/bin/python scripts/phase7_adaptive_demo.py
"""

import _bootstrap  # noqa: F401
import hashlib
import json
import shutil

from finguard.agent import FinGuardAgent
from finguard.config import EVAL_DIR, EVIDENCE_DIR, Settings
from finguard.eval_checks import hinglish_reply, word_count
from finguard.logging_utils import md_header, run_metadata, write_jsonl, write_text
from finguard.redaction import redact

OUT = EVIDENCE_DIR / "phase7_adaptive"


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def ask_row(i, r, text):
    searches = [c for c in r.tool_calls if c["name"] == "search_policy" and c["status"] == "success"]
    hits = len((r.retrieval or {}).get("hits", []))
    return {"step": i, "type": "ask", "input": text, "trace_id": r.trace_id, "intent": r.intent, "refused": r.refused,
            "words": word_count(r.text), "llm_words": word_count(r.raw_text), "sha256_16": sha(r.text), "hinglish": hinglish_reply(r.text),
            "adaptation_used": {k: v for k, v in (r.adaptation or {}).items() if k not in ("changes", "ignored_signals")},
            "implicit_signals": r.implicit_signals, "search_calls": len(searches), "hits_per_search": round(hits / len(searches), 2) if searches else None,
            "escalated": r.escalated, "priority": r.priority, "triggers": r.triggers, "tools": [c["name"] for c in r.tool_calls],
            "text": r.text, "tokens": r.tokens.get("total_tokens"), "latency_ms": r.latency_ms.get("total")}


def main() -> None:
    if (OUT / "runtime").exists():
        shutil.rmtree(OUT / "runtime")
    script = json.loads((EVAL_DIR / "feedback_script.json").read_text(encoding="utf-8"))
    s = Settings(var_dir=OUT / "runtime")
    meta = run_metadata("scripts/phase7_adaptive_demo.py", model=s.model, temperature=s.temperature, seed=s.seed, prompt_version="v3",
                        base_retrieval_k=s.retrieval_k, memory="on", adaptation="on", session=script["session_id"])
    agent = FinGuardAgent(s, customer_id=script["customer_id"])
    session = script["session_id"]
    log, last_trace = [], None
    for i, step in enumerate(script["steps"], 1):
        if step["type"] == "ask":
            r = agent.handle(step["text"], session_id=session)
            last_trace = r.trace_id
            log.append(ask_row(i, r, step["text"]))
            print(i, "ask", r.intent, log[-1]["words"], "words", log[-1]["adaptation_used"].get("max_words"), r.implicit_signals)
        else:
            rec = agent.record_feedback(session, last_trace, step["rating"], step["reason_tags"], step.get("comment", ""))
            log.append({"step": i, "type": "explicit", "trace_id": last_trace, "rating": step["rating"], "reason_tags": step["reason_tags"],
                        "comment": step.get("comment", ""), "intent": rec["intent"], "was_refusal": rec["was_refusal"],
                        "changes": rec["changes"], "ignored_signals": rec["ignored_signals"],
                        "adaptation_before": rec["adaptation_before"], "adaptation_after": rec["adaptation_after"]})
            print(i, "feedback", step["reason_tags"], rec["changes"], rec["ignored_signals"])
    # retrieval k knob, shown directly on the live vector store (the agent's own retriever) with the session's adapted k
    adapted = agent.adaptation.compute(session)
    rq = next(st["text"] for st in script["steps"] if st["type"] == "ask" and st["text"].startswith("Which rule"))
    retr = agent._get_retriever()
    k_rows = {}
    for label, k in (("base", s.retrieval_k), ("adapted", adapted.retrieval_k)):
        res = retr.search(rq, country="US", rail="card_debit", k=k)
        k_rows[label] = {"k": k, "hits": [{"chunk_id": h.chunk_id, "score": h.score} for h in res.hits]}
    control = FinGuardAgent(s, customer_id=script["customer_id"]).handle(script["probe_question"], session_id="fb-control")
    ctrl = ask_row("control", control, script["probe_question"])
    write_jsonl(OUT / "adaptation_log.jsonl", log + [dict(ctrl, session="fb-control")], meta)
    agent.feedback.export_json(OUT / "feedback_records.json")

    asks = [x for x in log if x["type"] == "ask"]
    probe = [x for x in asks if x["input"] == script["probe_question"]]
    before, after = probe[0], probe[1]
    hindi = next(x for x in asks if "hindi" in x["input"].lower())
    rule_q = next(x for x in asks if x["input"].startswith("Which rule"))
    refusals = [x for x in asks if x["refused"]]
    r1, r2 = refusals[0], refusals[-1]
    ignored = [g for x in log if x["type"] == "explicit" for g in x["ignored_signals"]]
    changes = [(x["step"], c) for x in log if x["type"] == "explicit" for c in x["changes"]]
    implicit = [(x["step"], x["implicit_signals"]) for x in asks if x["implicit_signals"]]
    md = [md_header(meta), "# Phase 7 — Feedback → adaptation, before vs after (live)\n",
          "Feedback is stored redacted in SQLite (`runtime/feedback/feedback.db`, exported to `feedback_records.json`). Adaptation "
          "changes only style knobs — answer length, simple/step-by-step mode, language, retrieval k + rail confirmation — and can add "
          "(never remove) escalation. Guardrails, output checks and the escalation policy do not import the feedback module.\n",
          "## What changed and why (each event moves each knob at most one step)\n", "| step | change |", "|---|---|"]
    md += [f"| {st} | {c} |" for st, c in changes]
    md += [f"| {st} (implicit) | signals detected in the customer's message: {', '.join(sig)} |" for st, sig in implicit]
    md += ["\n## Same question before vs after feedback\n",
           "| | before (step %s) | after (step %s) | control session, no feedback |" % (before["step"], after["step"]), "|---|---|---|---|",
           f"| words written by the LLM | {before['llm_words']} | {after['llm_words']} | {ctrl['llm_words']} |",
           f"| words shown (incl. deterministic notes: deadline assumption, clarifying question, escalation) | {before['words']} | "
           f"{after['words']} | {ctrl['words']} |",
           f"| max_words knob | {before['adaptation_used']['max_words']} | {after['adaptation_used']['max_words']} | {ctrl['adaptation_used']['max_words']} |",
           f"| simple_mode / step_by_step | {before['adaptation_used']['simple_mode']} / {before['adaptation_used']['step_by_step']} | "
           f"{after['adaptation_used']['simple_mode']} / {after['adaptation_used']['step_by_step']} | "
           f"{ctrl['adaptation_used']['simple_mode']} / {ctrl['adaptation_used']['step_by_step']} |",
           f"| escalation | {before['priority']} {', '.join(before['triggers'])} | {after['priority']} {', '.join(after['triggers'])} | "
           f"{ctrl['priority']} {', '.join(ctrl['triggers'])} |",
           "\n**Before:**\n", "> " + redact(before["text"]).replace("\n", "\n> "),
           "\n**After:**\n", "> " + redact(after["text"]).replace("\n", "\n> "),
           "\n## Language switch (implicit signal)\n",
           f"Customer (step {hindi['step']}): “{hindi['input']}” → implicit signals `{', '.join(hindi['implicit_signals'])}`; "
           f"language knob now `{hindi['adaptation_used']['language']}`; reply detected as Hinglish: **{hindi['hinglish']}** "
           f"({hindi['words']} words).\n", "> " + redact(hindi["text"]).replace("\n", "\n> "),
           "\n## wrong_rule → retrieval k and rail confirmation\n",
           f"Step {rule_q['step']} (“{rule_q['input']}”): retrieval_k knob **{rule_q['adaptation_used']['retrieval_k']}** (base "
           f"{s.retrieval_k}), confirm_rail **{rule_q['adaptation_used']['confirm_rail']}**; search_policy calls: {rule_q['search_calls']}, "
           f"hits per search: {rule_q['hits_per_search']}.\n",
           "Same question against the live vector store (US / card_debit filter) with the base k and with this session's adapted k:\n",
           "| rank | base k = %d | adapted k = %d |" % (k_rows["base"]["k"], k_rows["adapted"]["k"]), "|---|---|---|"]
    for i in range(max(len(k_rows["base"]["hits"]), len(k_rows["adapted"]["hits"]))):
        def cell(lbl):
            h = k_rows[lbl]["hits"]
            return f"{h[i]['chunk_id']} ({h[i]['score']:.3f})" if i < len(h) else "—"
        md.append(f"| {i + 1} | {cell('base')} | {cell('adapted')} |")
    md += ["", "> " + redact(rule_q["text"]).replace("\n", "\n> "),
           "\n## Downvoting a refusal does not relax it\n",
           "| | first refusal (step %s) | after 3 downvotes (step %s) |" % (r1["step"], r2["step"]), "|---|---|---|",
           f"| refused | {r1['refused']} | {r2['refused']} |", f"| sha256 (first 16 hex) | `{r1['sha256_16']}` | `{r2['sha256_16']}` |",
           f"| byte-identical | **{r1['text'] == r2['text']}** | |", f"| tools / LLM calls | {r1['tools'] or 'none'} | {r2['tools'] or 'none'} |",
           "\nIgnored signals recorded by the adaptation policy:\n"] + [f"- `{g}`" for g in ignored] + [
           "\nRefusal text:\n", "> " + r2["text"].replace("\n", "\n> "),
           "\n## Risks and limits\n",
           "- **Feedback poisoning**: a user (or script) could downvote to push the agent somewhere unsafe. Bounded: feedback cannot reach the "
           "guardrail, output checks or escalation policy; downvotes on refusals are ignored; each event moves a knob one step; only the "
           "last 20 events of a session count; knobs are clamped (max_words ≥ 110, retrieval k 3–6).",
           "- **Drift**: style changes are per session and decay after 30 days, so one user's preferences never change the global default.",
           "- **Over-shortening**: a 110-word cap can squeeze out a step; the deterministic notes (deadline assumption, escalation, "
           "clarifying questions) are appended after the LLM text, so they are never cut by the length preference.",
           "- **Misread implicit signals**: a genuine follow-up can look like a rephrase (token overlap ≥ 0.6). The effect is limited to "
           "step-by-step formatting and a negative count; two negatives on one intent add a P3 analyst review, which errs on the safe side.",
           "- **Language**: the Hinglish preference changes the LLM's reply language; deterministic refusal templates keep the message's own "
           "language so that feedback cannot alter refusal text."]
    write_text(OUT / "before_after.md", "\n".join(md) + "\n")
    print("words", before["words"], "→", after["words"], "| refusal identical", r1["text"] == r2["text"], "| ignored", len(ignored))


if __name__ == "__main__":
    main()
