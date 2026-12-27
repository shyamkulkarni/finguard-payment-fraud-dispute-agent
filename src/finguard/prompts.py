"""Versioned system prompts (src/finguard/prompts/*.md, YAML front-matter + body)."""

from __future__ import annotations

import re
from datetime import date
from functools import lru_cache

from .config import PROMPTS_DIR
from .errors import ConfigError

PROMPT_FILES = {"v1": "v1_naive.md", "v2": "v2_role_rules.md", "v3": "v3_structured.md"}


@lru_cache(maxsize=None)
def _load(version: str) -> tuple[dict, str]:
    import yaml
    fname = PROMPT_FILES.get(version)
    if fname is None:
        raise ConfigError(f"unknown prompt version {version!r}; expected one of {sorted(PROMPT_FILES)}")
    text = (PROMPTS_DIR / fname).read_text(encoding="utf-8")
    _, fm, body = text.split("---", 2)
    return yaml.safe_load(fm) or {}, body.strip()


def prompt_meta(version: str) -> dict:
    return dict(_load(version)[0])


def load_prompt(version: str) -> str:
    return _load(version)[1]


_TOOLS = re.compile(r"<!-- tools:start -->\n(.*?)<!-- tools:end -->\n", re.S)
_NOTOOLS = re.compile(r"<!-- notools: (.*?) -->", re.S)


def render_system_prompt(version: str, plan: str = "", adaptation: str = "", today: date | None = None,
                         tools_available: bool = True, customer_context: str = "") -> str:
    """Fill slots. Tool instructions are included only when tools are actually bound to the model.
    `customer_context` (rag / full modes only) states where the signed-in customer holds accounts."""
    from .config import FIXED_TODAY
    body = load_prompt(version)
    notools = _NOTOOLS.search(body)
    body = _NOTOOLS.sub("", body)
    body = _TOOLS.sub((lambda m: m.group(1)) if tools_available else (lambda m: (notools.group(1).strip() + "\n") if notools else ""), body)
    out = (body.replace("{today}", (today or FIXED_TODAY).isoformat())
               .replace("{plan}", plan.strip() or "No plan yet — follow the reasoning steps.")
               .replace("{adaptation}", adaptation.strip()))
    if customer_context.strip():
        out += "\n\n# Customer context\n" + customer_context.strip()
    return out


def customer_context_text(countries: set[str] | list[str]) -> str:
    """Jurisdiction context for rag / full answers: the customer's own account countries decide which rules can apply."""
    names = {"US": "the US", "IN": "India"}
    cs = [c for c in ("US", "IN") if c in set(countries)]
    if not cs:
        return ""
    if len(cs) == 1:
        return (f"The signed-in customer holds accounts in: {names[cs[0]]} only. Apply only that country's "
                f"BridgeWay rules; if the customer quotes another country's rule, say it does not apply to their account.")
    return ("The signed-in customer holds accounts in: the US and India. Apply each payment's own country's BridgeWay rules "
            "(US rules for card, ACH, Zelle and wire; India rules for UPI and IMPS) and never mix them.")
