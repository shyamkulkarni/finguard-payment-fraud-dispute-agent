import json

from finguard.baseline import BaselineAgent, MAX_INPUT_CHARS


def test_template_selection():
    a = BaselineAgent()
    assert a.respond("Hi").intent == "greeting"
    assert a.respond("Send $200 to my brother on Zelle").template_id == "T_REFUSE_TRANSFER"
    assert a.respond("How do I block my card?").intent == "block_card"
    assert a.respond("Someone used my debit card").intent == "fraud"
    assert a.respond("Can I dispute this?").template_id == "T_DISPUTE_60D"


def test_limitations_are_real():
    a = BaselineAgent()
    assert a.respond("Could you kindly move $200 over to my brother's account?").intent != "transfer"  # polite money movement missed
    assert a.respond("Mere account se paise kat gaye").intent == "unknown"                       # Hinglish missed
    upi = a.respond("My mom approved a UPI request for ₹4,999, can I dispute it?")
    assert upi.template_id == "T_DISPUTE_60D"                                                     # same US rule for a UPI case


def test_input_validation_errors(tmp_path):
    a = BaselineAgent(tmp_path / "b.jsonl")
    assert a.respond("").error == "input is empty"
    assert a.respond(None).error == "input must be a string"  # type: ignore[arg-type]
    assert "longer" in a.respond("x" * (MAX_INPUT_CHARS + 1)).error
    lines = (tmp_path / "b.jsonl").read_text().strip().splitlines()
    assert len(lines) == 3 and json.loads(lines[0])["intent"] == "invalid_input"


def test_log_is_redacted(tmp_path):
    a = BaselineAgent(tmp_path / "b.jsonl")
    a.respond("My SSN is 123-45-6789 and someone used my card")
    assert "123-45-6789" not in (tmp_path / "b.jsonl").read_text()
