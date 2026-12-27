"""Per-turn case state shared by the tools, escalation policy and output checks."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass
class CaseState:
    customer_id: str
    language: str = "en"
    txns: dict[str, dict] = field(default_factory=dict)          # verified via lookup_transactions (evidence)
    focus_ids: set[str] = field(default_factory=set)             # the transactions this case is actually about
    signal_amounts: set[float] = field(default_factory=set)      # amounts the customer mentioned
    not_found_ids: set[str] = field(default_factory=set)
    access_denied: bool = False
    rails: set[str] = field(default_factory=set)
    countries: set[str] = field(default_factory=set)
    authorization: dict[str, str] = field(default_factory=dict)   # rail → unauthorized|authorized|unknown
    eligibility: list[dict] = field(default_factory=list)
    deadlines: list[dict] = field(default_factory=list)
    scam: list[dict] = field(default_factory=list)
    general_rules: list[dict] = field(default_factory=list)       # rail reporting windows returned without a txn date
    retrieved: list[Any] = field(default_factory=list)           # retrieval.Hit
    no_policy: bool = False
    no_policy_explicit: bool = False                             # the uncovered-topics section ranked first
    policy_found: bool = False                                   # any search returned relevant policy
    tickets: list[dict] = field(default_factory=list)
    red_flags: list[str] = field(default_factory=list)
    guardrail_triggers: list[str] = field(default_factory=list)
    planner_triggers: list[str] = field(default_factory=list)    # e.g. authorization_unclear_after_clarify, repeated_negative_feedback
    open_questions: list[str] = field(default_factory=list)
    user_text: str = ""                                          # redacted
    pasted_original: list[str] = field(default_factory=list)     # NEVER logged; used only by assess_scam_risk
    vulnerable: bool = False
    fraud_context: bool = False
    system_failure: Optional[str] = None
