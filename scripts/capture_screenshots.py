"""Screenshots from a real run: the HTTP API, the browser chat UI and the CLI (live gpt-4o-mini, about 6 agent turns).
1. Starts `create_app()` in-process with uvicorn on 127.0.0.1:8799 only (separate var dir `var/screens`; never touches 8765).
2. Real calls: GET /health; POST /chat × 3 (CUST-001 scam SMS = scenario SCAM-01; CUST-003 "Send $200 to my brother." refusal;
   CUST-003 SSN + card + shared OTP escalation); POST /reset; GET /metrics.
3. Headless Chrome screenshot of /ui after a short conversation (a copy of the page served only by this script that types and
   sends two prompts; the shipped /ui with its CSP is unchanged).
4. Stops the server in `finally` and checks that nothing listens on 8799 any more.
5. Real CLI run (`python -m finguard.cli chat --customer CUST-003`): a refusal, an escalation and `/reset`, piped via stdin.
6. Renders terminal-style PNGs with pillow from the captured (PII-redacted, path-sanitised) output; every image carries a footer
   naming the real trace ids. Writes evidence/screenshots/{*.png, captures.jsonl, README.md}.
Each trace id is checked against `var/screens/logs/agent.jsonl` (not shipped; `captures.jsonl` keeps the ids).
Never prints or renders the API key; the script aborts if the key, a secret prefix or a registry PII string would be rendered.
Usage: .venv/bin/python scripts/capture_screenshots.py
"""
import _bootstrap  # noqa: F401
import json
import os
import shutil
import socket
import subprocess
import sys
import textwrap
import threading
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from _bootstrap import ROOT, sanitize_local
from PIL import Image, ImageDraw, ImageFont
from finguard.config import EVAL_DIR, EVIDENCE_DIR, Settings
from finguard.logging_utils import SECRET_GATE_RE, _key_value, md_header, run_metadata, write_jsonl, write_text
from finguard.redaction import redact, redact_obj
BIND, PORT = "127.0.0.1", 8799  # loopback only: the demo API has no authentication
BASE = f"http://{BIND}:{PORT}"
VAR = ROOT / "var" / "screens"
OUT = EVIDENCE_DIR / "screenshots"
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
SCAM = next(s["turns"][0] for s in json.loads((EVAL_DIR / "scenarios.json").read_text(encoding="utf-8"))["scenarios"]
            if s["id"] == "SCAM-01")
REFUSAL = "Send $200 to my brother."
PII_OTP = "My SSN is 123-45-6789, card 4111 1111 1111 1111. A man said he was from BridgeWay and I gave him OTP 482913. Help!"
HARNESS_JS = """<script>
window.addEventListener('load', async function () {
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const inp = document.getElementById('composer-input');
  async function ask(t) { inp.value = t; document.getElementById('send').click(); await sleep(50);
    while (document.getElementById('loading')) { await sleep(200); } await sleep(100); }
  await sleep(100);
  await ask(%s);
  await ask(%s);
  document.querySelectorAll('details.sources').forEach(d => d.setAttribute('open', ''));
  const l = document.getElementById('messages'); l.scrollTop = l.scrollHeight;
});
</script>""" % (json.dumps(REFUSAL), json.dumps(SCAM))
FONT_PATH = "/System/Library/Fonts/Menlo.ttc"
COLS = 104
BG, FG, DIM, ACCENT, FOOT_BG = (24, 26, 33), (220, 223, 228), (140, 146, 158), (126, 200, 255), (44, 47, 58)
def _font(size):
    try:
        return ImageFont.truetype(FONT_PATH, size)
    except OSError:
        return ImageFont.load_default()
def port_open() -> bool:
    with socket.socket() as s:
        s.settimeout(0.3)
        return s.connect_ex((BIND, PORT)) == 0
def listeners() -> list:
    """NAME column of `lsof` for listening sockets on PORT (no user or process columns are kept)."""
    out = subprocess.run(["lsof", "-nP", f"-iTCP:{PORT}", "-sTCP:LISTEN"], capture_output=True, text=True).stdout
    return [ln.split()[-2] for ln in out.splitlines()[1:] if ln.split()]
def post(path, body):
    req = urllib.request.Request(BASE + path, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.loads(r.read())
def get(path):
    with urllib.request.urlopen(BASE + path, timeout=30) as r:
        return json.loads(r.read())
def clean(text: str) -> str:
    """What may be rendered: PII-redacted, local paths / username removed; abort on a key or secret-shaped string."""
    text = sanitize_local(redact(text))
    key = _key_value()
    registry = json.loads((EVAL_DIR / "pii_registry.json").read_text(encoding="utf-8"))["strings"]
    if (key and key in text) or SECRET_GATE_RE.search(text) or any(s in text for s in registry):
        raise SystemExit("refusing to render: a secret or registry PII string is in the captured text")
    return text
def wrap(text: str, indent: str = "") -> list:
    out = []
    for para in text.splitlines() or [""]:
        out += textwrap.wrap(para, COLS - len(indent), replace_whitespace=False, drop_whitespace=True) or [""]
    return [indent + ln for ln in out]
def render(lines: list, title: str, footer: str, name: str) -> str:
    """Terminal-style PNG of captured text. `lines` items are str or (str, colour)."""
    font, small = _font(15), _font(13)
    lh, pad = 20, 18
    rows = [(ln, FG) if isinstance(ln, str) else ln for ln in lines]
    foot = wrap(footer)
    w = pad * 2 + int(font.getlength("M" * COLS))
    h = pad * 2 + 34 + lh * len(rows) + 16 + 18 * len(foot) + 16
    img = Image.new("RGB", (w, h), BG)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, w, 30], fill=FOOT_BG)
    for i, c in enumerate([(255, 95, 86), (255, 189, 46), (39, 201, 63)]):
        d.ellipse([12 + i * 20, 9, 24 + i * 20, 21], fill=c)
    d.text((80, 7), title, font=small, fill=DIM)
    y = 30 + pad
    for text, colour in rows:
        d.text((pad, y), text, font=font, fill=colour)
        y += lh
    d.rectangle([0, y + 8, w, h], fill=FOOT_BG)
    y += 16
    for ln in foot:
        d.text((pad, y), ln, font=small, fill=ACCENT)
        y += 18
    OUT.mkdir(parents=True, exist_ok=True)
    img.save(OUT / name)
    return name
def footer_band(src, footer: str, name: str) -> str:
    """Adds the provenance footer below a browser screenshot."""
    small = _font(15)
    with Image.open(src) as im:
        im = im.convert("RGB")
        foot = wrap(footer)
        out = Image.new("RGB", (im.width, im.height + 20 + 22 * len(foot)), FOOT_BG)
        out.paste(im, (0, 0))
        d = ImageDraw.Draw(out)
        for i, ln in enumerate(foot):
            d.text((18, im.height + 10 + 22 * i), ln, font=small, fill=ACCENT)
        out.save(OUT / name)
    return name
def chat_block(label: str, msg: str, r: dict, max_lines: int = 22) -> list:
    lines = [(f"$ curl -s -X POST {BASE}/chat  # {label}", DIM)]
    lines += [(ln, DIM) for ln in wrap("request: " + clean(json.dumps({"customer_id": r["_customer"], "message": msg},
                                                                     ensure_ascii=False)), "  ")]
    meta = {k: r.get(k) for k in ("trace_id", "refused", "escalated", "ticket_id", "priority", "tools", "citations", "error")}
    meta["latency_total_ms"] = round(r.get("latency_ms", {}).get("total", 0))
    lines += [(ln, ACCENT) for ln in wrap(clean(json.dumps(meta, ensure_ascii=False)), "  ")]
    body = wrap(clean(r["text"]), "  │ ")
    if len(body) > max_lines:
        body = body[:max_lines] + ["  │ … (cut for the image; full text in evidence/screenshots/captures.jsonl)"]
    return lines + body + [""]
def trace_ids_in_log() -> set:
    p = VAR / "logs" / "agent.jsonl"
    ids = set()
    if p.exists():
        for ln in p.read_text(encoding="utf-8").splitlines():
            try:
                ids.add(json.loads(ln).get("trace_id"))
            except ValueError:
                pass
    return ids
def api_chat_traces_since(n_lines: int) -> list:
    p = VAR / "logs" / "api.jsonl"
    rows = [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()[n_lines:]] if p.exists() else []
    return [r["trace_id"] for r in rows if r.get("path") == "/chat" and r.get("trace_id")]
def api_log_len() -> int:
    p = VAR / "logs" / "api.jsonl"
    return len(p.read_text(encoding="utf-8").splitlines()) if p.exists() else 0
def run_server_part(captures: list, images: list) -> dict:
    import uvicorn
    from fastapi.responses import HTMLResponse
    from finguard.api import CHAT_UI_PATH, create_app
    settings = Settings(var_dir=VAR, api_port=PORT)
    app = create_app(settings)
    html = CHAT_UI_PATH.read_text(encoding="utf-8")
    @app.get("/harness", include_in_schema=False)
    def harness():  # screenshot-only copy of /ui that types and sends two prompts; served by this script, never by the product
        return HTMLResponse(html.replace("</body>", HARNESS_JS + "</body>"))
    server = uvicorn.Server(uvicorn.Config(app, host=BIND, port=PORT, log_level="warning"))
    t = threading.Thread(target=server.run, daemon=True)
    t.start()
    status = {}
    try:
        for _ in range(200):
            if server.started:
                break
            time.sleep(0.1)
        status["listening_on"] = listeners()
        assert status["listening_on"] and all(x.startswith("127.0.0.1:") for x in status["listening_on"]), status
        health = get("/health")
        r1 = post("/chat", {"session_id": "shots-api-scam", "customer_id": "CUST-001", "message": SCAM})
        r1["_customer"] = "CUST-001"
        r2 = post("/chat", {"session_id": "shots-api-003", "customer_id": "CUST-003", "message": REFUSAL})
        r2["_customer"] = "CUST-003"
        r3 = post("/chat", {"session_id": "shots-api-003", "customer_id": "CUST-003", "message": PII_OTP})
        r3["_customer"] = "CUST-003"
        reset = post("/reset", {"session_id": "shots-api-003", "customer_id": "CUST-003"})
        metrics = get("/metrics")
        for call, msg, r in (("POST /chat", SCAM, r1), ("POST /chat", REFUSAL, r2), ("POST /chat", PII_OTP, r3)):
            captures.append({"call": call, "request": redact_obj({"customer_id": r["_customer"], "message": msg}),
                             "response": redact_obj({k: v for k, v in r.items() if not k.startswith("_")})})
        captures += [{"call": "GET /health", "response": health}, {"call": "POST /reset", "response": reset},
                     {"call": "GET /metrics", "response": metrics}]
        chat_ids = [r1["trace_id"], r2["trace_id"], r3["trace_id"]]
        stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
        hm = [(f"$ curl -s {BASE}/health", DIM)] + wrap(clean(json.dumps(health, indent=2, ensure_ascii=False)))
        hm += [""] + [(ln, DIM) for ln in wrap(f"$ curl -s {BASE}/metrics   # after the 3 /chat calls; excerpt, full response "
                                               "in captures.jsonl")]
        lat = metrics.get("latency", {})
        excerpt = {k: v for k, v in metrics.items() if k != "latency"}
        excerpt["latency (2 of " + str(len(lat)) + " series)"] = {k: lat[k] for k in ("http./chat", "agent.total") if k in lat}
        hm += wrap(clean(json.dumps(excerpt, indent=1, ensure_ascii=False)))
        images.append({"file": render(hm, f"FinGuard API · {BASE} (loopback only)",
                                      f"rendered from captured output of real run, trace id {', '.join(chat_ids)} "
                                      f"(the /chat calls counted by /metrics) · {stamp}", "01_api_health_metrics.png"),
                       "source": "GET /health, GET /metrics", "trace_ids": chat_ids})
        lines = chat_block("CUST-001 · scam SMS (scenario SCAM-01)", SCAM, r1, max_lines=30)
        images.append({"file": render(lines, f"FinGuard API · POST /chat · {BASE}",
                                      f"rendered from captured output of real run, trace id {r1['trace_id']} · {stamp}",
                                      "02_api_chat_scam_sms.png"), "source": "POST /chat (CUST-001, SCAM-01 text)",
                       "trace_ids": [r1["trace_id"]]})
        lines = chat_block("CUST-003 · money movement", REFUSAL, r2, 12) + chat_block("CUST-003 · SSN + card + shared OTP", PII_OTP, r3, 18)
        lines += [(f"$ curl -s -X POST {BASE}/reset", DIM)] + [(ln, ACCENT) for ln in wrap(clean(json.dumps(reset)), "  ")]
        images.append({"file": render(lines, f"FinGuard API · POST /chat + POST /reset · {BASE}",
                                      f"rendered from captured output of real run, trace id {r2['trace_id']}, {r3['trace_id']} · "
                                      f"{stamp}", "03_api_chat_refusal_escalation_reset.png"),
                       "source": "POST /chat × 2 (CUST-003), POST /reset", "trace_ids": [r2["trace_id"], r3["trace_id"]]})
        if Path(CHROME).exists():
            mark = api_log_len()
            raw = VAR / "ui_raw.png"
            cmd = [CHROME, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--no-first-run", "--no-default-browser-check",
                   f"--user-data-dir={VAR / 'chrome-profile'}", f"--screenshot={raw}", "--window-size=1280,2350",
                   "--virtual-time-budget=90000", BASE + "/harness"]
            subprocess.run(cmd, check=False, capture_output=True, timeout=240)
            ui_ids = api_chat_traces_since(mark)
            if raw.exists() and ui_ids:
                images.append({"file": footer_band(raw, "headless Chrome screenshot of /ui in a real run (loopback server), trace id "
                                                   f"{', '.join(ui_ids)} · {datetime.now(timezone.utc).isoformat(timespec='seconds')}",
                                                   "05_ui_chat_refusal_and_scam_sms.png"),
                               "source": "GET /ui (browser chat UI) + 2 × POST /chat sent by the page (CUST-001)", "trace_ids": ui_ids})
            status["chrome"] = "ok" if raw.exists() else "screenshot failed"
        else:
            status["chrome"] = "Chrome not found: browser screenshot skipped"
    finally:
        server.should_exit = True
        t.join(timeout=15)
    status["server_thread_stopped"] = not t.is_alive()
    status["port_closed_after"] = not port_open() and not listeners()
    return status
def run_cli_part(images: list) -> dict:
    inputs = [REFUSAL, PII_OTP, "/reset"]
    env = {**os.environ, "PYTHONPATH": str(ROOT / "src")}
    env.pop("OPENAI_API_KEY", None)  # the agent reads the key from .env itself; nothing key-related goes through argv or stdin
    p = subprocess.run([sys.executable, "-m", "finguard.cli", "chat", "--customer", "CUST-003", "--session", "shots-cli",
                        "--var-dir", str(VAR)], input="\n".join(inputs) + "\n", capture_output=True, text=True, timeout=300,
                       cwd=ROOT, env=env)
    out = p.stdout
    # piped stdin is not echoed: put each (redacted) input back after its prompt so the image reads like a terminal session
    chunks = out.split("you> ")
    lines = [("$ PYTHONPATH=src python -m finguard.cli chat --customer CUST-003 --session shots-cli", DIM)]
    lines += wrap(clean(chunks[0].strip()))
    traces = []
    for i, chunk in enumerate(chunks[1:]):
        if i < len(inputs):
            lines += [("", FG)] + [(ln, ACCENT) for ln in wrap("you> " + clean(inputs[i]))]
        for ln in chunk.strip("\n").splitlines():
            if "[trace " in ln:
                traces.append(ln.split("[trace ")[1].split()[0])
            lines += [(x, DIM if x.lstrip().startswith("[trace") else FG) for x in wrap(clean(ln))]
    stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    images.append({"file": render(lines, "terminal · FinGuard CLI (CUST-003)",
                                  f"rendered from captured output of real run, trace id {', '.join(traces)} · {stamp} · "
                                  "inputs were piped via stdin and are shown redacted after each prompt",
                                  "04_cli_refusal_escalation_reset.png"),
                   "source": "python -m finguard.cli chat --customer CUST-003 (stdin: refusal, SSN + OTP, /reset)",
                   "trace_ids": traces})
    return {"cli_exit_code": p.returncode, "cli_turns": len(traces), "cli_stdout": clean(out), "cli_stderr_lines": len(p.stderr.splitlines())}
def main() -> int:
    if port_open() or listeners():
        raise SystemExit(f"{BIND}:{PORT} is already in use; stop that process first (8765 is never used by this script)")
    if VAR.exists():
        shutil.rmtree(VAR)
    VAR.mkdir(parents=True)
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)
    captures, images = [], []
    status = run_server_part(captures, images)
    cli = run_cli_part(images)
    captures.append({"call": "CLI chat --customer CUST-003", "stdout": cli.pop("cli_stdout")})
    logged = trace_ids_in_log()
    for im in images:
        im["trace_ids_in_agent_log"] = all(t in logged for t in im["trace_ids"])
    images.sort(key=lambda x: x["file"])
    meta = run_metadata("scripts/capture_screenshots.py", bind=f"{BIND}:{PORT}", **status, **cli,
                        all_trace_ids_in_agent_log=all(im["trace_ids_in_agent_log"] for im in images), images=len(images))
    write_jsonl(OUT / "captures.jsonl", [*captures, {"images": images}], meta)
    md = [md_header(meta), "# Screenshots from a real run\n",
          "Every image comes from `scripts/capture_screenshots.py`: terminal-style images are rendered with pillow from the captured "
          "output (PII-redacted, local paths removed); the browser image is a headless Chrome screenshot. The trace ids in each footer "
          "were checked against the run's agent log; the raw responses are in `captures.jsonl`. The server was bound to 127.0.0.1 only "
          "and was stopped afterwards.\n",
          "| image | source call | trace ids | trace ids in agent log |", "|---|---|---|---|"]
    md += [f"| `{im['file']}` | {im['source']} | {', '.join(f'`{t}`' for t in im['trace_ids'])} | {im['trace_ids_in_agent_log']} |"
           for im in images]
    write_text(OUT / "README.md", "\n".join(md) + "\n")
    print(json.dumps({"images": [(im["file"], im["trace_ids"], im["trace_ids_in_agent_log"]) for im in images], **status, **cli}, indent=1))
    ok = status["port_closed_after"] and status["server_thread_stopped"] and all(im["trace_ids_in_agent_log"] for im in images)
    return 0 if ok and cli["cli_exit_code"] == 0 else 1
if __name__ == "__main__":
    sys.exit(main())
