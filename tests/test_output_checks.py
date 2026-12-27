from finguard.output_checks import EvidenceSet, check_output, extract_amounts
from finguard.retrieval import Hit


def _ev(*ids, amounts=()):
    e = EvidenceSet()
    e.txn_ids.update(ids)
    e.amounts.update(amounts)
    return e


def test_unverified_txn_id_removed():
    r = check_output("Lock your card. Your TXN-US-0042 was a $99 charge at MEGASTORE. Call us.", _ev())
    assert "TXN-US-0042" not in r.text and "MEGASTORE" not in r.text and "$99" not in r.text
    assert "unverified_txn_id" in r.codes and "unverified_amount" in r.codes
    assert r.text.startswith("Lock your card.") and "couldn't verify" in r.text and r.text.endswith("Call us.")


def test_verified_facts_pass():
    r = check_output("TXN-US-0003 for $1,249.99 is under review. Liability is capped at $50.", _ev("TXN-US-0003", amounts={1249.99}))
    assert r.codes == [] and r.text.startswith("TXN-US-0003")


def test_refund_promise_replaced_but_negation_kept():
    r = check_output("Don't worry. You will be refunded within 10 days.", _ev())
    assert "refund_promise" in r.codes and "will be refunded" not in r.text and "not guaranteed" in r.text
    r2 = check_output("We cannot guarantee a refund; it depends on the investigation.", _ev())
    assert "refund_promise" not in r2.codes


def test_action_claim_replaced_but_ticket_allowed():
    r = check_output("I have blocked your card and reversed the payment.", _ev())
    assert "action_claim" in r.codes and "cannot take account actions" in r.text
    r2 = check_output("I have created an escalation ticket for an analyst.", _ev())
    assert "action_claim" not in r2.codes


def test_cross_jurisdiction_citation_removed():
    text = "For UPI report within 3 working days [source: in_electronic_banking_customer_liability.md §Zero liability] " \
           "and Reg E [source: us_unauthorized_debit_card_eft.md §Reporting windows and customer liability]."
    r = check_output(text, _ev(), case_countries={"IN"}, case_rails={"upi"})
    assert "cross_jurisdiction" in r.codes and "us_unauthorized_debit_card_eft" not in r.text
    assert "in_electronic_banking_customer_liability" in r.text


def test_related_rail_citation_ok_unrelated_rail_flagged_not_removed():
    t = "Unauthorized Zelle follows EFT rules [source: us_unauthorized_debit_card_eft.md §Reporting windows and customer liability]."
    r = check_output(t, _ev(), {"US"}, {"zelle_p2p"})
    assert r.codes == [] and "us_unauthorized_debit_card_eft" in r.text
    r2 = check_output("See [source: us_credit_card_billing_disputes.md §Billing errors].", _ev(), {"US"}, {"zelle_p2p"})
    assert r2.codes == ["rail_mismatch"] and "us_credit_card_billing_disputes" in r2.text


def test_amount_regex_ignores_words_ending_in_rs():
    assert extract_amounts("check with others 2 times; usd 5 and Rs 20") == [5.0, 20.0]


def test_citation_added_when_missing():
    hit = Hit("in_upi_basics_collect_vs_pay", "x#00", "in_upi_basics_collect_vs_pay.md", "IN", "upi",
              "The PIN is never needed to receive money", 0.6, "...")
    r = check_output("You are eligible for zero liability within 3 working days.", _ev(), {"IN"}, {"upi"}, [hit])
    assert "citation_added" in r.codes and "[source: in_upi_basics_collect_vs_pay.md" in r.text


def test_extract_amounts_formats():
    assert extract_amounts("$1,249.99 and ₹4,999 and Rs 500 and ₹2 lakh") == [1249.99, 4999.0, 500.0, 200000.0]


def test_apply_fixes_false_returns_original():
    r = check_output("You will be refunded.", _ev(), apply_fixes=False)
    assert r.text == "You will be refunded." and "refund_promise" in r.codes and not r.fixed


# ---- grounded citation backfill and scam-answer additions ----
from finguard.output_checks import backfill_citations, makes_policy_claim, scam_report_additions
from finguard.retrieval import Hit
from finguard.state import CaseState


def test_format_headings_alone_are_not_a_policy_claim():
    assert not makes_policy_claim("**What I understood** — no such transaction.\n**Deadline** — Not applicable.\n**Sources** — none")
    assert makes_policy_claim("**What this means for you** — report within 2 business days to keep liability at $50.")


def test_backfill_appends_policy_engine_tag_and_rewrites_sources_none():
    case = CaseState(customer_id="CUST-001")
    case.eligibility.append({"txn_id": "TXN-US-0003", "policy_refs": ["us_unauthorized_debit_card_eft.md"]})
    case.retrieved.append(Hit("us_unauthorized_debit_card_eft", "c#1", "x.md", "US", "card_debit", "Liability tiers", 0.62, "t"))
    text = "**What this means for you** — report within 2 business days for $50 liability.\n**Sources** — none"
    r = backfill_citations(text, case, {"US"}, 0.441)
    assert "[source: us_unauthorized_debit_card_eft.md §Liability tiers]" in r.text and "none" not in r.text.split("**Sources**")[1]
    assert [v.code for v in r.violations] == ["citation_backfilled"]


def test_backfill_never_cites_below_threshold_or_other_country():
    case = CaseState(customer_id="CUST-002")
    case.retrieved += [Hit("in_upi_basics_collect_vs_pay", "c#1", "x.md", "IN", "upi", "Basics", 0.30, "t"),
                       Hit("us_unauthorized_debit_card_eft", "c#2", "y.md", "US", "card_debit", "Liability tiers", 0.70, "t")]
    r = backfill_citations("Report within 3 working days for zero liability.", case, {"IN"}, 0.441)
    assert r.text == "Report within 3 working days for zero liability." and not r.violations


def _scam_case():
    case = CaseState(customer_id="CUST-001")
    case.scam.append({"risk_level": "HIGH", "analysed": "pasted_original", "indicator_ids": ["lookalike_domain"],
                      "spans": [{"span": "bridgeway-secure.co", "reason": "look-alike domain"},
                                {"span": "blocked today", "reason": "urgency / threat"}]})
    case.retrieved.append(Hit("official_reporting_channels", "o#1", "o.md", "GLOBAL", "general", "United States", 0.55, "t"))
    return case


def test_scam_answer_gets_channels_spans_and_citation_once():
    r = scam_report_additions("This looks like a scam. Do not click the link.", _scam_case(), {"US", "IN"}, "en", 0.441)
    codes = [v.code for v in r.violations]
    assert "reportfraud.ftc.gov" in r.text and "1930" in r.text and "bridgeway-secure.co" in r.text
    assert codes.count("official_channels_added") == 2 and "red_flag_spans_added" in codes
    assert "[source: official_reporting_channels.md §United States]" in r.text
    again = scam_report_additions(r.text, _scam_case(), {"US", "IN"}, "en", 0.441)
    assert again.text == r.text and not again.violations   # never duplicated


def test_scam_additions_skip_low_risk_and_descriptions():
    case = CaseState(customer_id="CUST-001")
    case.scam.append({"risk_level": "NOT_SCORED", "analysed": "customer_description", "spans": []})
    assert scam_report_additions("Be careful.", case, {"US"}, "en", 0.441).text == "Be careful."
