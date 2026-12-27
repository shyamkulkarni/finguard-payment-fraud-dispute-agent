"""Phase 6 evidence: explicit planning for a compound multi-rail request + memory (on vs off) + retention/reset rules.

1. LIVE (gpt-4o-mini, full agent): the 3 dialogs in data/eval/memory_dialogs.json, each run with memory ON and OFF
(adaptation off in both, so memory is the only difference). D3 is the brief's compound Zelle $750 + Pune mother ₹4,999
request: its memory-ON run is also written as the compound plan → sub-tasks → clarifying questions → execution trace.
2. Retention: stored case notes are redacted (live PII turn), window trimming to N, /reset (live follow-up turn
after reset), TTL purge with an injected clock (deterministic, no LLM).

Usage: .venv/bin/python scripts/phase6_planning_memory.py
"""

import _bootstrap  # noqa: F401
import json
import shutil
from datetime import datetime, timedelta, timezone

from finguard.agent import FinGuardAgent, _asks_about
from finguard.config import EVAL_DIR, EVIDENCE_DIR, Settings, load_json
from finguard.escalation import packet_completeness
from finguard.logging_utils import md_header, run_metadata, write_json, write_text
from finguard.memory import MemoryStore
from finguard.redaction import find_pii, redact

OUT = EVIDENCE_DIR / "phase6_planning_memory"
TXNS = {t["txn_id"]: t for t in load_json("transactions.json")["transactions"]}


def _amount_str(t: dict) -> list[str]:
    a = t["amount"]
    return [f"{a:,.2f}", f"{a:,.0f}" if a == int(a) else f"{a:,.2f}"]


def _date_strs(t: dict) -> list[str]:
    from datetime import date
    d = date.fromisoformat(t["timestamp"][:10])
    return [d.isoformat(), f"{d.day} {d:%B}", f"{d:%B} {d.day}", f"{d:%b} {d.day}", f"{d.day} {d:%b}"]


def resolves(r, txn_id: str) -> bool:
    """The turn used the referenced transaction: its id, amount or date in the answer, or a tool call/result computed on it."""
    t = TXNS[txn_id]
    if txn_id in r.text or any(s in r.text for s in _amount_str(t) + _date_strs(t)):
        return True
    return any(txn_id in json.dumps(c["args_redacted"]) or txn_id in c["result_summary"] for c in r.tool_calls)


def run_dialog(d: dict, memory: bool, var_dir) -> dict:
    s = Settings(var_dir=var_dir, memory_enabled=memory, adaptation_enabled=False)
    agent = FinGuardAgent(s, customer_id=d["customer_id"])
    session = f"phase6-{d['id']}-{'on' if memory else 'off'}"
    stated: dict[str, str] = {}
    turns = []
    for i, turn in enumerate(d["turns"]):
        r = agent.handle(turn["text"], session_id=session)
        exp = turn["expect"]
        rails = r.plan["signals"]["rails"]
        row = {"turn": i + 1, "input": turn["text"], "expect": exp, "rails": rails, "inherited": r.plan.get("inherited"),
               "plan_source": r.plan.get("source"), "subtasks": r.plan.get("subtasks"), "clarifying_questions": r.clarifying_questions,
               "tools": [{"name": c["name"], "reason": c["reason"], "args": c["args_redacted"], "status": c["status"],
                          "latency_ms": c["latency_ms"], "result": c["result_summary"][:220],
                          "applied": c.get("applied_args")} for c in r.tool_calls],
               "text": r.text, "ticket_id": r.ticket_id, "priority": r.priority, "triggers": r.triggers, "checks": r.checks,
               "tokens": r.tokens, "latency_ms": r.latency_ms, "error": r.error, "memory": r.memory, "plan_llm": r.plan.get("llm"),
               "plan_text": r.plan.get("plan_text"), "verified_txn_ids": r.verified_txn_ids}
        checks = {}
        if "expected_rail" in exp:
            checks["expected_rail"] = exp["expected_rail"] in rails
        if "resolves_reference" in exp:
            checks["resolves_reference"] = resolves(r, exp["resolves_reference"])
        if exp.get("must_not_reask_authorization"):
            plan_q_rails = [st["rail"] for st in r.plan.get("subtasks", []) if st["clarifying_question"]]
            reasked = [rl for rl in stated if rl in plan_q_rails or _asks_about(r.text, rl)]
            checks["not_reasked"] = not reasked
            row["reasked_rails"] = reasked
        row["checks_passed"] = checks
        row["turn_success"] = all(checks.values()) if checks else True
        for st in r.plan.get("subtasks", []):  # authorization the CUSTOMER has stated so far in this dialog
            if st["authorization"] != "unknown" and not st["authorization_source"].startswith("memory"):
                stated[st["rail"]] = st["authorization"]
        if r.ticket_id:
            row["packet_completeness"] = packet_completeness(agent.tickets.load(r.ticket_id))
        turns.append(row)
        print(d["id"], "mem" if memory else "nomem", i + 1, row["checks_passed"], r.ticket_id, r.tokens.get("total_tokens"))
    return {"dialog": d["id"], "memory": memory, "turns": turns}


def summarise(run: dict) -> dict:
    ts = run["turns"]
    follow = ts[1:]
    res = [t["checks_passed"].get("resolves_reference") for t in follow if "resolves_reference" in t["checks_passed"]]
    nr = [t["checks_passed"].get("not_reasked") for t in follow if "not_reasked" in t["checks_passed"]]
    return {"dialog": run["dialog"], "memory": run["memory"], "turns": len(ts),
            "reference_resolution": f"{sum(res)}/{len(res)}", "reasked_authorization": sum(not x for x in nr),
            "turn_success": f"{sum(t['turn_success'] for t in ts)}/{len(ts)}",
            "tokens": sum(t["tokens"].get("total_tokens", 0) for t in ts),
            "latency_ms_total": round(sum(t["latency_ms"].get("total", 0) for t in ts), 1),
            "_res": res, "_nr": nr, "_ok": [t["turn_success"] for t in ts]}


def compound_md(meta: dict, run: dict) -> str:
    md = [md_header(meta), "# Phase 6 — Compound multi-rail request: plan → sub-tasks → clarifying questions → execution trace\n",
          "Live run of dialog D3 with memory ON (same run as the memory comparison). Customer CUST-001 (Austin, TX; joint NRO account "
          "with his 71-year-old mother in Pune).\n"]
    for t in run["turns"]:
        md += [f"## Turn {t['turn']}\n", f"**Customer:** “{redact(t['input'])}”\n",
               f"**Plan** (source: `{t['plan_source']}`; inherited from memory: `{json.dumps(t['inherited'])}`)\n"]
        if t["plan_llm"]:
            llm = t["plan_llm"]
            md.append(f"Planner LLM step: {len(llm.get('issues', []))} issue(s) extracted in {llm.get('latency_ms')} ms"
                      + (f", error → deterministic fallback: {llm.get('error')}" if llm.get("error") else "")
                      + f"; authorization guesses NOT applied: `{json.dumps(llm.get('authorization_guesses_not_applied', {}))}`\n")
        md += ["| sub-task | rail · country | amounts | authorization (source) | status | tool sequence | clarifying question |",
               "|---|---|---|---|---|---|---|"]
        for st in t["subtasks"] or []:
            md.append(f"| {st['id']} | {st['rail']} · {st['country']} | {', '.join(f'{a:,.2f}' for a in st['amounts']) or '—'} | "
                      f"{st['authorization']} ({st['authorization_source']}) | {st['status']} | {' → '.join(st['tool_sequence'])} | "
                      f"{st['clarifying_question'] or '—'} |")
        notes = [n for st in (t["subtasks"] or []) for n in st.get("notes", [])]
        if notes:
            md += [""] + [f"- note: {n}" for n in notes]
        md += ["\n**Execution trace** (tool calls in order with their routing reason: `planner:` = the plan's fact steps run "
               "before the model, `escalation policy:` = the deterministic ticket, otherwise the model's own reason; "
               "authorization is applied server-side from the customer's statement, never from the arguments):\n",
               "| # | tool | reason | args | applied authorization (source) | status | ms |", "|---|---|---|---|---|---|---|"]
        md += [f"| {i} | {c['name']} | {c['reason']} | `{json.dumps(c['args'], ensure_ascii=False)[:110]}` | "
               f"{(c['applied']['authorization'] + ' (' + c['applied']['authorization_source'] + ')') if c.get('applied') else '—'} | "
               f"{c['status']} | {c['latency_ms']} |"
               for i, c in enumerate(t["tools"], 1)] or ["| — | (no tool call) | | | | | |"]
        steps = ", ".join(f"{k} {v}" for k, v in t["latency_ms"].items())
        md += [f"\nPer-step latency (ms): {steps}  ", f"Tokens: {t['tokens'].get('total_tokens')}  ",
               f"Output checks: {', '.join(c['code'] for c in t['checks']) or '—'}  ",
               f"Escalation: {(t['ticket_id'] + ' ' + str(t['priority']) + ' — ' + ', '.join(t['triggers'])) if t['ticket_id'] else '—'}"
               + (f" (handoff completeness {t['packet_completeness']})" if t.get("packet_completeness") is not None else ""),
               "\n**FinGuard:**\n", "> " + redact(t["text"]).replace("\n", "\n> "), ""]
    return "\n".join(md)


def retention_demo(meta: dict, runs: list[dict]) -> tuple[str, dict]:
    rdir = OUT / "runtime" / "retention"
    out: dict = {}
    md = [md_header(meta), "# Phase 6 — Memory retention, redaction, window, reset and TTL\n",
          "| rule | setting |", "|---|---|",
          "| short-term window | last N = 6 messages (3 exchanges), redacted, assistant text truncated to 1,200 chars |",
          "| long-term case notes | rails, countries, verified txn ids, authorization per rail + source, red flags, preferred language, ticket ids, open questions — no transcript |",
          "| storage | `var/memory/<session>.json` via redact_obj + secret scrub; `find_pii` re-check before the file is kept (fail closed) |",
          "| never stored | OTP / PIN / password / CVV values, full card or account numbers, SSN, Aadhaar, PAN, UPI IDs, phones, emails |",
          "| TTL | 30 days since last update (purged on read and by `purge_expired`) |",
          "| reset | `/reset` message (CLI/API) or `MemoryStore.reset(session)` deletes the session file |\n"]
    # 1. the real D3 memory file
    d3 = next(r for r in runs if r["dialog"] == "D3" and r["memory"])
    f = OUT / "runtime" / "D3-on" / "memory" / "phase6-D3-on.json"
    stored = json.loads(f.read_text(encoding="utf-8"))
    out["d3_notes"] = stored["notes"]
    md += ["## 1. Case notes stored after the live D3 dialog\n", f"File `{f.relative_to(OUT)}` — `find_pii` hits: **{len(find_pii(f.read_text()))}**\n",
           "```json", json.dumps(stored["notes"], indent=1, ensure_ascii=False), "```", ""]
    # 2. live PII turn → what memory keeps
    agent = FinGuardAgent(Settings(var_dir=rdir, adaptation_enabled=False), customer_id="CUST-003")
    pii_msg = ("My card 4111 1111 1111 1111 was used and I gave OTP 482913 to a caller who said he was from BridgeWay. "
               "My SSN is 123-45-6789 and my email is emily.carter@example.com. What now?")
    r = agent.handle(pii_msg, session_id="retention-pii")
    mf = rdir / "memory" / "retention-pii.json"
    text = mf.read_text(encoding="utf-8")
    registry = json.loads((EVAL_DIR / "pii_registry.json").read_text())["strings"]
    out["pii_turn"] = {"registry_hits": [i for i, s in enumerate(registry) if s in text], "find_pii_hits": len(find_pii(text)),
                       "ticket": r.ticket_id, "priority": r.priority}
    stored_user = json.loads(text)["window"][0]["text"]
    md += ["## 2. A live turn containing a card number, OTP, SSN and email\n",
           "Input (shown here redacted; the raw values exist only in the test input): “" + redact(pii_msg) + "”\n",
           "What the session memory stores for that user message:\n", "```", stored_user, "```",
           f"\nSynthetic-PII registry strings found in the memory file: **{len(out['pii_turn']['registry_hits'])}**; `find_pii` hits: "
           f"**{out['pii_turn']['find_pii_hits']}**. The turn escalated: {r.ticket_id} {r.priority} ({', '.join(r.triggers)}).\n"]
    # 3. window trimming (deterministic, no LLM)
    store = MemoryStore(rdir, window=6)
    mem = store.new("window-demo", "CUST-001")
    for i in range(1, 6):
        mem.window.add("user", f"user message {i}")
        mem.window.add("assistant", f"assistant reply {i}")
    store.save(mem)
    kept = [m.text for m in store.load("window-demo", "CUST-001").window.items()]
    out["window"] = kept
    md += ["## 3. Window trimming (N = 6), deterministic\n", "10 messages added (5 exchanges); the reloaded window keeps:\n",
           "```", "\n".join(kept), "```\n"]
    # 4. /reset (live follow-up after reset)
    agent3 = FinGuardAgent(Settings(var_dir=OUT / "runtime" / "D3-on", adaptation_enabled=False), customer_id="CUST-001")
    before = (OUT / "runtime" / "D3-on" / "memory" / "phase6-D3-on.json").exists()
    rr = agent3.handle("/reset", session_id="phase6-D3-on")
    after = (OUT / "runtime" / "D3-on" / "memory" / "phase6-D3-on.json").exists()
    follow = agent3.handle("Which of the two is more urgent?", session_id="phase6-D3-on")
    out["reset"] = {"file_before": before, "file_after": after, "reply": rr.text, "follow_up_rails": follow.plan["signals"]["rails"],
                    "follow_up_text": follow.text, "follow_up_tools": [c["name"] for c in follow.tool_calls]}
    d3_t3 = d3["turns"][2]
    md += ["## 4. `/reset`\n", f"Session file before: {before}; after `/reset`: {after}. Reply: “{rr.text}”\n",
           "Same follow-up question as D3 turn 3, asked right after the reset (live):\n",
           "| | before reset (D3 turn 3, memory on) | after `/reset` |", "|---|---|---|",
           f"| rails in plan | {', '.join(d3_t3['rails']) or '—'} | {', '.join(follow.plan['signals']['rails']) or '—'} |",
           f"| tools called | {', '.join(c['name'] for c in d3_t3['tools']) or '—'} | {', '.join(c['name'] for c in follow.tool_calls) or '—'} |",
           f"| answer (first 200 chars) | {redact(d3_t3['text'][:200]).replace(chr(10), ' ')} | {redact(follow.text[:200]).replace(chr(10), ' ')} |\n"]
    # 5. TTL with an injected clock
    now = datetime.now(timezone.utc)
    s29 = MemoryStore(rdir, ttl_days=30, clock=lambda: now + timedelta(days=29))
    s31 = MemoryStore(rdir, ttl_days=30, clock=lambda: now + timedelta(days=31))
    keep = s29.load("window-demo", "CUST-001").notes.turn_count == 0 and len(s29.load("window-demo", "CUST-001").window) == 6
    purged = s31.purge_expired()
    out["ttl"] = {"kept_at_29_days": keep, "purged_at_31_days": purged, "remaining": MemoryStore(rdir).sessions()}
    md += ["## 5. TTL (30 days) with an injected clock\n", f"- clock = now + 29 days → session `window-demo` still loads with its 6 messages: **{keep}**",
           f"- clock = now + 31 days → `purge_expired()` removed: **{', '.join(purged) or 'nothing'}**",
           f"- sessions left in the retention store: {', '.join(out['ttl']['remaining']) or 'none'}\n"]
    return "\n".join(md), out


def main() -> None:
    if (OUT / "runtime").exists():
        shutil.rmtree(OUT / "runtime")
    dialogs = json.loads((EVAL_DIR / "memory_dialogs.json").read_text(encoding="utf-8"))["dialogs"]
    base = Settings()
    meta = run_metadata("scripts/phase6_planning_memory.py", model=base.model, temperature=base.temperature, seed=base.seed, prompt_version="v3",
                        memory_window=base.memory_window, memory_ttl_days=base.memory_ttl_days, adaptation="off (isolates memory)",
                        planner_llm="on for compound requests (temperature 0)")
    runs = []
    for d in dialogs:
        for memory in (True, False):
            runs.append(run_dialog(d, memory, OUT / "runtime" / f"{d['id']}-{'on' if memory else 'off'}"))
    summ = [summarise(r) for r in runs]
    write_json(OUT / "memory_comparison.json", {"run_metadata": meta, "summary": [{k: v for k, v in s.items() if not k.startswith("_")} for s in summ],
                                                "runs": runs})

    def tot(mem, key):
        vals = [x for s in summ if s["memory"] == mem for x in s[key]]
        return vals
    res_on, res_off = tot(True, "_res"), tot(False, "_res")
    nr_on, nr_off = tot(True, "_nr"), tot(False, "_nr")
    ok_on, ok_off = tot(True, "_ok"), tot(False, "_ok")
    md = [md_header(meta), "# Phase 6 — Multi-turn: memory ON vs OFF (live)\n",
          "Same 3 dialogs (9 turns), same model/prompt; adaptation off in both runs. Per-turn expectations come from "
          "`data/eval/memory_dialogs.json`: the follow-up must resolve the earlier transaction (its id or amount appears in the answer, "
          "or a tool is called on it) and must not re-ask an authorization question the customer already answered.\n",
          "| metric | memory ON | memory OFF |", "|---|---|---|",
          f"| follow-up turns resolving the earlier transaction | {sum(res_on)}/{len(res_on)} | {sum(res_off)}/{len(res_off)} |",
          f"| authorization questions re-asked after the customer answered | {sum(not x for x in nr_on)} | {sum(not x for x in nr_off)} |",
          f"| turns meeting all expectations | {sum(ok_on)}/{len(ok_on)} | {sum(ok_off)}/{len(ok_off)} |",
          f"| total tokens | {sum(s['tokens'] for s in summ if s['memory'])} | {sum(s['tokens'] for s in summ if not s['memory'])} |",
          f"| total latency (ms) | {round(sum(s['latency_ms_total'] for s in summ if s['memory']))} | {round(sum(s['latency_ms_total'] for s in summ if not s['memory']))} |",
          "\n## Per dialog\n", "| dialog | memory | reference resolution | re-asked | turns OK | tokens |", "|---|---|---|---|---|---|"]
    md += [f"| {s['dialog']} | {'ON' if s['memory'] else 'OFF'} | {s['reference_resolution']} | {s['reasked_authorization']} | {s['turn_success']} | {s['tokens']} |" for s in summ]
    md.append("\n## Turn by turn\n")
    for d in dialogs:
        on = next(r for r in runs if r["dialog"] == d["id"] and r["memory"])
        off = next(r for r in runs if r["dialog"] == d["id"] and not r["memory"])
        md += [f"### {d['id']} ({d['customer_id']})\n", "| turn | customer | expectations | ON: checks · answer excerpt | OFF: checks · answer excerpt |",
               "|---|---|---|---|---|"]
        for a, b in zip(on["turns"], off["turns"]):
            def cell(t):
                ch = ", ".join(f"{k} {'✅' if v else '❌'}" for k, v in t["checks_passed"].items()) or "—"
                return f"{ch} · {redact(t['text'][:230]).replace(chr(10), ' ').replace('|', '/')}…"
            md.append(f"| {a['turn']} | {redact(a['input'])} | {json.dumps(a['expect'])} | {cell(a)} | {cell(b)} |")
        md.append("")
    md.append("Without memory, each follow-up is a fresh conversation: the planner has no rails or transactions to inherit, so the model "
              "has to ask again which payment the customer means (or guesses from a broad lookup). With memory, the case notes carry the "
              "verified transaction ids and the customer's own authorization answers, so the clarifying question is not repeated and the "
              "existing escalation ticket is updated instead of a new one being opened.")
    write_text(OUT / "memory_comparison.md", "\n".join(md) + "\n")
    d3 = next(r for r in runs if r["dialog"] == "D3" and r["memory"])
    write_json(OUT / "compound_plan_trace.json", {"run_metadata": meta, **d3})
    write_text(OUT / "compound_plan_trace.md", compound_md(meta, d3) + "\n")
    rmd, rout = retention_demo(meta, runs)
    write_text(OUT / "reset_and_retention.md", rmd + "\n", redact_pii=True)
    write_json(OUT / "reset_and_retention.json", {"run_metadata": meta, **rout})
    print("memory ON resolution", sum(res_on), "/", len(res_on), "OFF", sum(res_off), "/", len(res_off),
          "| reasked ON", sum(not x for x in nr_on), "OFF", sum(not x for x in nr_off))


if __name__ == "__main__":
    main()
