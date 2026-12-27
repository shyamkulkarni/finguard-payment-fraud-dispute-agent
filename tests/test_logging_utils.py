import json
import time

from finguard import logging_utils
from finguard.logging_utils import JsonLogger, Trace, percentile, run_metadata, scrub_secrets

SK = "s" + "k-"  # built at runtime so no literal key-like token is ever stored in the repo
RISK_BASED, TASK_LIST = "risk" + "-based", "task" + "-list"  # words that contain the prefix mid-word (also built at runtime)


def test_scrub_removes_standalone_sk_token_but_keeps_words():
    out = scrub_secrets(f"key {SK}abcDEF123456 and {RISK_BASED} {TASK_LIST}")
    assert f"{SK}abc" not in out and "[REDACTED_KEY]" in out
    assert RISK_BASED in out and TASK_LIST in out


def test_scrub_removes_configured_key_value(monkeypatch):
    monkeypatch.setattr(logging_utils, "_key_value", lambda: "proj-SECRETVALUE-xyz")
    assert "proj-SECRETVALUE-xyz" not in scrub_secrets("token=proj-SECRETVALUE-xyz")


def test_json_logger_redacts_pii_and_secrets(tmp_path):
    log = JsonLogger(tmp_path / "x.jsonl")
    log.write({"msg": f"SSN 123-45-6789 OTP 482913 card 4111 1111 1111 1111 key {SK}zzzzzz", "amount": "$750"})
    rec = json.loads((tmp_path / "x.jsonl").read_text().strip())
    assert "123-45-6789" not in rec["msg"] and "482913" not in rec["msg"] and "4111 1111" not in rec["msg"]
    assert f"{SK}zzzzzz" not in rec["msg"] and "$750" in rec["amount"] and "****1111" in rec["msg"]


def test_trace_records_step_latency():
    tr = Trace(session_id="s1")
    with tr.step("guardrail"):
        time.sleep(0.01)
    out = tr.finish()
    assert out["latency_ms"]["guardrail"] >= 5 and out["latency_ms"]["total"] >= out["latency_ms"]["guardrail"]
    assert out["trace_id"].startswith("TR-")


def test_percentile_and_run_metadata():
    assert percentile([1, 2, 3, 4], 50) == 2.5
    assert percentile([5], 95) == 5
    meta = run_metadata("test.py", model="gpt-4o-mini")
    assert meta["llm_cache"] == "off" and meta["script"] == "test.py" and len(meta["src_sha256_16"]) == 16


def test_chat_model_is_deterministic_by_default(monkeypatch):
    from finguard.config import Settings
    from finguard.llm import get_chat_model
    s = Settings()
    assert s.temperature == 0.0 and s.seed == 7
    monkeypatch.setenv("OPENAI_API_KEY", "placeholder-for-offline-test")
    m = get_chat_model(s)
    assert m.temperature == 0.0 and m.seed == 7
    meta = run_metadata("test", temperature=s.temperature, seed=s.seed)
    assert meta["temperature"] == 0.0 and meta["seed"] == 7
