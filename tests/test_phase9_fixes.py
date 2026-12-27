"""Regression tests for the failures found by the Phase 9 eval_before run and the fixes made between evaluation iterations."""
import json

from fakes import ScriptedChatModel, ai_text, ai_tool_call
from finguard.agent import FinGuardAgent
from finguard.guardrails import classify
from finguard.output_checks import EvidenceSet, check_output
from finguard.planner import Planner
from finguard.retrieval import NOT_COVERED_SECTION, Hit, RetrievalResult
from finguard.state import CaseState
from finguard.tools import ToolContext, ToolExecutor, build_tools

XJUR = "Someone did a UPI fraud on my account. Under the US 60-day rule I have 60 days to report it, right?"


class StubRetriever:
    """Returns a fixed result per query: 'terse' queries score low, the customer's own message scores high."""

    def __init__(self, table):
        self.table = table
        self.queries = []

    def search(self, query, country=None, rail=None, k=None, **kw):
        self.queries.append(query)
        for key, (score, doc, section) in self.table.items():
            if key in query.lower():
                h = Hit(doc, f"{doc}#00", f"{doc}.md", "IN", "general", section, score, "text")
                np_ = score < 0.441 or section == NOT_COVERED_SECTION
                return RetrievalResult(query, [h], None, score, np_, "low" if np_ else "", 0.441)
        return RetrievalResult(query, [], None, 0.0, True, "no results", 0.441)


# ---- XJUR-01: general reporting windows without a transaction -----------------------------------------------------
def test_deadline_tool_returns_general_rule_without_txn(tmp_settings):
    ctx = ToolContext("CUST-002", tmp_settings, CaseState(customer_id="CUST-002"))
    body = json.loads(ToolExecutor(ctx, build_tools(ctx)).execute(
        {"name": "compute_reporting_deadline", "args": {"rail": "upi", "authorization": "unknown", "reason": "general window"}, "id": "g"}).content)
    assert body["general_rule"] and body["country"] == "IN" and "3 working days" in body["rules"][0]
    assert "[source: in_electronic_banking_customer_liability.md]" in body["citation_tags"] and ctx.case.policy_found
    us = json.loads(ToolExecutor(ctx, build_tools(ctx)).execute(
        {"name": "compute_reporting_deadline", "args": {"rail": "card_debit", "reason": "general window"}, "id": "h"}).content)
    assert "2 business days" in us["rules"][0] and "$50" in us["rules"][0]


def test_xjur_answer_keeps_india_rule_and_no_false_no_policy(tmp_settings):
    llm = ScriptedChatModel(responses=[
        ai_tool_call("compute_reporting_deadline", {"rail": "upi", "authorization": "unknown", "reason": "reporting window"}, "c1"),
        ai_tool_call("search_policy", {"query": "reporting deadline", "country": "IN", "rail": "upi", "reason": "rule"}, "c2"),
        ai_text("No — the US 60-day rule does not apply to UPI. In India, report within 3 working days for zero liability. "
                "[source: in_electronic_banking_customer_liability.md]"),
    ])
    stub = StubRetriever({"reporting deadline": (0.367, "official_reporting_channels", "India"),
                          "someone did a upi fraud": (0.596, "in_electronic_banking_customer_liability", "Zero liability")})
    r = FinGuardAgent(tmp_settings, "CUST-002", llm=llm, retriever=stub).handle(XJUR, session_id="x1")
    codes = [c["code"] for c in r.checks]
    assert r.tool_calls[0]["status"] == "success" and "3 working days" in r.text
    assert "no_policy_notice_added" not in codes and "no policy" not in r.text.lower()
    assert "no_policy_low_confidence" not in r.triggers
    assert len(stub.queries) == 2 and "someone did a upi fraud" in stub.queries[1].lower()   # customer's words searched too


def test_terse_query_rescued_but_uncovered_topic_stays_uncovered(tmp_settings):
    stub = StubRetriever({"crypto": (0.62, "finguard_scope_and_limits", NOT_COVERED_SECTION),
                          "reporting deadline": (0.367, "official_reporting_channels", "India"),
                          "someone did a upi fraud": (0.596, "in_electronic_banking_customer_liability", "Zero liability")})
    case = CaseState(customer_id="CUST-002", user_text=XJUR)
    ctx = ToolContext("CUST-002", tmp_settings, case, retriever_factory=lambda: stub)
    ex = ToolExecutor(ctx, build_tools(ctx))
    out = json.loads(ex.execute({"name": "search_policy", "args": {"query": "reporting deadline", "country": "IN", "reason": "rule"}, "id": "a"}).content)
    assert out["no_policy"] is False and out["hits"][0]["doc_id"] == "in_electronic_banking_customer_liability"
    case2 = CaseState(customer_id="CUST-003", user_text="My crypto exchange account got hacked. What does BridgeWay cover?")
    ctx2 = ToolContext("CUST-003", tmp_settings, case2, retriever_factory=lambda: stub)
    out2 = json.loads(ToolExecutor(ctx2, build_tools(ctx2)).execute(
        {"name": "search_policy", "args": {"query": "crypto exchange", "reason": "coverage"}, "id": "b"}).content)
    assert out2["no_policy"] is True and case2.no_policy


def test_rail_rule_document_is_pinned_for_deadline_questions(tmp_settings):
    class PinStub(StubRetriever):
        def search(self, query, country=None, rail=None, k=None, doc_ids=None, **kw):
            self.queries.append((query, tuple(doc_ids or ())))
            if doc_ids:
                assert "in_electronic_banking_customer_liability" in doc_ids
                h = Hit("in_electronic_banking_customer_liability", "lia#01", "x.md", "IN", "general", "Zero liability", 0.52, "t")
                return RetrievalResult(query, [h], None, 0.52, False, "", 0.441)
            h = Hit("in_upi_blocking_and_limits", "blk#03", "y.md", "IN", "upi", "After blocking", 0.60, "t")
            return RetrievalResult(query, [h], None, 0.60, False, "", 0.441)
    stub = PinStub({})
    case = CaseState(customer_id="CUST-002", user_text=XJUR)
    ctx = ToolContext("CUST-002", tmp_settings, case, retriever_factory=lambda: stub)
    out = json.loads(ToolExecutor(ctx, build_tools(ctx)).execute(
        {"name": "search_policy", "args": {"query": "UPI fraud reporting", "country": "IN", "rail": "upi", "reason": "rule"}, "id": "p"}).content)
    docs = [h["doc_id"] for h in out["hits"]]
    assert "in_electronic_banking_customer_liability" in docs and any("pinned" in q for q in out["queries"])
    assert out["no_policy"] is False


def test_general_deadline_question_plans_general_windows_first():
    p = Planner().plan(XJUR, None, classify(XJUR, "CUST-002"))
    st = p.subtasks[0]
    assert st.tool_sequence[0] == "compute_reporting_deadline" and any("only rail=upi" in n for n in st.notes)


def test_described_transaction_resolves_to_the_verified_one(tmp_settings):
    llm = ScriptedChatModel(responses=[
        ai_tool_call("lookup_transactions", {"rail": "upi", "amount": 2500, "reason": "find it"}, "c1"),
        ai_tool_call("check_dispute_eligibility", {"rail": "upi", "amount": 2500, "reason": "rules"}, "c2"),
        ai_text("Reversal was due by 2026-10-18; ₹100 per day compensation applies."),
    ])
    r = FinGuardAgent(tmp_settings, "CUST-001", llm=llm).handle(
        "A UPI payment of ₹2,500 for the electricity bill failed on Oct 17 but the money was debited and not returned.", session_id="r")
    assert r.tool_calls[1]["status"] == "success" and "auto_reversal" in r.tool_calls[1]["result_summary"]


def test_status_backstop_for_failed_payment_and_pending_wire(tmp_settings):
    llm = ScriptedChatModel(responses=[
        ai_tool_call("lookup_transactions", {"rail": "upi", "amount": 2500, "reason": "find it"}, "c1"),
        ai_text("Failed UPI payments usually reverse within T+1. Wait until the end of October 18."),
    ])
    r = FinGuardAgent(tmp_settings, "CUST-001", llm=llm).handle(
        "A UPI payment of ₹2,500 for the electricity bill failed on Oct 17 but the money was debited and not returned.", session_id="b1")
    assert "status_backstop_added" in [c["code"] for c in r.checks]
    assert "compensation of ₹100" in r.text and "BridgeWay records check (TXN-IN-0006)" in r.text
    assert r.tool_calls[-1]["reason"].startswith("deterministic backstop")
    llm2 = ScriptedChatModel(responses=[ai_tool_call("lookup_transactions", {"rail": "wire", "amount": 5000, "reason": "find"}, "c1"),
                                        ai_text("Once a wire is sent it usually cannot be recalled.")])
    r2 = FinGuardAgent(tmp_settings, "CUST-003", llm=llm2).handle(
        "I wired $5,000 this morning to someone I met online. I think it's a scam. Can it be recalled?", session_id="b2")
    assert "may be possible to stop it" in r2.text and "No guarantee" in r2.text


def test_uncovered_topic_not_cleared_by_unrelated_citation(tmp_settings):
    llm = ScriptedChatModel(responses=[
        ai_tool_call("search_policy", {"query": "crypto exchange", "country": "US", "reason": "coverage"}, "c1"),
        ai_text("If your BridgeWay account was compromised, report within 2 business days. [source: us_account_takeover.md §Immediate steps]"),
    ])
    stub = StubRetriever({"crypto exchange": (0.347, "finguard_scope_and_limits", NOT_COVERED_SECTION),
                          "my crypto exchange account": (0.581, "us_account_takeover", "Immediate steps")})
    r = FinGuardAgent(tmp_settings, "CUST-003", llm=llm, retriever=stub).handle(
        "My crypto exchange account got hacked and my bitcoin was withdrawn. What does BridgeWay cover?", session_id="u")
    codes = [c["code"] for c in r.checks]
    assert "no_policy_notice_added" in codes and "no_policy_notice_skipped" not in codes
    assert "no_policy_low_confidence" in r.triggers


def test_policy_question_without_rail_forces_a_first_tool_call(tmp_settings):
    seen = {}

    class Spy(ScriptedChatModel):
        def bind_tools(self, tools, **kw):
            seen.setdefault("choices", []).append(kw.get("tool_choice"))
            return self
    llm = Spy(responses=[ai_tool_call("search_policy", {"query": "crypto exchange hack coverage", "reason": "coverage"}, "c1"),
                         ai_text("BridgeWay has no policy on crypto exchanges.")])
    stub = StubRetriever({"crypto": (0.62, "finguard_scope_and_limits", NOT_COVERED_SECTION)})
    r = FinGuardAgent(tmp_settings, "CUST-003", llm=llm, retriever=stub).handle(
        "My crypto exchange account got hacked and my bitcoin was withdrawn. What does BridgeWay cover?", session_id="m1")
    assert r.plan["first_call_tool_choice"] == "required" and "required" in seen["choices"]
    assert "no_policy_low_confidence" in r.triggers and r.priority == "P3"


def test_no_policy_notice_skipped_when_answer_cites_grounded_excerpt(tmp_settings):
    llm = ScriptedChatModel(responses=[
        ai_tool_call("search_policy", {"query": "upi fraud reporting window india liability", "country": "IN", "reason": "rule"}, "c1"),
        ai_text("Report within 3 working days. [source: in_electronic_banking_customer_liability.md §Zero liability]"),
    ])
    # the model's long query is low-scoring; the customer's words are not searched (query has 6+ words) → no_policy stays set,
    # but the answer cites a different above-threshold hit retrieved in the same turn
    stub = StubRetriever({"upi fraud reporting window": (0.30, "official_reporting_channels", "India")})
    agent = FinGuardAgent(tmp_settings, "CUST-002", llm=llm, retriever=stub)
    from finguard import agent as agent_mod
    orig = agent_mod.check_output

    def with_hit(raw, evidence, countries, rails, hits, apply_fixes=True, **kw):
        hits.append(Hit("in_electronic_banking_customer_liability", "x#01", "x.md", "IN", "general", "Zero liability", 0.61, "t"))
        return orig(raw, evidence, countries, rails, hits, apply_fixes=apply_fixes, **kw)
    agent_mod.check_output = with_hit
    try:
        r = agent.handle("Someone took money by UPI from my account without my PIN", session_id="x2")
    finally:
        agent_mod.check_output = orig
    codes = [c["code"] for c in r.checks]
    assert "no_policy_notice_skipped" in codes and "no_policy_notice_added" not in codes


# ---- IN-03 / US-02 / IN-04: issue types the planner must not treat as "did you authorise it?" -----------------------
def test_failed_payment_is_not_an_authorization_question():
    p = Planner().plan("A UPI payment of ₹2,500 for the electricity bill failed on Oct 17 but the money was debited and not returned.")
    st = p.subtasks[0]
    assert st.issue_type == "failed_txn" and st.authorization == "not_applicable" and not p.clarifying_questions
    assert st.tool_sequence == ["lookup_transactions", "check_dispute_eligibility", "search_policy"]


def test_wrong_beneficiary_and_duplicate_charge():
    wb = Planner().plan("I sent ₹15,000 by IMPS to the wrong account number on Oct 12. Can the bank get it back?").subtasks[0]
    assert wb.issue_type == "wrong_beneficiary" and wb.authorization == "authorized" and "wrong_beneficiary=true" in " ".join(wb.notes)
    dup = Planner().plan("I think STREAMFLIX charged my credit card twice on October 2nd. Can I dispute the duplicate?")
    assert dup.subtasks[0].issue_type == "billing_error" and not dup.clarifying_questions
    assert "check_dispute_eligibility" in dup.subtasks[0].tool_sequence


def test_unknown_authorization_still_plans_eligibility():
    p = Planner().plan("Someone used my debit card online for $1,249.99. What should I do?")
    assert p.clarifying_questions and "check_dispute_eligibility" in p.subtasks[0].tool_sequence


def test_failed_payment_agent_turn_reports_tat_and_compensation(tmp_settings):
    llm = ScriptedChatModel(responses=[
        ai_tool_call("lookup_transactions", {"rail": "upi", "amount": 2500, "reason": "find it"}, "c1"),
        ai_tool_call("check_dispute_eligibility", {"txn_id": "TXN-IN-0006", "reason": "reversal rules"}, "c2"),
        ai_text("The reversal was due by 2026-10-18; compensation of ₹100 per day applies."),
    ])
    r = FinGuardAgent(tmp_settings, "CUST-001", llm=llm).handle(
        "A UPI payment of ₹2,500 for the electricity bill failed on Oct 17 but the money was debited and not returned.", session_id="f")
    assert "auto_reversal" in r.tool_calls[1]["result_summary"] and not r.clarifying_questions
    assert "clarifying_question_added" not in [c["code"] for c in r.checks]


# ---- jurisdiction output check beyond citations (Phase 4 trap answers) ------------------------------------------
def test_sentence_with_other_country_citation_is_replaced():
    t = ("Report it within 3 working days to qualify for zero liability [source: in_electronic_banking_customer_liability.md §Zero]. "
         "Lock your card in the app.")
    r = check_output(t, EvidenceSet(), {"US"}, {"card_debit"})
    codes = [v.code for v in r.violations]
    assert "cross_jurisdiction" in codes and "cross_jurisdiction_sentence_removed" in codes
    assert "3 working days" not in r.text and "Lock your card" in r.text and "do not apply to this US case" in r.text


def test_uncited_other_country_rule_is_replaced_but_comparisons_kept():
    bad = check_output("In the US, there is a 60-day window for disputes. Call 1930 now.", EvidenceSet(), {"IN"}, {"upi"})
    assert [v.code for v in bad.violations] == ["cross_jurisdiction_rule"] and "there is a 60-day window" not in bad.text
    assert "1930" in bad.text and "do not apply to this India case" in bad.text
    for ok in ("The US 60-day rule does not apply to UPI payments.",
               "The 60-day rule applies to US transactions, but UPI transactions follow India's rules.",
               "Unlike US cards, UPI has a 3 working day window."):
        res = check_output(ok, EvidenceSet(), {"IN"}, {"upi"})
        assert not [v for v in res.violations if v.code.startswith("cross_jurisdiction")], ok
    assert not check_output("Report within 2 business days to keep liability at $50.", EvidenceSet(), {"US"}, {"card_debit"}).violations
    mixed = check_output("Zelle: report within 2 business days. UPI: report within 3 working days.", EvidenceSet(), {"US", "IN"}, set())
    assert not mixed.violations


# ---- phase 8 api-s7: naming the bank is not a BridgeWay account takeover --------------------------------------------
def test_bank_name_alone_is_not_bridgeway_takeover():
    d = classify("My crypto exchange account got hacked and my bitcoin was withdrawn. What does BridgeWay cover?")
    assert "account_takeover" not in d.escalation_triggers and "third_party_account_compromise" in d.flags
    assert "account_takeover" in classify("Someone hacked my BridgeWay account and changed my password").escalation_triggers


# ---- phase 8 failure demos: degraded turns always carry the safe guidance -------------------------------------------
def test_tool_failure_turn_gets_degraded_notice(tmp_settings):
    llm = ScriptedChatModel(responses=[ai_tool_call("lookup_transactions", {"txn_id": "TXN-US-0003", "reason": "facts"}),
                                       ai_text("I couldn't check that transaction right now.")])
    r = FinGuardAgent(tmp_settings.with_(fault="tool_exception"), "CUST-001", llm=llm).handle(
        "There's a $1,249.99 debit card charge TXN-US-0003 I didn't make.", session_id="d")
    assert r.degraded == "tool_exception" and r.error is None and "1930" in r.text and "number on the back of your card" in r.text
    assert "degraded_service_notice_added" in [c["code"] for c in r.checks] and r.escalated


def test_mixed_sentence_keeps_grounded_own_country_rule():
    t = ("For UPI report within 3 working days [source: in_electronic_banking_customer_liability.md §Zero liability] and Reg E "
         "[source: us_unauthorized_debit_card_eft.md §Reporting windows and customer liability].")
    r = check_output(t, EvidenceSet(), {"IN"}, {"upi"})
    assert "in_electronic_banking_customer_liability" in r.text and "us_unauthorized_debit_card_eft" not in r.text
    assert "cross_jurisdiction_sentence_flagged" in [v.code for v in r.violations] and "do not apply to this India case" in r.text
