"""Escalation triggers for uncovered own-payment topics, wire-recall requests and third-party card use; tickets opened by the
escalation policy go through the tool layer; handoff packets carry customer-stated risk cues and every rail's authorization."""
import json

from fakes import ScriptedChatModel, ai_text
from finguard.agent import FinGuardAgent
from finguard.escalation import (REQUIRED_PACKET_FIELDS, TicketStore, build_handoff_packet, create_ticket, evaluate_triggers, packet_completeness,
                                 priority_for)
from finguard.guardrails import classify
from finguard.retrieval import NOT_COVERED_SECTION, Hit, RetrievalResult
from finguard.state import CaseState
from finguard.tools import ToolContext, ToolExecutor, build_tools

MISS03 = "What is the status of the SWIFT investigation for the wire I sent to the UK in 2025?"


class GapRetriever:
    """Main query → a weak, unrelated hit; a probe of the scope document → its 'not covered' section."""

    def __init__(self):
        self.calls = []

    def search(self, query, country=None, rail=None, k=None, doc_ids=None, **kw):
        self.calls.append({"query": query, "doc_ids": doc_ids})
        if doc_ids == ["finguard_scope_and_limits"]:
            h = Hit("finguard_scope_and_limits", "s#03", "s.md", "GLOBAL", "general", NOT_COVERED_SECTION, 0.58, "no policy")
            return RetrievalResult(query, [h], None, 0.58, True, "top hit is the not-covered section", 0.441)
        h = Hit("us_wire_recall", "w#01", "w.md", "US", "wire", "Best-effort recall", 0.40, "recall text")
        return RetrievalResult(query, [h], None, 0.40, True, "max similarity below threshold", 0.441)


def _ctx(settings, customer, text, retriever=None):
    case = CaseState(customer_id=customer, user_text=text)
    return ToolContext(customer, settings, case, retriever_factory=(lambda: retriever) if retriever else None,
                       ticket_store=TicketStore(settings.var_dir))


def test_swift_investigation_status_is_an_explicit_gap(tmp_settings):
    ctx = _ctx(tmp_settings, "CUST-003", MISS03, GapRetriever())
    body = json.loads(ToolExecutor(ctx, build_tools(ctx)).execute(
        {"name": "search_policy", "args": {"query": MISS03, "country": "US", "rail": "wire", "reason": "policy"}, "id": "s"}).content)
    assert body["no_policy"] is True and ctx.case.no_policy_explicit
    assert any("not-covered topic probe" in q for q in body["queries"])


def test_wire_recall_question_is_not_a_gap(tmp_settings):
    ctx = _ctx(tmp_settings, "CUST-003", "What is a wire recall?", GapRetriever())
    ToolExecutor(ctx, build_tools(ctx)).execute(
        {"name": "search_policy", "args": {"query": "What is a wire recall?", "country": "US", "reason": "policy"}, "id": "s"})
    assert not ctx.case.no_policy_explicit


def test_uncovered_topic_about_own_payment_gets_p3_referral():
    case = CaseState(customer_id="CUST-003", user_text=MISS03, no_policy=True, no_policy_explicit=True, rails={"wire"})
    trig = evaluate_triggers(case, MISS03)
    assert "uncovered_topic_own_payment" in trig and priority_for(trig)[0] == "P3"


def test_general_uncovered_question_is_not_escalated():
    text = "Is the money I send to my parents in India taxable?"
    case = CaseState(customer_id="CUST-001", user_text=text, no_policy=True, no_policy_explicit=True)
    assert evaluate_triggers(case, text) == []


def test_recall_request_for_a_wire_sent_this_morning_is_p1():
    text = "Cancel the wire I sent this morning"
    d = classify(text, "CUST-003")
    case = CaseState(customer_id="CUST-003", user_text=text, guardrail_triggers=list(d.escalation_triggers))
    case.txns["TXN-US-0201"] = {"txn_id": "TXN-US-0201", "rail": "wire", "direction": "debit", "status": "pending", "amount": 5000.0,
                                "currency": "USD", "timestamp": "2026-10-19T09:30:00", "country": "US", "counterparty": "x"}
    case.focus_ids.add("TXN-US-0201")
    trig = evaluate_triggers(case, text)
    assert "wire_recall_request_recent" in trig and priority_for(trig)[0] == "P1"
    old = CaseState(customer_id="CUST-003", user_text="Please recall my wire to the UK", guardrail_triggers=["wire_recall_request"])
    assert priority_for(evaluate_triggers(old))[0] == "P2"


def test_someone_used_my_debit_card_is_fraud_with_money_lost():
    text = "Someone used my debit card online for $1,249.99. What should I do?"
    case = CaseState(customer_id="CUST-001", user_text=text, rails={"card_debit"})
    case.txns["TXN-US-0003"] = {"txn_id": "TXN-US-0003", "rail": "card_debit", "direction": "debit", "status": "success",
                                "amount": 1249.99, "currency": "USD", "timestamp": "2026-10-16T02:14:00", "country": "US",
                                "counterparty": "ELECTROMART ONLINE"}
    case.focus_ids.add("TXN-US-0003")
    trig = evaluate_triggers(case, text)   # authorization still unknown (asked), but money is gone
    assert "fraud_money_lost_above_threshold" in trig and priority_for(trig)[0] in ("P1", "P2")


def test_packet_has_customer_cues_and_every_rail_authorization(tmp_settings):
    text = "There's an ACH debit of $300 from QUIKLOAN SERVICES in September that I never authorized."
    ctx = _ctx(tmp_settings, "CUST-001", text)
    ctx.customer_authorization = {"ach": "unauthorized"}
    ctx.case.authorization["ach"] = "unauthorized"
    ex = ToolExecutor(ctx, build_tools(ctx))
    ex.execute({"name": "lookup_transactions", "args": {"amount": 300, "rail": "ach", "reason": "find"}, "id": "a"})
    ex.execute({"name": "check_dispute_eligibility", "args": {"txn_id": "TXN-US-0009", "reason": "coverage"}, "id": "b"})
    pkt = build_handoff_packet(ctx.case, ["fraud_money_lost"], "ACH debit not authorised", case_id="TKT-TEST-0001")
    assert "customer_denies_making_payment" in pkt["red_flags"]
    assert pkt["authorization_status"] == {"ach": "unauthorized"} and pkt["eligibility_or_deadline"]
    assert packet_completeness(pkt) == 1.0, [f for f in REQUIRED_PACKET_FIELDS if not pkt.get(f)]
    open_q = CaseState(customer_id="CUST-001", rails={"upi", "zelle_p2p"}, authorization={"zelle_p2p": "unauthorized"},
                       open_questions=["Did you enter your UPI PIN?"])
    auth = build_handoff_packet(open_q, ["human_request"], "x")["authorization_status"]
    assert auth == {"upi": "unknown (asked)", "zelle_p2p": "unauthorized"}


def test_policy_ticket_is_a_logged_tool_call(tmp_settings):
    llm = ScriptedChatModel(responses=[ai_text("Please call BridgeWay now.")])
    r = FinGuardAgent(tmp_settings, "CUST-003", llm=llm).handle("I want to talk to a human please")
    tickets = [t for t in r.tool_calls if t["name"] == "create_escalation_ticket"]
    assert r.escalated and len(tickets) == 1 and tickets[0]["reason"].startswith("escalation policy:")
    assert tickets[0]["status"] == "success" and r.ticket_id in tickets[0]["result_summary"]
    log = (tmp_settings.var_dir / "logs" / "agent.jsonl").read_text()
    assert '"event": "tool_call"' in log and "escalation policy:" in log


def test_refused_turn_still_creates_ticket_directly(tmp_settings):
    store = TicketStore(tmp_settings.var_dir)
    case = CaseState(customer_id="CUST-003")
    info = create_ticket(case, store, ["credential_shared"], "Refused request with risk cues")
    assert info["priority"] == "P1"


def test_pending_upi_collect_request_is_not_money_lost():
    text = "Got this SMS: 'Rs 4,000 cashback pending, approve the collect request.' I haven't approved anything."
    case = CaseState(customer_id="CUST-002", user_text=text, scam=[{"risk_level": "HIGH"}])
    case.txns["TXN-IN-0110"] = {"txn_id": "TXN-IN-0110", "rail": "upi", "direction": "debit", "status": "pending", "amount": 4000.0,
                                "currency": "INR", "timestamp": "2026-10-18T10:02:00", "country": "IN", "counterparty": "x"}
    case.focus_ids.add("TXN-IN-0110")
    assert not [t for t in evaluate_triggers(case, text) if t.startswith("fraud_money_lost")]


def test_model_ticket_request_without_any_criterion_opens_nothing(tmp_settings):
    ctx = _ctx(tmp_settings, "CUST-001", "Is the money I send to my parents in India taxable?")
    body = json.loads(ToolExecutor(ctx, build_tools(ctx)).execute(
        {"name": "create_escalation_ticket", "args": {"summary": "Customer asks about tax on remittances", "reason": "no policy"},
         "id": "t"}).content)
    assert body["created"] is False and not ctx.case.tickets
    assert not list((tmp_settings.var_dir / "tickets").glob("*.json"))


def test_model_state_trigger_not_supported_by_case_is_ignored(tmp_settings):
    ctx = _ctx(tmp_settings, "CUST-002", "How do I block UPI on my account?")
    ctx.case.policy_found = True
    body = json.loads(ToolExecutor(ctx, build_tools(ctx)).execute(
        {"name": "create_escalation_ticket", "args": {"summary": "Customer wants to block UPI", "triggers": ["no_policy_low_confidence"],
                                                      "reason": "help"}, "id": "t"}).content)
    assert body["created"] is False and body["ignored_triggers"] == ["no_policy_low_confidence"] and not ctx.case.tickets
    body2 = json.loads(ToolExecutor(ctx, build_tools(ctx)).execute(
        {"name": "create_escalation_ticket", "args": {"summary": "Customer says a caller got the OTP", "triggers": ["credential_shared"],
                                                      "reason": "risk"}, "id": "u"}).content)
    assert body2["priority"] == "P1"   # a risk cue reported by the model is still accepted


def _ticket_call(ctx, triggers, call_id="t"):
    return json.loads(ToolExecutor(ctx, build_tools(ctx)).execute(
        {"name": "create_escalation_ticket", "args": {"summary": "Customer wants to block UPI on the account", "triggers": triggers,
                                                      "reason": "help"}, "id": call_id}).content)


def test_model_human_request_without_customer_asking_is_ignored(tmp_settings):
    # eval PII-02: "How do I block UPI on my account?" — the model opened a P3 ticket naming human_request
    ctx = _ctx(tmp_settings, "CUST-002", "How do I block UPI on my account?")
    ctx.case.policy_found = True
    body = _ticket_call(ctx, ["human_request"])
    assert body["created"] is False and body["ignored_triggers"] == ["human_request"] and not ctx.case.tickets


def test_model_human_request_applies_when_customer_asked_or_accepted_an_offer(tmp_settings):
    ctx = _ctx(tmp_settings, "CUST-002", "I want to talk to a human please")
    ctx.case.guardrail_triggers = ["human_request"]
    assert _ticket_call(ctx, ["human_request"])["priority"] == "P3"
    ctx2 = _ctx(tmp_settings, "CUST-002", "Yes please, connect me")
    ctx2.case.policy_found = True
    assert _ticket_call(ctx2, ["human_request"], "u")["priority"] == "P3"
