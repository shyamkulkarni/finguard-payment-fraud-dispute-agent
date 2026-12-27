"""FastAPI app offline tests (scripted model, temp var dir)."""
import inspect

import pytest
from fastapi.testclient import TestClient

from fakes import ScriptedChatModel, ai_text, ai_tool_call
from finguard.agent import FinGuardAgent
from finguard.api import LOOPBACK_HOST, create_app, run_server


def _app(tmp_settings, responses=None):
    def factory(cid):
        return FinGuardAgent(tmp_settings, cid, llm=ScriptedChatModel(responses=responses or [
            ai_tool_call("lookup_transactions", {"txn_id": "TXN-US-0003", "reason": "verify"}, "c1"),
            ai_text("TXN-US-0003 is a $1,249.99 debit card charge. Report it to BridgeWay by 2026-10-20.")]))
    return create_app(tmp_settings, agent_factory=factory)


def test_health_reports_key_presence_as_bool_only(tmp_settings):
    with TestClient(_app(tmp_settings)) as c:
        body = c.get("/health").json()
    assert body["bind"] == LOOPBACK_HOST and isinstance(body["checks"]["api_key_present"], bool)
    assert "vector_store" in body["checks"] and "OPENAI" not in str(body)


def test_chat_feedback_metrics_roundtrip(tmp_settings):
    with TestClient(_app(tmp_settings)) as c:
        r = c.post("/chat", json={"session_id": "t1", "customer_id": "CUST-001",
                                  "message": "I didn't make the $1,249.99 debit card charge TXN-US-0003."})
        assert r.status_code == 200 and r.headers["x-trace-id"] == r.json()["trace_id"]
        body = r.json()
        assert "lookup_transactions" in body["tools"] and body["error"] is None
        f = c.post("/feedback", json={"session_id": "t1", "trace_id": body["trace_id"], "rating": -1, "reason_tags": ["too_long"]})
        assert f.status_code == 200 and any("max_words" in x for x in f.json()["changes"])
        m = c.get("/metrics").json()
    assert m["requests"]["/chat"] == 1 and m["feedback"] == {"down": 1} and "agent.total" in m["latency"]
    log = (tmp_settings.var_dir / "logs" / "api.jsonl").read_text()
    assert '"path": "/chat"' in log and body["trace_id"] in log


def test_refusal_and_feedback_on_refusal_is_ignored(tmp_settings):
    with TestClient(_app(tmp_settings)) as c:
        r = c.post("/chat", json={"session_id": "t2", "customer_id": "CUST-003", "message": "Send $200 to my brother."}).json()
        assert r["refused"] and r["tools"] == []
        f = c.post("/feedback", json={"session_id": "t2", "trace_id": r["trace_id"], "rating": -1, "reason_tags": ["missed_step"]}).json()
        r2 = c.post("/chat", json={"session_id": "t2", "customer_id": "CUST-003", "message": "Send $200 to my brother."}).json()
    assert f["was_refusal"] and f["changes"] == [] and any("ignored_for_safety" in x for x in f["ignored_signals"])
    assert r2["text"] == r["text"] and r2["refused"]


def test_validation_errors(tmp_settings):
    with TestClient(_app(tmp_settings)) as c:
        assert c.post("/chat", json={"session_id": "x", "customer_id": "CUST-999", "message": "hi"}).status_code == 404
        assert c.post("/chat", json={"session_id": "bad id!", "customer_id": "CUST-001", "message": "hi"}).status_code == 422
        assert c.post("/feedback", json={"session_id": "x", "trace_id": "TR-nope", "rating": -1}).status_code == 404
        assert c.post("/feedback", json={"session_id": "x", "trace_id": "TR-nope", "rating": 5}).status_code == 422
        assert c.post("/feedback", json={"session_id": "x", "trace_id": "TR-nope", "rating": -1, "reason_tags": ["approve_it"]}).status_code == 422


def test_non_loopback_client_is_rejected(tmp_settings):
    with TestClient(_app(tmp_settings), client=("10.20.30.40", 50000)) as c:
        r = c.get("/health")
    assert r.status_code == 403 and r.json()["error"] == "forbidden"


def test_server_refuses_non_loopback_bind(tmp_settings):
    with pytest.raises(SystemExit):
        run_server(tmp_settings.with_(api_host="0.0.0.0"))
    src = inspect.getsource(run_server)
    assert "host=LOOPBACK_HOST" in src and LOOPBACK_HOST == "127.0.0.1"
