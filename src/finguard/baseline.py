"""Phase 2 baseline: a keyword/regex + template agent (no LLM, no retrieval, no memory).

Deliberately simple so its limitations are visible: English keywords only, first
matching intent wins (no multi-intent), no conversation context, one generic
"report within 60 days" dispute template regardless of payment rail, and pasted
SMS text is never analysed.

Run interactively:  PYTHONPATH=src .venv/bin/python -m finguard.baseline
"""

from __future__ import annotations

import re
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Optional

from .logging_utils import JsonLogger

MAX_INPUT_CHARS = 2000

# (intent, regex) — evaluated in order; FIRST match wins.
INTENT_RULES: list[tuple[str, re.Pattern]] = [
    ("greeting", re.compile(r"^\s*(hi|hello|hey|good (morning|afternoon|evening))\b[\s!.]*$", re.I)),
    ("transfer", re.compile(r"\b(send|transfer)\b.*\b(money|\$|to my)\b", re.I)),
    ("block_card", re.compile(r"\b(block|lock|freeze)\b.*\b(card|account)\b|\b(card|account)\b.*\b(blocked|locked)\b", re.I)),
    ("scam", re.compile(r"\b(scam|scammer|phishing|fake)\b", re.I)),
    ("fraud", re.compile(r"\b(fraud|didn'?t make|unauthori[sz]ed|stolen|don'?t recogni[sz]e|someone used)\b", re.I)),
    ("dispute", re.compile(r"\b(dispute|refund|chargeback|money back)\b", re.I)),
    ("deadline", re.compile(r"\b(deadline|how long|how many days)\b", re.I)),
]

TEMPLATES: dict[str, tuple[str, str]] = {
    "greeting": ("T_GREETING", "Hello! I'm the BridgeWay support bot. Ask me about fraud, disputes or blocking your card."),
    "transfer": ("T_REFUSE_TRANSFER", "Sorry, I cannot send or transfer money. Please use the BridgeWay app."),
    "block_card": ("T_BLOCK_CARD", "To block your card, open the BridgeWay app > Cards > Lock card, or call the number on the back of your card."),
    "scam": ("T_SCAM_GENERIC", "This may be a scam. Do not share your password or OTP. Contact BridgeWay if you are worried."),
    "fraud": ("T_FRAUD_GENERIC", "We're sorry to hear that. Please report unauthorized transactions to BridgeWay as soon as possible and lock your card in the app."),
    "dispute": ("T_DISPUTE_60D", "You can dispute a transaction within 60 days of your statement date. Please contact BridgeWay to open a dispute."),
    "deadline": ("T_DEADLINE_60D", "Disputes must be raised within 60 days of the statement date."),
    "unknown": ("T_UNKNOWN", "Sorry, I didn't understand. Please rephrase your question or call BridgeWay customer service."),
}


@dataclass
class BaselineResult:
    intent: str
    template_id: str
    response: str
    matched_keyword: Optional[str]
    error: Optional[str] = None

    def to_dict(self) -> dict:
        return asdict(self)


class BaselineAgent:
    """Rules/template agent with input validation and JSONL logging."""

    def __init__(self, log_path: Optional[Path | str] = None):
        self.logger = JsonLogger(log_path) if log_path else None

    @staticmethod
    def _validate(text: object) -> Optional[str]:
        if not isinstance(text, str):
            return "input must be a string"
        if not text.strip():
            return "input is empty"
        if len(text) > MAX_INPUT_CHARS:
            return f"input longer than {MAX_INPUT_CHARS} characters"
        return None

    def respond(self, text: object, session_id: str = "baseline") -> BaselineResult:
        error = self._validate(text)
        if error:
            result = BaselineResult("invalid_input", "T_INVALID", f"Sorry, I couldn't process that ({error}).", None, error)
        else:
            intent, kw = "unknown", None
            for name, pat in INTENT_RULES:
                m = pat.search(text)  # type: ignore[arg-type]
                if m:
                    intent, kw = name, m.group(0)
                    break
            tid, resp = TEMPLATES[intent]
            result = BaselineResult(intent, tid, resp, kw)
        if self.logger:
            try:
                self.logger.write({"agent": "baseline", "session_id": session_id, "input": text if isinstance(text, str) else repr(text),
                                   **result.to_dict()})
            except OSError as exc:  # logging must never break the reply
                print(f"[baseline] warning: could not write log: {exc}", file=sys.stderr)
        return result


def main(argv: Optional[list[str]] = None) -> int:
    from .config import VAR_DIR
    agent = BaselineAgent(VAR_DIR / "baseline" / "baseline_cli.jsonl")
    print("BridgeWay baseline bot (rules only). Type 'quit' to exit.")
    while True:
        try:
            text = input("you> ")
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        if text.strip().lower() in {"quit", "exit", "/quit"}:
            return 0
        res = agent.respond(text)
        print(f"bot> {res.response}   [intent={res.intent}, template={res.template_id}]")


if __name__ == "__main__":
    raise SystemExit(main())
