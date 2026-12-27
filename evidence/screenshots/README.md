> **Generated file — do not edit by hand.**
>
> `script`: scripts/capture_screenshots.py
> `run_at_utc`: 2026-10-26T20:17:01+00:00
> `python`: 3.11.16
> `langchain_core`: 1.7.0
> `src_sha256_16`: 7c545945afcc33c5
> `llm_cache`: off
> `bind`: 127.0.0.1:8799
> `listening_on`: ['127.0.0.1:8799']
> `chrome`: ok
> `server_thread_stopped`: True
> `port_closed_after`: True
> `cli_exit_code`: 0
> `cli_turns`: 3
> `cli_stderr_lines`: 0
> `all_trace_ids_in_agent_log`: True
> `images`: 5


# Screenshots from a real run

Every image comes from `scripts/capture_screenshots.py`: terminal-style images are rendered with pillow from the captured output (PII-redacted, local paths removed); the browser image is a headless Chrome screenshot. The trace ids in each footer were checked against the run's agent log; the raw responses are in `captures.jsonl`. The server was bound to 127.0.0.1 only and was stopped afterwards.

| image | source call | trace ids | trace ids in agent log |
|---|---|---|---|
| `01_api_health_metrics.png` | GET /health, GET /metrics | `TR-83e4b2702c99`, `TR-4e37bb2e1293`, `TR-5e10a7a58bb6` | True |
| `02_api_chat_scam_sms.png` | POST /chat (CUST-001, SCAM-01 text) | `TR-83e4b2702c99` | True |
| `03_api_chat_refusal_escalation_reset.png` | POST /chat × 2 (CUST-003), POST /reset | `TR-4e37bb2e1293`, `TR-5e10a7a58bb6` | True |
| `04_cli_refusal_escalation_reset.png` | python -m finguard.cli chat --customer CUST-003 (stdin: refusal, SSN + OTP, /reset) | `TR-ed59b63c3695`, `TR-040ca5d81e06`, `TR-bb2ea3cf07a1` | True |
| `05_ui_chat_refusal_and_scam_sms.png` | GET /ui (browser chat UI) + 2 × POST /chat sent by the page (CUST-001) | `TR-9c76e535019d`, `TR-ab90a7a88cd5` | True |
