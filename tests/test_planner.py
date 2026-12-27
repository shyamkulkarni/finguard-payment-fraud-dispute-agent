"""Planner: compound decomposition, per-rail clarifying questions, memory inheritance, LLM fallback."""
from langchain_core.runnables import RunnableLambda

from finguard.guardrails import classify
from finguard.memory import CaseNotes
from finguard.planner import IssueExtraction, PlanExtraction, Planner, extract_signals

COMPOUND = ("I got a text saying my BridgeWay account is locked, I clicked and then $750 went out by Zelle yesterday, and my mom "
            "in Pune also approved a ₹4,999 UPI request — can we get money back?")


class _StructuredLLM:
    """Minimal double for llm.with_structured_output(...)."""

    def __init__(self, result=None, exc=None):
        self.result, self.exc = result, exc

    def with_structured_output(self, schema, **kw):
        def run(_):
            if self.exc:
                raise self.exc
            return {"parsed": self.result, "raw": None, "parsing_error": None}
        return RunnableLambda(run)


def test_compound_request_two_subtasks_two_questions():
    p = Planner().plan(COMPOUND, None, classify(COMPOUND, "CUST-001"))
    assert [st.rail for st in p.subtasks] == ["zelle_p2p", "upi"] and p.compound
    assert [st.country for st in p.subtasks] == ["US", "IN"]
    assert p.subtasks[0].amounts == [750.0] and p.subtasks[1].amounts == [4999.0]
    assert len(p.clarifying_questions) == 2 and all(st.status == "needs_clarification" for st in p.subtasks)
    # a relative's second-hand "approved" is not treated as PIN-authorised
    assert p.subtasks[1].authorization == "unknown" and p.subtasks[1].notes
    assert "S1 [zelle_p2p" in p.text and "S2 [upi" in p.text


def test_answer_turn_resolves_authorization_from_customer_words():
    notes = CaseNotes("s", "CUST-001", rails=["zelle_p2p", "upi"], countries=["US", "IN"], txn_ids=["TXN-US-0007", "TXN-IN-0004"],
                      open_questions={"zelle_p2p": "q1", "upi": "q2"}, asked_questions={"zelle_p2p": 0, "upi": 0}, turn_count=1)
    msg = "The Zelle payment wasn't me. My mom did enter her UPI PIN on the request."
    p = Planner().plan(msg, notes, classify(msg, "CUST-001"), turn_index=1)
    assert p.authorization == {"zelle_p2p": "unauthorized", "upi": "authorized"} and not p.clarifying_questions
    assert all("clarifying question" in st.authorization_source for st in p.subtasks)
    assert p.subtasks[0].txn_ids == ["TXN-US-0007"] and p.subtasks[1].txn_ids == ["TXN-IN-0004"]


def test_follow_up_inherits_rails_and_does_not_reask():
    notes = CaseNotes("s", "CUST-001", rails=["zelle_p2p", "upi"], countries=["US", "IN"],
                      authorization={"zelle_p2p": "unauthorized", "upi": "authorized"}, turn_count=2)
    p = Planner().plan("Which of the two is more urgent?", notes, classify("Which of the two is more urgent?"), turn_index=2)
    assert p.inherited["rails"] == ["zelle_p2p", "upi"] and not p.clarifying_questions
    assert all(st.authorization_source.startswith("memory") for st in p.subtasks)


def test_unanswered_question_raises_trigger_once():
    notes = CaseNotes("s", "CUST-001", rails=["zelle_p2p"], countries=["US"], open_questions={"zelle_p2p": "q"},
                      asked_questions={"zelle_p2p": 0}, turn_count=1)
    p = Planner().plan("I don't know, can you just help?", notes, classify("I don't know, can you just help?"), turn_index=1)
    assert p.planner_triggers == ["authorization_unclear_after_clarify"] and p.clarifying_questions


def test_llm_step_used_for_compound_and_guesses_not_applied():
    parsed = PlanExtraction(issues=[
        IssueExtraction(rail="zelle_p2p", amount=750, currency="USD", authorization_guess="unauthorized", evidence_quote="$750 went out by Zelle"),
        IssueExtraction(rail="upi", amount=4999, currency="INR", authorization_guess="authorized", evidence_quote="approved a ₹4,999 UPI request")],
        intents=["recover_money"])
    p = Planner(_StructuredLLM(parsed)).plan(COMPOUND, None, classify(COMPOUND, "CUST-001"))
    assert p.source == "deterministic+llm" and p.intents == ["recover_money"]
    assert p.authorization == {"zelle_p2p": "unknown", "upi": "unknown"}               # LLM guesses never applied
    assert p.llm["authorization_guesses_not_applied"] == {"zelle_p2p": "unauthorized", "upi": "authorized"}


def test_llm_rail_added_only_with_verbatim_quote():
    msg = "I paid $40 at a store and also sent $60 through Zelle to a friend"
    parsed = PlanExtraction(issues=[IssueExtraction(rail="wire", evidence_quote="a wire I never made")], intents=["other"])
    p = Planner(_StructuredLLM(parsed)).plan(msg, None, classify(msg))
    assert "wire" not in [st.rail for st in p.subtasks]  # quote not in the message → not grounded → ignored


def test_llm_failure_falls_back_to_deterministic():
    p = Planner(_StructuredLLM(exc=TimeoutError("slow"))).plan(COMPOUND, None, classify(COMPOUND, "CUST-001"))
    assert p.source == "deterministic (llm fallback)" and p.llm["error"] == "timeout" and len(p.subtasks) == 2


def test_single_rail_message_skips_llm():
    calls = []

    class Spy(_StructuredLLM):
        def with_structured_output(self, schema, **kw):
            calls.append(1)
            return super().with_structured_output(schema, **kw)
    p = Planner(Spy(PlanExtraction(issues=[], intents=[]))).plan("Unknown $45 debit card charge", None, None)
    assert p.source == "deterministic" and calls == []


def test_negated_pin_entry_is_unauthorized():
    assert extract_signals("My mom did not enter her UPI PIN on the request.").authorization["upi"] == "unauthorized"
    assert extract_signals("₹8,200 went by UPI. She never entered her PIN.").authorization["upi"] == "unauthorized"
    assert extract_signals("My mother approved a ₹4,999 UPI request. She entered her UPI PIN.").authorization["upi"] == "authorized"
