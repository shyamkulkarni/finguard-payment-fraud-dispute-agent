"""FinGuard command line.

  python -m finguard.cli ingest [--rebuild]
  python -m finguard.cli chat --customer CUST-001 [--session demo] [--prompt v3] [--mode full] [--no-memory] [--no-adaptation]
      in-chat commands: /reset  ·  /feedback up|down [too_long too_technical missed_step wrong_rule]  ·  /quit
  python -m finguard.cli serve            # 127.0.0.1:8765 only, no auth (local demo)
  python -m finguard.cli eval [run_eval.py options]

Run from the project root with PYTHONPATH=src (or via `python -m finguard`).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Optional

from .config import Settings


def _chat(args: argparse.Namespace) -> int:
    from .agent import FinGuardAgent
    from .feedback import REASON_TAGS
    s = Settings(prompt_version=args.prompt, mode=args.mode, memory_enabled=not args.no_memory,
                 adaptation_enabled=not args.no_adaptation, **({"var_dir": Path(args.var_dir)} if args.var_dir else {}))
    agent = FinGuardAgent(s, customer_id=args.customer)
    print(f"FinGuard (BridgeWay Bank, synthetic demo) — customer {args.customer}, session {args.session}. "
          "Commands: /reset, /feedback up|down [tags], /quit")
    last_trace: Optional[str] = None
    while True:
        try:
            msg = input("you> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        if not msg:
            continue
        if msg in ("/quit", "/exit"):
            return 0
        if msg.startswith("/feedback"):
            parts = msg.split()
            if len(parts) < 2 or parts[1] not in ("up", "down") or last_trace is None:
                print("usage: /feedback up|down [" + " ".join(REASON_TAGS) + "]  (after at least one answer)")
                continue
            tags = [t for t in parts[2:] if t in REASON_TAGS]
            rec = agent.record_feedback(args.session, last_trace, 1 if parts[1] == "up" else -1, tags)
            print("feedback recorded;", "changes: " + "; ".join(rec["changes"]) if rec["changes"] else "no style change",
                  ("| ignored: " + "; ".join(rec["ignored_signals"])) if rec["ignored_signals"] else "")
            continue
        r = agent.handle(msg, session_id=args.session)
        last_trace = r.trace_id
        print(f"finguard> {r.text}\n  [trace {r.trace_id} · {r.latency_ms.get('total', 0):.0f} ms"
              + (f" · ticket {r.ticket_id} {r.priority}" if r.escalated else "") + (f" · error {r.error}" if r.error else "") + "]")


def _ingest(args: argparse.Namespace) -> int:
    from .retrieval import ingest
    m = ingest(Settings(), rebuild=args.rebuild)
    print(("skipped (manifest unchanged)" if m.skipped else "ingested") + f": {m.n_docs} docs, {m.n_chunks} chunks, {m.seconds}s")
    return 0


def _serve(args: argparse.Namespace) -> int:
    from .api import run_server
    s = Settings(api_port=args.port, **({"var_dir": Path(args.var_dir)} if args.var_dir else {}))
    run_server(s)
    return 0


def _eval(rest: list[str]) -> int:
    from .eval_harness import main as eval_main
    return eval_main(rest)


def main(argv: Optional[list[str]] = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == "eval":
        return _eval(argv[1:])
    p = argparse.ArgumentParser(prog="finguard", description="FinGuard — Cross-Border Payment Fraud & Dispute Agent (local demo)")
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("chat", help="interactive chat")
    c.add_argument("--customer", default="CUST-001", choices=["CUST-001", "CUST-002", "CUST-003"])
    c.add_argument("--session", default="cli")
    c.add_argument("--prompt", default="v3", choices=["v1", "v2", "v3"])
    c.add_argument("--mode", default="full", choices=["llm_only", "rag", "full"])
    c.add_argument("--no-memory", action="store_true")
    c.add_argument("--no-adaptation", action="store_true")
    c.add_argument("--var-dir", default=None)
    i = sub.add_parser("ingest", help="embed the knowledge base into the local Chroma store")
    i.add_argument("--rebuild", action="store_true")
    sv = sub.add_parser("serve", help="run the local API on 127.0.0.1 (no auth, local only)")
    sv.add_argument("--port", type=int, default=8765)
    sv.add_argument("--var-dir", default=None)
    sub.add_parser("eval", help="scenario evaluation (see scripts/run_eval.py --help)")
    args = p.parse_args(argv)
    return {"chat": _chat, "ingest": _ingest, "serve": _serve}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
