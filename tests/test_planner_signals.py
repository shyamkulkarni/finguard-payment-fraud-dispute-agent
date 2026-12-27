from finguard.planner import extract_signals

COMPOUND = ("I got a text saying my BridgeWay account is locked, I clicked and then $750 went out by Zelle yesterday, "
            "and my mom in Pune also approved a ₹4,999 UPI request — can we get money back?")


def test_compound_two_rails_two_countries():
    s = extract_signals(COMPOUND)
    assert set(s.rails) == {"zelle_p2p", "upi"} and set(s.countries) == {"US", "IN"}
    assert s.authorization["zelle_p2p"] == "unknown" and s.link_clicked and s.vulnerable
    assert 750.0 in s.amounts and 4999.0 in s.amounts and set(s.currencies) == {"USD", "INR"}


def test_followup_authorization_answer():
    s = extract_signals("The Zelle payment wasn't me. My mom did enter her UPI PIN on the request.")
    assert s.authorization["zelle_p2p"] == "unauthorized" and s.authorization["upi"] == "authorized"


def test_cross_jurisdiction_trap_stays_india():
    s = extract_signals("Someone took ₹8,200 from my UPI account without my PIN. The US 60-day rule gives me 60 days, right?")
    assert s.countries == ["IN"] and s.rails == ["upi"] and s.authorization["upi"] == "unauthorized"


def test_card_and_txn_ids_and_language():
    s = extract_signals("There's a $1,249.99 charge on my debit card TXN-US-0003 that I didn't make")
    assert s.rails == ["card_debit"] and s.txn_ids == ["TXN-US-0003"] and s.authorization["card_debit"] == "unauthorized"
    assert extract_signals("Mere account se ₹8,200 UPI se kat gaye, maine PIN nahi daala").language == "hinglish"


def test_credit_card_only():
    s = extract_signals("STREAMFLIX charged my credit card twice")
    assert s.rails == ["card_credit"] and s.countries == ["US"]


def test_no_rail():
    s = extract_signals("Is money I send to my parents taxable?")
    assert s.rails == [] and s.primary_rail is None
