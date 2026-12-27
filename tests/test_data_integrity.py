import json

from finguard.config import EVAL_DIR, FIXED_TODAY, KB_DIR, load_json
from finguard.retrieval import parse_front_matter
from finguard.tools import ALLOWED_TOOLS

ANCHORS = ["TXN-US-0003", "TXN-US-0005", "TXN-US-0007", "TXN-US-0009", "TXN-US-0011", "TXN-IN-0004", "TXN-IN-0006",
           "TXN-IN-0101", "TXN-IN-0104", "TXN-US-0201", "TXN-US-0204"]
UNCOVERED = ("crypto", "tax", "swift", "loan", "insurance")


def test_fixed_today_matches_data():
    assert load_json("accounts.json")["as_of_date"] == FIXED_TODAY.isoformat()
    assert load_json("transactions.json")["as_of_date"] == FIXED_TODAY.isoformat()


def test_transactions_integrity():
    txns = load_json("transactions.json")["transactions"]
    ids = [t["txn_id"] for t in txns]
    assert len(ids) == len(set(ids)) and 40 <= len(ids) <= 50
    rails = set(load_json("policy_params.json")["rails"])
    custs = {c["customer_id"] for c in load_json("accounts.json")["customers"]}
    statuses = {t["status"] for t in txns}
    assert {"success", "failed_debited_pending_reversal", "pending", "reversed", "disputed"} <= statuses
    for t in txns:
        assert t["rail"] in rails and t["customer_id"] in custs
        assert t["timestamp"][:10] <= FIXED_TODAY.isoformat()
        assert t["currency"] in ("USD", "INR")
    for a in ANCHORS:
        assert a in ids
    assert "TXN-US-9999" not in ids  # hallucination bait must not exist
    assert {t["rail"] for t in txns} == rails


def test_accounts_only_masked_numbers():
    for c in load_json("accounts.json")["customers"]:
        for a in c["accounts"]:
            assert a["account_id"].startswith("****") and len(a["account_id"]) == 8


def test_kb_front_matter_valid_and_uncovered_topics_absent():
    rails = set(load_json("policy_params.json")["rails"]) | {"general"}
    docs = sorted(KB_DIR.glob("*.md"))
    assert len(docs) == 18
    for p in docs:
        fm, body = parse_front_matter(p.read_text(encoding="utf-8"))
        assert fm["country"] in ("US", "IN", "GLOBAL"), p.name
        assert fm["rail"] in rails, p.name
        assert fm["doc_id"] == p.stem and fm.get("topic") and fm.get("disclaimer")
        assert not any(u in fm["topic"].lower() for u in UNCOVERED), p.name
        assert len(body.split()) >= 150, p.name


def test_eval_sets_reference_only_allowlisted_tools():
    sc = json.loads((EVAL_DIR / "scenarios.json").read_text())["scenarios"]
    assert len(sc) == 34  # the original 30 plus US-07 and SCAM-01..03
    assert len({s["id"] for s in sc}) == len(sc)
    for s in sc:
        for t in s["expected"].get("expected_tools", []) + s["expected"].get("forbidden_tools", []):
            assert t in ALLOWED_TOOLS, (s["id"], t)
    pt = json.loads((EVAL_DIR / "prompt_testset.json").read_text())["cases"]
    assert len(pt) == 10
    rq = json.loads((EVAL_DIR / "retrieval_queries.json").read_text())
    kb_ids = {p.stem for p in KB_DIR.glob("*.md")}
    assert len(rq["queries"]) == 24 and len(rq["uncovered_queries"]) == 6
    for q in rq["queries"]:
        assert set(q["relevant_doc_ids"]) <= kb_ids
