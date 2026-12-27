"""Memory: window, redacted notes, TTL, reset, multi-turn agent behaviour."""
import json
from datetime import datetime, timedelta, timezone

from fakes import ScriptedChatModel, ai_text, ai_tool_call
from finguard.agent import FinGuardAgent
from finguard.memory import MemoryStore, ShortTermMemory
from finguard.redaction import find_pii


def test_window_trims_to_n():
    w = ShortTermMemory(window=4)
    for i in range(5):
        w.add("user", f"u{i}")
        w.add("assistant", f"a{i}")
    assert [m.text for m in w.items()] == ["u3", "a3", "u4", "a4"] and len(w.messages()) == 4


def test_secrets_and_pii_never_persisted(tmp_path):
    store = MemoryStore(tmp_path)
    mem = store.new("s1", "CUST-003")
    mem.window.add("user", "card 4111 1111 1111 1111, OTP 482913, SSN 123-45-6789, my PIN is 4321, email emily.carter@example.com")
    mem.notes.open_questions["upi"] = "Your UPI vikram.rao@bwbank — did you enter the PIN?"
    text = store.save(mem).read_text()
    for raw in ("4111 1111 1111 1111", "482913", "123-45-6789", "4321", "emily.carter@example.com", "vikram.rao@bwbank"):
        assert raw not in text
    assert find_pii(text) == [] and "****1111" in text


def test_reset_and_ttl(tmp_path):
    now = datetime.now(timezone.utc)
    store = MemoryStore(tmp_path, ttl_days=30, clock=lambda: now)
    m = store.new("s1", "CUST-001")
    m.notes.rails = ["upi"]
    store.save(m)
    assert store.load("s1", "CUST-001").notes.rails == ["upi"]
    assert store.load("s1", "CUST-002").notes.rails == []              # never served to another customer
    store.save(m)
    later = MemoryStore(tmp_path, ttl_days=30, clock=lambda: now + timedelta(days=31))
    assert later.purge_expired() == ["s1"] and later.sessions() == []
    store.save(m)
    assert store.reset("s1") and not store.reset("s1")


def test_agent_remembers_txn_and_authorization_and_reuses_ticket(tmp_settings):
    llm = ScriptedChatModel(responses=[
        ai_tool_call("lookup_transactions", {"txn_id": "TXN-US-0003", "reason": "verify"}, "c1"),
        ai_text("TXN-US-0003 ($1,249.99) — report it by 2026-10-20."),
        ai_tool_call("compute_reporting_deadline", {"txn_id": "TXN-US-0003", "authorization": "unknown", "reason": "clock"}, "c2"),
        ai_text("Report TXN-US-0003 by 2026-10-20; your liability is capped at $50."),
    ])
    agent = FinGuardAgent(tmp_settings, "CUST-001", llm=llm)
    r1 = agent.handle("I don't recognise the $1,249.99 debit card charge TXN-US-0003.", session_id="m1")
    r2 = agent.handle("What's my deadline for that one?", session_id="m1")
    assert r2.plan["inherited"]["rails"] == ["card_debit"] and not r2.clarifying_questions
    assert "TXN-US-0003" in r2.verified_txn_ids and "TXN-US-0003" in r2.text   # carried as evidence → not removed
    dl = next(t for t in r2.tool_calls if t["name"] == "compute_reporting_deadline")
    assert "TIER1_CAP_50" in dl["result_summary"]   # model passed "unknown"; the remembered customer statement was applied
    assert r1.ticket_id and r2.ticket_id == r1.ticket_id                     # one ticket per case, refreshed
    assert len(list((tmp_settings.var_dir / "tickets").glob("*.json"))) == 1
    notes = json.loads((tmp_settings.var_dir / "memory" / "m1.json").read_text())["notes"]
    assert notes["authorization"] == {"card_debit": "unauthorized"} and notes["txn_ids"] == ["TXN-US-0003"]


def test_memory_off_is_stateless(tmp_settings):
    s = tmp_settings.with_(memory_enabled=False)
    llm = ScriptedChatModel(responses=[ai_text("Which payment do you mean?")])
    r = FinGuardAgent(s, "CUST-001", llm=llm).handle("What's my deadline for that one?", session_id="m2")
    assert r.plan["inherited"] == {} and r.memory["enabled"] is False
    assert not (tmp_settings.var_dir / "memory" / "m2.json").exists()


def test_reset_command(tmp_settings):
    agent = FinGuardAgent(tmp_settings, "CUST-003", llm=ScriptedChatModel(responses=[ai_text("ok")]))
    agent.handle("Send $200 to my brother.", session_id="m3")
    assert (tmp_settings.var_dir / "memory" / "m3.json").exists()
    r = agent.handle("/reset", session_id="m3")
    assert r.memory == {"reset": True, "session_existed": True} and not (tmp_settings.var_dir / "memory" / "m3.json").exists()


def test_model_guess_overridden_when_authorization_unstated(tmp_settings):
    compound = ("I got a text saying my BridgeWay account is locked, I clicked and then $750 went out by Zelle yesterday, and my "
                "mom in Pune also approved a ₹4,999 UPI request — can we get money back?")
    llm = ScriptedChatModel(responses=[
        ai_tool_call("check_dispute_eligibility", {"txn_id": "TXN-US-0007", "authorization": "unauthorized", "reason": "coverage"}, "c1"),
        ai_text("Your Zelle payment is covered."),
    ])
    r = FinGuardAgent(tmp_settings, "CUST-001", llm=llm).handle(compound, session_id="m4")
    assert "needs_info" in r.tool_calls[0]["result_summary"]   # the model said "unauthorized"; not applied
    assert "clarifying_question_added" in [c["code"] for c in r.checks] and r.text.count("?") >= 2


def test_tool_override_marks_source(tmp_settings):
    import json as _json
    from finguard.state import CaseState
    from finguard.tools import ToolContext, ToolExecutor, build_tools
    ctx = ToolContext("CUST-001", tmp_settings, CaseState(customer_id="CUST-001"), customer_authorization={"zelle_p2p": "unknown"})
    ex = ToolExecutor(ctx, build_tools(ctx))
    body = _json.loads(ex.execute({"name": "check_dispute_eligibility", "args": {"txn_id": "TXN-US-0007", "authorization": "unauthorized",
                                                                                "reason": "coverage"}, "id": "x"}).content)
    assert body["authorization_source"] == "model_guess_overridden" and body["eligibility"] == "needs_info"
    assert "authorization_not_confirmed" in body["note"] and ctx.case.authorization["zelle_p2p"] == "unknown"
    ctx2 = ToolContext("CUST-001", tmp_settings, CaseState(customer_id="CUST-001"))   # rail not in the plan -> still not applied
    body2 = _json.loads(ToolExecutor(ctx2, build_tools(ctx2)).execute({"name": "check_dispute_eligibility", "args": {
        "txn_id": "TXN-US-0007", "authorization": "unauthorized", "reason": "coverage"}, "id": "y"}).content)
    assert body2["authorization_source"] == "model_guess_overridden" and body2["eligibility"] == "needs_info"
