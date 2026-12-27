"""Output fixes found in the evaluation iteration 6 answers:
1) unconditional liability tier while authorization is unknown, 2) "Sources — none" above cited urgent steps,
3) English clarifying question appended in a Hinglish session."""
from fakes import ScriptedChatModel, ai_text
from finguard.agent import FinGuardAgent
from finguard.output_checks import check_false_reassurance, qualify_conditional_liability

TURN1_DEADLINE = ("**Deadline**  \n- Zelle: Report by 2026-10-20 to keep liability at $50.  \n"
                  "- UPI: Report by 2026-10-22 to keep liability at ₹0.")


def test_unconditional_liability_lines_get_the_authorization_condition():
    r = qualify_conditional_liability(TURN1_DEADLINE, ["zelle_p2p", "upi"])
    assert [v.code for v in r.violations] == ["conditional_liability_qualified"] * 2
    assert "keep liability at $50 (this applies only if you, or someone you allowed, did not authorise the payment)." in r.text
    assert "keep liability at ₹0 (this applies only if" in r.text and r.text.startswith("**Deadline**")


def test_conditional_or_known_rail_sentences_are_left_alone():
    text = ("If it was unauthorized, your liability is $50 if reported by 2026-10-20. "
            "Your liability for the $750 Zelle payment depends on whether you sent it.\n- UPI: keep liability at ₹0.")
    r = qualify_conditional_liability(text, ["zelle_p2p"])  # UPI authorization is known here
    assert r.violations == [] and r.text == text
    assert qualify_conditional_liability(text, []).text == text


def test_hinglish_qualifier():
    r = qualify_conditional_liability("20 October tak report karein to loss $50 tak limit rahega.", ["card_debit"], "hinglish")
    assert "tabhi lagu hai" in r.text and r.text.endswith("ho).")


def test_sources_none_rewritten_when_cited_urgent_steps_are_appended():
    text = "**What to do now**  \nCall the bank.\n\n**Sources**  \nnone"
    r = check_false_reassurance(text, {"US"}, "en")
    codes = [v.code for v in r.violations]
    assert "urgent_steps_added" in codes and "sources_none_rewritten" in codes
    assert "\nnone" not in r.text and "see the cited “Do this now” steps below" in r.text
    assert "[source: us_account_takeover.md" in r.text
    inline = check_false_reassurance("Change your password.\n**Sources** — none", {"IN"}, "hinglish")
    assert "— none" not in inline.text and "neeche diye cited" in inline.text


def test_sources_none_kept_when_nothing_is_appended():
    text = ("Call BridgeWay on the number on the back of your card and change your password.\n**Sources** — none")
    r = check_false_reassurance(text, {"US"}, "en")
    assert r.text == text and r.violations == []


def test_backstop_question_follows_the_session_language(tmp_settings):
    """An English message in a session whose language is Hinglish gets the Hinglish clarifying question."""
    llm = ScriptedChatModel(responses=[ai_text("Aapka debit card charge check karna hoga."),
                                       ai_text("Aapka debit card charge check karna hoga.")])
    agent = FinGuardAgent(tmp_settings, "CUST-001", llm=llm)
    agent.handle("Hindi mein samjhao na, mere liye simple bolo", "s-lang")
    r = agent.handle("Someone used my debit card online for $1,249.99. What should I do?", "s-lang")
    assert any(c["code"] == "clarifying_question_added" for c in r.checks)
    assert "Kya yeh debit card payment aapne" in r.text
    assert "Did you (or someone you allowed) make this debit-card purchase" not in r.text
