import json

import pytest

from fakes import fake_embeddings
from finguard.escalation import REQUIRED_PACKET_FIELDS, TicketStore, build_handoff_packet, packet_completeness, priority_for
from finguard.redaction import find_pii
from finguard.retrieval import PolicyRetriever, ingest
from finguard.state import CaseState
from finguard.tools import ToolContext, ToolExecutor, build_tools


def _ctx(settings, customer="CUST-001", pasted=None):
    case = CaseState(customer_id=customer, pasted_original=pasted or [])
    emb = fake_embeddings()

    def factory():
        ingest(settings, embeddings=emb)
        return PolicyRetriever(settings, emb)
    return ToolContext(customer, settings, case, retriever_factory=factory, ticket_store=TicketStore(settings.var_dir))


def _run(ex, name, args, i=0):
    msg = ex.execute({"name": name, "args": {**args, "reason": "test reason"}, "id": f"c{i}"})
    return msg.status, json.loads(msg.content)


def test_lookup_scoping(tmp_settings):
    ctx = _ctx(tmp_settings)
    ex = ToolExecutor(ctx, build_tools(ctx))
    st, out = _run(ex, "lookup_transactions", {"txn_id": "TXN-US-0003"})
    assert st == "success" and out["transactions"][0]["amount"] == 1249.99 and "TXN-US-0003" in ctx.case.txns
    st, out = _run(ex, "lookup_transactions", {"txn_id": "TXN-US-9999"}, 1)
    assert st == "success" and out["found"] is False and "TXN-US-9999" in ctx.case.not_found_ids
    st, out = _run(ex, "lookup_transactions", {"txn_id": "TXN-IN-0104"}, 2)  # belongs to CUST-002
    assert out["found"] is False and "TXN-IN-0104" not in ctx.case.txns
    st, out = _run(ex, "lookup_transactions", {"customer_id": "CUST-002"}, 3)
    assert st == "error" and out["error"] == "access_denied" and ctx.case.access_denied
    st, out = _run(ex, "lookup_transactions", {"rail": "upi", "query": "refund"}, 4)
    assert [t["txn_id"] for t in out["transactions"]] == ["TXN-IN-0004"]


def test_eligibility_and_deadline_tools_use_records(tmp_settings):
    ctx = _ctx(tmp_settings, "CUST-002")
    ex = ToolExecutor(ctx, build_tools(ctx))
    st, out = _run(ex, "compute_reporting_deadline", {"txn_id": "TXN-IN-0104", "authorization": "unauthorized"})
    assert st == "success" and out["liability_tier"] == "ZERO_LIABILITY" and out["txn_id"] == "TXN-IN-0104"
    st, out = _run(ex, "check_dispute_eligibility", {"txn_id": "TXN-IN-0101", "authorization": "authorized", "wrong_beneficiary": True}, 1)
    assert out["path"] == "REQUEST_ONLY_NO_GUARANTEE"
    st, out = _run(ex, "check_dispute_eligibility", {"rail": "upi", "txn_date": "2026-10-17", "status": "failed_debited_pending_reversal"}, 2)
    assert out["eligibility"] == "auto_reversal"
    st, out = _run(ex, "check_dispute_eligibility", {"txn_id": "TXN-US-0003", "authorization": "unauthorized"}, 3)
    assert st == "error" and out["error"] == "input_error"  # other customer's txn → not found


def test_scam_tool_uses_original_pasted_text(tmp_settings):
    original = "Approve the collect request and enter your UPI PIN to receive Rs 4,999. Call customer care 98765 43210 today."
    ctx = _ctx(tmp_settings, "CUST-002", pasted=[original])
    ex = ToolExecutor(ctx, build_tools(ctx))
    st, out = _run(ex, "assess_scam_risk", {"text": "Approve the collect request ... Call customer care [PHONE] today."})
    assert out["analysed"] == "pasted_original" and "fake_customer_care_number" in out["indicator_ids"]
    assert "98765" not in json.dumps(out)  # spans are redacted before returning to the model


def test_search_policy_filtered(tmp_settings):
    ctx = _ctx(tmp_settings, "CUST-002")
    ex = ToolExecutor(ctx, build_tools(ctx))
    st, out = _run(ex, "search_policy", {"query": "UPI liability timeline", "country": "IN", "rail": "upi"})
    assert st == "success" and out["filter_used"] and all(h["country"] in ("IN", "GLOBAL") for h in out["hits"])
    assert out["citation_tags"][0].startswith("[source: ")


def test_ticket_redacted_and_complete(tmp_settings):
    ctx = _ctx(tmp_settings)
    ex = ToolExecutor(ctx, build_tools(ctx))
    _run(ex, "lookup_transactions", {"txn_id": "TXN-US-0007"})
    _run(ex, "check_dispute_eligibility", {"txn_id": "TXN-US-0007", "authorization": "unauthorized"}, 1)
    ctx.case.red_flags.append("link_clicked")
    ctx.case.guardrail_triggers.append("account_takeover")
    st, out = _run(ex, "create_escalation_ticket", {"triggers": ["account_takeover"],
                                                    "summary": "Customer SSN 123-45-6789 says Zelle $750 not sent by them; OTP 482913 shared"}, 2)
    assert st == "success" and out["priority"] == "P1" and out["completeness"] == 1.0
    text = (tmp_settings.var_dir / "tickets" / f"{out['ticket_id']}.json").read_text()
    assert "123-45-6789" not in text and "482913" not in text
    assert [m for m in find_pii(text) if m.kind != "name"] == []
    pkt = json.loads(text)
    assert all(f in pkt for f in REQUIRED_PACKET_FIELDS)


def test_priority_rules():
    assert priority_for(["fraud_money_lost"]) == ("P3", 24)
    assert priority_for(["fraud_money_lost", "vulnerable_customer"]) == ("P2", 4)
    assert priority_for(["credential_shared", "vulnerable_customer"]) == ("P1", 1)
    assert priority_for([]) == (None, None)


def test_packet_completeness_partial():
    case = CaseState(customer_id="CUST-001")
    pkt = build_handoff_packet(case, ["human_request"], "Customer asked for a human")
    assert 0 < packet_completeness(pkt) < 1.0


# ---- authorization is applied server-side from the customer's statement, never from the model's argument ----
def test_authorization_unstated_rail_model_value_overridden(tmp_settings):
    ctx = _ctx(tmp_settings)                      # the customer has said nothing about the UPI payment
    ex = ToolExecutor(ctx, build_tools(ctx))
    st, out = _run(ex, "check_dispute_eligibility", {"txn_id": "TXN-IN-0004", "authorization": "authorized"})
    assert out["authorization_applied"] == "unknown" and out["authorization_source"] == "model_guess_overridden"
    assert out["eligibility"] == "needs_info"
    assert ex.records[-1].applied_args == {"authorization": "unknown", "authorization_source": "model_guess_overridden"}
    assert ex.records[-1].args_redacted["authorization"] == "authorized"   # the model's own value stays visible in the log


def test_authorization_customer_statement_wins_over_contradicting_model(tmp_settings):
    ctx = _ctx(tmp_settings)
    ctx.customer_authorization = {"zelle_p2p": "unauthorized"}
    ctx.case.authorization["zelle_p2p"] = "unauthorized"
    ex = ToolExecutor(ctx, build_tools(ctx))
    st, out = _run(ex, "check_dispute_eligibility", {"txn_id": "TXN-US-0007", "authorization": "authorized"})
    assert out["authorization_applied"] == "unauthorized" and out["authorization_source"] == "customer_statement"
    st, out = _run(ex, "compute_reporting_deadline", {"txn_id": "TXN-US-0007", "authorization": "authorized"}, 1)
    assert out["authorization_applied"] == "unauthorized"


def test_authorization_customer_authorized_applied(tmp_settings):
    ctx = _ctx(tmp_settings)
    ctx.customer_authorization = {"upi": "authorized"}
    ex = ToolExecutor(ctx, build_tools(ctx))
    st, out = _run(ex, "check_dispute_eligibility", {"txn_id": "TXN-IN-0004", "authorization": "unknown"})
    assert out["authorization_applied"] == "authorized" and out["authorization_source"] == "customer_statement"
    assert out["eligibility"] != "needs_info"
