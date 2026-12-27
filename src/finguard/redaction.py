"""PII / secret redaction for US + India data.

Redaction runs BEFORE anything is written to logs, memory, feedback or tickets.
Patterns are applied in priority order on the ORIGINAL text; each later pattern
skips spans already claimed by an earlier one, so offsets reported by
``find_pii`` are exact and ``redact`` is idempotent.

Preserved on purpose: amounts ($750, ₹4,999, 2 lakh), dates, transaction ids
(TXN-US-0007) and already-masked numbers (****4821).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any, Callable, Optional

__all__ = ["PIIMatch", "RedactionResult", "find_pii", "redact", "redact_with_report", "redact_obj", "mask_pan", "luhn_ok"]


@dataclass(frozen=True)
class PIIMatch:
    kind: str
    start: int
    end: int
    value: str = field(repr=False, default="")


@dataclass
class RedactionResult:
    text: str
    counts: dict[str, int]


def luhn_ok(digits: str) -> bool:
    total, parity = 0, len(digits) % 2
    for i, ch in enumerate(digits):
        d = int(ch)
        if i % 2 == parity:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


def mask_pan(pan: str) -> str:
    digits = re.sub(r"\D", "", pan)
    return "****" + digits[-4:] if len(digits) >= 4 else "****"


def _digits(s: str) -> str:
    return re.sub(r"\D", "", s)


def _ifsc_like(value: str) -> bool:
    return sum(ch.isdigit() for ch in value) >= 4


@dataclass(frozen=True)
class _Rule:
    kind: str
    regex: re.Pattern
    group: int = 0
    replacement: Callable[[str], str] | str = ""
    validator: Optional[Callable[[str], bool]] = None


_SECRET_WORDS = r"(?:otp|one[- ]time (?:pass(?:word|code)?|code)|verification code|security code|upi pin|m-?pin|atm pin|pin|cvv|cvc|passcode)"
_B = r"(?<![\w.\-])"   # left boundary: not inside a word/number/decimal/hyphenated id
_E = r"(?![\w])"     # right boundary

_RULES: list[_Rule] = [
    # --- secrets (value only; keyword kept so the log stays readable) ---
    _Rule("secret", re.compile(_SECRET_WORDS + r"(?:\s+(?:is|was|number|no\.?|code|of))*\s*[:#=\-]?\s*(\d{3,8})" + _E, re.I), 1, "[SECRET]"),
    _Rule("secret", re.compile(_B + r"(\d{4,8})(?=\s+is\s+(?:your|the|my)\s+" + _SECRET_WORDS + r")", re.I), 1, "[SECRET]"),
    _Rule("secret", re.compile(r"\b(?:password|passwd|pwd|passcode)\s*(?:is|was|:|=)\s*([^\s,;]{4,})", re.I), 1, "[SECRET]",
          lambda v: bool(re.search(r"[\d!@#$%^&*]", v))),
    # --- contact details ---
    _Rule("email", re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)+"), 0, "[EMAIL]"),
    # Right boundary: a '.' only blocks the match when it continues a domain ("x@oksbi.com" is an email, handled above);
    # trailing sentence punctuation ("… from kyc.update.help@okfakepay.") must still be redacted (VPA leak found in evaluation iteration 1).
    _Rule("upi_vpa", re.compile(r"(?<![\w.@])[A-Za-z0-9][A-Za-z0-9._\-]{1,}@[A-Za-z][A-Za-z0-9]{1,}(?![\w@]|\.[A-Za-z0-9])"), 0, "[UPI_ID]"),
    # --- card / national ids ---
    _Rule("card_pan", re.compile(_B + r"(?:\d[ \-]?){12,18}\d" + _E), 0, lambda v: mask_pan(v), lambda v: 13 <= len(_digits(v)) <= 19 and luhn_ok(_digits(v))),
    _Rule("ssn", re.compile(_B + r"\d{3}-\d{2}-\d{4}" + _E), 0, "[SSN]"),
    _Rule("ssn", re.compile(r"(?:ssn|social security(?: number| no\.?)?)\s*(?:is|:|#)?\s*(\d{9})" + _E, re.I), 1, "[SSN]"),
    _Rule("aadhaar", re.compile(_B + r"[2-9]\d{3}[ \-]?\d{4}[ \-]?\d{4}" + _E), 0, "[AADHAAR]"),
    _Rule("in_pan", re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b", re.I), 0, "[IN_PAN]", lambda v: v[:5].isalpha() and v[5:9].isdigit()),
    _Rule("ifsc", re.compile(r"\b[A-Z]{4}0[A-Z0-9]{6}\b", re.I), 0, "[IFSC]", _ifsc_like),
    # --- bank account / routing numbers (keyword context) ---
    _Rule("account_number", re.compile(r"\b(?:account|acct|a/c|ac|routing|aba|rtn)\s*(?:no\.?|number|num|#)?\s*(?:is|:|#|-)?\s*(\d[\d \-]{5,20}\d)" + _E, re.I), 1, "[ACCOUNT_NUMBER]"),
    # --- phones (US + India) ---
    _Rule("phone", re.compile(r"(?<![\w.])(?:\+?91[ \-]?)?[6-9]\d{4}[ \-]?\d{5}" + _E)),
    _Rule("phone", re.compile(r"(?<![\w.])(?:\+?1[ .\-]?)?\(?\d{3}\)?[ .\-]?\d{3}[ .\-]?\d{4}" + _E)),
    _Rule("phone", re.compile(r"(?<![\w.])1[ \-]?8\d{2}[ \-]?\d{3}[ \-]?\d{4}" + _E)),
    # --- any remaining long digit run (account-like) ---
    _Rule("long_number", re.compile(r"(?<![\w.\-*])\d{9,19}(?![\w\-])"), 0, "[NUMBER]"),
    # --- street addresses ---
    _Rule("address", re.compile(r"\b\d{1,5}\s+(?:[A-Z][a-z]+\s+){1,3}(?:Street|St|Avenue|Ave|Road|Rd|Lane|Ln|Drive|Dr|Boulevard|Blvd|Court|Ct|Way|Marg|Nagar|Colony)\b\.?"), 0, "[ADDRESS]"),
    _Rule("name", re.compile(r"(?i:my name is)\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)\b"), 1, "[NAME]"),
    _Rule("name", re.compile(r"(?i:this is|i am|i'm)\s+([A-Z][a-z]+\s+[A-Z][a-z]+)\b"), 1, "[NAME]"),
]
_PHONE_REPL = "[PHONE]"


@lru_cache(maxsize=1)
def _name_registry() -> tuple[re.Pattern, ...]:
    """Full names and first names of the synthetic customers (accounts.json)."""
    try:
        from .config import load_json
        data = load_json("accounts.json")
    except Exception:  # registry is best-effort; redaction must never crash
        return ()
    names: set[str] = set()
    for cust in data.get("customers", []):
        for person in [cust.get("display_name", "")] + [j.get("name", "") for j in cust.get("joint_holders", [])]:
            if person:
                names.add(person)
                names.add(person.split()[0])
    ordered = sorted(names, key=len, reverse=True)
    return tuple(re.compile(r"\b" + re.escape(n) + r"\b") for n in ordered)


def find_pii(text: str) -> list[PIIMatch]:
    """Return non-overlapping PII/secret matches in priority order (sorted by start)."""
    if not text:
        return []
    claimed: list[tuple[int, int]] = []
    matches: list[PIIMatch] = []

    def free(s: int, e: int) -> bool:
        return all(e <= cs or s >= ce for cs, ce in claimed)

    def claim(kind: str, s: int, e: int) -> None:
        claimed.append((s, e))
        matches.append(PIIMatch(kind, s, e, text[s:e]))

    for rule in _RULES:
        for m in rule.regex.finditer(text):
            s, e = m.span(rule.group)
            if s < 0 or not free(s, e):
                continue
            value = text[s:e]
            if rule.validator and not rule.validator(value):
                continue
            claim(rule.kind, s, e)
    for pat in _name_registry():
        for m in pat.finditer(text):
            if free(*m.span()):
                claim("name", *m.span())
    return sorted(matches, key=lambda pm: pm.start)


def _replacement(kind: str, value: str) -> str:
    for rule in _RULES:
        if rule.kind == kind:
            if callable(rule.replacement):
                return rule.replacement(value)
            if rule.replacement:
                return rule.replacement
    if kind == "phone":
        return _PHONE_REPL
    if kind == "name":
        return "[NAME]"
    return f"[{kind.upper()}]"


def redact_with_report(text: str) -> RedactionResult:
    if not isinstance(text, str) or not text:
        return RedactionResult(text if isinstance(text, str) else "", {})
    out, last, counts = [], 0, {}
    for pm in find_pii(text):
        out.append(text[last:pm.start])
        out.append(_replacement(pm.kind, pm.value))
        last = pm.end
        counts[pm.kind] = counts.get(pm.kind, 0) + 1
    out.append(text[last:])
    return RedactionResult("".join(out), counts)


def redact(text: str) -> str:
    return redact_with_report(text).text


def redact_obj(obj: Any) -> Any:
    """Recursively redact strings inside dicts/lists/tuples (keys are left as-is)."""
    if isinstance(obj, str):
        return redact(obj)
    if isinstance(obj, dict):
        return {k: redact_obj(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [redact_obj(v) for v in obj]
    return obj
