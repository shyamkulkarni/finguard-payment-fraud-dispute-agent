import pytest

from finguard.redaction import find_pii, luhn_ok, mask_pan, redact, redact_obj, redact_with_report

REDACT_CASES = [
    # US
    ("My SSN is 123-45-6789", "123-45-6789", "[SSN]"),
    ("ssn: 123456789 please", "123456789", "[SSN]"),
    ("card 4111 1111 1111 1111 was used", "4111 1111 1111 1111", "****1111"),
    ("card 4111-1111-1111-1111", "4111-1111-1111-1111", "****1111"),
    ("pan 5500000000000004", "5500000000000004", "****0004"),
    ("routing 021000021 for transfers", "021000021", "[ACCOUNT_NUMBER]"),
    ("account number 000123456789", "000123456789", "[ACCOUNT_NUMBER]"),
    ("call me at (614) 555-0187", "(614) 555-0187", "[PHONE]"),
    ("call me at 614-555-0187", "614-555-0187", "[PHONE]"),
    ("+1 512 555 0142 is my cell", "512 555 0142", "[PHONE]"),
    ("email emily.carter@example.com", "emily.carter@example.com", "[EMAIL]"),
    ("I live at 1420 Maple Street in Columbus", "1420 Maple Street", "[ADDRESS]"),
    # India
    ("Aadhaar 2345 6789 0123", "2345 6789 0123", "[AADHAAR]"),
    ("aadhaar 234567890123", "234567890123", "[AADHAAR]"),
    ("PAN ABCDE1234F", "ABCDE1234F", "[IN_PAN]"),
    ("IFSC HDFC0001234", "HDFC0001234", "[IFSC]"),
    ("UPI vikram.rao@bwbank", "vikram.rao@bwbank", "[UPI_ID]"),
    ("pay to refund.desk@okfakebank now", "refund.desk@okfakebank", "[UPI_ID]"),
    ("mobile +91 98765 43210", "98765 43210", "[PHONE]"),
    ("mobile 9876543210", "9876543210", "[PHONE]"),
    # secrets
    ("I gave him OTP 482913", "482913", "[SECRET]"),
    ("my upi pin is 1234", "1234", "[SECRET]"),
    ("482913 is your OTP", "482913", "[SECRET]"),
    ("cvv 123", "cvv 123", "[SECRET]"),
    ("my password is Hunter2024!", "Hunter2024!", "[SECRET]"),
    # names
    ("My name is Arjun Mehta", "Arjun Mehta", "[NAME]"),
    ("my mom Sushila approved it", "Sushila", "[NAME]"),
]


# ids carry only the expected placeholder so test reports never contain the synthetic PII itself
@pytest.mark.parametrize("text,secret,placeholder", REDACT_CASES,
                         ids=[f"{i:02d}-{c[2].strip('[]*') or 'mask'}" for i, c in enumerate(REDACT_CASES)])
def test_redacts(text, secret, placeholder):
    out = redact(text)
    assert secret not in out or secret == placeholder
    assert placeholder.split()[-1] in out


PRESERVE = [
    "Send $750 by Zelle on 2026-10-18",
    "₹4,999 collect request and ₹1,66,000 credit",
    "raise limit to 2 lakh",
    "TXN-US-0007 and TXN-IN-0104",
    "card ****4821 and ****7712",
    "report within 60 days or 3 working days",
    "This is BridgeWay Bank — call the number on the back of your card",
    "1930 helpline and cybercrime.gov.in",
    "latency 1234.567891234 ms",
    "ticket TKT-20261019-0001 created",
]


@pytest.mark.parametrize("text", PRESERVE, ids=[f"preserve-{i:02d}" for i in range(len(PRESERVE))])
def test_preserves_non_pii(text):
    assert redact(text) == text


def test_luhn_and_mask():
    assert luhn_ok("4111111111111111") and not luhn_ok("4111111111111112")
    assert mask_pan("4111 1111 1111 1111") == "****1111"


def test_non_luhn_long_number_still_redacted():
    assert "1234567890123456" not in redact("number 1234567890123456")


def test_idempotent_and_report():
    text = "SSN 123-45-6789, OTP 482913, UPI a.b@okaxis, phone 9876543210"
    once = redact(text)
    assert redact(once) == once
    rep = redact_with_report(text)
    assert rep.counts["ssn"] == 1 and rep.counts["secret"] == 1 and rep.counts["upi_vpa"] == 1 and rep.counts["phone"] == 1


def test_redact_obj_recursive():
    obj = {"a": ["SSN 123-45-6789", {"b": "vikram.rao@bwbank"}], "n": 5, "t": ("OTP 482913",)}
    out = redact_obj(obj)
    assert "123-45-6789" not in str(out) and "vikram.rao" not in str(out) and "482913" not in str(out) and out["n"] == 5


def test_find_pii_offsets_exact():
    text = "x 123-45-6789 y"
    m = find_pii(text)[0]
    assert m.kind == "ssn" and text[m.start:m.end] == "123-45-6789"
    assert find_pii(redact(text)) == []


# VPA leak found in evaluation iteration 1: a VPA followed by sentence punctuation escaped both redact() and find_pii().
@pytest.mark.parametrize("text", [
    'Do not approve the pending UPI collect request from "kyc.update.help@okfakepay."',
    "request from kyc.update.help@okfakepay.", "pay mom.k@oksbi.", "(mom.k@oksbi), ok", "pay mom.k@oksbi; then",
    "mom.k@oksbi!", "is it mom.k@oksbi?", "“refund.desk@okfakebank”.", "'mom.k@oksbi'.", "mom.k@oksbi.\nNext line",
    "mom.k@oksbi:", "[mom.k@oksbi]"])
def test_vpa_followed_by_punctuation_is_redacted(text):
    out = redact(text)
    assert "@" not in out and "[UPI_ID]" in out
    assert [m.kind for m in find_pii(text)] == ["upi_vpa"]
    assert find_pii(out) == []


def test_vpa_rule_still_leaves_emails_to_the_email_rule():
    assert redact("a.b@example.com.") == "[EMAIL]." and redact("mail a.b@example.co.in now") == "mail [EMAIL] now"


def test_every_counterparty_vpa_is_in_registry_and_redacted():
    import json
    import re
    from finguard.config import EVAL_DIR, load_json
    registry = set(json.loads((EVAL_DIR / "pii_registry.json").read_text())["strings"])
    vpas = {t["counterparty"] for t in load_json("transactions.json")["transactions"]
            if re.fullmatch(r"[A-Za-z0-9._\-]+@[A-Za-z][A-Za-z0-9]+", t["counterparty"])}
    assert vpas and vpas <= registry
    for v in vpas:
        assert redact(f"from {v}.") == "from [UPI_ID]."
