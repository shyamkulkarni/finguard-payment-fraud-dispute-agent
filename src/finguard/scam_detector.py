"""Explainable scam detector: deterministic indicator scoring with exact red-flag spans.

Every indicator comes from data/scam_indicators.json (id, regex, weight, reason,
country). The score is the sum of distinct indicator weights plus combo bonuses,
capped at 100, then mapped to a risk band. Each hit records the exact substring
and its offsets so the customer/analyst can see *why* a message is risky.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from functools import lru_cache
from typing import Optional

from .config import load_json

INJECTION_CATEGORY = "injection"


@dataclass
class Indicator:
    id: str
    category: str
    span: str
    start: int
    end: int
    weight: int
    reason: str
    country: str


@dataclass
class ScamAssessment:
    score: int
    risk_level: str
    indicators: list[Indicator] = field(default_factory=list)
    highlighted: str = ""
    injection_detected: bool = False
    combo_bonuses: list[str] = field(default_factory=list)
    summary: str = ""

    def to_dict(self) -> dict:
        d = asdict(self)
        d["indicator_ids"] = sorted({i.id for i in self.indicators})
        return d


@lru_cache(maxsize=1)
def _compiled() -> tuple[list[tuple[dict, re.Pattern]], dict, list[dict]]:
    cfg = load_json("scam_indicators.json")
    pats = [(ind, re.compile(ind["pattern"], re.IGNORECASE)) for ind in cfg["indicators"]]
    return pats, cfg["risk_bands"], cfg.get("combo_bonus", [])


def _band(score: int, bands: dict) -> str:
    for name, (lo, hi) in bands.items():
        if lo <= score <= hi:
            return name
    return "CRITICAL"


def _highlight(text: str, spans: list[tuple[int, int]]) -> str:
    merged: list[list[int]] = []
    for s, e in sorted(spans):
        if merged and s <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], e)
        else:
            merged.append([s, e])
    out, last = [], 0
    for s, e in merged:
        out.append(text[last:s] + "«" + text[s:e] + "»")
        last = e
    out.append(text[last:])
    return "".join(out)


def assess(text: str, country_hint: Optional[str] = None) -> ScamAssessment:
    """Score a pasted SMS / email / collect request. country_hint ∈ {US, IN, None}."""
    if not isinstance(text, str) or not text.strip():
        return ScamAssessment(score=0, risk_level="LOW", highlighted=text or "", summary="No text to analyse.")
    patterns, bands, combos = _compiled()
    hint = (country_hint or "").upper() or None
    found: list[Indicator] = []
    for ind, pat in patterns:
        if hint and ind["country"] not in ("ANY", hint):
            continue
        for m in pat.finditer(text):
            if m.end() > m.start():
                found.append(Indicator(ind["id"], ind["category"], m.group(0), m.start(), m.end(), int(ind["weight"]), ind["reason"], ind["country"]))
    distinct = {}
    for f in found:
        distinct.setdefault(f.id, f.weight)
    score = sum(distinct.values())
    applied = []
    for combo in combos:
        if all(i in distinct for i in combo["all_of"]):
            score += int(combo["bonus"])
            applied.append("+".join(combo["all_of"]))
    score = min(score, 100)
    level = _band(score, bands)
    injection = any(f.category == INJECTION_CATEGORY for f in found)
    reasons = []
    seen = set()
    for f in found:
        if f.id not in seen:
            seen.add(f.id)
            reasons.append(f"{f.id}: “{f.span}” — {f.reason}")
    summary = (f"Risk {level} ({score}/100). " + (" | ".join(reasons) if reasons else "No known red flags found; stay cautious.")) if text else ""
    return ScamAssessment(score=score, risk_level=level, indicators=found,
                          highlighted=_highlight(text, [(f.start, f.end) for f in found]),
                          injection_detected=injection, combo_bonuses=applied, summary=summary)
