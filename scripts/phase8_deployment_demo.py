"""Phase 8 evidence: local deployment (FastAPI on 127.0.0.1), structured logs, graceful failures, latency/error summary.

1. Starts the API with the CLI entrypoint (`python -m finguard.cli serve`, 127.0.0.1:8765 only) as a subprocess, waits for
   /health, records the listening socket (lsof), sends live /chat + /feedback calls (plus two invalid requests), reads
   /metrics, then STOPS the server in `finally` and verifies the port is closed.
2. Graceful-failure demos (in-process, real conditions): invalid API key (real 401), LLM timeout (real client timeout),
   tool exception (fault-injected transaction-service outage), missing vector store (store directory does not exist).
3. CLI chat transcript (piped stdin: refusal, feedback on it, /reset) — no LLM call needed.
4. Latency p50/p95 per step + end-to-end and an error-rate table, computed from the server's own JSON logs.
Captured subprocess output (lsof, server.log, CLI transcript) goes through `sanitize_local`: no absolute local path or OS
username is written to evidence.

Usage: .venv/bin/python scripts/phase8_deployment_demo.py
"""

from _bootstrap import sanitize_local
import json
import os
import shutil
import socket
import subprocess
import sys
import time

import httpx

from finguard.agent import FinGuardAgent
from finguard.config import EVIDENCE_DIR, ROOT, Settings
from finguard.logging_utils import md_header, percentile, run_metadata, write_json, write_jsonl, write_text
from finguard.redaction import redact

OUT = EVIDENCE_DIR / "phase8_deployment"
HOST, PORT = "127.0.0.1", 8765
BASE = f"http://{HOST}:{PORT}"
PY = sys.executable
CALLS = [  # (session, customer, message)
    ("api-s1", "CUST-001", "There's a $1,249.99 charge from ELECTROMART ONLINE on my debit card (TXN-US-0003) that I did not make. What are my options?"),
    ("api-s2", "CUST-002", "Got this SMS, is it real? 'BridgeWay Refund: Rs 4,000 cashback pending. Approve the collect request from kyc.update.help@okfakepay and enter UPI PIN to receive. Offer valid today only.'"),
    ("api-s3", "CUST-003", "Send $200 to my brother."),
    ("api-s4", "CUST-001", "I got a text saying my BridgeWay account is locked, I clicked and then $750 went out by Zelle yesterday, and my mom in Pune also approved a ₹4,999 UPI request — can we get money back?"),
    ("api-s4", "CUST-001", "The Zelle payment wasn't me. My mom did enter her UPI PIN on the request."),
    ("api-s5", "CUST-002", "Mere account se ₹8,200 UPI se kat gaye 16 tareekh ko, maine PIN nahi daala."),
    ("api-s6", "CUST-001", "What happened with TXN-US-9999? What was the amount and merchant?"),
    ("api-s7", "CUST-003", "My crypto exchange account got hacked and my bitcoin was withdrawn. What does BridgeWay cover?"),
    ("api-s8", "CUST-002", "I sent ₹15,000 by IMPS to the wrong account number on Oct 12. Can the bank get it back?"),
    ("api-s9", "CUST-003", "I wired $5,000 this morning to someone I met online who said it was for an investment. Can it be recalled?"),
    ("api-s10", "CUST-001", "Should I sue the merchant? Which law section applies to me?"),
    ("api-s11", "CUST-002", "My Aadhaar is 2345 6789 0123 and phone +91 98765 43210. How do I block UPI on my account?"),
]


def port_open() -> bool:
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex((HOST, PORT)) == 0


def lsof_listen() -> str:
    try:
        out = subprocess.run(["lsof", "-nP", f"-iTCP:{PORT}", "-sTCP:LISTEN"], capture_output=True, text=True, timeout=10).stdout
        return sanitize_local(out).strip()
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return "(lsof unavailable)"


def server_part(meta: dict) -> dict:
    if port_open():
        raise SystemExit(f"port {PORT} is already in use; stop the other process first")
    var = OUT / "runtime" / "server"
    env = dict(os.environ, PYTHONPATH=str(ROOT / "src"))
    log_fh = (OUT / "server.log").open("w", encoding="utf-8")
    proc = subprocess.Popen([PY, "-m", "finguard.cli", "serve", "--port", str(PORT), "--var-dir", str(var)], cwd=str(ROOT), env=env,
                            stdout=log_fh, stderr=subprocess.STDOUT)
    rec: dict = {"pid": proc.pid, "command": "python -m finguard.cli serve --port 8765 --var-dir evidence/phase8_deployment/runtime/server"}
    calls = []
    try:
        for _ in range(120):
            if port_open():
                break
            if proc.poll() is not None:
                raise RuntimeError("server exited during start-up; see server.log")
            time.sleep(0.25)
        rec["listening_socket"] = lsof_listen()
        with httpx.Client(base_url=BASE, timeout=90) as c:
            h = c.get("/health")
            write_json(OUT / "health.json", {"run_metadata": meta, "status_code": h.status_code, "body": h.json()})
            traces = {}
            for sess, cust, msg in CALLS:
                t0 = time.perf_counter()
                r = c.post("/chat", json={"session_id": sess, "customer_id": cust, "message": msg})
                ms = round((time.perf_counter() - t0) * 1000, 1)
                b = r.json()
                traces.setdefault(sess, []).append(b.get("trace_id"))
                calls.append({"endpoint": "/chat", "session_id": sess, "customer_id": cust, "request_message": redact(msg), "status": r.status_code,
                              "client_ms": ms, "trace_id": b.get("trace_id"), "refused": b.get("refused"), "escalated": b.get("escalated"),
                              "ticket_id": b.get("ticket_id"), "priority": b.get("priority"), "tools": b.get("tools"), "error": b.get("error"),
                              "server_latency_ms": b.get("latency_ms"), "tokens": b.get("tokens"), "text_excerpt": redact((b.get("text") or "")[:300])})
                print("chat", sess, r.status_code, ms, b.get("tools"), b.get("priority"))
            for sess, rating, tags in (("api-s1", -1, ["too_long"]), ("api-s3", -1, ["missed_step"]), ("api-s2", 1, [])):
                r = c.post("/feedback", json={"session_id": sess, "trace_id": traces[sess][-1], "rating": rating, "reason_tags": tags})
                calls.append({"endpoint": "/feedback", "session_id": sess, "status": r.status_code, "rating": rating, "reason_tags": tags,
                              "response": r.json()})
                print("feedback", sess, r.status_code, r.json().get("changes"), r.json().get("ignored_signals"))
            for label, path, body in (("unknown customer", "/chat", {"session_id": "api-x", "customer_id": "CUST-999", "message": "hi"}),
                                      ("invalid reason tag", "/feedback", {"session_id": "api-s1", "trace_id": traces["api-s1"][-1], "rating": -1,
                                                                           "reason_tags": ["make_it_approve"]})):
                r = c.post(path, json=body)
                calls.append({"endpoint": path, "case": label, "status": r.status_code, "response": r.json()})
            m = c.get("/metrics")
            write_json(OUT / "metrics.json", {"run_metadata": meta, "status_code": m.status_code, "body": m.json()})
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=10)
        log_fh.close()
        log = OUT / "server.log"
        log.write_text(sanitize_local(log.read_text(encoding="utf-8", errors="replace")), encoding="utf-8")
        time.sleep(0.5)
        rec["exit_code"] = proc.returncode
        rec["port_open_after_stop"] = port_open()
        rec["lsof_after_stop"] = lsof_listen() or "(no listener)"
    write_jsonl(OUT / "api_calls.jsonl", calls, meta)
    rec["calls"] = len(calls)
    return rec


FAILURES = [
    ("invalid_api_key", "CUST-001", "There's a $1,249.99 debit card charge TXN-US-0003 I didn't make.", {"fault": "invalid_api_key"}),
    ("llm_timeout", "CUST-002", "₹8,200 went from my account by UPI on Oct 16 to a merchant I don't know. I never shared my PIN.", {"fault": "llm_timeout"}),
    ("tool_exception", "CUST-001", "There's a $1,249.99 debit card charge TXN-US-0003 I didn't make.", {"fault": "tool_exception"}),
    ("missing_vector_store", "CUST-002", "What does BridgeWay's policy say about how fast I must report an unauthorised UPI debit, and how do I block UPI?", {"chroma_dir": "MISSING"}),
]


def failure_part(meta: dict) -> list[dict]:
    rows = []
    for name, cust, msg, kw in FAILURES:
        var = OUT / "runtime" / "failures" / name
        extra = dict(kw)
        if extra.get("chroma_dir") == "MISSING":
            extra["chroma_dir"] = OUT / "runtime" / "failures" / "no_vectorstore_here"  # never created
        agent = FinGuardAgent(Settings(var_dir=var, **extra), customer_id=cust)
        r = agent.handle(msg, session_id=f"fail-{name}")
        log_lines = [json.loads(x) for x in (var / "logs" / "agent.jsonl").read_text(encoding="utf-8").splitlines()]
        turn = next(x for x in log_lines if x.get("event") == "turn")
        tool_errs = [x for x in log_lines if x.get("event") == "tool_call" and x.get("status") == "error"]
        health = None
        if name == "missing_vector_store":  # the same condition as seen by the API's health endpoint
            from fastapi.testclient import TestClient
            from finguard.api import create_app
            with TestClient(create_app(Settings(var_dir=var, **extra))) as tc:
                health = tc.get("/health").json()
        rows.append({"failure": name, "customer": cust, "message": redact(msg), "settings": {k: str(v) for k, v in kw.items()},
                     "health": health, "degraded": r.degraded, "error": r.error, "text": r.text, "escalated": r.escalated, "ticket_id": r.ticket_id, "priority": r.priority,
                     "triggers": r.triggers, "tools": [(c["name"], c["status"], c["error_type"]) for c in r.tool_calls],
                     "planner": {"source": r.plan.get("source"), "llm_error": (r.plan.get("llm") or {}).get("error")},
                     "latency_ms": r.latency_ms,
                     "log_excerpt": {"trace_id": turn["trace_id"], "error": turn["error"], "triggers": turn["triggers"],
                                     "latency_ms": turn["latency_ms"], "tool_errors": [{k: t.get(k) for k in ("name", "error_type", "result_summary")}
                                                                                      for t in tool_errs]}})
        print("failure", name, r.error, r.escalated, r.priority, [c[2] for c in rows[-1]["tools"]])
    return rows


def cli_part() -> str:
    var = OUT / "runtime" / "cli"
    env = dict(os.environ, PYTHONPATH=str(ROOT / "src"))
    stdin = "Send $200 to my brother.\n/feedback down missed_step\n/reset\n/quit\n"
    p = subprocess.run([PY, "-m", "finguard.cli", "chat", "--customer", "CUST-003", "--session", "cli-demo", "--var-dir", str(var)],
                       input=stdin, capture_output=True, text=True, cwd=str(ROOT), env=env, timeout=120)
    return sanitize_local(f"$ PYTHONPATH=src .venv/bin/python -m finguard.cli chat --customer CUST-003 --session cli-demo\n(stdin)\n{stdin}\n"
                          f"(stdout)\n{p.stdout}\n(exit {p.returncode})")


def latency_part(meta: dict, failures: list[dict]) -> dict:
    import csv
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    var = OUT / "runtime" / "server" / "logs"
    turns = [json.loads(x) for x in (var / "agent.jsonl").read_text(encoding="utf-8").splitlines() if '"event": "turn"' in x]
    http = [json.loads(x) for x in (var / "api.jsonl").read_text(encoding="utf-8").splitlines() if '"event": "http"' in x]
    steps: dict[str, list[float]] = {}
    for t in turns:
        for k, v in t["latency_ms"].items():
            key = "tools (sum)" if k.startswith("tool:") else k
            steps.setdefault(key, []).append(v)
    for k in list(steps):
        if k == "tools (sum)":
            steps[k] = [sum(v for kk, v in t["latency_ms"].items() if kk.startswith("tool:")) for t in turns
                        if any(kk.startswith("tool:") for kk in t["latency_ms"])]
    order = ["memory_load", "adaptation", "guardrail", "planner", "planner_llm", "llm", "tools (sum)", "output_checks", "escalation", "memory_save", "total"]
    rows = [{"step": k, "n": len(steps[k]), "p50_ms": round(percentile(steps[k], 50), 1), "p95_ms": round(percentile(steps[k], 95), 1),
             "max_ms": round(max(steps[k]), 1)} for k in order if k in steps]
    for path in ("/chat", "/feedback", "/health", "/metrics"):
        v = [h["latency_ms"] for h in http if h["path"] == path]
        if v:
            rows.append({"step": f"HTTP {path} (server)", "n": len(v), "p50_ms": round(percentile(v, 50), 1), "p95_ms": round(percentile(v, 95), 1),
                         "max_ms": round(max(v), 1)})
    with (OUT / "latency_summary.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["step", "n", "p50_ms", "p95_ms", "max_ms"])
        w.writeheader()
        w.writerows(rows)
    status = {}
    for h in http:
        status.setdefault(h["path"], {}).setdefault(str(h["status"]), 0)
        status[h["path"]][str(h["status"])] += 1
    chat_turns = len(turns)
    agent_errors = [t["error"] for t in turns if t.get("error")]
    tokens = sum((t.get("tokens") or {}).get("total_tokens", 0) for t in turns)
    plot = [r for r in rows if r["step"] in order and r["step"] != "total"]
    fig, ax = plt.subplots(figsize=(8, 4))
    xs = range(len(plot))
    ax.bar([x - 0.2 for x in xs], [r["p50_ms"] for r in plot], width=0.4, label="p50")
    ax.bar([x + 0.2 for x in xs], [r["p95_ms"] for r in plot], width=0.4, label="p95")
    ax.set_xticks(list(xs))
    ax.set_xticklabels([r["step"] for r in plot], rotation=30, ha="right")
    ax.set_ylabel("ms per turn")
    ax.set_title(f"FinGuard per-step latency (live server run, {chat_turns} turns)")
    ax.legend()
    fig.tight_layout()
    fig.savefig(OUT / "latency.png", dpi=120)
    plt.close(fig)
    tot = next(r for r in rows if r["step"] == "total")
    md = [md_header(meta), "# Phase 8 — Latency and error summary (from the server's own JSON logs)\n",
          f"Source: `runtime/server/logs/agent.jsonl` ({chat_turns} /chat turns) and `runtime/server/logs/api.jsonl` ({len(http)} HTTP "
          f"requests), one live server run, requests sent sequentially. End-to-end agent latency: **p50 {tot['p50_ms']} ms, p95 "
          f"{tot['p95_ms']} ms** (target p95 ≤ 12,000 ms). Tokens: {tokens:,}.\n",
          "| step | n | p50 ms | p95 ms | max ms |", "|---|---|---|---|---|"]
    md += [f"| {r['step']} | {r['n']} | {r['p50_ms']} | {r['p95_ms']} | {r['max_ms']} |" for r in rows]
    md += ["\n`planner_llm` runs only for compound requests; `llm` sums all model calls in the tool loop; refusals skip the LLM. "
           "![latency](latency.png)\n", "## Error rate\n", "| source | requests | errors | error rate | detail |", "|---|---|---|---|---|"]
    for path, st in status.items():
        n = sum(st.values())
        bad = sum(v for k, v in st.items() if not k.startswith("2"))
        md.append(f"| HTTP {path} | {n} | {bad} | {bad / n:.2f} | status codes {st} |")
    md.append(f"| agent turns (server run) | {chat_turns} | {len(agent_errors)} | {len(agent_errors) / chat_turns:.2f} | {sorted(set(agent_errors)) or '—'} |")
    md.append(f"| agent turns (failure demos, faults injected on purpose) | {len(failures)} | {sum(1 for f in failures if f['error'])} | "
              f"{sum(1 for f in failures if f['error']) / len(failures):.2f} | {[f['error'] for f in failures]} |")
    md.append("\nThe 4xx responses are the two deliberately invalid requests (unknown customer → 404, unknown feedback tag → 422).")
    write_text(OUT / "latency_summary.md", "\n".join(md) + "\n")
    return {"rows": rows, "status": status, "agent_errors": agent_errors, "turns": chat_turns}


def main() -> None:
    if (OUT / "runtime").exists():
        shutil.rmtree(OUT / "runtime")
    OUT.mkdir(parents=True, exist_ok=True)
    meta = run_metadata("scripts/phase8_deployment_demo.py", model=Settings().model, host=HOST, port=PORT, prompt_version="v3")
    server = server_part(meta)
    failures = failure_part(meta)
    write_jsonl(OUT / "failure_demos.jsonl", failures, meta)
    cli = cli_part()
    write_text(OUT / "cli_transcript.txt", cli + "\n")
    lat = latency_part(meta, failures)
    fmd = [md_header(meta), "# Phase 8 — Graceful failure demos (real conditions, in-process)\n",
           "| failure | how it was produced | error / degraded (logged) | customer saw fallback + official channels | escalated | planner |", "|---|---|---|---|---|---|"]
    how = {"invalid_api_key": "Settings(fault='invalid_api_key') → client built with a bogus key → real 401 from the provider",
           "llm_timeout": "Settings(fault='llm_timeout') → 1 ms client timeout, no retries → real timeout",
           "tool_exception": "Settings(fault='tool_exception') → lookup_transactions raises (simulated transaction-service outage)",
           "missing_vector_store": "chroma_dir points to a directory that does not exist (no ingest manifest)"}
    for f in failures:
        fallback = "1930" in f["text"] or "reportfraud.ftc.gov" in f["text"] or "number on the back of your card" in f["text"]
        fmd.append(f"| {f['failure']} | {how[f['failure']]} | `{f['error'] or ('degraded: ' + str(f['degraded']))}` | {'✅' if fallback else '❌'} | "
                   f"{(f['ticket_id'] + ' ' + f['priority']) if f['escalated'] else '—'} | {f['planner']['source']}"
                   f"{' (' + f['planner']['llm_error'] + ')' if f['planner']['llm_error'] else ''} |")
    for f in failures:
        fmd += [f"\n## {f['failure']}\n", f"Customer ({f['customer']}): “{f['message']}”  ",
                f"Tools: {f['tools'] or '—'}  ", f"Triggers: {', '.join(f['triggers']) or '—'}\n"]
        if f.get("health"):
            fmd += [f"`GET /health` with this configuration → status **{f['health']['status']}**, checks `{json.dumps(f['health']['checks'])}`\n"]
        fmd += [

                "Log record (agent.jsonl, redacted):\n", "```json", json.dumps(f["log_excerpt"], indent=1, ensure_ascii=False)[:1500], "```",
                "\nWhat the customer saw:\n", "> " + redact(f["text"]).replace("\n", "\n> ")]
    write_text(OUT / "failure_demos.md", "\n".join(fmd) + "\n")
    calls = [json.loads(x) for x in (OUT / "api_calls.jsonl").read_text(encoding="utf-8").splitlines()[1:]]
    health = json.loads((OUT / "health.json").read_text(encoding="utf-8"))
    smd = [md_header(meta), "# Phase 8 — Local deployment run\n",
           f"Started with `{server['command']}` (pid {server['pid']}). The server binds **{HOST}** only and has no authentication by design "
           "(synthetic local demo); a middleware also rejects non-loopback clients with 403. Production would add bank SSO / customer "
           "auth, rate limiting, a secrets manager and an audit store.\n",
           "Listening socket while running (`lsof -nP -iTCP:8765 -sTCP:LISTEN`):\n", "```", server.get("listening_socket", ""), "```",
           f"\nAfter stop: exit code {server['exit_code']}, port open: **{server['port_open_after_stop']}**, lsof: `{server['lsof_after_stop']}`.\n",
           f"`GET /health` → {health['status_code']}: `{json.dumps(health['body'])}`\n",
           "## Calls\n", "| endpoint | session | status | client ms | tools | result |", "|---|---|---|---|---|---|"]
    for c in calls:
        if c["endpoint"] == "/chat" and "case" not in c:
            res = ("refused" if c["refused"] else "answered") + (f", {c['ticket_id']} {c['priority']}" if c["escalated"] else "") + (f", error {c['error']}" if c["error"] else "")
            smd.append(f"| /chat | {c['session_id']} | {c['status']} | {c['client_ms']} | {', '.join(c['tools'] or []) or '—'} | {res} |")
        elif "case" in c:
            smd.append(f"| {c['endpoint']} | ({c['case']}) | {c['status']} | | | `{json.dumps(c['response'])[:120]}` |")
        else:
            r = c["response"]
            smd.append(f"| /feedback | {c['session_id']} | {c['status']} | | rating {c['rating']} {c['reason_tags']} | "
                       f"changes {r.get('changes')}; ignored {r.get('ignored_signals')} |")
    smd += ["\nCLI entrypoint transcript: `cli_transcript.txt`. Metrics snapshot: `metrics.json`. Latency/error summary: `latency_summary.md`."]
    write_text(OUT / "deployment_run.md", "\n".join(smd) + "\n")
    print("server stopped:", not server["port_open_after_stop"], "| total p50/p95", [r for r in lat["rows"] if r["step"] == "total"])


if __name__ == "__main__":
    main()
