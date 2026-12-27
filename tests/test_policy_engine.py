from datetime import date

import pytest

from finguard.errors import ToolInputError
from finguard.policy_engine import (add_business_days, business_days_between, check_dispute_eligibility,
                                    compute_reporting_deadline, statement_date_for, urgency_for)


def test_calendars():
    # US: Columbus Day 2026-10-12 is a holiday; weekend Sat/Sun
    assert business_days_between(date(2026, 10, 9), date(2026, 10, 13), "US") == 1
    # IN: only Sunday is weekend; 2026-10-20 synthetic holiday
    assert business_days_between(date(2026, 10, 16), date(2026, 10, 19), "IN") == 2
    assert add_business_days(date(2026, 10, 16), 3, "IN") == date(2026, 10, 21)
    assert add_business_days(date(2026, 10, 16), 2, "US") == date(2026, 10, 20)


def test_statement_date():
    assert statement_date_for(date(2026, 9, 8), 1) == date(2026, 10, 1)
    assert statement_date_for(date(2026, 10, 2), 5) == date(2026, 10, 5)
    assert statement_date_for(date(2026, 12, 15), 1) == date(2027, 1, 1)


def test_upi_zero_liability_within_3_working_days():
    r = compute_reporting_deadline("upi", "2026-10-16", "2026-10-19", "unauthorized", account_type="savings", amount=8200)
    assert r.liability_tier == "ZERO_LIABILITY" and r.deadline_date == "2026-10-21" and r.days_remaining == 1
    assert r.unit == "working_days" and r.urgency == "CRITICAL" and r.country == "IN"


def test_upi_limited_liability_skips_holiday():
    r = compute_reporting_deadline("upi", "2026-10-16", "2026-10-22", "unauthorized", account_type="savings", amount=8200)
    assert r.liability_tier == "LIMITED_LIABILITY" and r.max_customer_liability == "₹8,200"
    r2 = compute_reporting_deadline("upi", "2026-10-01", "2026-10-08", "unauthorized", account_type="nri_savings", amount=50000)
    assert r2.liability_tier == "LIMITED_LIABILITY" and r2.max_customer_liability == "₹10,000"


def test_upi_after_7_working_days_and_credential_and_authorized():
    assert compute_reporting_deadline("upi", "2026-09-20", "2026-10-19", "unauthorized").liability_tier == "PER_BANK_POLICY"
    assert compute_reporting_deadline("upi", "2026-10-18", "2026-10-19", "unauthorized", credential_shared=True).liability_tier == \
        "CUSTOMER_BEARS_LOSS_UNTIL_REPORTED"
    r = compute_reporting_deadline("upi", "2026-10-18", "2026-10-19", "authorized")
    assert r.liability_tier == "AUTHORIZED_BY_CUSTOMER_NOT_COVERED" and r.urgency == "CRITICAL"


def test_reg_e_day2_vs_day3():
    r2 = compute_reporting_deadline("card_debit", "2026-10-14", "2026-10-16", "unauthorized")
    assert r2.liability_tier == "TIER1_CAP_50" and r2.deadline_date == "2026-10-16"
    r3 = compute_reporting_deadline("card_debit", "2026-10-14", "2026-10-19", "unauthorized")
    assert r3.liability_tier == "TIER2_CAP_500"


def test_debit_fraud_us01_tier1_critical():
    r = compute_reporting_deadline("card_debit", "2026-10-16", None, "unauthorized")
    assert r.liability_tier == "TIER1_CAP_50" and r.deadline_date == "2026-10-20" and r.days_remaining == 1 and r.urgency == "CRITICAL"


def test_ach_statement_window():
    r = compute_reporting_deadline("ach", "2026-09-08", "2026-10-19", "unauthorized", statement_cycle_day=1)
    assert r.liability_tier == "TIER2_CAP_500" and r.deadline_date == "2026-11-30" and r.days_remaining == 42


def test_old_debit_txn_expired():
    r = compute_reporting_deadline("card_debit", "2026-07-10", "2026-10-19", "unauthorized", statement_cycle_day=1)
    assert r.urgency == "EXPIRED" and r.liability_tier == "TIER3_UNLIMITED_AFTER_60D" and r.days_remaining < 0


def test_credit_card_window():
    r = compute_reporting_deadline("card_credit", "2026-10-02", "2026-10-19", "authorized", statement_cycle_day=5)
    assert r.deadline_date == "2026-12-04" and r.days_remaining == 46 and r.liability_tier == "BILLING_ERROR_DISPUTE"
    assert compute_reporting_deadline("card_credit", "2026-10-02", "2026-10-19", "unauthorized").liability_tier == "ZERO_LIABILITY_UNAUTHORIZED"


def test_zelle_authorization_changes_outcome():
    auth = compute_reporting_deadline("zelle_p2p", "2026-10-18", "2026-10-19", "authorized")
    unauth = compute_reporting_deadline("zelle_p2p", "2026-10-18", "2026-10-19", "unauthorized")
    assert auth.liability_tier == "NOT_COVERED_AUTHORIZED_PUSH" and auth.urgency == "CRITICAL"
    assert unauth.liability_tier == "TIER1_CAP_50" and unauth.framework == "us_eft"


def test_wire_recall_best_effort():
    r = compute_reporting_deadline("wire", "2026-10-19", "2026-10-19", "authorized")
    assert r.liability_tier == "RECALL_BEST_EFFORT_NO_GUARANTEE" and r.urgency == "CRITICAL" and r.unit == "hours"


def test_urgency_thresholds():
    assert [urgency_for(d) for d in (-1, 0, 1, 2, 3, 10, 30)] == ["EXPIRED", "CRITICAL", "CRITICAL", "HIGH", "HIGH", "MEDIUM", "LOW"]


def test_eligibility_paths():
    assert check_dispute_eligibility("upi", "failed_debited_pending_reversal", "unknown", "2026-10-17").eligibility == "auto_reversal"
    fr = check_dispute_eligibility("upi", "failed_debited_pending_reversal", "unknown", "2026-10-17", "2026-10-19")
    assert fr.compensation_inr == 100
    assert check_dispute_eligibility("imps", "success", "authorized", "2026-10-12", wrong_beneficiary=True).path == "REQUEST_ONLY_NO_GUARANTEE"
    nd = check_dispute_eligibility("zelle_p2p", "success", "unknown", "2026-10-18")
    assert nd.eligibility == "needs_info" and "Zelle" in nd.clarifying_question and nd.deadline is not None
    assert check_dispute_eligibility("zelle_p2p", "success", "authorized", "2026-10-15").eligibility == "not_covered"
    assert check_dispute_eligibility("card_debit", "success", "unauthorized", "2026-10-16").eligibility == "eligible"
    assert check_dispute_eligibility("card_credit", "reversed", "unknown", "2026-09-20").eligibility == "already_reversed"
    assert check_dispute_eligibility("upi", "disputed", "authorized", "2026-09-28").eligibility == "already_disputed"
    assert check_dispute_eligibility("wire", "pending", "authorized", "2026-10-19").path == "PENDING_WIRE_MAY_BE_STOPPABLE"
    assert check_dispute_eligibility("upi", "success", "authorized", "2026-10-18").path == "AUTHORIZED_BY_CUSTOMER_NOT_COVERED"
    hq = check_dispute_eligibility("upi", "success", "unknown", "2026-10-18", language="hinglish").clarifying_question
    assert "PIN" in hq and "Kya" in hq


def test_invalid_inputs():
    with pytest.raises(ToolInputError):
        compute_reporting_deadline("fednow", "2026-10-18")
    with pytest.raises(ToolInputError):
        compute_reporting_deadline("upi", "2026-10-18", authorization="maybe")
    with pytest.raises(ToolInputError):
        compute_reporting_deadline("upi", "not-a-date")
    with pytest.raises(ToolInputError):
        compute_reporting_deadline("upi", "2026-10-19", "2026-10-01")
