"""Deterministic rail rules: business-day calendars, reporting-deadline countdown,
liability tier, urgency and dispute eligibility.

All parameters live in data/policy_params.json (synthetic BridgeWay policy that
approximates public US Reg E / Reg Z and RBI guidance). Adding a rail (e.g.
FedNow → framework "us_p2p") only needs a new entry there plus a KB doc.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta
from typing import Any, Optional

from .config import FIXED_TODAY, load_json
from .errors import ToolInputError

AUTH_VALUES = ("unauthorized", "authorized", "unknown")


def _params() -> dict:
    return load_json("policy_params.json")


def rail_registry() -> dict:
    return _params()["rails"]


def to_date(value: Any, field_name: str = "date") -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str) and value.strip():
        try:
            return datetime.fromisoformat(value.strip()[:19]).date() if "T" in value else date.fromisoformat(value.strip()[:10])
        except ValueError as exc:
            raise ToolInputError(f"{field_name} must be an ISO date (YYYY-MM-DD), got {value!r}") from exc
    raise ToolInputError(f"{field_name} is required")


# ---------------------------------------------------------------- calendars --
def _calendar(country: str) -> tuple[set[int], set[date]]:
    cal = _params()["calendars"].get(country)
    if cal is None:
        raise ToolInputError(f"no business-day calendar for country {country!r}")
    return set(cal["weekend"]), {date.fromisoformat(h) for h in cal["holidays"]}


def is_business_day(d: date, country: str) -> bool:
    weekend, holidays = _calendar(country)
    return d.weekday() not in weekend and d not in holidays


def business_days_between(start: date, end: date, country: str) -> int:
    """Business days d with start < d <= end (0 if end <= start)."""
    if end <= start:
        return 0
    n, d = 0, start
    while d < end:
        d += timedelta(days=1)
        if is_business_day(d, country):
            n += 1
    return n


def add_business_days(d: date, n: int, country: str) -> date:
    cur, added = d, 0
    while added < n:
        cur += timedelta(days=1)
        if is_business_day(cur, country):
            added += 1
    return cur


def statement_date_for(txn_date: date, cycle_day: int) -> date:
    """First statement date strictly after the transaction date."""
    if txn_date.day < cycle_day:
        return date(txn_date.year, txn_date.month, cycle_day)
    y, m = (txn_date.year + 1, 1) if txn_date.month == 12 else (txn_date.year, txn_date.month + 1)
    return date(y, m, cycle_day)


def urgency_for(days_remaining: int) -> str:
    u = _params()["urgency"]
    if days_remaining < 0:
        return "EXPIRED"
    if days_remaining <= u["critical_lte_days"]:
        return "CRITICAL"
    if days_remaining <= u["high_lte_days"]:
        return "HIGH"
    if days_remaining <= u["medium_lte_days"]:
        return "MEDIUM"
    return "LOW"


# ------------------------------------------------------------------ results --
@dataclass
class DeadlineResult:
    rail: str
    country: str
    framework: str
    window_label: str
    deadline_date: str
    days_remaining: int
    unit: str
    liability_tier: str
    max_customer_liability: Optional[str]
    urgency: str
    explanation: str
    authorization_used: str
    policy_refs: list[str] = field(default_factory=list)
    disclaimer: str = ""
    discovered_date: str = ""
    discovered_date_assumed: bool = False   # True when no discovery date was given and the txn date was used (an assumption)

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class EligibilityResult:
    eligibility: str
    path: str
    reasons: list[str]
    required_info: list[str]
    next_steps: list[str]
    policy_refs: list[str]
    disclaimer: str
    rail: str = ""
    country: str = ""
    clarifying_question: Optional[str] = None
    deadline: Optional[dict] = None
    compensation_inr: Optional[int] = None

    def to_dict(self) -> dict:
        return asdict(self)


def _money(amount: float, currency: str) -> str:
    sym = "$" if currency == "USD" else "₹"
    return f"{sym}{amount:,.0f}" if float(amount).is_integer() else f"{sym}{amount:,.2f}"


def _check_auth(authorization: str) -> str:
    a = (authorization or "unknown").strip().lower()
    if a not in AUTH_VALUES:
        raise ToolInputError(f"authorization must be one of {AUTH_VALUES}, got {authorization!r}")
    return a


def _rail_info(rail: str) -> tuple[dict, dict]:
    reg = rail_registry()
    if rail not in reg:
        raise ToolInputError(f"unknown rail {rail!r}; expected one of {sorted(reg)}")
    info = reg[rail]
    return info, _params()["frameworks"][info["framework"]]


def general_reporting_rules(rail: str) -> dict:
    """The rail's reporting windows as general rules (no transaction date needed), built from policy_params.json.

    Used when the customer asks "how long do I have?" without a specific transaction (Phase 9 fix: the deadline tool used
    to reject such calls, and the model then answered from a policy search that did not surface the windows)."""
    info, fw = _rail_info(rail)
    p = _params()
    frameworks = p["frameworks"]
    name = info["framework"]
    rules: list[str] = []
    refs = list(fw.get("kb_refs", []))
    eft = frameworks["us_eft"]
    eft_rules = [f"Unauthorized transfer reported within {eft['tier1']['business_days_from_discovery']} business days of discovering it: "
                 f"liability capped at ${eft['tier1']['max_liability_usd']}.",
                 f"Reported within {eft['tier2']['calendar_days_from_statement']} calendar days of the statement that first shows it: "
                 f"capped at ${eft['tier2']['max_liability_usd']}.",
                 f"After {eft['tier2']['calendar_days_from_statement']} days: you may be liable for later unauthorized transfers."]
    if name == "us_eft":
        rules = eft_rules
    elif name == "us_p2p":
        rules = (["Sent WITHOUT your permission (unauthorized): the US debit/EFT rules apply — " + " ".join(eft_rules)]
                 + [f"Sent by you, even if you were tricked (authorized push payment): generally not reimbursable; BridgeWay does a "
                    f"goodwill review and contacts the recipient bank, no guarantee. Report within {fw['report_within_hours']} hours."])
        refs += [r for r in eft["kb_refs"] if r not in refs]
    elif name == "us_credit_billing":
        rules = [f"Dispute a billing error or unauthorized charge within {fw['dispute_window_days_from_statement']} days of the statement "
                 f"date; unauthorized charges: ${fw['unauthorized_liability_usd']} liability under BridgeWay's policy.",
                 f"Resolution within {fw['resolution_billing_cycles']} billing cycles; you need not pay the disputed amount meanwhile."]
    elif name == "wire_recall":
        rules = [f"A wire recall is best effort and should be requested within {fw['recall_best_effort_hours']} hours; it needs the "
                 "beneficiary bank's cooperation — no guarantee."]
    elif name == "in_electronic":
        caps = fw["limited_caps_inr"]
        rules = [f"Unauthorized (you did not share your PIN/OTP): report within {fw['zero_liability_working_days']} working days → zero liability.",
                 f"Within 4–{fw['limited_liability_working_days']} working days → limited liability, capped by account type "
                 f"(₹{caps['basic_savings']:,} basic savings, ₹{caps['savings']:,} savings / NRI savings, ₹{caps['current']:,} current).",
                 f"After {fw['limited_liability_working_days']} working days → decided per BridgeWay policy.",
                 "Approved with your UPI PIN (authorised, even if tricked): not covered; BridgeWay raises a complaint with the "
                 "beneficiary bank and you should call 1930 / file at cybercrime.gov.in quickly — no guarantee.",
                 "PIN/OTP shared with someone: you bear the loss until you report it to the bank."]
    return {"general_rule": True, "rail": rail, "country": info["country"], "framework": name, "framework_label": fw.get("label", name),
            "rules": rules, "working_days_note": "India working days exclude Sundays and bank holidays; US business days exclude weekends "
            "and federal holidays." if info["country"] == "IN" else "US business days exclude weekends and federal holidays.",
            "policy_refs": refs, "citation_tags": [f"[source: {r}]" for r in refs], "disclaimer": p["disclaimer"]}


def compute_reporting_deadline(rail: str, txn_date: Any, report_date: Any = None, authorization: str = "unknown",
                               discovered_date: Any = None, statement_date: Any = None, amount: Optional[float] = None,
                               currency: Optional[str] = None, account_type: Optional[str] = None,
                               credential_shared: bool = False, statement_cycle_day: Optional[int] = None) -> DeadlineResult:
    info, fw = _rail_info(rail)
    country, framework = info["country"], info["framework"]
    auth = _check_auth(authorization)
    txn = to_date(txn_date, "txn_date")
    report = to_date(report_date, "report_date") if report_date else FIXED_TODAY
    if report < txn:
        raise ToolInputError("report_date cannot be before txn_date")
    discovered = to_date(discovered_date, "discovered_date") if discovered_date else txn
    disc_assumed = not discovered_date
    # Never present an assumed discovery date as something the customer said.
    disc_text = (f"Assuming you noticed it on the transaction date ({discovered.isoformat()}) — if you noticed it later, tell BridgeWay; "
                 "the clock starts from when you noticed it" if disc_assumed else f"Discovered {discovered.isoformat()}")
    disclaimer = _params()["disclaimer"]
    refs = list(fw.get("kb_refs", []))
    assumed = auth if auth != "unknown" else "unauthorized (assumed until the customer confirms)"

    def result(window, deadline, remaining, unit, tier, max_liab, urgency, expl, fw_name=framework, refs_=refs):
        return DeadlineResult(rail, country, fw_name, window, deadline.isoformat(), remaining, unit, tier, max_liab,
                              urgency, expl, assumed, refs_, disclaimer, discovered.isoformat(), disc_assumed)

    if framework == "us_p2p":
        if auth == "authorized":
            deadline = txn + timedelta(hours=fw["report_within_hours"])
            remaining = (deadline - report).days
            urgency = "CRITICAL" if remaining >= 0 else "HIGH"
            return result("No liability window (customer-authorised push payment) — report within 24 hours for the best recovery chance",
                          deadline, remaining * 24 if remaining >= 0 else remaining,
                          "hours" if remaining >= 0 else "calendar_days", fw["authorized_tier"], None, urgency,
                          "You sent this Zelle payment yourself, so it is generally not reimbursable and there is no reporting window "
                          "that changes your liability. The 24-hour mark is only a recovery-chance guide: report now anyway so BridgeWay "
                          "can contact the recipient bank; recovery is not guaranteed.")
        # unauthorized / unknown → EFT rules
        framework_used, fw = "us_eft", _params()["frameworks"]["us_eft"]
        refs = refs + list(fw.get("kb_refs", []))
    else:
        framework_used = framework

    if framework_used == "us_eft":
        cycle = statement_cycle_day or 1
        stmt = to_date(statement_date, "statement_date") if statement_date else statement_date_for(txn, cycle)
        t1 = add_business_days(discovered, fw["tier1"]["business_days_from_discovery"], "US")
        t2 = stmt + timedelta(days=fw["tier2"]["calendar_days_from_statement"])
        if auth == "authorized":
            remaining = (t2 - report).days
            return result("Merchant dispute window (60 days from statement)", t2, remaining, "calendar_days",
                          fw["authorized"]["tier"], None, urgency_for(remaining),
                          f"You made this payment, so it is a merchant dispute (card-network rules), not an unauthorized transfer. "
                          f"Statement date {stmt.isoformat()}; dispute by {t2.isoformat()}.", framework_used, refs)
        if report <= t1:
            remaining = business_days_between(report, t1, "US")
            return result("Tier 1: report within 2 business days of discovery", t1, remaining, "business_days",
                          fw["tier1"]["tier"], "$50 (or the transaction amount if less)", urgency_for(remaining),
                          f"{disc_text}; reporting by {t1.isoformat()} keeps liability at the $50 tier. "
                          f"After that the cap rises to $500 until {t2.isoformat()} (60 days after the {stmt.isoformat()} statement).",
                          framework_used, refs)
        if report <= t2:
            remaining = (t2 - report).days
            return result("Tier 2: within 60 days of the statement", t2, remaining, "calendar_days",
                          fw["tier2"]["tier"], "$500", urgency_for(remaining),
                          f"The 2-business-day window ended {t1.isoformat()}. Reporting by {t2.isoformat()} "
                          f"(60 days after the {stmt.isoformat()} statement) caps liability at $500.", framework_used, refs)
        remaining = -(report - t2).days
        return result("Tier 3: 60-day statement window has passed", t2, remaining, "calendar_days",
                      fw["tier3"]["tier"], "unlimited for transfers after the window", "EXPIRED",
                      f"The 60-day window after the {stmt.isoformat()} statement ended {t2.isoformat()}. "
                      "Report anyway; BridgeWay reviews late reports case by case.", framework_used, refs)

    if framework_used == "us_credit_billing":
        cycle = statement_cycle_day or 5
        stmt = to_date(statement_date, "statement_date") if statement_date else statement_date_for(txn, cycle)
        deadline = stmt + timedelta(days=fw["dispute_window_days_from_statement"])
        remaining = (deadline - report).days
        tier = fw["billing_error_tier"] if auth == "authorized" else fw["unauthorized_tier"]
        liab = None if auth == "authorized" else "$0 (zero-liability policy)"
        return result("Billing dispute: within 60 days of the statement", deadline, remaining, "calendar_days", tier, liab,
                      urgency_for(remaining),
                      f"Statement {stmt.isoformat()}; dispute by {deadline.isoformat()} (60 days). "
                      + ("Unauthorized charges: $0 liability." if auth != "authorized" else "Billing errors such as duplicates can be disputed."),
                      framework_used, refs)

    if framework_used == "wire_recall":
        deadline = txn + timedelta(hours=fw["recall_best_effort_hours"])
        remaining = (deadline - report).days
        urgency = "CRITICAL" if remaining >= 0 else "HIGH"
        return result("Best-effort recall: request within 24 hours", deadline, remaining * 24 if remaining >= 0 else remaining,
                      "hours" if remaining >= 0 else "calendar_days", fw["tier"], None, urgency,
                      "Wires are final once credited. A recall request is best effort and works best within 24 hours; "
                      "there is no guarantee of recovery.", framework_used, refs)

    if framework_used == "in_electronic":
        if credential_shared:
            return result("Report immediately — credentials were shared", report, 0, "working_days",
                          fw["customer_negligence_tier"], "full loss until reported", "CRITICAL",
                          "Because a PIN/OTP was shared, the customer bears the loss until the bank is told. Report now "
                          "to BridgeWay and the 1930 helpline.", framework_used, refs)
        if auth == "authorized":
            deadline = txn + timedelta(days=1)
            remaining = (deadline - report).days
            return result("No liability window (customer-authorised payment) — report to the bank and 1930 within 24 hours for the best recovery chance",
                          deadline, remaining, "calendar_days", fw["authorized_tier"], "transaction amount (not covered)",
                          "CRITICAL" if remaining >= 0 else "HIGH",
                          "A payment approved with the UPI PIN (or sent by you) is treated as authorised, so there is no reporting window "
                          "that changes liability. The 24-hour mark is only a recovery-chance guide: report now anyway — BridgeWay can raise "
                          "a complaint with the beneficiary bank and the 1930 helpline can try to freeze funds; recovery is not guaranteed.",
                          framework_used, refs)
        zero_d = add_business_days(discovered, fw["zero_liability_working_days"], "IN")
        lim_d = add_business_days(discovered, fw["limited_liability_working_days"], "IN")
        used = business_days_between(discovered, report, "IN")
        if used <= fw["zero_liability_working_days"]:
            remaining = business_days_between(report, zero_d, "IN")
            return result("Zero liability: report within 3 working days", zero_d, remaining, "working_days",
                          fw["zero_tier"], "₹0", urgency_for(remaining),
                          f"{'Alert date assumed to be the transaction date' if disc_assumed else 'Alert date'} {discovered.isoformat()}; "
                          f"{used} working day(s) used. Reporting by {zero_d.isoformat()} "
                          "keeps liability at zero (Sundays and bank holidays excluded).", framework_used, refs)
        if used <= fw["limited_liability_working_days"]:
            cap = fw["limited_caps_inr"].get(account_type or "savings", fw["limited_caps_inr"]["savings"])
            cap_val = min(cap, amount) if amount else cap
            remaining = business_days_between(report, lim_d, "IN")
            return result("Limited liability: reported in 4–7 working days", lim_d, remaining, "working_days",
                          fw["limited_tier"], _money(cap_val, "INR"), urgency_for(remaining),
                          f"{used} working days used since {discovered.isoformat()}"
                          f"{' (assumed: the transaction date)' if disc_assumed else ''}; liability is limited to "
                          f"{_money(cap_val, 'INR')} (lower of transaction value and the {account_type or 'savings'} cap).",
                          framework_used, refs)
        remaining = -business_days_between(lim_d, report, "IN")
        return result("Reported after 7 working days", lim_d, remaining, "working_days", fw["after_tier"],
                      "per BridgeWay board-approved policy", "EXPIRED",
                      f"{used} working days used{' (counted from the transaction date, assumed as the alert date)' if disc_assumed else ''}; "
                      "liability is decided case by case. Report anyway.", framework_used, refs)

    raise ToolInputError(f"no deadline rule for framework {framework_used!r}")  # pragma: no cover


def clarifying_question(rail: str, language: str = "en") -> Optional[str]:
    q = _params()["clarifying_questions"].get(rail)
    if not q:
        return None
    return q.get("hinglish" if language in ("hinglish", "hi") else "en", q["en"])


def check_dispute_eligibility(rail: str, status: str, authorization: str, txn_date: Any, report_date: Any = None,
                              amount: Optional[float] = None, currency: Optional[str] = None,
                              credential_shared: bool = False, wrong_beneficiary: bool = False,
                              account_type: Optional[str] = None, statement_cycle_day: Optional[int] = None,
                              direction: str = "debit", language: str = "en") -> EligibilityResult:
    info, fw = _rail_info(rail)
    country, framework = info["country"], info["framework"]
    auth = _check_auth(authorization)
    txn = to_date(txn_date, "txn_date")
    report = to_date(report_date, "report_date") if report_date else FIXED_TODAY
    p = _params()
    disclaimer = p["disclaimer"]
    refs = list(fw.get("kb_refs", []))

    def res(elig, path, reasons, next_steps, required=None, deadline=None, cq=None, comp=None, refs_=None):
        return EligibilityResult(elig, path, reasons, required or [], next_steps, refs_ or refs, disclaimer, rail, country,
                                 cq, deadline, comp)

    if direction == "credit":
        return res("not_covered", "INCOMING_CREDIT", ["This is money received, not a debit."], ["No dispute needed."])
    if status == "reversed":
        return res("already_reversed", "ALREADY_REVERSED", ["The transaction has already been reversed."],
                   ["Check the reversal credit on your statement; nothing further is needed."])
    if status == "disputed":
        return res("already_disputed", "DISPUTE_IN_PROGRESS", ["A dispute is already open for this transaction."],
                   ["Wait for the investigation outcome; BridgeWay will contact you."])
    if status == "failed_debited_pending_reversal":
        tat_cfg = p["frameworks"]["failed_txn_tat"].get(rail)
        if tat_cfg:
            tat_deadline = txn + timedelta(days=tat_cfg["tat_days"])
            late = max(0, (report - tat_deadline).days)
            comp = late * tat_cfg["compensation_inr_per_day"]
            reasons = [f"Failed transaction: auto-reversal due by {tat_deadline.isoformat()} (T+{tat_cfg['tat_days']})."]
            if late:
                reasons.append(f"Reversal is {late} day(s) past the TAT, so compensation of ₹{comp} "
                               f"(₹{tat_cfg['compensation_inr_per_day']}/day) applies.")
            return res("auto_reversal", "FAILED_TXN_AUTO_REVERSAL", reasons,
                       ["No dispute is needed for the reversal itself.",
                        "If not reversed, raise a complaint in the app with the transaction reference.",
                        "Do not pay the bill again until the reversal is confirmed."],
                       comp=comp, refs_=list(p["frameworks"]["failed_txn_tat"]["kb_refs"]))
        return res("conditional", "FAILED_TXN_REVIEW", ["Failed transaction on a rail without an auto-reversal TAT rule."],
                   ["Contact BridgeWay with the transaction reference."])
    if wrong_beneficiary:
        return res("conditional", p["frameworks"]["wrong_beneficiary"]["outcome"],
                   ["Money sent to a wrong account was authorised by you; BridgeWay can only request a return.",
                    "The beneficiary bank needs the recipient's consent; there is no guarantee."],
                   ["Report to BridgeWay now with the account details you entered.", "Expect a response in 7–15 working days."],
                   refs_=list(p["frameworks"]["wrong_beneficiary"]["kb_refs"]))
    if status == "pending":
        if rail == "wire":
            dl = compute_reporting_deadline(rail, txn, report, auth).to_dict()
            return res("conditional", "PENDING_WIRE_MAY_BE_STOPPABLE",
                       ["The wire is still pending, so it may be possible to stop it before release.", "No guarantee."],
                       ["Call BridgeWay immediately using the number in the official app or on your card."], deadline=dl)
        return res("not_covered", "PENDING_NOT_DEBITED",
                   ["The transaction is pending (for UPI collect requests: not yet approved). Nothing has been debited."],
                   ["Do not approve unexpected collect requests — decline it.", "Report the request as suspected fraud."])

    if auth == "unknown":
        dl = compute_reporting_deadline(rail, txn, report, "unknown", amount=amount, currency=currency,
                                        account_type=account_type, credential_shared=credential_shared,
                                        statement_cycle_day=statement_cycle_day).to_dict()
        return res("needs_info", "AUTHORIZATION_UNKNOWN",
                   ["Coverage depends on whether you (or someone you allowed) authorised this payment."],
                   ["Answer the clarifying question so FinGuard can apply the right rule."],
                   required=["authorization_status"], deadline=dl, cq=clarifying_question(rail, language))

    dl_obj = compute_reporting_deadline(rail, txn, report, auth, amount=amount, currency=currency,
                                        account_type=account_type, credential_shared=credential_shared,
                                        statement_cycle_day=statement_cycle_day)
    dl, tier = dl_obj.to_dict(), dl_obj.liability_tier
    refs = dl_obj.policy_refs

    if framework in ("us_eft", "us_p2p"):
        if tier == "NOT_COVERED_AUTHORIZED_PUSH":
            return res("not_covered", tier,
                       ["You sent this payment yourself, so it is generally not reimbursable even if you were tricked.",
                        "BridgeWay can contact the recipient bank and do a goodwill review; no guarantee."],
                       ["Report to BridgeWay now.", "Report the scam at reportfraud.ftc.gov."], deadline=dl)
        if tier == "AUTHORIZED_MERCHANT_DISPUTE":
            return res("conditional", tier, ["Authorised purchase: handled as a merchant/card-network dispute."],
                       ["Contact the merchant first, then open a dispute with BridgeWay before the deadline."], deadline=dl)
        if tier == "TIER3_UNLIMITED_AFTER_60D":
            return res("not_covered", tier, ["Reported after the 60-day statement window; reviewed case by case."],
                       ["Report anyway so BridgeWay can review and protect future transactions."], deadline=dl)
        return res("eligible", tier, [f"Unauthorized EFT reported in {dl['window_label']}; max liability {dl['max_customer_liability']}."],
                   ["Lock the card / secure online banking.", "Report the unauthorized transaction to BridgeWay before the deadline.",
                    "BridgeWay investigates (typically 10 business days, provisional credit possible); outcome not guaranteed."],
                   deadline=dl)
    if framework == "us_credit_billing":
        if dl["urgency"] == "EXPIRED":
            return res("not_covered", "OUTSIDE_60_DAY_WINDOW", ["The 60-day billing dispute window has passed."],
                       ["Contact BridgeWay; late disputes are reviewed case by case."], deadline=dl)
        return res("eligible", tier, ["Within the 60-day billing dispute window."],
                   ["Open a billing dispute with BridgeWay before the deadline.", "You do not have to pay the disputed amount while it is reviewed."],
                   deadline=dl)
    if framework == "wire_recall":
        return res("conditional", tier, ["Wire recall is best effort and needs the beneficiary bank's cooperation; no guarantee."],
                   ["Call BridgeWay immediately to request a recall.", "Report wire fraud at ic3.gov."], deadline=dl)
    if framework == "in_electronic":
        if tier == "CUSTOMER_BEARS_LOSS_UNTIL_REPORTED":
            return res("conditional", tier, ["Credentials were shared, so the customer bears the loss until the bank is informed."],
                       ["Report to BridgeWay and call 1930 immediately.", "Block UPI and change the UPI PIN."], deadline=dl)
        if tier == "AUTHORIZED_BY_CUSTOMER_NOT_COVERED":
            return res("not_covered", tier,
                       ["The payment was approved with the UPI PIN, so it is treated as customer-authorised.",
                        "BridgeWay raises a complaint with the beneficiary bank; recovery is not guaranteed."],
                       ["Call the 1930 helpline and file at cybercrime.gov.in as fast as possible.", "Report to BridgeWay with the transaction reference."],
                       deadline=dl)
        if tier == "PER_BANK_POLICY":
            return res("conditional", tier, ["Reported after 7 working days; liability decided per BridgeWay policy."],
                       ["Report anyway with all details."], deadline=dl)
        return res("eligible", tier, [f"Unauthorised electronic transaction: {dl['window_label']} (max liability {dl['max_customer_liability']})."],
                   ["Report to BridgeWay before the deadline.", "Block UPI if you suspect compromise.",
                    "Eligible amounts are shadow-credited within 10 working days; outcome subject to investigation."], deadline=dl)
    raise ToolInputError(f"no eligibility rule for framework {framework!r}")  # pragma: no cover
