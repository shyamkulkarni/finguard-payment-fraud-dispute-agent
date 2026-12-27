"""Conversation memory: a short-term message window + long-term (per-session) redacted case notes.

Scope and retention rules (also documented in docs/Engineering_Justification):
- Short-term window: the last `window` messages (user + assistant, default 6 = 3 exchanges), redacted, assistant text
  truncated to 1,200 chars. Replayed to the LLM so follow-ups ("that one", "which is more urgent?") resolve.
- Long-term case notes: structured facts only — rails, countries, verified transaction ids, authorization per rail
  (+ where it came from), red flags, preferred language, ticket ids, open clarifying questions. No free-form transcript.
- Storage: JSON at <var_dir>/memory/<session_id>.json, written through redact_obj + secret scrub; a find_pii check runs
  on the serialised file before it is kept (fail closed: a file that still contains PII is re-redacted).
- Never stored: OTPs, PINs, passwords, CVVs, full card/account numbers, SSN/Aadhaar/PAN, VPAs, phones, emails
  (all replaced by the redactor before anything reaches memory).
- TTL: a session not updated for `ttl_days` (default 30) is purged on read and by purge_expired().
- Reset: `/reset` (CLI/API message) or MemoryStore.reset(session_id) deletes the session file.

This module must never import feedback/adaptation code.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Optional

from .logging_utils import safe_dumps
from .redaction import find_pii, redact, redact_obj

ASSISTANT_MAX_CHARS = 1200
_SAFE_SESSION = re.compile(r"[^A-Za-z0-9._\-]")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


@dataclass
class MemoryMessage:
    role: str  # "user" | "assistant"
    text: str  # redacted


class ShortTermMemory:
    """Sliding window of the last N redacted messages."""

    def __init__(self, window: int = 6, messages: Optional[list[MemoryMessage]] = None):
        self.window = max(0, int(window))
        self._msgs: list[MemoryMessage] = list(messages or [])[-self.window:] if self.window else []

    def add(self, role: str, text: str) -> None:
        if self.window == 0:
            return
        text = redact(text or "")
        if role == "assistant" and len(text) > ASSISTANT_MAX_CHARS:
            text = text[:ASSISTANT_MAX_CHARS] + " …"
        self._msgs.append(MemoryMessage(role, text))
        self._msgs = self._msgs[-self.window:]

    def items(self) -> list[MemoryMessage]:
        return list(self._msgs)

    def messages(self) -> list:
        from langchain_core.messages import AIMessage, HumanMessage
        return [HumanMessage(content=m.text) if m.role == "user" else AIMessage(content=m.text) for m in self._msgs]

    def last_user_text(self) -> Optional[str]:
        return next((m.text for m in reversed(self._msgs) if m.role == "user"), None)

    def clear(self) -> None:
        self._msgs = []

    def __len__(self) -> int:
        return len(self._msgs)


@dataclass
class CaseNotes:
    session_id: str
    customer_id: str
    rails: list[str] = field(default_factory=list)
    countries: list[str] = field(default_factory=list)
    txn_ids: list[str] = field(default_factory=list)                 # verified by a tool in an earlier turn
    authorization: dict[str, str] = field(default_factory=dict)     # rail → unauthorized|authorized
    authorization_source: dict[str, str] = field(default_factory=dict)  # rail → "customer, turn N"
    red_flags: list[str] = field(default_factory=list)
    preferred_language: Optional[str] = None
    ticket_ids: list[str] = field(default_factory=list)
    open_questions: dict[str, str] = field(default_factory=dict)    # rail → clarifying question still unanswered
    asked_questions: dict[str, int] = field(default_factory=dict)   # rail → turn in which FinGuard asked
    turn_count: int = 0
    created_at: str = ""
    updated_at: str = ""

    def to_dict(self) -> dict:
        return asdict(self)

    def summary_lines(self) -> list[str]:
        """Compact, redacted text for the system prompt's plan slot."""
        out = []
        if self.rails:
            out.append(f"- Rails discussed earlier: {', '.join(self.rails)} (countries: {', '.join(self.countries) or 'unknown'}).")
        if self.txn_ids:
            out.append(f"- Transactions already verified with lookup_transactions: {', '.join(self.txn_ids)}.")
        for r, a in self.authorization.items():
            out.append(f"- Authorization for {r}: {a} ({self.authorization_source.get(r, 'customer')}) — do NOT ask again.")
        for r, q in self.open_questions.items():
            out.append(f"- Still unanswered from earlier ({r}): \"{q}\"")
        if self.ticket_ids:
            out.append(f"- Escalation ticket already open: {', '.join(self.ticket_ids)} (update it; do not open a duplicate).")
        if self.red_flags:
            out.append(f"- Red flags noted earlier: {', '.join(self.red_flags)}.")
        return out


@dataclass
class SessionMemory:
    notes: CaseNotes
    window: ShortTermMemory

    @property
    def session_id(self) -> str:
        return self.notes.session_id


class MemoryStore:
    """Persists SessionMemory as redacted JSON; enforces TTL and reset."""

    def __init__(self, var_dir: Path | str, ttl_days: int = 30, window: int = 6,
                 clock: Callable[[], datetime] = _utcnow):
        self.dir = Path(var_dir) / "memory"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.ttl = timedelta(days=ttl_days)
        self.window = window
        self.clock = clock

    def _path(self, session_id: str) -> Path:
        return self.dir / f"{_SAFE_SESSION.sub('_', session_id)[:80] or 'default'}.json"

    def _expired(self, notes: CaseNotes) -> bool:
        try:
            ts = datetime.fromisoformat(notes.updated_at)
        except (TypeError, ValueError):
            return True
        return self.clock() - ts > self.ttl

    def new(self, session_id: str, customer_id: str) -> SessionMemory:
        now = self.clock().isoformat(timespec="seconds")
        return SessionMemory(CaseNotes(session_id, customer_id, created_at=now, updated_at=now), ShortTermMemory(self.window))

    def load(self, session_id: str, customer_id: str) -> SessionMemory:
        p = self._path(session_id)
        if not p.exists():
            return self.new(session_id, customer_id)
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
            notes = CaseNotes(**raw["notes"])
            msgs = [MemoryMessage(**m) for m in raw.get("window", [])]
        except (ValueError, KeyError, TypeError):
            p.unlink(missing_ok=True)  # corrupt file → start clean rather than crash
            return self.new(session_id, customer_id)
        if notes.customer_id != customer_id or self._expired(notes):
            p.unlink(missing_ok=True)  # TTL purge on read; never leak a session to another customer
            return self.new(session_id, customer_id)
        return SessionMemory(notes, ShortTermMemory(self.window, msgs))

    def save(self, mem: SessionMemory) -> Path:
        mem.notes.updated_at = self.clock().isoformat(timespec="seconds")
        payload = {"notes": mem.notes.to_dict(), "window": [asdict(m) for m in mem.window.items()]}
        text = safe_dumps(redact_obj(payload), indent=2)
        if [m for m in find_pii(text)]:  # fail closed: never keep PII on disk
            text = redact(text)
        p = self._path(mem.session_id)
        p.write_text(text, encoding="utf-8")
        return p

    def reset(self, session_id: str) -> bool:
        p = self._path(session_id)
        existed = p.exists()
        p.unlink(missing_ok=True)
        return existed

    def purge_expired(self) -> list[str]:
        purged = []
        for p in sorted(self.dir.glob("*.json")):
            try:
                notes = CaseNotes(**json.loads(p.read_text(encoding="utf-8"))["notes"])
                expired = self._expired(notes)
            except (ValueError, KeyError, TypeError):
                expired = True
            if expired:
                p.unlink(missing_ok=True)
                purged.append(p.stem)
        return purged

    def sessions(self) -> list[str]:
        return sorted(p.stem for p in self.dir.glob("*.json"))
