"""Typed exceptions used across FinGuard so failures can be mapped to safe fallbacks."""


class FinGuardError(Exception):
    """Base class for all FinGuard errors."""


class ConfigError(FinGuardError):
    """Missing/invalid configuration (e.g. no API key)."""


class VectorStoreUnavailable(FinGuardError):
    """The persisted Chroma store or ingest manifest is missing/unreadable."""


class ToolInputError(FinGuardError):
    """Tool arguments are missing or inconsistent."""


class ToolAccessDenied(FinGuardError):
    """A tool call tried to reach data outside the authenticated customer's scope."""


class LoopDetected(FinGuardError):
    """The same tool call was repeated or the tool budget was exhausted."""


class GuardrailViolation(FinGuardError):
    """A request was blocked by a deterministic guardrail."""
