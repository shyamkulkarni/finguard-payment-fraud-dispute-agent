"""Paths, settings, fixed clock and API-key loading.

The API key is only ever read from the environment / project .env and is never
printed or logged (see logging_utils.scrub_secrets).
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field, replace
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any, Optional

from .errors import ConfigError

ROOT: Path = Path(__file__).resolve().parents[2]
DATA_DIR: Path = ROOT / "data"
KB_DIR: Path = DATA_DIR / "kb"
EVAL_DIR: Path = DATA_DIR / "eval"
EVIDENCE_DIR: Path = ROOT / "evidence"
CHROMA_DIR: Path = ROOT / "vectorstore"
VAR_DIR: Path = ROOT / "var"
PROMPTS_DIR: Path = Path(__file__).resolve().parent / "prompts"

# Fixed "today" so every countdown / eligibility result is deterministic.
FIXED_TODAY: date = date(2026, 10, 19)

FAULTS = ("invalid_api_key", "llm_timeout", "tool_exception", "missing_vector_store")
MODES = ("llm_only", "rag", "full")
PLACEHOLDER_KEYS = {"", "your-openai-api-key-here"}
INVALID_DEMO_KEY = "invalid-demo-key-000"


@dataclass
class Settings:
    model: str = "gpt-4o-mini"
    embed_model: str = "text-embedding-3-small"
    # Temperature 0 plus a fixed seed: OpenAI then returns (best-effort) the same answer for the same request, which is
    # what the repeat-consistency metric measures. The seed is sent with every chat call (llm.get_chat_model).
    temperature: float = 0.0
    seed: Optional[int] = 7
    llm_timeout_s: float = 30.0
    max_retries: int = 1
    var_dir: Path = VAR_DIR
    chroma_dir: Path = CHROMA_DIR
    collection: str = "finguard_kb"
    prompt_version: str = "v3"
    mode: str = "full"
    guardrails_enabled: bool = True
    output_checks_enabled: bool = True
    use_metadata_filter: bool = True
    memory_enabled: bool = True
    adaptation_enabled: bool = True
    planner_llm_enabled: bool = True   # LLM decomposition step for compound (multi-rail) requests, full mode only
    planner_prefetch: bool = True      # full mode: run the plan's read-only fact steps before the first model call
    retrieval_k: int = 4
    # Calibrated in Phase 4 (evidence/phase4_rag/threshold_calibration.md): midpoint of the zero-false-"no policy" interval.
    relevance_threshold: float = 0.441
    chunk_size: int = 800
    chunk_overlap: int = 120
    max_llm_iterations: int = 4
    # Per-turn tool budget (loop safeguard). The planner's fact-gathering calls count against it: a two-rail case uses up
    # to 8 (lookup + eligibility + deadline + policy search per rail), leaving room for the model's own calls.
    max_tool_calls: int = 12
    memory_window: int = 6
    memory_ttl_days: int = 30
    fault: Optional[str] = None
    api_host: str = "127.0.0.1"
    api_port: int = 8765
    today: date = field(default_factory=lambda: FIXED_TODAY)

    def __post_init__(self) -> None:
        self.var_dir = Path(self.var_dir)
        self.chroma_dir = Path(self.chroma_dir)
        if self.mode not in MODES:
            raise ConfigError(f"unknown mode {self.mode!r}; expected one of {MODES}")
        if self.fault is not None and self.fault not in FAULTS:
            raise ConfigError(f"unknown fault {self.fault!r}; expected one of {FAULTS}")
        if not 0.0 <= self.temperature <= 0.2:
            raise ConfigError("temperature must stay within 0.0–0.2 for this project")

    def with_(self, **changes: Any) -> "Settings":
        return replace(self, **changes)


def _load_env() -> None:
    try:
        from dotenv import load_dotenv
    except ImportError:  # pragma: no cover - dependency is pinned
        return
    load_dotenv(ROOT / ".env", override=False)


def api_key_present() -> bool:
    """True if a non-placeholder key is configured (never returns the key)."""
    _load_env()
    return os.environ.get("OPENAI_API_KEY", "").strip() not in PLACEHOLDER_KEYS


def get_api_key(settings: Optional[Settings] = None) -> str:
    """Return the OpenAI key. Raises ConfigError if missing. Never log the result."""
    if settings is not None and settings.fault == "invalid_api_key":
        return INVALID_DEMO_KEY
    _load_env()
    key = os.environ.get("OPENAI_API_KEY", "").strip()
    if key in PLACEHOLDER_KEYS:
        raise ConfigError("OPENAI_API_KEY is not configured (copy .env.example to .env)")
    return key


@lru_cache(maxsize=None)
def _load_json_cached(path_str: str) -> Any:
    path = Path(path_str)
    try:
        with path.open(encoding="utf-8") as fh:
            return json.load(fh)
    except FileNotFoundError as exc:
        raise ConfigError(f"data file not found: {path.relative_to(ROOT)}") from exc
    except json.JSONDecodeError as exc:
        raise ConfigError(f"invalid JSON in {path.name}: {exc}") from exc


def load_json(name: str) -> Any:
    """Load a JSON file from data/ (cached; treat the result as read-only)."""
    return _load_json_cached(str(DATA_DIR / name))
