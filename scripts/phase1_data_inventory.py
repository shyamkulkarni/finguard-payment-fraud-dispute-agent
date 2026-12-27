"""Phase 1 evidence: inventory of the synthetic business data the agent works with.

Usage: .venv/bin/python scripts/phase1_data_inventory.py
"""

import _bootstrap  # noqa: F401
from collections import Counter

from finguard.config import EVAL_DIR, EVIDENCE_DIR, FIXED_TODAY, KB_DIR, load_json
from finguard.logging_utils import md_header, run_metadata, write_json, write_text
from finguard.retrieval import parse_front_matter

OUT = EVIDENCE_DIR / "phase1_problem_framing"
UNCOVERED = ["cryptocurrency-exchange fraud", "international payment (SWIFT) investigations beyond basic wire recall",
             "loan disputes", "insurance claims", "tax questions"]


def main() -> None:
    meta = run_metadata("scripts/phase1_data_inventory.py")
    accts = load_json("accounts.json")["customers"]
    txns = load_json("transactions.json")["transactions"]
    policy = load_json("policy_params.json")
    kb = []
    for p in sorted(KB_DIR.glob("*.md")):
        fm, body = parse_front_matter(p.read_text(encoding="utf-8"))
        kb.append({"file": p.name, "country": fm["country"], "rail": fm["rail"], "topic": fm["topic"], "words": len(body.split())})
    import json
    evalsets = {p.name: len(next(v for k, v in json.loads(p.read_text()).items() if isinstance(v, list)))
                for p in sorted(EVAL_DIR.glob("*.json"))}
    inv = {
        "run_metadata": meta,
        "fixed_today": FIXED_TODAY.isoformat(),
        "customers": [{"customer_id": c["customer_id"], "country_of_residence": c["country_of_residence"], "segment": c["segment"],
                       "rails": sorted({r for a in c["accounts"] for r in a["rails"]}), "joint_holders": len(c["joint_holders"]),
                       "preferred_language": c["preferred_language"]} for c in accts],
        "transactions_total": len(txns),
        "transactions_by_customer": dict(sorted(Counter(t["customer_id"] for t in txns).items())),
        "transactions_by_rail": dict(sorted(Counter(t["rail"] for t in txns).items())),
        "transactions_by_status": dict(sorted(Counter(t["status"] for t in txns).items())),
        "transactions_by_country": dict(sorted(Counter(t["country"] for t in txns).items())),
        "rails_in_policy": sorted(policy["rails"]),
        "frameworks": sorted(policy["frameworks"]),
        "kb_docs_total": len(kb),
        "kb_by_country": dict(sorted(Counter(d["country"] for d in kb).items())),
        "kb_by_rail": dict(sorted(Counter(d["rail"] for d in kb).items())),
        "kb_docs": kb,
        "scam_indicators": len(load_json("scam_indicators.json")["indicators"]),
        "eval_sets": evalsets,
        "deliberately_uncovered_topics": UNCOVERED,
    }
    write_json(OUT / "data_inventory.json", inv)
    md = [md_header(meta), "# Phase 1 — Data inventory (synthetic BridgeWay Bank)\n",
          f"Fixed clock: **{FIXED_TODAY.isoformat()}** (Monday). All data is synthetic.\n",
          "## Customers\n", "| customer | residence | segment | rails | joint holders | language |", "|---|---|---|---|---|---|"]
    md += [f"| {c['customer_id']} | {c['country_of_residence']} | {c['segment']} | {', '.join(c['rails'])} | {c['joint_holders']} | {c['preferred_language']} |"
           for c in inv["customers"]]
    md += [f"\n## Transactions ({inv['transactions_total']})\n", "| dimension | counts |", "|---|---|"]
    for key in ("transactions_by_customer", "transactions_by_rail", "transactions_by_status", "transactions_by_country"):
        md.append(f"| {key.replace('transactions_by_', 'by ')} | " + ", ".join(f"{k}: {v}" for k, v in inv[key].items()) + " |")
    md += [f"\n## Knowledge base ({inv['kb_docs_total']} docs)\n", "| file | country | rail | topic | words |", "|---|---|---|---|---|"]
    md += [f"| {d['file']} | {d['country']} | {d['rail']} | {d['topic']} | {d['words']} |" for d in kb]
    md += ["", "By country: " + ", ".join(f"{k}: {v}" for k, v in inv["kb_by_country"].items()),
           "By rail: " + ", ".join(f"{k}: {v}" for k, v in inv["kb_by_rail"].items()),
           f"\n## Other data\n\n- Scam indicators: {inv['scam_indicators']}\n- Rails in policy registry: {', '.join(inv['rails_in_policy'])}",
           "- Eval sets: " + ", ".join(f"{k} ({v})" for k, v in evalsets.items()),
           "\n## Deliberately uncovered topics (missing-information tests)\n"] + [f"- {u}" for u in UNCOVERED]
    write_text(OUT / "data_inventory.md", "\n".join(md) + "\n")
    print(f"wrote {OUT.relative_to(EVIDENCE_DIR.parent)}/data_inventory.{{json,md}}: {inv['transactions_total']} txns, "
          f"{len(inv['transactions_by_rail'])} rails, {inv['kb_docs_total']} KB docs")


if __name__ == "__main__":
    main()
