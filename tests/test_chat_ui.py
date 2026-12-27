"""Browser chat UI (GET /ui, GET / -> /ui) and POST /reset — offline (scripted model, temp var dir)."""
import base64
import hashlib
import json
import re

from fastapi.testclient import TestClient

from fakes import ScriptedChatModel, ai_text, ai_tool_call
from finguard.agent import FinGuardAgent
from finguard.api import CHAT_UI_PATH, create_app
from finguard.config import load_json
from finguard.feedback import REASON_TAGS

HEADER = "FinGuard — Cross-Border Payment Fraud &amp; Dispute Agent · BridgeWay Bank (synthetic demo)"
FOOTER = "Local demo only — no authentication; bound to 127.0.0.1"


def _app(tmp_settings):
    def factory(cid):
        return FinGuardAgent(tmp_settings, cid, llm=ScriptedChatModel(responses=[
            ai_tool_call("lookup_transactions", {"txn_id": "TXN-US-0003", "reason": "verify"}, "c1"),
            ai_text("TXN-US-0003 is a $1,249.99 debit card charge. Report it to BridgeWay by 2026-10-20.")]))
    return create_app(tmp_settings, agent_factory=factory)


def _script(html: str) -> str:
    blocks = re.findall(r"<script>(.*?)</script>", html, flags=re.S)
    assert len(blocks) == 1
    return blocks[0]


def test_ui_served_with_header_footer_and_strict_csp(tmp_settings):
    with TestClient(_app(tmp_settings)) as c:
        r = c.get("/ui")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/html")
    html = r.text
    assert HEADER in html and FOOTER in html
    csp = r.headers["content-security-policy"]
    assert "default-src 'none'" in csp and "connect-src 'self'" in csp and "frame-ancestors 'none'" in csp
    assert "unsafe-inline" not in csp and "unsafe-eval" not in csp
    digest = base64.b64encode(hashlib.sha256(_script(html).encode("utf-8")).digest()).decode()
    assert f"'sha256-{digest}'" in csp  # the inline script the browser sees is exactly the one the CSP pins
    assert r.headers["x-content-type-options"] == "nosniff"


def test_root_redirects_to_ui(tmp_settings):
    with TestClient(_app(tmp_settings)) as c:
        r = c.get("/", follow_redirects=False)
    assert r.status_code in (302, 307) and r.headers["location"] == "/ui"


def test_page_loads_no_external_resources():
    html = CHAT_UI_PATH.read_text(encoding="utf-8")
    assert "http://" not in html and "https://" not in html and "//cdn" not in html
    assert not re.search(r"<script[^>]*\bsrc=", html) and not re.search(r"<link[^>]*stylesheet", html)
    assert "@import" not in html and "url(" not in html


def test_page_js_never_parses_model_output_as_html():
    js = _script(CHAT_UI_PATH.read_text(encoding="utf-8"))
    for sink in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval(", "new Function"):
        assert sink not in js, sink
    assert "createTextNode" in js and "textContent" in js
    assert "OPENAI" not in js and "api_key" not in js.lower()
    # same-origin fetches only, to the app's own routes
    assert set(re.findall(r'postJSON\("([^"]+)"', js)) == {"/chat", "/feedback", "/reset"}


def test_page_controls_match_api_contract():
    html = CHAT_UI_PATH.read_text(encoding="utf-8")
    for tag in REASON_TAGS:
        assert f'"{tag}"' in html
    for cust in load_json("accounts.json")["customers"]:
        assert f'value="{cust["customer_id"]}"' in html
    assert 'aria-live="polite"' in html and '<label for="composer-input"' in html.replace(' class="sr-only"', "")
    assert 'maxlength="4000"' in html and "randomUUID" in html


def test_reset_route_clears_session_memory(tmp_settings):
    with TestClient(_app(tmp_settings)) as c:
        body = c.post("/chat", json={"session_id": "ui-1", "customer_id": "CUST-001",
                                     "message": "I didn't make the $1,249.99 debit card charge TXN-US-0003."}).json()
        assert body["error"] is None
        mem = tmp_settings.var_dir / "memory"
        assert any(mem.rglob("*.json"))
        first = c.post("/reset", json={"session_id": "ui-1", "customer_id": "CUST-001"})
        second = c.post("/reset", json={"session_id": "ui-1", "customer_id": "CUST-001"})
        assert c.post("/reset", json={"session_id": "ui-1", "customer_id": "CUST-999"}).status_code == 404
        assert c.post("/reset", json={"session_id": "bad id!", "customer_id": "CUST-001"}).status_code == 422
    assert first.status_code == 200 and first.json() == {"reset": True, "session_id": "ui-1", "existed": True}
    assert second.json()["existed"] is False


def test_docs_still_served_and_reset_in_schema(tmp_settings):
    with TestClient(_app(tmp_settings)) as c:
        assert c.get("/docs").status_code == 200
        paths = json.loads(c.get("/openapi.json").text)["paths"]
    assert {"/chat", "/feedback", "/reset", "/health", "/metrics"} <= set(paths) and "/ui" not in paths


def test_ui_is_behind_loopback_guard(tmp_settings):
    with TestClient(_app(tmp_settings), client=("10.20.30.40", 50000)) as c:
        assert c.get("/ui").status_code == 403
        assert c.post("/reset", json={"session_id": "x", "customer_id": "CUST-001"}).status_code == 403
