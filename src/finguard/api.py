"""Local FastAPI app: POST /chat, POST /feedback, POST /reset, GET /health, GET /metrics, GET /ui (browser chat), GET / -> /ui.

Deployment assumptions (local demo only):
- Binds 127.0.0.1 ONLY. `run_server` refuses any other host, and a middleware rejects (403) any request whose client
  address is not loopback, so the app stays private even if someone starts it with a wider --host by mistake.
- No user authentication: `customer_id` in the request stands in for the authenticated session of a synthetic demo
  customer. Production would put bank SSO / customer auth, rate limiting, a secrets manager and an audit store in front.
- Every request gets a structured, PII-redacted JSON log line (var/logs/api.jsonl) with trace id, status, latency.
- GET /ui serves one self-contained page (static/chat.html: inline CSS/JS, no external resources) under a strict
  Content-Security-Policy that pins the inline script/style by SHA-256 and allows same-origin fetch only.
"""

from __future__ import annotations

import base64
import hashlib
import ipaddress
import re
import os
import threading
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Callable, Optional

from pydantic import BaseModel, Field, field_validator

from .config import Settings, api_key_present, load_json
from .feedback import REASON_TAGS
from .logging_utils import JsonLogger, percentile

LOOPBACK_HOST = "127.0.0.1"
VAR_DIR_ENV = "FINGUARD_VAR_DIR"
CHAT_UI_PATH = Path(__file__).resolve().parent / "static" / "chat.html"


def _csp_for(html: str) -> str:
    """CSP for the chat page: nothing external; only the page's own inline <script>/<style> blocks (by hash) may run."""
    def hashes(tag: str) -> str:
        blocks = re.findall(rf"<{tag}>(.*?)</{tag}>", html, flags=re.S)
        return " ".join("'sha256-" + base64.b64encode(hashlib.sha256(b.encode("utf-8")).digest()).decode() + "'" for b in blocks)
    return (f"default-src 'none'; script-src {hashes('script')}; style-src {hashes('style')}; connect-src 'self'; "
            "img-src 'self' data:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")


class ChatRequest(BaseModel):
    session_id: str = Field(..., min_length=1, max_length=80, pattern=r"^[A-Za-z0-9._\-]+$")
    customer_id: str = Field(..., pattern=r"^CUST-\d{3}$")
    message: str = Field(..., min_length=1, max_length=4000)


class ResetRequest(BaseModel):
    session_id: str = Field(..., min_length=1, max_length=80, pattern=r"^[A-Za-z0-9._\-]+$")
    customer_id: str = Field(..., pattern=r"^CUST-\d{3}$")


class FeedbackRequest(BaseModel):
    session_id: str = Field(..., min_length=1, max_length=80, pattern=r"^[A-Za-z0-9._\-]+$")
    trace_id: str = Field(..., min_length=3, max_length=40)
    rating: int
    reason_tags: list[str] = Field(default_factory=list, max_length=4)
    comment: Optional[str] = Field(None, max_length=500)

    @field_validator("rating")
    @classmethod
    def _r(cls, v: int) -> int:
        if v not in (-1, 1):
            raise ValueError("rating must be -1 or 1")
        return v

    @field_validator("reason_tags")
    @classmethod
    def _t(cls, v: list[str]) -> list[str]:
        bad = [t for t in v if t not in REASON_TAGS]
        if bad:
            raise ValueError(f"unknown reason tags {bad}; allowed {list(REASON_TAGS)}")
        return v


class MetricsRegistry:
    """In-process counters + latency samples (reset on restart; the JSON logs are the durable record)."""

    def __init__(self):
        self.lock = threading.Lock()
        self.requests = Counter()
        self.status = Counter()
        self.errors = Counter()
        self.refusals = 0
        self.escalations = 0
        self.feedback = Counter()
        self.latency: dict[str, list[float]] = defaultdict(list)
        self.tokens = 0

    def observe_chat(self, r) -> None:
        with self.lock:
            if r.error:
                self.errors[r.error] += 1
            if getattr(r, "degraded", None):
                self.errors["degraded:" + r.degraded] += 1
            self.refusals += int(r.refused)
            self.escalations += int(r.escalated)
            self.tokens += int((r.tokens or {}).get("total_tokens", 0))
            for step, ms in (r.latency_ms or {}).items():
                self.latency["agent." + step].append(float(ms))

    def observe_http(self, path: str, status: int, ms: float) -> None:
        with self.lock:
            self.requests[path] += 1
            self.status[str(status)] += 1
            self.latency["http." + path].append(ms)
            if status >= 500:
                self.errors["http_5xx"] += 1

    def snapshot(self) -> dict:
        with self.lock:
            chats = self.requests.get("/chat", 0)
            lat = {k: {"n": len(v), "p50_ms": round(percentile(v, 50), 1), "p95_ms": round(percentile(v, 95), 1)}
                   for k, v in sorted(self.latency.items()) if v}
            return {"requests": dict(self.requests), "status_codes": dict(self.status), "errors_by_type": dict(self.errors),
                    "chat_error_rate": round(sum(v for k, v in self.errors.items() if k != "http_5xx" and not k.startswith("degraded:")) / chats, 3) if chats else 0.0,
                    "refusals": self.refusals, "escalations": self.escalations, "feedback": dict(self.feedback),
                    "total_tokens": self.tokens, "latency": lat}


def _is_loopback(host: Optional[str]) -> bool:
    if host in ("testclient", "localhost"):  # Starlette TestClient (in-process) / name form
        return True
    try:
        return ipaddress.ip_address(host or "").is_loopback
    except ValueError:
        return False


def create_app(settings: Optional[Settings] = None, agent_factory: Optional[Callable[[str], object]] = None):
    from fastapi import FastAPI, HTTPException, Request
    from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

    from .agent import FinGuardAgent, fallback_response

    if settings is None:
        var = os.environ.get(VAR_DIR_ENV)
        settings = Settings(var_dir=Path(var)) if var else Settings()
    app = FastAPI(title="FinGuard — Cross-Border Payment Fraud & Dispute Agent (BridgeWay Bank, synthetic demo)",
                  # Interactive Swagger UI for local browser testing; safe because the server binds 127.0.0.1 only.
                  version="1.0.0", docs_url="/docs", redoc_url=None, openapi_url="/openapi.json")
    metrics = MetricsRegistry()
    log = JsonLogger(Path(settings.var_dir) / "logs" / "api.jsonl")
    customers = {c["customer_id"] for c in load_json("accounts.json")["customers"]}
    agents: dict[str, object] = {}
    lock = threading.Lock()
    factory = agent_factory or (lambda cid: FinGuardAgent(settings, customer_id=cid))
    app.state.metrics, app.state.settings = metrics, settings

    def agent_for(cid: str):
        with lock:
            if cid not in agents:
                agents[cid] = factory(cid)
            return agents[cid]

    @app.middleware("http")
    async def loopback_and_log(request: Request, call_next):
        t0 = time.perf_counter()
        client = request.client.host if request.client else None
        if not _is_loopback(client):  # fail closed: this demo has no auth, so it only serves the local machine
            resp = JSONResponse({"error": "forbidden", "detail": "FinGuard demo API only serves loopback clients"}, status_code=403)
        else:
            try:
                resp = await call_next(request)
            except Exception as exc:  # noqa: BLE001 - never leak a stack trace to the client
                log.write({"event": "http_error", "path": request.url.path, "error_type": type(exc).__name__})
                resp = JSONResponse({"error": "internal_error", "text": fallback_response("en")}, status_code=500)
        ms = round((time.perf_counter() - t0) * 1000, 2)
        metrics.observe_http(request.url.path, resp.status_code, ms)
        log.write({"event": "http", "method": request.method, "path": request.url.path, "status": resp.status_code,
                   "latency_ms": ms, "trace_id": resp.headers.get("x-trace-id")})
        return resp

    @app.post("/chat")
    def chat(req: ChatRequest):
        if req.customer_id not in customers:
            raise HTTPException(status_code=404, detail="unknown demo customer")
        r = agent_for(req.customer_id).handle(req.message, session_id=req.session_id)
        metrics.observe_chat(r)
        body = {"trace_id": r.trace_id, "session_id": req.session_id, "text": r.text, "refused": r.refused, "escalated": r.escalated,
                "ticket_id": r.ticket_id, "priority": r.priority, "citations": r.citations,
                "clarifying_questions": r.clarifying_questions, "error": r.error, "degraded": r.degraded, "latency_ms": r.latency_ms,
                "tokens": r.tokens, "tools": [t["name"] for t in r.tool_calls]}
        return JSONResponse(body, headers={"x-trace-id": r.trace_id})

    @app.post("/feedback")
    def feedback(req: FeedbackRequest):
        agent = None
        with lock:
            for a in agents.values():
                if a.feedback.turn(req.trace_id):
                    agent = a
                    break
        if agent is None:
            raise HTTPException(status_code=404, detail="unknown trace_id")
        try:
            rec = agent.record_feedback(req.session_id, req.trace_id, req.rating, req.reason_tags, req.comment or "")
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        metrics.feedback["up" if req.rating > 0 else "down"] += 1
        return {"recorded": True, "intent": rec["intent"], "was_refusal": rec["was_refusal"], "changes": rec["changes"],
                "ignored_signals": rec["ignored_signals"], "adaptation_after": rec["adaptation_after"]}

    @app.get("/health")
    def health():
        from .retrieval import MANIFEST_NAME
        checks = {}
        try:
            load_json("policy_params.json"), load_json("transactions.json")
            checks["policy_and_data_files"] = "ok"
        except Exception as exc:  # noqa: BLE001
            checks["policy_and_data_files"] = f"error: {type(exc).__name__}"
        manifest = Path(settings.chroma_dir) / MANIFEST_NAME
        checks["kb_manifest"] = "ok" if manifest.exists() else "missing (run ingest)"
        if not manifest.exists():  # never open (and thereby create) a store that was not ingested
            checks["vector_store"] = "unavailable: no ingest manifest"
        else:
            try:
                import chromadb
                n = chromadb.PersistentClient(path=str(settings.chroma_dir)).get_collection(settings.collection).count()
                checks["vector_store"] = f"ok ({n} chunks)" if n else "empty"
            except Exception as exc:  # noqa: BLE001
                checks["vector_store"] = f"unavailable: {type(exc).__name__}"
        checks["api_key_present"] = api_key_present()  # boolean only — the key itself is never returned
        ok = checks["policy_and_data_files"] == "ok" and checks["vector_store"].startswith("ok") and checks["api_key_present"]
        return {"status": "ok" if ok else "degraded", "bind": LOOPBACK_HOST, "auth": "none (local demo only)",
                "model": settings.model, "checks": checks}

    @app.get("/metrics")
    def get_metrics():
        return metrics.snapshot()

    @app.post("/reset")
    def reset(req: ResetRequest):
        """Delete a session's memory (same call the CLI `/reset` command makes via FinGuardAgent.reset)."""
        if req.customer_id not in customers:
            raise HTTPException(status_code=404, detail="unknown demo customer")
        existed = agent_for(req.customer_id).reset(req.session_id)
        return {"reset": True, "session_id": req.session_id, "existed": existed}

    chat_html = CHAT_UI_PATH.read_text(encoding="utf-8")
    ui_headers = {"Content-Security-Policy": _csp_for(chat_html), "X-Content-Type-Options": "nosniff",
                  "Referrer-Policy": "no-referrer", "X-Frame-Options": "DENY", "Cache-Control": "no-store"}

    @app.get("/ui", response_class=HTMLResponse, include_in_schema=False)
    def chat_ui():
        return HTMLResponse(chat_html, headers=ui_headers)

    @app.get("/", include_in_schema=False)
    def root():
        return RedirectResponse("/ui", status_code=307)

    return app


def run_server(settings: Optional[Settings] = None) -> None:
    import uvicorn
    s = settings or Settings()
    if s.api_host != LOOPBACK_HOST:
        raise SystemExit(f"refusing to bind {s.api_host!r}: the FinGuard demo API binds {LOOPBACK_HOST} only (no auth)")
    uvicorn.run(create_app(s), host=LOOPBACK_HOST, port=s.api_port, log_level="info")


def __getattr__(name: str):
    """`uvicorn finguard.api:app` support without building the app at import time (tests import this module)."""
    if name == "app":
        return create_app()
    raise AttributeError(name)
