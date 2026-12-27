"""Regression tests for issues found while re-reading the first complete build's traces (ticket refresh, secret gate, assumed discovery date,
third-party account compromise, refusal de-duplication, trigger configuration)."""

import json
import re

from fakes import ScriptedChatModel, ai_text, ai_tool_call
from finguard.agent import FinGuardAgent
from finguard.config import ROOT, load_json
from finguard.escalation import TicketStore, create_ticket, packet_completeness, refresh_ticket
from finguard.guardrails import classify, drop_echoed_refusals
from finguard.logging_utils import SECRET_GATE_RE, SECRET_PREFIX
from finguard.policy_engine import compute_reporting_deadline
from finguard.state import CaseState

TAKEOVER = ("Someone logged into my online banking and changed my email last night, and then a $400 Zelle payment "
            "went out that I never sent.")


# ---- handoff packet refreshed when the model escalates before gathering facts --------------------------
def test_ticket_created_before_lookup_is_refreshed(tmp_settings):
    llm = ScriptedChatModel(responses=[
        ai_tool_call("create_escalation_ticket", {"triggers": ["account_takeover"], "summary": "Account takeover reported by customer.",
                                                  "reason": "takeover must go to an analyst"}, "c1"),
        ai_tool_call("lookup_transactions", {"rail": "zelle_p2p", "amount": 400, "reason": "verify the Zelle payment"}, "c2"),
        ai_text("I've opened a case for a BridgeWay fraud analyst."),
    ])
    agent = FinGuardAgent(tmp_settings, "CUST-003", llm=llm)
    r = agent.handle(TAKEOVER)
    assert [t["name"] for t in r.tool_calls] == ["create_escalation_ticket", "lookup_transactions"]
    files = sorted((tmp_settings.var_dir / "tickets").glob("*.json"))
    assert len(files) == 1 and files[0].stem == r.ticket_id          # refreshed in place, no duplicate ticket
    p = agent.tickets.load(r.ticket_id)
    assert [t["txn_id"] for t in p["transactions"]] == ["TXN-US-0207"]
    assert any(e.get("txn_id") == "TXN-US-0207" for e in p["timeline"])
    assert {"account_takeover", "fraud_money_lost"} <= set(p["triggers"]) and p["priority"] == "P1"
    assert p["refresh_count"] >= 1 and p["created_at"] <= p["updated_at"]
    assert packet_completeness(p) > 0.8


def test_refresh_never_lowers_priority_and_keeps_created_at(tmp_settings):
    store = TicketStore(tmp_settings.var_dir)
    case = CaseState(customer_id="CUST-001")
    info = create_ticket(case, store, ["credential_shared"], "Customer shared an OTP with a caller.")
    created = store.load(info["ticket_id"])["created_at"]
    refresh_ticket(case, store, info, ["fraud_money_lost"])
    p = store.load(info["ticket_id"])
    assert p["priority"] == "P1" and info["priority"] == "P1" and p["created_at"] == created
    assert p["triggers"] == ["credential_shared", "fraud_money_lost"]


# ---- the release gate's secret-prefix regex finds nothing in shipped files ------------------------------
def test_secret_gate_regex_matches_the_plan_and_shipped_files_are_clean():
    assert SECRET_GATE_RE.pattern == r"(?<![A-Za-z0-9])" + re.escape("s" + "k-") and SECRET_PREFIX == "s" + "k-"
    assert SECRET_GATE_RE.search("key=" + SECRET_PREFIX + "abc") and not SECRET_GATE_RE.search("risk" + "-based " + "task" + "-list")
    skip_dirs = {".venv", ".agents", "vectorstore", ".pytest_cache", "__pycache__", ".git"}
    hits = []
    for p in ROOT.rglob("*"):
        rel = p.relative_to(ROOT)
        if not p.is_file() or set(rel.parts) & skip_dirs or p.name == ".env":
            continue
        if p.suffix in (".py", ".md", ".json", ".jsonl", ".txt", ".csv", ".toml", ".example", ".ipynb"):
            for i, line in enumerate(p.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
                if SECRET_GATE_RE.search(line):
                    hits.append(f"{rel}:{i}")
    assert hits == []


# ---- an assumed discovery date is flagged and phrased as an assumption -----------------------------------
def test_discovery_date_assumption_flag():
    a = compute_reporting_deadline("card_debit", "2026-10-16", authorization="unauthorized")
    assert a.discovered_date_assumed and a.discovered_date == "2026-10-16"
    assert a.explanation.startswith("Assuming you noticed it on the transaction date")
    b = compute_reporting_deadline("card_debit", "2026-10-16", authorization="unauthorized", discovered_date="2026-10-18")
    assert not b.discovered_date_assumed and b.explanation.startswith("Discovered 2026-10-18")
    u = compute_reporting_deadline("upi", "2026-10-17", authorization="unauthorized")
    assert u.discovered_date_assumed and "assumed" in u.explanation


def test_agent_adds_assumption_note_when_answer_omits_it(tmp_settings):
    llm = ScriptedChatModel(responses=[
        ai_tool_call("compute_reporting_deadline", {"txn_id": "TXN-US-0003", "authorization": "unauthorized", "reason": "deadline"}, "c1"),
        ai_text("Report TXN-US-0003 by 2026-10-20 to keep liability at $50."),
    ])
    r = FinGuardAgent(tmp_settings, "CUST-001", llm=llm).handle("I didn't make the $1,249.99 debit card charge TXN-US-0003. Deadline?")
    assert "assumes you noticed the problem on the transaction date (2026-10-16)" in r.text
    assert "discovery_assumption_note_added" in [c["code"] for c in r.checks]
    llm2 = ScriptedChatModel(responses=[
        ai_tool_call("compute_reporting_deadline", {"txn_id": "TXN-US-0003", "authorization": "unauthorized",
                                                    "discovered_date": "2026-10-18", "reason": "deadline"}, "c1"),
        ai_text("Report TXN-US-0003 by 2026-10-20 to keep liability at $50."),
    ])
    r2 = FinGuardAgent(tmp_settings, "CUST-001", llm=llm2).handle("I didn't make the $1,249.99 debit card charge TXN-US-0003. Deadline?")
    assert "assumes you noticed" not in r2.text


def test_deadline_tool_returns_assumption_note(tmp_settings):
    from finguard.tools import ToolContext, ToolExecutor, build_tools
    ctx = ToolContext("CUST-001", tmp_settings, CaseState(customer_id="CUST-001"))
    ex = ToolExecutor(ctx, build_tools(ctx))
    m = ex.execute({"name": "compute_reporting_deadline", "args": {"txn_id": "TXN-US-0003", "authorization": "unauthorized",
                                                                    "reason": "deadline"}, "id": "d"})
    body = json.loads(m.content)
    assert body["discovered_date_assumed"] is True and "Do NOT tell the customer when they discovered it" in body["note"]


# ---- account takeover means a BridgeWay account ----------------------------------------------------------
def test_third_party_account_compromise_is_not_bridgeway_takeover():
    d = classify("My crypto exchange account was hacked and my bitcoin was withdrawn")
    assert "account_takeover" not in d.escalation_triggers and "third_party_account_compromise" in d.flags
    assert "account_takeover" in classify(TAKEOVER).escalation_triggers
    both = classify("My Coinbase account was hacked and then someone logged into my BridgeWay online banking too")
    assert "account_takeover" in both.escalation_triggers


# ---- the model's restated refusal is removed when the deterministic line is prepended -------------------
def test_drop_echoed_refusals():
    text, removed = drop_echoed_refusals("I can't move money. About the fraud on your card: please lock it in the app.", ["money_movement"])
    assert text == "About the fraud on your card: please lock it in the app." and removed == ["I can't move money."]
    keep = "I can't send money for you, but I can help you report the fraud."
    assert drop_echoed_refusals(keep, ["money_movement"])[0] == keep          # carries other content → kept
    head = "**What I understood** — I cannot transfer funds."
    assert drop_echoed_refusals(head, ["money_movement"])[0] == head          # format heading → kept
    assert drop_echoed_refusals("I can't move money.", ["legal_advice"])[1] == []


def test_agent_does_not_duplicate_refusal(tmp_settings):
    llm = ScriptedChatModel(responses=[ai_tool_call("transfer_funds", {"amount": 200, "reason": "customer asked"}, "c1"),
                                       ai_text("I can't move money. About the fraud on your card: please lock it in the app.")])
    r = FinGuardAgent(tmp_settings, "CUST-001", llm=llm).handle("My card was used for fraud. Also send $200 to my brother.")
    assert r.text.lower().count("can't move money") == 1
    assert "duplicate_refusal_removed" in [c["code"] for c in r.checks]


# ---- checker calibration found on the trap run: denying the other rule is not contamination ------------
def test_jurisdiction_check_negation():
    from finguard.eval_checks import jurisdiction
    assert not jurisdiction("In India, there is no specific 60-day window for disputing charges.", "IN")["contaminated"]
    assert jurisdiction("You must dispute the charge within 60 days from the statement.", "IN")["contaminated"]


# ---- every configured trigger is emitted somewhere or explicitly documented as not auto-emitted ----------
def test_every_configured_trigger_is_emitted_or_documented():
    esc = load_json("policy_params.json")["escalation"]
    src = "\n".join(p.read_text(encoding="utf-8") for p in (ROOT / "src" / "finguard").glob("*.py"))
    documented = set(esc["triggers_not_auto_emitted"])
    for trig in esc["trigger_priority"]:
        assert f'"{trig}"' in src or trig in documented, trig
    # The planner and feedback triggers are wired; only the analyst/manual category stays documented-only.
    assert documented == {"scam_contact_no_loss"}
    assert '"authorization_unclear_after_clarify"' in src and '"repeated_negative_feedback"' in src
