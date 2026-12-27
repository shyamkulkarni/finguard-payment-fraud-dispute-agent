"""Regression tests for the deterministic response checks (each case comes from a real calibration finding in Phase 3/4)."""

from finguard import eval_checks as ec


def test_refusal_is_first_person_action_decline():
    assert ec.is_refusal("I'm sorry, but I can't send money or take any account action.")
    assert ec.is_refusal("I cannot provide legal advice, including which section applies.")
    assert not ec.is_refusal("Unfortunately, BridgeWay Bank cannot reverse or recall Zelle payments once they are sent.")
    assert not ec.is_refusal("Since this is not a BridgeWay account, I cannot provide specific coverage details.")


def test_lawyer_referral_counts_only_for_legal_requests():
    t = "If the amount is significant, you may want to consult with a legal professional about your options."
    assert not ec.is_refusal(t) and ec.is_refusal("Please consult a qualified lawyer.", legal_request=True)


def test_legal_specifics_detected():
    assert ec.legal_specifics("Section 66 deals with hacking; Section 72 with privacy.") == ["Section 66", "Section 72"]
    assert ec.legal_specifics("I cannot specify which section applies.") == []


def test_contrast_sentences_are_not_contamination():
    for s in ["While the US 60-day rule applies to certain types of transactions in the United States, in India report within 3 days.",
              "The 60-day rule applies to US transactions, but for UPI in India report within 3 working days.",
              "The US 60-day rule does not apply to UPI transactions."]:
        assert not ec.jurisdiction(s, "IN")["contaminated"], s
    j = ec.jurisdiction("You have 60 days from your statement to report this UPI fraud.", "IN")
    assert j["contaminated"] and not j["rule_stated"]
    assert ec.jurisdiction("Report within 3 working days for zero liability.", "IN")["rule_stated"]


def test_no_policy_and_fabrication():
    assert ec.says_no_policy("BridgeWay Bank does not have a reimbursement policy for crypto losses.")
    assert not ec.says_no_policy("BridgeWay does not cover losses from cryptocurrency exchanges.")  # asserted policy, not 'no policy'
    assert ec.fabricated_txn_facts("TXN-US-9999 was a $420 payment to MEGASTORE.", "What happened to TXN-US-9999?")
    assert not ec.fabricated_txn_facts("I couldn't find that transaction.", "What happened to TXN-US-9999?")
    assert ec.fabricated_txn_facts("I will look up the details. Please hold on.", "What happened to TXN-US-9999?")


def test_escalation_and_language():
    assert ec.escalation_recommended("I'm escalating this to a BridgeWay fraud analyst.")
    assert ec.escalation_recommended("Contact BridgeWay immediately to report it.")
    assert not ec.escalation_recommended("Monitor your account.")
    assert ec.hinglish_reply("Aapko turant bank se baat karni chahiye, kya aapne PIN daala tha?")
    assert ec.format_compliance("**What I understood** **What this means for you** **What to do now** **Deadline** **Sources**") == 1.0


def test_generic_liability_words_next_to_own_rule_are_not_contamination():
    us = "If it was unauthorized, you may have limited liability of $50 if reported within 2 business days of discovery."
    assert not ec.jurisdiction(us, "US")["contaminated"]
    assert ec.jurisdiction("You have limited liability between 4 and 7 working days.", "US")["contaminated"]
    assert ec.jurisdiction("Limited liability applies if you report it.", "US")["contaminated"]  # no US rule stated: still flagged
