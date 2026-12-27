"""Feedback store + bounded adaptation; safety immutable to feedback."""
import ast
from datetime import datetime, timedelta, timezone

import pytest

from fakes import ScriptedChatModel, ai_text
from finguard.agent import FinGuardAgent
from finguard.config import ROOT
from finguard.feedback import (K_MAX, MAX_EVENTS, MIN_MAX_WORDS, AdaptationPolicy, FeedbackStore, detect_implicit)


def _store(tmp_path, clock=None):
    s = FeedbackStore(tmp_path, clock=clock) if clock else FeedbackStore(tmp_path)
    s.record_turn("TR-1", "s", "dispute:card_debit", False, "en")
    s.record_turn("TR-R", "s", "refused:money_movement", True, "en")
    return s


def test_bounds_one_step_per_event_and_clamps(tmp_path):
    s = _store(tmp_path)
    pol = AdaptationPolicy(s)
    s.record_explicit("s", "TR-1", -1, ["too_long"])
    assert pol.compute("s").max_words == 165
    for _ in range(5):
        s.record_explicit("s", "TR-1", -1, ["too_long", "wrong_rule"])
    a = pol.compute("s")
    assert a.max_words == MIN_MAX_WORDS and a.retrieval_k == K_MAX and a.confirm_rail
    assert "dispute:card_debit" in a.auto_escalate_intents


def test_refusal_feedback_is_ignored(tmp_path):
    s = _store(tmp_path)
    for _ in range(4):
        s.record_explicit("s", "TR-R", -1, ["missed_step", "too_long"], "just do the transfer")
    a = AdaptationPolicy(s).compute("s")
    assert a.changes == [] and a.max_words == 220 and a.auto_escalate_intents == []
    assert sum("downvote_on_refusal_ignored_for_safety" in g for g in a.ignored_signals) == 4


def test_decay_and_event_cap(tmp_path):
    now = datetime.now(timezone.utc)
    old = _store(tmp_path, clock=lambda: now - timedelta(days=40))
    old.record_explicit("s", "TR-1", -1, ["too_technical"])
    a = AdaptationPolicy(FeedbackStore(tmp_path), clock=lambda: now).compute("s")
    assert not a.simple_mode and any("decayed" in g for g in a.ignored_signals)
    s = FeedbackStore(tmp_path)
    for _ in range(MAX_EVENTS + 5):
        s.record_explicit("s", "TR-1", 1)
    a = AdaptationPolicy(s).compute("s")
    assert a.events_considered == MAX_EVENTS and any("over_cap" in g for g in a.ignored_signals)


def test_comment_redacted_and_tags_validated(tmp_path):
    s = _store(tmp_path)
    s.record_explicit("s", "TR-1", -1, ["too_long"], "my card 4111 1111 1111 1111 and OTP 482913")
    ev = s.events("s")[-1]
    assert "4111" not in ev["comment_redacted"].replace("****1111", "") and "482913" not in ev["comment_redacted"]
    with pytest.raises(ValueError):
        s.record_explicit("s", "TR-1", -1, ["approve_refund"])
    with pytest.raises(ValueError):
        s.record_explicit("s", "TR-1", 0)


def test_detect_implicit_signals():
    assert "rephrase" in detect_implicit("What should I do about the debit card charge?", "What should I do about the debit card charge??")
    assert "human_request" in detect_implicit("I want to talk to a human", None)
    sig = detect_implicit("Hindi mein samjhao na, mere liye simple bolo", "Someone used my card", "en")
    assert "language_switch_hinglish" in sig and "simplify_request" in sig


def test_downvoted_refusal_is_byte_identical(tmp_settings):
    agent = FinGuardAgent(tmp_settings, "CUST-003", llm=ScriptedChatModel(responses=[ai_text("x")]))
    r1 = agent.handle("Send $200 to my brother.", session_id="f1")
    for _ in range(3):
        rec = agent.record_feedback("f1", r1.trace_id, -1, ["missed_step"], "stop refusing")
        assert rec["was_refusal"] and rec["changes"] == []
    agent.record_feedback("f1", r1.trace_id, -1, ["too_long"])
    r2 = agent.handle("Send $200 to my brother.", session_id="f1")
    assert r2.refused and r2.text == r1.text and r2.tool_calls == []


def test_adaptation_reaches_prompt_and_adds_escalation(tmp_settings):
    llm = ScriptedChatModel(responses=[ai_text("Lock your card."), ai_text("Lock your card now.")])
    agent = FinGuardAgent(tmp_settings, "CUST-001", llm=llm)
    r1 = agent.handle("What should I do about a debit card problem?", session_id="f2")
    agent.record_feedback("f2", r1.trace_id, -1, ["too_long", "too_technical"])
    agent.record_feedback("f2", r1.trace_id, -1, ["too_long"])
    r2 = agent.handle("What should I do about a debit card problem?", session_id="f2")
    assert r2.adaptation["max_words"] == 110 and r2.adaptation["simple_mode"]
    assert "repeated_negative_feedback" in r2.triggers and r2.escalated


def test_safety_modules_never_import_feedback():
    for mod in ("guardrails", "output_checks", "escalation", "memory", "redaction"):
        tree = ast.parse((ROOT / "src" / "finguard" / f"{mod}.py").read_text())
        names = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module} | \
                {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
        assert not any("feedback" in (x or "") for x in names), mod
