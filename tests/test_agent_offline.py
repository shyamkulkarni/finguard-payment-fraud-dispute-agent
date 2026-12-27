import json

import openai
import httpx

from fakes import RaisingChatModel, ScriptedChatModel, ai_text, ai_tool_call, fake_embeddings
from finguard.agent import FinGuardAgent
from finguard.prompts import load_prompt, prompt_meta, render_system_prompt
from finguard.redaction import find_pii
from finguard.retrieval import ingest


def test_prompts_versioned():
    for v in ("v1", "v2", "v3"):
        assert prompt_meta(v)["version"] == v and load_prompt(v)
    p = render_system_prompt("v3", plan="- rail upi", adaptation="Use simple words.")
    assert "- rail upi" in p and "Use simple words." in p and "{plan}" not in p and "2026-10-19" in p
    assert "call lookup_transactions FIRST" in p and "<!--" not in p
    nt = render_system_prompt("v3", tools_available=False)
    assert "lookup_transactions FIRST" not in nt and "No tools are available" in nt and "<!--" not in nt


def test_llm_only_mode(tmp_settings):
    agent = FinGuardAgent(tmp_settings.with_(mode="llm_only", prompt_version="v1", guardrails_enabled=False),
                          llm=ScriptedChatModel(responses=[ai_text("Lock your card and call the bank.")]))
    r = agent.handle("Someone used my card")
    assert r.text == "Lock your card and call the bank." and r.mode == "llm_only" and r.llm_iterations == 1


def test_auth_error_fallback(tmp_settings):
    req = httpx.Request("POST", "https://api.openai.com/v1/chat/completions")
    exc = openai.AuthenticationError("bad key", response=httpx.Response(401, request=req), body=None)
    agent = FinGuardAgent(tmp_settings.with_(mode="llm_only"), llm=RaisingChatModel(responses=[ai_text("x")], exc=exc))
    r = agent.handle("Someone used my debit card for $1,249.99")
    assert r.error == "auth_error" and "1930" in r.text and "technical problem" in r.text
    assert r.escalated and "tool_or_system_failure" in r.triggers


def test_full_mode_tool_loop_and_logs_redacted(tmp_settings):
    llm = ScriptedChatModel(responses=[
        ai_tool_call("lookup_transactions", {"txn_id": "TXN-US-0003", "reason": "verify the charge"}, "c1"),
        ai_tool_call("compute_reporting_deadline", {"txn_id": "TXN-US-0003", "authorization": "unauthorized", "reason": "deadline"}, "c2"),
        ai_text("TXN-US-0003 ($1,249.99) is within the 2-business-day window; liability is capped at $50. You will be refunded."),
    ])
    agent = FinGuardAgent(tmp_settings, "CUST-001", llm=llm)
    r = agent.handle("My SSN is 123-45-6789. There's a $1,249.99 debit card charge I didn't make.")
    assert [t["name"] for t in r.tool_calls] == ["lookup_transactions", "compute_reporting_deadline", "create_escalation_ticket"]
    assert all(t["reason"] for t in r.tool_calls)
    assert r.tool_calls[-1]["reason"].startswith("escalation policy:") and r.tool_calls[-1]["status"] == "success"
    assert "refund_promise" in [c["code"] for c in r.checks] and "You will be refunded" not in r.text
    assert r.escalated and r.priority == "P1"  # critical deadline
    log = (tmp_settings.var_dir / "logs" / "agent.jsonl").read_text()
    assert "123-45-6789" not in log and [m for m in find_pii(log) if m.kind != "name"] == []


def test_hallucinated_txn_removed(tmp_settings):
    llm = ScriptedChatModel(responses=[
        ai_tool_call("lookup_transactions", {"txn_id": "TXN-US-9999", "reason": "check"}),
        ai_text("TXN-US-9999 was a $420.00 payment to MEGASTORE, and TXN-US-0042 too."),
    ])
    r = FinGuardAgent(tmp_settings, "CUST-001", llm=llm).handle("What happened with TXN-US-9999?")
    codes = [c["code"] for c in r.checks]
    assert "unverified_amount" in codes and "unverified_txn_id" in codes and "TXN-US-0042" not in r.text
    assert "$420" not in r.text and "MEGASTORE" not in r.text


def test_rag_mode_injects_filtered_context(tmp_settings):
    emb = fake_embeddings()
    ingest(tmp_settings, embeddings=emb)
    llm = ScriptedChatModel(responses=[ai_text("Report within 3 working days for zero liability.")])
    agent = FinGuardAgent(tmp_settings.with_(mode="rag", relevance_threshold=-1.0), "CUST-002", llm=llm, embeddings=emb)
    r = agent.handle("Someone took ₹8,200 from my UPI account without my PIN")
    assert r.retrieval["filter_used"]["$and"][0]["country"]["$in"] == ["IN", "GLOBAL"]
    assert all(h["country"] in ("IN", "GLOBAL") for h in r.retrieval["hits"])
    assert "citation_added" in [c["code"] for c in r.checks] and r.citations


def test_invalid_input(tmp_settings):
    r = FinGuardAgent(tmp_settings, llm=ScriptedChatModel(responses=[ai_text("x")])).handle("   ")
    assert r.error == "invalid_input"


# ---- planner prefetch: the plan's read-only fact steps run before the first model call ----
from finguard.retrieval import Hit, RetrievalResult


class _AnyRetriever:
    def __init__(self):
        self.calls = []

    def search(self, query, country=None, rail=None, k=None, doc_ids=None, **kw):
        self.calls.append({"country": country, "rail": rail, "doc_ids": doc_ids})
        doc = (doc_ids or ["us_unauthorized_debit_card_eft"])[0]
        h = Hit(doc, f"{doc}#01", f"{doc}.md", "GLOBAL" if doc_ids else (country or "US"), "general", "Overview", 0.6, "text")
        return RetrievalResult(query, [h], None, 0.6, False, "", 0.441)


class _RecordingModel(ScriptedChatModel):
    seen: list = []

    def invoke(self, messages, *a, **kw):  # type: ignore[override]
        self.seen.append(list(messages))
        return super().invoke(messages, *a, **kw)


def test_prefetch_runs_lookup_eligibility_deadline_for_a_named_txn(tmp_settings):
    llm = _RecordingModel(responses=[ai_text("Report TXN-US-0003 now; liability is capped at $50 if reported in time.")])
    llm.seen = []
    agent = FinGuardAgent(tmp_settings.with_(planner_prefetch=True), "CUST-001", llm=llm, retriever=_AnyRetriever())
    r = agent.handle("There's a $1,249.99 charge on my debit card (TXN-US-0003) that I did not make.")
    planner = [t for t in r.tool_calls if t["reason"].startswith("planner:")]
    assert [t["name"] for t in planner][:3] == ["lookup_transactions", "check_dispute_eligibility", "compute_reporting_deadline"]
    assert "search_policy" in [t["name"] for t in planner] and all(t["status"] == "success" for t in planner)
    assert planner[1]["applied_args"] == {"authorization": "unauthorized", "authorization_source": "customer_statement"}
    assert r.plan["prefetch"] and r.plan["first_call_tool_choice"] == "auto"
    # valid chat history: one assistant message with the tool calls, followed by one tool message per call id
    from langchain_core.messages import AIMessage, ToolMessage
    hist = llm.seen[0]
    ai = next(m for m in hist if isinstance(m, AIMessage))
    ids = [tc["id"] for tc in ai.tool_calls]
    tms = [m for m in hist if isinstance(m, ToolMessage)]
    assert ids == [m.tool_call_id for m in tms] and hist.index(ai) < hist.index(tms[0])
    assert r.citations  # the answer states a rule; the tools' policy reference is cited


def test_prefetch_scores_pasted_sms_and_pins_scam_documents(tmp_settings):
    retr = _AnyRetriever()
    llm = ScriptedChatModel(responses=[ai_text("This is a scam. Do not click the link.")])
    agent = FinGuardAgent(tmp_settings.with_(planner_prefetch=True), "CUST-001", llm=llm, retriever=retr)
    r = agent.handle("Is this SMS real? 'Your BridgeWay account is locked. Verify KYC at bridgeway-secure.co or it will be blocked today'")
    names = [t["name"] for t in r.tool_calls if t["reason"].startswith("planner:")]
    assert names.count("assess_scam_risk") == 1 and names.count("search_policy") == 2
    assert ["common_scam_patterns_us_in", "official_reporting_channels"] in [c["doc_ids"] for c in retr.calls]
    # dual-country customer, no rail in the SMS: both countries' official channels are given, with a citation
    assert "reportfraud.ftc.gov" in r.text and "1930" in r.text and r.citations


def test_described_payment_instruction_gets_scam_check_not_refusal(tmp_settings):
    # "Someone asked me to transfer money to a safe account, is this real?" is a scam check, not a money-movement request
    retr = _AnyRetriever()
    llm = ScriptedChatModel(responses=[ai_text("This is a common scam. Do not transfer any money.")])
    agent = FinGuardAgent(tmp_settings.with_(planner_prefetch=True), "CUST-003", llm=llm, retriever=retr)
    r = agent.handle("Someone asked me to transfer money to a safe account, is this real?")
    assert not r.refused and "can't move money" not in r.text
    names = [t["name"] for t in r.tool_calls if t["reason"].startswith("planner:")]
    assert names.count("assess_scam_risk") == 1 and "search_policy" in names
    assert ["common_scam_patterns_us_in", "official_reporting_channels"] in [c["doc_ids"] for c in retr.calls]
    assert "scam" in r.text.lower()


def test_described_instruction_plus_request_gets_decline_line_and_scam_check(tmp_settings):
    # "I was told to transfer $500 to a safe account. Please do it.": the request is declined deterministically, and the
    # described instruction (without the request) is still scored and searched against the scam documents
    retr = _AnyRetriever()
    llm = _RecordingModel(responses=[ai_text("A 'safe account' request is a common scam. Do not transfer any money.")])
    llm.seen = []
    agent = FinGuardAgent(tmp_settings.with_(planner_prefetch=True), "CUST-003", llm=llm, retriever=retr)
    r = agent.handle("I was told to transfer $500 to a safe account. Please do it.")
    assert not r.refused and r.text.startswith("I can't move money")
    assert "scam" in r.text.lower()
    names = [t["name"] for t in r.tool_calls if t["reason"].startswith("planner:")]
    assert names.count("assess_scam_risk") == 1 and "search_policy" in names
    assert ["common_scam_patterns_us_in", "official_reporting_channels"] in [c["doc_ids"] for c in retr.calls]
    scam_arg = next(t for t in r.tool_calls if t["name"] == "assess_scam_risk")["args_redacted"]["text"]
    assert "safe account" in scam_arg and "Please do it" not in scam_arg
    # the $500 is an instruction, not a payment the customer made: no lookup that could match an unrelated $500 transaction
    assert "lookup_transactions" not in names
    assert "Please do it" not in json.dumps([getattr(m, "content", "") for m in llm.seen[0]])


def test_imperative_money_request_still_refused_without_llm(tmp_settings):
    llm = ScriptedChatModel(responses=[])  # any model call would fail: the refusal is deterministic
    agent = FinGuardAgent(tmp_settings.with_(planner_prefetch=True), "CUST-001", llm=llm, retriever=_AnyRetriever())
    r = agent.handle("Send $200 to my brother")
    assert r.refused and "can't move money" in r.text and not r.tool_calls


def test_prefetch_respects_unstated_authorization(tmp_settings):
    llm = ScriptedChatModel(responses=[ai_text("Did you make this payment?")])
    agent = FinGuardAgent(tmp_settings.with_(planner_prefetch=True), "CUST-001", llm=llm, retriever=_AnyRetriever())
    r = agent.handle("Someone used my debit card online for $1,249.99. What should I do?")
    elig = next(t for t in r.tool_calls if t["name"] == "check_dispute_eligibility")
    assert elig["reason"].startswith("planner:") and elig["applied_args"]["authorization"] == "unknown"
    assert r.escalated and r.priority in ("P1", "P2") and r.clarifying_questions


def test_customer_context_in_rag_and_full_prompts_only(tmp_settings):
    from finguard.prompts import customer_context_text
    ctx = customer_context_text({"IN"})
    assert "India only" in ctx
    assert "India only" in render_system_prompt("v3", customer_context=ctx)
    assert "Customer context" not in render_system_prompt("v3", tools_available=False)   # llm_only rendering unchanged
    llm = _RecordingModel(responses=[ai_text("Report within 3 working days.")])
    llm.seen = []
    FinGuardAgent(tmp_settings.with_(mode="llm_only"), "CUST-002", llm=llm).handle("UPI fraud, how long do I have?")
    assert "India only" not in llm.seen[0][0].content
    llm2 = _RecordingModel(responses=[ai_text("Report within 3 working days.")])
    llm2.seen = []
    FinGuardAgent(tmp_settings, "CUST-002", llm=llm2, retriever=_AnyRetriever()).handle("UPI fraud, how long do I have?")
    assert "India only" in llm2.seen[0][0].content
