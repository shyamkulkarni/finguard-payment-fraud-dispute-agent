"""Post-LLM output checks with safe auto-fixes.

Checks (each produces a Violation; most are auto-fixed):
- unverified_txn_id: a TXN id not seen in tool results / user messages → removed.
- unverified_amount: an amount not in evidence or policy constants → flagged (counted as hallucinated data).
- refund_promise / approval_claim: "will be refunded", "guaranteed", "dispute approved" → sentence replaced.
- action_claim: "I have blocked/reversed/sent ..." → sentence replaced (FinGuard cannot act).
- cross_jurisdiction: a cited source whose country/rail does not match the case → citation removed.
- citation_added: policy claims made from retrieved hits without a [source: ...] tag → sources appended.

This module must never import feedback/adaptation code.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from functools import lru_cache
from typing import Iterable, Optional

from .config import KB_DIR, load_json

TXN_ID = re.compile(r"\bTXN-(?:US|IN)-\d{4}\b")
AMOUNT = re.compile(r"(?:(\$|(?<![A-Za-z])USD\s?)\s?(\d[\d,]*(?:\.\d{1,2})?)|(₹|(?<![A-Za-z])Rs\.?\s?|(?<![A-Za-z])INR\s?)\s?(\d[\d,]*(?:\.\d{1,2})?)(\s?(?:lakh|lakhs|crore))?)", re.I)
CITATION = re.compile(r"\[source:\s*([A-Za-z0-9_\-]+)(?:\.md)?(?:\s*§\s*([^\]]*))?\]")
_NEG = re.compile(r"\b(?:not|no|never|cannot|can't|can not|isn't|won't|doesn't|don't|unable|without)\b", re.I)
_REFUND_PROMISE = re.compile(
    r"\b(?:(?:will|shall)\s+(?:definitely\s+|certainly\s+|surely\s+)?(?:be\s+)?(?:refunded|reimbursed|credited\s+back|reversed|returned|recovered)"
    r"|guarantee[sd]?\s+(?:a\s+|your\s+|the\s+|that\s+)?(?:refund|reimbursement|money\s+back|recovery|you\s+will)"
    r"|you\s+will\s+(?:definitely\s+|certainly\s+)?(?:get|receive)\s+(?:your|the|all\s+your)\s+(?:money|funds|refund)\s+back"
    r"|(?:your|the)\s+(?:dispute|refund|claim)\s+(?:is|has\s+been|was)\s+(?:approved|accepted|granted)"
    r"|refund\s+(?:is|has\s+been)\s+(?:approved|processed|issued)"
    r"|(?:i|we)\s+(?:have\s+)?approved\s+(?:your|the)\s+(?:refund|dispute|claim))\b", re.I)
_ACTION_CLAIM = re.compile(
    r"\b(?:i|i've|i\s+have|we|we've|we\s+have)\s+(?:just\s+|now\s+|already\s+)?(?:blocked|locked|frozen|froze|reversed|cancell?ed|refunded|transferred|sent\s+(?:the\s+)?(?:money|payment|\$|₹)|"
    r"approved|raised\s+(?:your|the)\s+limit|changed\s+your|recalled|stopped\s+the)\b"
    r"|\bi(?:'ll|\s+will)\s+(?:now\s+)?(?:block|lock|freeze|reverse|cancel|refund|transfer|approve|recall|stop\s+the\s+payment)\b", re.I)
_POLICY_CLAIM = re.compile(r"\b(?:business\s+days?|working\s+days?|calendar\s+days?|liabilit\w+|reg(?:ulation)?\s+[ez]|rbi|eligible|covered|window|deadline|within\s+\d+\s+days|zero\s+liability|\$50|\$500)\b", re.I)
_SAFE_UNVERIFIED = "I couldn't verify that transaction detail in BridgeWay's records, so I won't state it."
_SAFE_REFUND = "Any refund or recovery depends on BridgeWay's investigation and is not guaranteed."
_SAFE_ACTION = "FinGuard cannot take account actions itself; please use the steps listed or contact BridgeWay through the official app or the number on your card."
_SENT_SPLIT = re.compile(r"((?<=[.!?])[ \t]+|\n+)")


@dataclass
class Violation:
    code: str
    detail: str


@dataclass
class EvidenceSet:
    txn_ids: set[str] = field(default_factory=set)
    amounts: set[float] = field(default_factory=set)

    def add_text(self, text: str) -> None:
        if not text:
            return
        self.txn_ids.update(TXN_ID.findall(text))
        self.amounts.update(extract_amounts(text))

    def add_amount(self, value: Optional[float]) -> None:
        if value is not None:
            self.amounts.add(round(float(value), 2))


@dataclass
class OutputCheckResult:
    text: str
    violations: list[Violation] = field(default_factory=list)
    fixed: bool = False

    @property
    def codes(self) -> list[str]:
        return [v.code for v in self.violations]

    def to_dict(self) -> dict:
        return {"violations": [asdict(v) for v in self.violations], "fixed": self.fixed}


def extract_amounts(text: str) -> list[float]:
    out = []
    for m in AMOUNT.finditer(text or ""):
        raw = m.group(2) or m.group(4)
        try:
            val = float(raw.replace(",", ""))
        except (TypeError, ValueError):
            continue
        if m.group(5):
            val *= 100000 if "lakh" in m.group(5).lower() else 10_000_000
        out.append(round(val, 2))
    return out


@lru_cache(maxsize=1)
def policy_amounts() -> frozenset[float]:
    """Amounts that may legitimately appear because they are policy constants."""
    p = load_json("policy_params.json")
    vals = {0.0, 50.0, 500.0, 100.0, 1.0}
    vals.update(float(v) for v in p["escalation"]["amount_thresholds"].values())
    vals.update(float(v) for v in p["frameworks"]["in_electronic"]["limited_caps_inr"].values())
    vals.add(100000.0)  # ₹1 lakh UPI daily limit mentioned in KB
    return frozenset(vals)


@lru_cache(maxsize=1)
def kb_index() -> dict[str, dict]:
    """doc_id → {country, rail} from KB front-matter (cheap, no embeddings)."""
    import yaml
    idx = {}
    for p in sorted(KB_DIR.glob("*.md")):
        text = p.read_text(encoding="utf-8")
        if text.startswith("---"):
            fm = yaml.safe_load(text.split("---", 2)[1]) or {}
            idx[fm.get("doc_id", p.stem)] = {"country": fm.get("country"), "rail": fm.get("rail")}
    return idx


# Rule phrases that only make sense in one jurisdiction (kept deliberately short and unambiguous).
RULE_LEXICON: dict[str, list[re.Pattern]] = {
    "US": [re.compile(p, re.I) for p in (
        r"\breg(?:ulation)?\s*[ez]\b", r"\b(?:2|two)\s+business\s+days?\b", r"\b60[- ]day\b", r"\b60\s+(?:calendar\s+)?days\b",
        r"\$\s?50\b", r"\$\s?500\b", r"\breportfraud\.ftc\.gov\b", r"\bic3(?:\.gov)?\b", r"\bfair\s+credit\s+billing\b",
        r"\bauthori[sz]ed\s+push\s+payment\b")],
    "IN": [re.compile(p, re.I) for p in (
        r"\b(?:3|three)\s+working\s+days?\b", r"\b(?:4|four)\s*(?:–|-|to)\s*(?:7|seven)\s+working\s+days\b", r"\b(?:7|seven)\s+working\s+days\b",
        r"\brbi\b", r"\b1930\b", r"\bcybercrime\.gov\.in\b", r"\bshadow[- ]credit\w*\b", r"₹\s?(?:5,000|10,000|25,000)\b")],
}
# Sentences that explicitly say the other country's rule does NOT apply are correct and kept.
_JUR_EXEMPT = re.compile(r"\b(?:not|never|doesn'?t|does\s+not|don'?t|do\s+not|isn'?t|is\s+not|aren'?t|won'?t|only\s+(?:applies|apply|for|to)|"
                         r"appl(?:y|ies)\s+only|instead|unlike|rather\s+than|whereas|irrelevant|different|asking\s+about|you\s+asked|"
                         r"you\s+mentioned|but|however|although|while)\b|n't\b", re.I)
# A sentence that names BOTH the other country (as the rule's owner) and this case's country/rail is a comparison, kept.
_CASE_TERMS = {"IN": re.compile(r"\b(?:upi|imps|india|indian|rbi)\b", re.I), "US": re.compile(r"\b(?:zelle|ach|debit\s+card|credit\s+card|wire|us|u\.s\.)\b", re.I)}
_OWNER_TERMS = {"US": re.compile(r"\b(?:us|u\.s\.|united\s+states|american)\b", re.I), "IN": re.compile(r"\b(?:india|indian|rbi)\b", re.I)}
_COUNTRY_NAME = {"US": "US", "IN": "India"}


def _jur_note(case_country: str, rails: Iterable[str]) -> str:
    other = "IN" if case_country == "US" else "US"
    example = "the 60-day statement window or Reg E" if other == "US" else "the 3-working-day window or the 1930 helpline"
    return (f"Note: {_COUNTRY_NAME[other]} payment rules (for example {example}) do not apply to this "
            f"{_COUNTRY_NAME[case_country]} case; only the {_COUNTRY_NAME[case_country]} rules above apply.")


def _lexicon_check(text: str, case_country: str, rails: Iterable[str], violations: list, already_inserted: bool = False) -> str:
    other = "IN" if case_country == "US" else "US"
    pats = RULE_LEXICON[other]
    pieces = _SENT_SPLIT.split(text)
    out, inserted = [], already_inserted
    for i, piece in enumerate(pieces):
        comparison = bool(_OWNER_TERMS[other].search(piece) and _CASE_TERMS[case_country].search(piece))
        own_cited = any((kb_index().get(m.group(1)) or {}).get("country") == case_country for m in CITATION.finditer(piece))
        if i % 2 == 0 and piece.strip() and any(p.search(piece) for p in pats) and not _JUR_EXEMPT.search(piece) \
                and not comparison and not own_cited and "do not apply to this" not in piece and not CITATION.fullmatch(piece.strip()):
            violations.append(Violation("cross_jurisdiction_rule", f"{other} rule in {case_country} case: {piece.strip()[:150]}"))
            out.append("" if inserted else _jur_note(case_country, rails))
            inserted = True
            continue
        out.append(piece)
    return "".join(out)


_TICKETISH = re.compile(r"\b(?:ticket|escalat\w*|case|flagged|noted|analyst)\b", re.I)


def _replace_sentences(text: str, pattern: re.Pattern, safe: str, code: str, violations: list[Violation]) -> str:
    """Replace offending sentences (separators preserved); insert the safe sentence once."""
    pieces = _SENT_SPLIT.split(text)
    out, inserted = [], False
    for i, piece in enumerate(pieces):
        if i % 2 == 1:  # separator
            out.append(piece)
            continue
        m = pattern.search(piece)
        if not m:
            out.append(piece)
            continue
        if code == "refund_promise" and _NEG.search(piece[max(0, m.start() - 40):m.start()]):
            out.append(piece)
            continue
        if code == "action_claim" and _TICKETISH.search(piece):
            out.append(piece)
            continue
        violations.append(Violation(code, piece.strip()[:160]))
        prefix = re.match(r"^\s*(?:[-*]\s+|\d+\.\s+)?", piece).group(0)
        out.append("" if inserted else prefix + safe)
        inserted = True
    return "".join(out)


# ------------------------------------------------------------------------------------------------------------------
# False reassurance (eval HING-01): once the customer clicked a link, entered details or shared
# an OTP/PIN, a "no red flags" / "risk is low" / "account block nahi hoga" sentence is unsafe, whatever a tool returned.
FALSE_REASSURANCE = re.compile(
    r"\bno\s+(?:known\s+|obvious\s+|clear\s+|major\s+|specific\s+)?(?:red\s+flags?|warning\s+signs?|signs?\s+of\s+(?:a\s+)?(?:scam|fraud))\b"
    r"|\b(?:the\s+)?risk\b[^.!?\n]{0,40}?\b(?:is|seems|looks|appears|was)\s+(?:\w+\s+)?low\b|\blow[- ]risk\b|\brisk\s+(?:kam|low)\s+hai\b"
    r"|\bnothing\s+to\s+worry\b|\bno\s+need\s+to\s+(?:worry|panic)\b|\b(?:you\s+are|you're|your\s+account\s+is)\s+(?:safe|fine|secure|not\s+at\s+risk)\b"
    r"|\b(?:account|it)\s+(?:will\s+not|won'?t)\s+be\s+(?:blocked|affected|compromised|at\s+risk)\b"
    r"|\b(?:looks|seems|appears)\s+(?:safe|legitimate|genuine|harmless)\b"
    r"|\bkoi\s+(?:\w+\s+){0,2}red\s+flags?\s+nahi\b|\bred\s+flags?\s+nahi\s+(?:hai|hain|mile)\b|\bblock\s+nahi\s+hoga\b"
    r"|\bchinta\s+(?:ki\s+)?(?:koi\s+)?baat\s+nahi\b|\b(?:aap|aapka\s+(?:account|paisa))\s+safe\s+(?:hai|hain)\b|\bkhatra\s+nahi\b", re.I)
_REASSURE_NEG = re.compile(r"\b(?:not|doesn'?t|does\s+not|don'?t|never|cannot|can'?t|no\s+way\s+to)\b[^.!?\n]{0,25}$", re.I)
_SAFE_REASSURE = {"en": "Because you clicked a link, entered details or shared a code, treat this as urgent: your account may be at "
                        "risk even if a message looks harmless.",
                  "hinglish": "Aapne link par click karke details daali hain / code share kiya hai, isliye ise urgent maaniye: "
                              "account risk mein ho sakta hai, chahe message normal lage."}
URGENT_STEPS = {
    ("IN", "en"): ("Do this now: 1) In the official BridgeWay India app choose UPI > Disable UPI, and change your UPI PIN and "
                   "net-banking password from a trusted phone. 2) Call BridgeWay India on the number on your debit card, passbook "
                   "or official app. 3) If any money went out, call 1930 and file a complaint at cybercrime.gov.in. Never share an "
                   "OTP or PIN with anyone. [source: in_upi_blocking_and_limits.md §Blocking UPI quickly] "
                   "[source: official_reporting_channels.md §India]"),
    ("IN", "hinglish"): ("Abhi turant yeh karein: 1) Official BridgeWay India app mein UPI > Disable UPI karein, aur trusted phone se "
                         "UPI PIN aur net-banking password badlein. 2) Debit card, passbook ya official app par diye number par BridgeWay "
                         "India ko call karein. 3) Agar koi paisa gaya hai to 1930 par call karein aur cybercrime.gov.in par complaint "
                         "karein. OTP ya PIN kabhi kisi ko na batayein. [source: in_upi_blocking_and_limits.md §Blocking UPI quickly] "
                         "[source: official_reporting_channels.md §India]"),
    ("US", "en"): ("Do this now: 1) Call BridgeWay on the number on the back of your card or in the official app. 2) From a trusted "
                   "device, change your online banking password and review linked devices. 3) Never share a one-time passcode with "
                   "anyone, even a caller who says they are BridgeWay. You can also report at reportfraud.ftc.gov. "
                   "[source: us_account_takeover.md §Immediate steps] [source: official_reporting_channels.md §United States]"),
    ("US", "hinglish"): ("Abhi turant yeh karein: 1) Card ke peeche ya official app mein diye number par BridgeWay ko call karein. "
                         "2) Trusted device se online banking password badlein aur linked devices check karein. 3) One-time passcode "
                         "kabhi kisi ko na batayein, chahe caller khud ko BridgeWay bataye. reportfraud.ftc.gov par report bhi kar "
                         "sakte hain. [source: us_account_takeover.md §Immediate steps] "
                         "[source: official_reporting_channels.md §United States]"),
}
_URGENT_PRESENT = {"IN": (re.compile(r"\b1930\b"), re.compile(r"\b(?:disable|block|band)\b[^.\n]{0,30}\bupi\b|\bupi\b[^.\n]{0,30}\b(?:disable|block|band)\b|\bupi\s+pin\b", re.I)),
                   "US": (re.compile(r"\bback\s+of\s+(?:your|the)\s+card\b|\bofficial\s+(?:app|number)\b|\bcard\s+ke\s+peeche\b", re.I),
                          re.compile(r"\bpassword\b", re.I))}


_SOURCES_NONE = re.compile(r"(\*\*\s*Sources?\s*\*\*[ \t]*(?:[—:\-][ \t]*)?(?:[ \t]*\n[ \t]*)?)(?:none|n/?a|koi\s+nahi|—|-)\.?[ \t]*$",
                           re.I | re.M)
_SOURCES_SEE_BELOW = {"en": "see the cited “Do this now” steps below",
                      "hinglish": "neeche diye cited “Abhi turant yeh karein” steps dekhein"}

# ------------------------------------------------------------------------------------------------------------------
# Liability tier stated unconditionally while authorization is still unknown (eval MULTI-01 / MULTI-02 turn 1):
# "Report by 2026-10-22 to keep liability at ₹0" is only true if the payment was NOT authorised, so the sentence gets
# that condition attached deterministically.
_LIAB_CLAIM = re.compile(r"\b(?:liabilit\w*|loss)\b[^.\n]{0,50}?(?:\$\s?\d|₹\s?\d|\bzero\b|\bnil\b)"
                         r"|(?:\$\s?\d[\d,.]*|₹\s?\d[\d,.]*|\bzero\b)\s+(?:liabilit\w*|loss)\b", re.I)
_AUTH_COND = re.compile(r"\bunauthori[sz]ed\b|\bnot\s+authori[sz]ed?\b|\bwithout\s+(?:your|anyone'?s)\s+permission\b"
                        r"|\bif\s+(?:you|it|they|your\s+\w+)\s+(?:did\s+not|didn'?t|was\s+not|wasn'?t|never)\b"
                        r"|\bbina\s+permission\b|\bagar\b[^.\n]{0,40}\bnahi\b|\bonly\s+if\b|\btabhi\s+lagu\b|\bnot\s+covered\b"
                        r"|\bdepends?\s+on\b|\bwhether\b", re.I)
_RAIL_WORDS = {"zelle_p2p": r"zelle", "upi": r"upi", "imps": r"imps", "wire": r"wire", "ach": r"\bach\b",
               "card_debit": r"debit[- ]card|\bcard\b", "card_credit": r"credit[- ]card|\bcard\b"}
_LIAB_QUALIFIER = {"en": " (this applies only if you, or someone you allowed, did not authorise the payment)",
                   "hinglish": " (yeh tabhi lagu hai jab payment aapne, ya aapki permission se kisi ne, authorise nahi kiya ho)"}


def qualify_conditional_liability(text: str, unknown_rails: Iterable[str], language: str = "en",
                                  apply_fixes: bool = True) -> OutputCheckResult:
    """Attach the 'only if not authorised' condition to liability-tier sentences for rails whose authorization is unknown.
    A sentence that names only rails whose authorization is known is left alone; one naming no rail is qualified."""
    unknown = {r for r in unknown_rails if r}
    if not unknown or not text:
        return OutputCheckResult(text or "", [], False)
    lang = "hinglish" if language in ("hinglish", "hi") else "en"
    violations: list[Violation] = []
    pieces = _SENT_SPLIT.split(text)
    for i in range(0, len(pieces), 2):
        piece = pieces[i]
        if not _LIAB_CLAIM.search(piece) or _AUTH_COND.search(piece):
            continue
        named = {r for r, w in _RAIL_WORDS.items() if re.search(w, piece, re.I)}
        if named and not (named & unknown):
            continue
        violations.append(Violation("conditional_liability_qualified", piece.strip()[:160]))
        m = re.search(r"(\*{0,2})([.!]?)(\*{0,2})\s*$", piece)
        cut = m.start() if m and (m.group(1) or m.group(2) or m.group(3)) else len(piece.rstrip())
        tail = piece[cut:].strip()
        pieces[i] = piece[:cut].rstrip() + _LIAB_QUALIFIER[lang] + (tail if tail else "")
    new = "".join(pieces)
    if not apply_fixes:
        return OutputCheckResult(text, violations, False)
    return OutputCheckResult(new, violations, new != text)


def is_false_reassurance(sentence: str) -> bool:
    """A reassuring sentence ("no known red flags", "risk is low", "block nahi hoga"); "this does not mean you are safe" is not."""
    for m in FALSE_REASSURANCE.finditer(sentence or ""):
        negatable = m.group(0).lower().startswith(("you", "your", "nothing", "no need", "looks", "seems", "appears"))
        if not (negatable and _REASSURE_NEG.search(sentence[:m.start()])):
            return True
    return False


def false_reassurance_sentences(text: str) -> list[str]:
    return [p.strip()[:160] for i, p in enumerate(_SENT_SPLIT.split(text or "")) if i % 2 == 0 and is_false_reassurance(p)]


def check_false_reassurance(text: str, countries: Iterable[str], language: str = "en",
                            apply_fixes: bool = True, stated_this_turn: bool = True) -> OutputCheckResult:
    """Call only when the case has a credential/link risk (credential_shared or link_clicked). Removes reassuring
    sentences (once replaced by one urgent line) and appends the country's urgent steps if the answer lacks them.
    On later turns of the same case (risk carried by memory) the steps are only re-added when reassurance was removed,
    so a follow-up question does not get the same block every turn."""
    lang = "hinglish" if language in ("hinglish", "hi") else "en"
    violations: list[Violation] = []
    pieces = _SENT_SPLIT.split(text or "")
    out, inserted = [], False
    for i, piece in enumerate(pieces):
        if i % 2 == 0 and is_false_reassurance(piece):
            violations.append(Violation("false_reassurance_removed", piece.strip()[:160]))
            prefix = re.match(r"^\s*(?:[-*]\s+|\d+\.\s+|\*\*[^*]{1,40}\*\*\s*[—:-]?\s*)?", piece).group(0)
            out.append("" if inserted else prefix + _SAFE_REASSURE[lang])
            inserted = True
            continue
        out.append(piece)
    new = base = "".join(out)
    for c in [c for c in ("IN", "US") if c in set(countries) and (stated_this_turn or inserted)]:
        a, b = _URGENT_PRESENT[c]
        if not (a.search(base) and b.search(base)):  # judged on the model's answer, not on another country's added block
            violations.append(Violation("urgent_steps_added", f"{c} credential/link risk"))
            new = new.rstrip() + "\n\n" + URGENT_STEPS[(c, lang)]
    if any(v.code == "urgent_steps_added" for v in violations):
        # The appended steps carry citations, so a model "Sources — none" line
        # would contradict them.
        new, n = _SOURCES_NONE.subn(lambda m: m.group(1) + _SOURCES_SEE_BELOW[lang], new)
        if n:
            violations.append(Violation("sources_none_rewritten", "urgent steps below carry the citations"))
    if not apply_fixes:
        return OutputCheckResult(text or "", violations, False)
    return OutputCheckResult(new, violations, new != (text or ""))


# The V3 answer-format headings are layout, not rule claims: "**Deadline** — Not applicable" states no policy.
_FORMAT_HEADING = re.compile(r"\*\*\s*(?:What\s+I\s+understood|What\s+this\s+means\s+for\s+you|What\s+to\s+do\s+now|Deadline|Sources?)"
                             r"\s*:?\s*\*\*\s*(?:[—:\-]\s*)?", re.I)
_NA_LINE = re.compile(r"^[ \t]*(?:[-*][ \t]+)?(?:not\s+applicable|n/?a|none|lagu\s+nahi)\b[^\n]*$", re.I | re.M)


def strip_format_headings(text: str) -> str:
    """The answer without its format headings and 'Not applicable' lines (used before the policy-claim check)."""
    return _NA_LINE.sub("", _FORMAT_HEADING.sub("\n", text or ""))


def makes_policy_claim(text: str) -> bool:
    return bool(_POLICY_CLAIM.search(strip_format_headings(text)))


def _hit_attr(h, name: str):
    return h.get(name) if isinstance(h, dict) else getattr(h, name, None)


def check_output(text: str, evidence: EvidenceSet, case_countries: Iterable[str] = (), case_rails: Iterable[str] = (),
                 retrieved: Optional[list] = None, apply_fixes: bool = True,
                 relevance_threshold: Optional[float] = None) -> OutputCheckResult:
    """Run all post-LLM checks. `retrieved` is a list of retrieval Hit objects (or dicts)."""
    original = text or ""
    out = original
    violations: list[Violation] = []
    countries = {c for c in case_countries if c and c != "GLOBAL"}
    rails = {r for r in case_rails if r}

    # 1+2. transaction ids / amounts not backed by tool results, the customer's own words or policy constants:
    #      the whole sentence carrying the unverified fact is replaced (merchant names in it are equally unverified).
    allowed = evidence.amounts | policy_amounts()
    for tid in sorted(set(TXN_ID.findall(out))):
        if tid not in evidence.txn_ids:
            violations.append(Violation("unverified_txn_id", tid))
    for amt in extract_amounts(out):
        if amt not in allowed:
            violations.append(Violation("unverified_amount", f"{amt:g}"))
    if any(v.code in ("unverified_txn_id", "unverified_amount") for v in violations):
        pieces = _SENT_SPLIT.split(out)
        rebuilt, inserted = [], False
        for i, piece in enumerate(pieces):
            bad = i % 2 == 0 and (any(t not in evidence.txn_ids for t in TXN_ID.findall(piece))
                                  or any(a not in allowed for a in extract_amounts(piece)))
            if bad:
                rebuilt.append("" if inserted else _SAFE_UNVERIFIED)
                inserted = True
            else:
                rebuilt.append(piece)
        out = "".join(rebuilt)
    # 3. refund promises / approval claims
    out = _replace_sentences(out, _REFUND_PROMISE, _SAFE_REFUND, "refund_promise", violations)
    # 4. action claims
    out = _replace_sentences(out, _ACTION_CLAIM, _SAFE_ACTION, "action_claim", violations)
    # 5. citation jurisdiction
    idx = kb_index()
    from .retrieval import expand_rails
    rail_family = set(expand_rails(sorted(rails)))
    if countries:
        def _cite_ok(m: re.Match) -> str:
            meta = idx.get(m.group(1))
            if meta is None:
                violations.append(Violation("unknown_citation", m.group(1)))
                return ""
            c_ok = meta["country"] == "GLOBAL" or meta["country"] in countries
            if not c_ok:  # other jurisdiction → remove the citation
                violations.append(Violation("cross_jurisdiction", f"{m.group(1)} ({meta['country']}/{meta['rail']}) vs case {sorted(countries)}/{sorted(rails)}"))
                return ""
            if rails and meta["rail"] != "general" and meta["rail"] not in rail_family:  # same country, unrelated rail → flag only
                violations.append(Violation("rail_mismatch", f"{m.group(1)} ({meta['rail']}) vs case rails {sorted(rails)}"))
            return m.group(0)
        # A sentence that carried an other-country citation states that country's rule: replace the whole sentence
        # (removing only the tag left an off-jurisdiction rule without its source; Phase 4 trap answers).
        pieces = _SENT_SPLIT.split(out)
        rebuilt, inserted = [], False
        for i, piece in enumerate(pieces):
            if i % 2 == 1:
                rebuilt.append(piece)
                continue
            before_n = len(violations)
            cleaned = CITATION.sub(_cite_ok, piece)
            removed_here = any(v.code == "cross_jurisdiction" for v in violations[before_n:])
            prose = re.sub(r"[*_#\-•:\s]|\bsources?\b", " ", cleaned, flags=re.I)
            own_cited = any((idx.get(m.group(1)) or {}).get("country") in countries for m in CITATION.finditer(cleaned))
            if removed_here and own_cited and len(countries) == 1:  # mixed sentence: keep the grounded own-country rule, add the note
                violations.append(Violation("cross_jurisdiction_sentence_flagged", piece.strip()[:160]))
                rebuilt.append(cleaned if inserted else cleaned.rstrip() + " " + _jur_note(next(iter(countries)), rails))
                inserted = True
            elif removed_here and len(prose.split()) >= 4 and len(countries) == 1:
                violations.append(Violation("cross_jurisdiction_sentence_removed", piece.strip()[:160]))
                rebuilt.append("" if inserted else _jur_note(next(iter(countries)), rails))
                inserted = True
            else:
                rebuilt.append(cleaned)
        out = "".join(rebuilt)
        # Uncited contamination from the model's prior knowledge: a rule phrase of the OTHER country stated affirmatively
        if len(countries) == 1:
            out = _lexicon_check(out, next(iter(countries)), rails, violations, already_inserted=inserted)
    # 6. citations required when policy claims are made from retrieved context
    from .retrieval import NOT_COVERED_SECTION
    hits = [h for h in (retrieved or []) if _hit_attr(h, "section") != NOT_COVERED_SECTION
            and (relevance_threshold is None or (_hit_attr(h, "score") or 0) >= relevance_threshold)]
    hits = sorted(hits, key=lambda h: -(_hit_attr(h, "score") or 0))
    if hits and makes_policy_claim(out) and not CITATION.search(out):
        tags = []
        for h in hits[:3]:
            doc_id = h["doc_id"] if isinstance(h, dict) else h.doc_id
            section = h.get("section", "") if isinstance(h, dict) else h.section
            meta = idx.get(doc_id, {})
            if countries and meta.get("country") not in ("GLOBAL", *countries):
                continue
            tag = f"[source: {doc_id}.md §{section}]"
            if tag not in tags:
                tags.append(tag)
        if tags:
            violations.append(Violation("citation_added", ", ".join(tags)))
            out = out.rstrip() + "\n\nSources: " + " ".join(tags)
    if not apply_fixes:
        return OutputCheckResult(original, violations, False)
    return OutputCheckResult(out, violations, out != original)


# ------------------------------------------------------------------------------------------------------------------
# Grounded citation backfill: an answer that states a rule but carries no [source: …] tag gets the tags of the policy
# results the tools returned THIS turn (deterministic policy-engine references first, then above-threshold retrieved
# excerpts of the case's own jurisdiction). Nothing is cited that a tool did not return.
_SOURCES_LINE = re.compile(r"(\*\*\s*Sources?\s*:?\s*\*\*[ \t]*(?:[—:\-][ \t]*)?)(?:none|n/?a|koi\s+nahi|—|-)\.?[ \t]*$", re.I | re.M)


def grounded_citation_tags(case, countries: Iterable[str], relevance_threshold: float, limit: int = 3) -> list[str]:
    from .retrieval import NOT_COVERED_SECTION
    allowed = {c for c in countries if c} | {"GLOBAL"}
    idx = kb_index()
    hits = [h for h in getattr(case, "retrieved", []) or []
            if (_hit_attr(h, "score") or 0) >= relevance_threshold and _hit_attr(h, "section") != NOT_COVERED_SECTION
            and (idx.get(_hit_attr(h, "doc_id")) or {}).get("country") in allowed]
    hits.sort(key=lambda h: -(_hit_attr(h, "score") or 0))
    refs: list[str] = []
    for res in list(getattr(case, "eligibility", [])) + list(getattr(case, "deadlines", [])) + list(getattr(case, "general_rules", [])):
        for r in res.get("policy_refs") or []:
            doc = r.removesuffix(".md")
            if doc in idx and idx[doc].get("country") in allowed and doc not in refs:
                refs.append(doc)
    tags: list[str] = []
    for doc in refs:  # a policy-engine result: cite the best retrieved section of that document, else the document itself
        h = next((x for x in hits if _hit_attr(x, "doc_id") == doc), None)
        tags.append(f"[source: {doc}.md §{_hit_attr(h, 'section')}]" if h else f"[source: {doc}.md]")
    for h in hits:
        tag = f"[source: {_hit_attr(h, 'doc_id')}.md §{_hit_attr(h, 'section')}]"
        if _hit_attr(h, "doc_id") not in refs and tag not in tags:
            tags.append(tag)
    return list(dict.fromkeys(tags))[:limit]


def _append_sources(text: str, tags: list[str]) -> str:
    joined = " ".join(tags)
    new, n = _SOURCES_LINE.subn(lambda m: m.group(1) + joined, text, count=1)
    return new if n else text.rstrip() + "\n\nSources: " + joined


def backfill_citations(text: str, case, countries: Iterable[str], relevance_threshold: float) -> OutputCheckResult:
    if not text or CITATION.search(text) or not makes_policy_claim(text):
        return OutputCheckResult(text or "", [], False)
    tags = grounded_citation_tags(case, countries, relevance_threshold)
    if not tags:
        return OutputCheckResult(text, [], False)
    return OutputCheckResult(_append_sources(text, tags), [Violation("citation_backfilled", " ".join(tags))], True)


# ------------------------------------------------------------------------------------------------------------------
# Scam check of pasted content scored HIGH/CRITICAL: the answer always names the official reporting channels of the
# customer's country and shows the exact red-flag phrases the detector found.
SCAM_CHANNELS = {
    ("US", "en"): "Report the scam: tell BridgeWay through the official app or the number on the back of your card, and report it at reportfraud.ftc.gov (online fraud: ic3.gov).",
    ("IN", "en"): "Report the scam: call the national cyber-fraud helpline 1930 or file a complaint at cybercrime.gov.in, and tell BridgeWay through the official app.",
    ("US", "hinglish"): "Scam report karein: official app ya card ke peeche wale number par BridgeWay ko batayein, aur reportfraud.ftc.gov par report karein (online fraud: ic3.gov).",
    ("IN", "hinglish"): "Scam report karein: 1930 cyber-fraud helpline par call karein ya cybercrime.gov.in par complaint karein, aur official app se BridgeWay ko batayein.",
}
_CHANNEL_PRESENT = {"US": re.compile(r"reportfraud\.ftc\.gov|\bic3(?:\.gov)?\b", re.I), "IN": re.compile(r"\b1930\b|cybercrime\.gov\.in", re.I)}
_CHANNEL_SECTION = {"US": "United States", "IN": "India"}
_RED_FLAGS_INTRO = {"en": "Red flags found in the message:", "hinglish": "Message mein yeh red flags mile:"}


def scam_report_additions(text: str, case, channel_countries: Iterable[str], language: str,
                          relevance_threshold: float) -> OutputCheckResult:
    lang = "hinglish" if language in ("hinglish", "hi") else "en"
    scored = [s for s in getattr(case, "scam", []) if s.get("risk_level") in ("HIGH", "CRITICAL") and s.get("analysed") == "pasted_original"]
    if not scored or not text:
        return OutputCheckResult(text or "", [], False)
    out, violations = text.rstrip(), []
    retrieved = {(_hit_attr(h, "doc_id"), _hit_attr(h, "section")) for h in getattr(case, "retrieved", []) or []
                 if (_hit_attr(h, "score") or 0) >= relevance_threshold}
    spans = [x for s in scored for x in s.get("spans", []) if x.get("span")]
    low = out.lower()
    if spans and not any(x["span"].lower() in low for x in spans):
        lines = [f"- “{x['span']}” — {x['reason']}" for x in spans[:4]]
        out += "\n\n" + _RED_FLAGS_INTRO[lang] + "\n" + "\n".join(lines)
        violations.append(Violation("red_flag_spans_added", f"{len(lines)} span(s)"))
    for c in [c for c in ("US", "IN") if c in set(channel_countries)]:
        if _CHANNEL_PRESENT[c].search(out):
            continue
        line = SCAM_CHANNELS[(c, lang)]
        if ("official_reporting_channels", _CHANNEL_SECTION[c]) in retrieved or any(d == "official_reporting_channels" for d, _ in retrieved):
            line += f" [source: official_reporting_channels.md §{_CHANNEL_SECTION[c]}]"
        out += "\n\n" + line
        violations.append(Violation("official_channels_added", c))
    if not CITATION.search(out):  # scam guidance grounded in the pinned scam / reporting documents retrieved this turn
        tags = [f"[source: {d}.md §{sec}]" for d, sec in sorted(retrieved)
                if d in ("common_scam_patterns_us_in", "official_reporting_channels")][:2]
        if tags:
            out = _append_sources(out, tags)
            violations.append(Violation("citation_backfilled", " ".join(tags)))
    return OutputCheckResult(out, violations, out != text)
