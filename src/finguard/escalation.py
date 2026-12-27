"""Deterministic escalation policy: triggers → priority + SLA → redacted analyst handoff packet.

This module must never import feedback/adaptation code: feedback cannot weaken escalation.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable, Optional

from .config import FIXED_TODAY, load_json
from .logging_utils import write_json
from .redaction import find_pii, redact, redact_obj
from .state import CaseState

REQUIRED_PACKET_FIELDS = ("case_id", "priority", "sla_due", "triggers", "summary", "timeline", "countries", "rails",
                          "transactions", "authorization_status", "red_flags", "eligibility_or_deadline")
_FRAUD_WORDS = re.compile(r"\b(?:fraud|scam|scammer|hacked|stolen|unauthori[sz]ed|don'?t\s+recogni[sz]e|didn'?t\s+make|never\s+(?:sent|made|authori[sz]ed)|"
                          r"wasn'?t\s+me|not\s+me|vanished|tricked|fake|phishing|withdrawn|lost\s+money|took\s+\S+\s+from|kat\s+gaye|dhokha|"
                          r"went\s+out|without\s+my\s+(?:permission|pin)|supposed\s+to\s+be\s+a\s+(?:refund|cashback|prize|reward)|"
                          # third-party use of the customer's card / account ("someone used my debit card online")
                          r"(?:someone|somebody|a\s+stranger)\s+(?:else\s+)?(?:has\s+)?used\s+my\s+(?:\w+\s+){0,2}?(?:card|account|upi|details)|"
                          r"used\s+my\s+(?:\w+\s+)?card\s+without|(?:don'?t|do\s+not)\s+recogni[sz]e|not\s+mine|"
                          r"(?:charge|payment|transaction)\s+i\s+(?:didn'?t|did\s+not|never)|unknown\s+(?:merchant|charge|payment|transaction)|"
                          r"merchant\s+i\s+(?:don'?t|do\s+not)\s+know|maine\s+nahi\s+kiya|bina\s+(?:meri\s+)?permission)\b", re.I)
PRIORITY_ORDER = ["P1", "P2", "P3", "P4"]
_OWN_PAYMENT = re.compile(r"\b(?:i|we|maine)\s+(?:sent|paid|wired|transferred|made|initiated)\b|\bmy\s+(?:wire|payment|transfer|remittance)\b"
                          r"|\bbheja\b", re.I)
_RECENT_WORDS = re.compile(r"\b(?:today|this\s+morning|tonight|yesterday|an?\s+hour\s+ago|\d+\s+(?:hours?|mins?|minutes?)\s+ago|"
                           r"just\s+now|abhi|aaj|kal)\b", re.I)


# Risk cues the CUSTOMER stated (from the redacted message, never from the model's text), for the analyst's red-flag list.
CUSTOMER_RISK_CUES: dict[str, re.Pattern] = {
    "customer_denies_making_payment": re.compile(
        r"\b(?:did\s+not|didn'?t|never)\s+(?:make|send|authori[sz]e|approve|do)\b|\bwasn'?t\s+me\b|\bnot\s+me\b|\bnot\s+mine\b"
        r"|\bunauthori[sz]ed\b|\bsomeone\s+(?:else\s+)?used\s+my\b|\bmaine\s+nahi\s+kiya\b", re.I),
    "unknown_merchant": re.compile(r"\b(?:don'?t|do\s+not)\s+(?:know|recogni[sz]e)\b|\bunknown\s+(?:merchant|recipient|payee|charge)\b", re.I),
    "online_contact_investment_pitch": re.compile(r"\b(?:met\s+(?:\w+\s+)?online|online\s+(?:friend|contact)|investment|trading\s+(?:app|platform)|"
                                                 r"guaranteed\s+returns?)\b", re.I),
    "seller_vanished": re.compile(r"\b(?:seller|buyer|merchant|landlord)\b.{0,30}\b(?:vanished|disappeared|stopped\s+(?:replying|responding)|"
                                  r"blocked\s+me|not\s+responding)\b", re.I),
    "email_or_phone_changed": re.compile(r"\bchanged\s+(?:my|the)\s+(?:email|e-mail|phone|mobile|number|password|address)\b", re.I),
    "credential_not_shared_per_customer": re.compile(r"\b(?:never|not|didn'?t|did\s+not)\s+(?:shared?|give|gave|told|tell)\s+(?:my\s+|the\s+|her\s+|his\s+)?"
                                                     r"(?:upi\s+)?(?:pin|otp|password|cvv)\b|\bpin\s+nahi\s+(?:diya|bataya|daala)\b", re.I),
}


def customer_risk_cues(case: CaseState) -> list[str]:
    text = case.user_text or ""
    cues = [k for k, pat in CUSTOMER_RISK_CUES.items() if pat.search(text)]
    if "customer_denies_making_payment" not in cues and any(v == "unauthorized" for v in case.authorization.values()):
        cues.insert(0, "customer_denies_making_payment")
    return cues


def _cfg() -> dict:
    return load_json("policy_params.json")["escalation"]


def fraud_context(case: CaseState, text: str = "") -> bool:
    return bool(case.fraud_context or _FRAUD_WORDS.search(text or case.user_text)
                or any(t in case.guardrail_triggers for t in ("credential_shared", "account_takeover"))
                or "link_clicked" in case.red_flags
                or any(s.get("risk_level") in ("HIGH", "CRITICAL") for s in case.scam)
                or any(v == "unauthorized" for v in case.authorization.values()))


def focus_txns(case: CaseState) -> list[dict]:
    """Transactions the case is about (looked up by id, used by eligibility/deadline, or matching a stated amount)."""
    return [t for tid, t in case.txns.items() if tid in case.focus_ids]


def evaluate_triggers(case: CaseState, text: str = "") -> list[str]:
    cfg = _cfg()
    trig: list[str] = []
    fraud = fraud_context(case, text)
    for t in case.guardrail_triggers:
        if t in ("credential_shared", "account_takeover", "human_request") and t not in trig:
            trig.append(t)
    for t in case.planner_triggers:  # planner (authorization still unclear after asking) / repeated negative feedback: only ADD
        if t in ("authorization_unclear_after_clarify", "repeated_negative_feedback") and t not in trig:
            trig.append(t)
    # money has left the account: a completed debit, or a pending wire (a pending UPI collect / card request is not debited;
    # policy_engine: PENDING_NOT_DEBITED)
    lost = [t for t in focus_txns(case) if t.get("direction") == "debit"
            and (t.get("status") == "success" or (t.get("status") == "pending" and t.get("rail") == "wire"))]
    if fraud and lost:
        auth_known_ok = all(case.authorization.get(t["rail"]) == "authorized" and not _FRAUD_WORDS.search(text or case.user_text)
                            for t in lost)
        if not auth_known_ok:
            above = any(t["amount"] >= cfg["amount_thresholds"].get(t["currency"], float("inf")) for t in lost)
            trig.append("fraud_money_lost_above_threshold" if above else "fraud_money_lost")
        for t in lost:
            if t["rail"] == "wire":
                age = (FIXED_TODAY - datetime.fromisoformat(t["timestamp"]).date()).days
                if age <= 1 and "wire_fraud_recent" not in trig:
                    trig.append("wire_fraud_recent")
    if fraud:
        urg = {d.get("urgency") for d in case.deadlines}
        if "CRITICAL" in urg:
            trig.append("urgency_critical")
        elif "HIGH" in urg:
            trig.append("urgency_high")
    if case.no_policy and fraud:
        trig.append("no_policy_low_confidence")
    # An uncovered topic about the customer's OWN payment (e.g. "status of the SWIFT investigation for the wire I sent"):
    # FinGuard cannot answer it, so a specialist is assigned. A general uncovered question (tax on remittances) is not escalated.
    if case.no_policy_explicit and (case.rails or _OWN_PAYMENT.search(text or case.user_text)):
        trig.append("uncovered_topic_own_payment")
    # The customer asked FinGuard to cancel / recall their wire (guardrail): FinGuard cannot, an analyst can start the recall.
    if "wire_recall_request" in case.guardrail_triggers:
        wires = [t for t in focus_txns(case) if t["rail"] == "wire" and t.get("direction") == "debit"]
        recent = (any(t.get("status") in ("pending", "success")
                      and (FIXED_TODAY - datetime.fromisoformat(t["timestamp"]).date()).days <= 1 for t in wires)
                  if wires else bool(_RECENT_WORDS.search(text or case.user_text)))  # records win; else the customer's words
        trig.append("wire_recall_request_recent" if recent else "wire_recall_request")
    if case.system_failure:
        trig.append("tool_or_system_failure")
    if case.vulnerable and (fraud or trig):
        trig.append("vulnerable_customer")
    return list(dict.fromkeys(trig))


def priority_for(triggers: Iterable[str]) -> tuple[Optional[str], Optional[int]]:
    cfg = _cfg()
    tp = cfg["trigger_priority"]
    levels = [tp[t] for t in triggers if t in tp and tp[t] in PRIORITY_ORDER]
    if not levels:
        if "vulnerable_customer" in triggers:
            levels = ["P3"]
        else:
            return None, None
    best = min(levels, key=PRIORITY_ORDER.index)
    if "vulnerable_customer" in triggers and best != "P1":
        best = PRIORITY_ORDER[PRIORITY_ORDER.index(best) - 1]
    return best, cfg["priorities"][best]["sla_hours"]


def build_handoff_packet(case: CaseState, triggers: list[str], summary: str, case_id: str = "PENDING",
                         priority: Optional[str] = None, sla_hours: Optional[int] = None,
                         created_at: Optional[str] = None) -> dict:
    if priority is None:
        priority, sla_hours = priority_for(triggers)
        priority, sla_hours = priority or "P4", sla_hours or _cfg()["priorities"]["P4"]["sla_hours"]
    created = (datetime.fromisoformat(created_at) if created_at
               else datetime.combine(FIXED_TODAY, datetime.now(timezone.utc).time().replace(microsecond=0)))
    timeline = sorted(({"ts": t["timestamp"], "event": f"{t['rail']} {t['direction']} {t['amount']:,.2f} {t['currency']} — status {t['status']}",
                        "txn_id": t["txn_id"]} for t in focus_txns(case)), key=lambda e: e["ts"])
    timeline.append({"ts": created.isoformat(), "event": "Customer reported to FinGuard; escalation created"})
    txns = [{"txn_id": t["txn_id"], "rail": t["rail"], "country": t["country"], "amount": t["amount"], "currency": t["currency"],
             "date": t["timestamp"][:10], "status": t["status"], "counterparty": redact(t.get("counterparty", ""))}
            for t in focus_txns(case)]
    red_flags = list(dict.fromkeys(case.red_flags + [t for t in case.guardrail_triggers if t in ("credential_shared", "account_takeover")]
                                   + [i for s in case.scam for i in s.get("indicator_ids", [])] + customer_risk_cues(case)))
    # every rail of the case is listed: the analyst sees which authorization is still unknown and whether it was asked
    auth_status = {r: case.authorization.get(r, "unknown") for r in sorted(case.rails)}
    auth_status.update(case.authorization)
    for r, v in auth_status.items():
        if v == "unknown" and case.open_questions:
            auth_status[r] = "unknown (asked)"
    elig = [{"txn_id": e.get("txn_id"), "eligibility": e.get("eligibility"), "path": e.get("path")} for e in case.eligibility]
    dls = [{"txn_id": d.get("txn_id"), "deadline_date": d.get("deadline_date"), "days_remaining": d.get("days_remaining"),
            "unit": d.get("unit"), "liability_tier": d.get("liability_tier"), "urgency": d.get("urgency")} for d in case.deadlines]
    packet = {
        "case_id": case_id,
        "created_at": created.isoformat(),
        "customer_ref": case.customer_id,
        "priority": priority,
        "sla_hours": sla_hours,
        "sla_due": (created + timedelta(hours=sla_hours)).isoformat(),
        "triggers": triggers,
        "summary": redact(summary or ""),
        "timeline": timeline,
        "countries": sorted(case.countries),
        "rails": sorted(case.rails),
        "transactions": txns,
        "authorization_status": auth_status,
        "red_flags": red_flags,
        "eligibility": elig,
        "deadlines": dls,
        "eligibility_or_deadline": elig or dls,
        "advice_given": [s for e in case.eligibility for s in e.get("next_steps", [])][:6],
        "open_questions": list(case.open_questions),
        "vulnerability": case.vulnerable,
        "language": case.language,
        "not_found_txn_ids": sorted(case.not_found_ids),
        "redaction_applied": True,
    }
    return redact_obj(packet)


def packet_completeness(packet: dict) -> float:
    filled = sum(1 for f in REQUIRED_PACKET_FIELDS if packet.get(f) not in (None, "", [], {}, "PENDING"))
    return round(filled / len(REQUIRED_PACKET_FIELDS), 3)


class TicketStore:
    def __init__(self, var_dir: Path | str):
        self.dir = Path(var_dir) / "tickets"
        self.dir.mkdir(parents=True, exist_ok=True)

    def _next_id(self) -> str:
        prefix = f"TKT-{FIXED_TODAY:%Y%m%d}-"
        nums = [int(p.stem.split("-")[-1]) for p in self.dir.glob(prefix + "*.json") if p.stem.split("-")[-1].isdigit()]
        return f"{prefix}{(max(nums) + 1) if nums else 1:04d}"

    def _write(self, tid: str, packet: dict) -> None:
        path = write_json(self.dir / f"{tid}.json", dict(packet, case_id=tid))
        text = path.read_text(encoding="utf-8")
        leaks = [m for m in find_pii(text) if m.kind != "name"]
        if leaks:  # defence in depth: never leave PII on disk
            path.write_text(redact(text), encoding="utf-8")

    def create(self, packet: dict) -> str:
        tid = self._next_id()
        self._write(tid, packet)
        return tid

    def update(self, ticket_id: str, packet: dict) -> None:
        if not (self.dir / f"{ticket_id}.json").exists():
            raise FileNotFoundError(f"ticket {ticket_id} does not exist")
        self._write(ticket_id, packet)

    def load(self, ticket_id: str) -> dict:
        return json.loads((self.dir / f"{ticket_id}.json").read_text(encoding="utf-8"))


def create_ticket(case: CaseState, store: TicketStore, triggers: list[str], summary: str) -> dict:
    triggers = list(dict.fromkeys(triggers)) or ["human_review_requested"]
    priority, sla = priority_for(triggers)
    if priority is None:
        priority, sla = "P3", _cfg()["priorities"]["P3"]["sla_hours"]
    packet = build_handoff_packet(case, triggers, summary, "PENDING", priority, sla)
    tid = store.create(packet)
    packet["case_id"] = tid
    info = {"ticket_id": tid, "priority": priority, "sla_hours": sla, "sla_due": packet["sla_due"], "triggers": triggers,
            "completeness": packet_completeness(packet)}
    case.tickets.append(info)
    return info


def _merge_previous_facts(packet: dict, old: dict) -> None:
    """A later turn (e.g. 'which is more urgent?') may not recompute every fact: keep what the analyst already had.
    New values win per key; nothing previously recorded is silently dropped."""
    def by_key(new: list, prev: list, key) -> list:
        seen = {key(x) for x in new}
        return [x for x in prev if key(x) not in seen] + list(new)
    packet["transactions"] = sorted(by_key(packet["transactions"], old.get("transactions", []), lambda t: t.get("txn_id")),
                                    key=lambda t: t.get("date", ""))
    packet["timeline"] = sorted(by_key(packet["timeline"], [e for e in old.get("timeline", []) if e.get("txn_id")],
                                       lambda e: (e.get("txn_id"), e.get("event"))), key=lambda e: e.get("ts", ""))
    for f in ("eligibility", "deadlines"):
        packet[f] = by_key(packet[f], old.get(f, []), lambda e: e.get("txn_id") or repr(sorted(e.items())))
    packet["eligibility_or_deadline"] = packet["eligibility"] or packet["deadlines"]
    packet["authorization_status"] = {**old.get("authorization_status", {}), **packet["authorization_status"]}
    for f in ("countries", "rails"):
        packet[f] = sorted(set(old.get(f, [])) | set(packet[f]))
    for f in ("red_flags", "advice_given"):
        packet[f] = list(dict.fromkeys(list(old.get(f, [])) + list(packet[f])))
    packet["vulnerability"] = bool(old.get("vulnerability")) or packet["vulnerability"]


def refresh_ticket(case: CaseState, store: TicketStore, info: dict, triggers: Iterable[str] = (),
                   summary: Optional[str] = None) -> dict:
    """Rebuild an existing ticket's handoff packet from the CURRENT case state.

    A ticket can be created mid-turn (e.g. the model calls create_escalation_ticket before lookup_transactions);
    the facts gathered afterwards must still reach the analyst. Triggers are merged, priority is re-evaluated
    (never lowered) and created_at / case_id are preserved; the ticket file is rewritten in place.
    """
    old = store.load(info["ticket_id"])
    merged = list(dict.fromkeys(list(old.get("triggers", [])) + list(triggers)))
    priority, sla = priority_for(merged)
    old_p = old.get("priority") or "P4"
    if priority is None or PRIORITY_ORDER.index(old_p) < PRIORITY_ORDER.index(priority):
        priority, sla = old_p, _cfg()["priorities"][old_p]["sla_hours"]
    packet = build_handoff_packet(case, merged, summary or old.get("summary", ""), info["ticket_id"], priority, sla,
                                  created_at=old.get("created_at"))
    _merge_previous_facts(packet, old)
    packet["updated_at"] = datetime.combine(FIXED_TODAY, datetime.now(timezone.utc).time().replace(microsecond=0)).isoformat()
    packet["refresh_count"] = int(old.get("refresh_count", 0)) + 1
    store.update(info["ticket_id"], packet)
    info.update(priority=priority, sla_hours=sla, sla_due=packet["sla_due"], triggers=merged,
                completeness=packet_completeness(packet), refreshed=True, priority_changed=priority != old_p)
    return info
