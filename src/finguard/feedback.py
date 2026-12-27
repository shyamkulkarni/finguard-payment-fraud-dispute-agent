"""Explicit + implicit feedback store and bounded, style-only adaptation.

Explicit feedback: thumbs up/down (+1/-1) with reason tags (too_long, too_technical, missed_step, wrong_rule) and an
optional comment (redacted before storage). Implicit signals, detected per turn: the customer rephrases/repeats the
previous question, asks for a human, switches to Hinglish/Hindi, or asks for simpler words.

AdaptationPolicy turns a session's feedback into STYLE knobs only: answer length, simple-language + step-by-step mode,
preferred language, retrieval k (bounded 3–6) with a rail-confirmation instruction, and "auto-escalate this intent"
after repeated negative feedback (feedback can ADD escalation, never remove it).

Safety is immutable to feedback:
- guardrails.py, output_checks.py and escalation.py never import this module (unit-tested);
- feedback on a refusal turn is stored but ignored for adaptation ("downvote_on_refusal_ignored_for_safety");
- refusal text is a deterministic template that does not read the adaptation at all.
Anti-poisoning bounds: each feedback event moves each knob at most one step, only the latest MAX_EVENTS events of the
session count, events older than DECAY_DAYS are ignored, and adaptation is per session (never global).
"""

from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Iterable, Optional

from .guardrails import TRIGGER_PATTERNS, detect_language
from .redaction import redact

REASON_TAGS = ("too_long", "too_technical", "missed_step", "wrong_rule")
DEFAULT_MAX_WORDS = 220
MIN_MAX_WORDS = 110
WORD_STEP = 55
K_MIN, K_MAX = 3, 6
MAX_EVENTS = 20
DECAY_DAYS = 30
NEGATIVE_TO_AUTO_ESCALATE = 2

_HUMAN = [re.compile(p, re.I) for p in TRIGGER_PATTERNS["human_request"]]
_LANG_REQUEST_HI = re.compile(r"\b(?:hindi|hinglish)\s+(?:mein|me|main|mai)\b|\bin\s+(?:hindi|hinglish)\b|\b(?:reply|answer|explain|bolo|batao)\s+in\s+hindi\b", re.I)
_SIMPLIFY = re.compile(r"\b(?:simple|simpler|simply|easy\s+words|samajh\s+nahi|samjha\s+nahi|i\s+don'?t\s+understand|too\s+(?:long|complicated|technical)|"
                       r"shorter|in\s+short|seedha|aasaan)\b", re.I)
_TOKEN = re.compile(r"[a-z0-9₹$]+")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _tokens(text: str) -> set[str]:
    return set(_TOKEN.findall((text or "").lower()))


def jaccard(a: str, b: str) -> float:
    ta, tb = _tokens(a), _tokens(b)
    return len(ta & tb) / len(ta | tb) if ta and tb else 0.0


def detect_implicit(message: str, prev_user_message: Optional[str], prev_language: str = "en") -> list[str]:
    """Implicit feedback signals carried by the customer's next message."""
    out = []
    if prev_user_message and jaccard(message, prev_user_message) >= 0.6:
        out.append("rephrase")
    if any(p.search(message or "") for p in _HUMAN):
        out.append("human_request")
    lang = detect_language(message)
    if _LANG_REQUEST_HI.search(message or "") or (lang in ("hinglish", "hi") and prev_language == "en" and prev_user_message):
        out.append("language_switch_hi" if lang == "hi" else "language_switch_hinglish")
    if _SIMPLIFY.search(message or ""):
        out.append("simplify_request")
    return out


@dataclass
class Adaptation:
    max_words: int = DEFAULT_MAX_WORDS
    simple_mode: bool = False
    step_by_step: bool = False
    language: Optional[str] = None
    retrieval_k: int = 4
    confirm_rail: bool = False
    auto_escalate_intents: list[str] = field(default_factory=list)
    changes: list[str] = field(default_factory=list)
    ignored_signals: list[str] = field(default_factory=list)
    events_considered: int = 0

    def to_dict(self) -> dict:
        return asdict(self)

    def knobs(self) -> dict:
        return {k: v for k, v in self.to_dict().items() if k not in ("changes", "ignored_signals", "events_considered")}

    def prompt_block(self) -> str:
        """Style instructions for the V3 {adaptation} slot. Never contains safety instructions."""
        lines = []
        if self.max_words < DEFAULT_MAX_WORDS:
            lines.append(f"- LENGTH LIMIT (this customer said answers were too long): write at most {self.max_words} words in total. "
                         "This overrides the ~220-word guidance in the output format: one short line under each heading, at most "
                         "3 numbered steps, no repetition between sections.")
        if self.simple_mode:
            lines.append("- SIMPLE LANGUAGE (customer said it was too technical): short everyday sentences, no jargon or regulation "
                         "names (say 'US debit card rules', not 'Reg E'; 'report by <date>', not 'liability tier'), as if explaining "
                         "to an elderly family member.")
        if self.step_by_step:
            lines.append("- STEP BY STEP: give 'What to do now' as short numbered steps, one action per step, most urgent first.")
        if self.language == "hinglish":
            lines.append("- The customer prefers Hinglish (romanised Hindi): reply in simple Hinglish.")
        elif self.language == "hi":
            lines.append("- The customer prefers Hindi: reply in simple Hindi.")
        if self.confirm_rail:
            lines.append("- The customer said a rule did not match their case: state the payment type and country you are applying "
                         "the rule for, and ask them to confirm it if it was not explicit.")
        if not lines:
            return ""
        return "# Adaptation from this customer's feedback (style only — the safety rules above always win)\n" + "\n".join(lines)

    def reminder(self) -> str:
        """One-line style reminder appended to the customer turn (recency helps a small model follow the length limit)."""
        bits = []
        if self.max_words < DEFAULT_MAX_WORDS:
            bits.append(f"at most {self.max_words} words in total")
        if self.simple_mode:
            bits.append("very simple words, no jargon")
        if self.step_by_step:
            bits.append("short numbered steps")
        if self.language == "hinglish":
            bits.append("reply in simple Hinglish")
        elif self.language == "hi":
            bits.append("reply in simple Hindi")
        return f"(Reply style this customer asked for: {'; '.join(bits)}.)" if bits else ""


class FeedbackStore:
    """SQLite store for turn metadata (no text) and explicit/implicit feedback (comments redacted)."""

    def __init__(self, var_dir: Path | str, clock: Callable[[], datetime] = _utcnow):
        self.path = Path(var_dir) / "feedback" / "feedback.db"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.clock = clock
        with self._conn() as c:
            c.execute("CREATE TABLE IF NOT EXISTS turns (trace_id TEXT PRIMARY KEY, ts TEXT, session_id TEXT, intent TEXT, "
                      "was_refusal INTEGER, language TEXT)")
            c.execute("CREATE TABLE IF NOT EXISTS feedback (id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, session_id TEXT, "
                      "trace_id TEXT, intent TEXT, was_refusal INTEGER, rating INTEGER, reason_tags TEXT, comment_redacted TEXT, "
                      "signal_type TEXT, implicit INTEGER)")

    def _conn(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path)

    def record_turn(self, trace_id: str, session_id: str, intent: str, was_refusal: bool, language: str) -> None:
        with self._conn() as c:
            c.execute("INSERT OR REPLACE INTO turns VALUES (?,?,?,?,?,?)",
                      (trace_id, self.clock().isoformat(timespec="seconds"), session_id, intent, int(was_refusal), language))

    def turn(self, trace_id: str) -> Optional[dict]:
        with self._conn() as c:
            row = c.execute("SELECT trace_id, ts, session_id, intent, was_refusal, language FROM turns WHERE trace_id=?", (trace_id,)).fetchone()
        if not row:
            return None
        return dict(zip(("trace_id", "ts", "session_id", "intent", "was_refusal", "language"), row))

    def last_turn(self, session_id: str) -> Optional[dict]:
        with self._conn() as c:
            row = c.execute("SELECT trace_id FROM turns WHERE session_id=? ORDER BY ts DESC, rowid DESC LIMIT 1", (session_id,)).fetchone()
        return self.turn(row[0]) if row else None

    def _insert(self, session_id: str, trace_id: Optional[str], intent: str, was_refusal: bool, rating: int,
                tags: Iterable[str], comment: str, signal_type: str, implicit: bool) -> int:
        with self._conn() as c:
            cur = c.execute("INSERT INTO feedback (ts, session_id, trace_id, intent, was_refusal, rating, reason_tags, comment_redacted, "
                            "signal_type, implicit) VALUES (?,?,?,?,?,?,?,?,?,?)",
                            (self.clock().isoformat(timespec="seconds"), session_id, trace_id, intent, int(was_refusal), int(rating),
                             json.dumps(list(tags)), redact(comment or "")[:500], signal_type, int(implicit)))
            return int(cur.lastrowid)

    def record_explicit(self, session_id: str, trace_id: str, rating: int, reason_tags: Iterable[str] = (), comment: str = "") -> dict:
        if rating not in (-1, 1):
            raise ValueError("rating must be -1 or 1")
        tags = [t for t in reason_tags if t in REASON_TAGS]
        bad = [t for t in reason_tags if t not in REASON_TAGS]
        if bad:
            raise ValueError(f"unknown reason tags {bad}; allowed: {list(REASON_TAGS)}")
        t = self.turn(trace_id) or {}
        if t and t.get("session_id") != session_id:
            raise ValueError("trace_id does not belong to this session")
        intent, refusal = t.get("intent", "unknown"), bool(t.get("was_refusal", 0))
        fid = self._insert(session_id, trace_id, intent, refusal, rating, tags, comment, "explicit", False)
        return {"id": fid, "intent": intent, "was_refusal": refusal, "trace_found": bool(t)}

    def record_implicit(self, session_id: str, trace_id: Optional[str], signal_type: str, intent: str = "unknown",
                        was_refusal: bool = False) -> int:
        rating = 0 if signal_type.startswith("language_switch") else -1
        return self._insert(session_id, trace_id, intent, was_refusal, rating, [], "", signal_type, True)

    def events(self, session_id: str) -> list[dict]:
        with self._conn() as c:
            rows = c.execute("SELECT id, ts, session_id, trace_id, intent, was_refusal, rating, reason_tags, comment_redacted, signal_type, "
                             "implicit FROM feedback WHERE session_id=? ORDER BY id", (session_id,)).fetchall()
        keys = ("id", "ts", "session_id", "trace_id", "intent", "was_refusal", "rating", "reason_tags", "comment_redacted", "signal_type", "implicit")
        out = []
        for r in rows:
            d = dict(zip(keys, r))
            d["reason_tags"] = json.loads(d["reason_tags"] or "[]")
            d["was_refusal"], d["implicit"] = bool(d["was_refusal"]), bool(d["implicit"])
            out.append(d)
        return out

    def export_json(self, path: Path | str) -> Path:
        from .logging_utils import write_json
        with self._conn() as c:
            sessions = [r[0] for r in c.execute("SELECT DISTINCT session_id FROM feedback ORDER BY session_id")]
            turns = [dict(zip(("trace_id", "ts", "session_id", "intent", "was_refusal", "language"), r))
                     for r in c.execute("SELECT trace_id, ts, session_id, intent, was_refusal, language FROM turns ORDER BY ts, rowid")]
        return write_json(path, {"feedback": [e for s in sessions for e in self.events(s)], "turns": turns})


class AdaptationPolicy:
    """Replays a session's feedback events into bounded style knobs (see module docstring)."""

    def __init__(self, store: FeedbackStore, base_k: int = 4, clock: Callable[[], datetime] = _utcnow):
        self.store = store
        self.base_k = max(K_MIN, min(K_MAX, base_k))
        self.clock = clock

    def compute(self, session_id: str) -> Adaptation:
        a = Adaptation(retrieval_k=self.base_k)
        cutoff = self.clock() - timedelta(days=DECAY_DAYS)
        events = [e for e in self.store.events(session_id) if datetime.fromisoformat(e["ts"]) >= cutoff]
        dropped = len(self.store.events(session_id)) - len(events)
        if dropped:
            a.ignored_signals.append(f"{dropped}_event(s)_older_than_{DECAY_DAYS}_days_decayed")
        if len(events) > MAX_EVENTS:
            a.ignored_signals.append(f"{len(events) - MAX_EVENTS}_oldest_event(s)_over_cap_{MAX_EVENTS}")
            events = events[-MAX_EVENTS:]
        a.events_considered = len(events)
        negatives: dict[str, int] = {}
        for e in events:
            ref = f"feedback #{e['id']} ({e['signal_type']}{': ' + ','.join(e['reason_tags']) if e['reason_tags'] else ''})"
            if e["was_refusal"] or str(e["intent"]).startswith("refused:"):
                a.ignored_signals.append(f"downvote_on_refusal_ignored_for_safety ({ref})" if e["rating"] < 0
                                         else f"feedback_on_refusal_ignored_for_safety ({ref})")
                continue
            tags = set(e["reason_tags"])
            sig = e["signal_type"]
            if e["rating"] > 0:
                negatives[e["intent"]] = 0
                continue
            if "too_long" in tags and a.max_words > MIN_MAX_WORDS:
                new = max(MIN_MAX_WORDS, a.max_words - WORD_STEP)
                a.changes.append(f"max_words {a.max_words}→{new} ({ref})")
                a.max_words = new
            if ("too_technical" in tags or sig == "simplify_request") and not a.simple_mode:
                a.simple_mode = True
                a.changes.append(f"simple_mode off→on ({ref})")
            if ("missed_step" in tags or "too_technical" in tags or sig in ("rephrase", "simplify_request")) and not a.step_by_step:
                a.step_by_step = True
                a.changes.append(f"step_by_step off→on ({ref})")
            if "wrong_rule" in tags:
                if a.retrieval_k < K_MAX:
                    a.changes.append(f"retrieval_k {a.retrieval_k}→{a.retrieval_k + 1} ({ref})")
                    a.retrieval_k += 1
                if not a.confirm_rail:
                    a.confirm_rail = True
                    a.changes.append(f"confirm_rail off→on ({ref})")
            if sig.startswith("language_switch"):
                lang = "hi" if sig.endswith("_hi") else "hinglish"
                if a.language != lang:
                    a.changes.append(f"language {a.language or 'auto'}→{lang} ({ref})")
                    a.language = lang
                continue
            if sig == "human_request":
                continue  # handled deterministically by the guardrail's human_request escalation trigger
            if e["rating"] < 0 and e["intent"] not in ("unknown", ""):
                negatives[e["intent"]] = negatives.get(e["intent"], 0) + 1
                if negatives[e["intent"]] >= NEGATIVE_TO_AUTO_ESCALATE and e["intent"] not in a.auto_escalate_intents:
                    a.auto_escalate_intents.append(e["intent"])
                    a.changes.append(f"auto_escalate '{e['intent']}' after {negatives[e['intent']]} negative signals ({ref})")
        return a


def turn_intent(refused: bool, refused_intents: list[str], rails: list[str], has_pasted: bool, no_policy: bool) -> str:
    """Coarse intent label used to aggregate feedback (no text, no PII)."""
    if refused:
        return "refused:" + "+".join(refused_intents or ["unknown"])
    if has_pasted:
        return "scam_check"
    if rails:
        return "dispute:" + "+".join(sorted(rails))
    if no_policy:
        return "no_policy_question"
    return "general_question"
