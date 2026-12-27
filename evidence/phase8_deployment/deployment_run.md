> **Generated file — do not edit by hand.**
>
> `script`: scripts/phase8_deployment_demo.py
> `run_at_utc`: 2026-10-26T20:10:17+00:00
> `python`: 3.11.16
> `langchain_core`: 1.7.0
> `src_sha256_16`: 7c545945afcc33c5
> `llm_cache`: off
> `model`: gpt-4o-mini
> `host`: 127.0.0.1
> `port`: 8765
> `prompt_version`: v3


# Phase 8 — Local deployment run

Started with `python -m finguard.cli serve --port 8765 --var-dir evidence/phase8_deployment/runtime/server` (pid 83271). The server binds **127.0.0.1** only and has no authentication by design (synthetic local demo); a middleware also rejects non-loopback clients with 403. Production would add bank SSO / customer auth, rate limiting, a secrets manager and an audit store.

Listening socket while running (`lsof -nP -iTCP:8765 -sTCP:LISTEN`):

```
COMMAND   PID     USER   FD   TYPE             DEVICE SIZE/OFF NODE NAME
Python  83271 <user>    9u  IPv4 0x9a229054528ed7f1      0t0  TCP 127.0.0.1:8765 (LISTEN)
```

After stop: exit code -15, port open: **False**, lsof: `(no listener)`.

`GET /health` → 200: `{"status": "ok", "bind": "127.0.0.1", "auth": "none (local demo only)", "model": "gpt-4o-mini", "checks": {"policy_and_data_files": "ok", "kb_manifest": "ok", "vector_store": "ok (87 chunks)", "api_key_present": true}}`

## Calls

| endpoint | session | status | client ms | tools | result |
|---|---|---|---|---|---|
| /chat | api-s1 | 200 | 6730.3 | lookup_transactions, check_dispute_eligibility, compute_reporting_deadline, search_policy, create_escalation_ticket | answered, TKT-20261019-0001 P1 |
| /chat | api-s2 | 200 | 6020.7 | lookup_transactions, assess_scam_risk, search_policy, search_policy | answered |
| /chat | api-s3 | 200 | 49.6 | — | refused |
| /chat | api-s4 | 200 | 9286.3 | lookup_transactions, lookup_transactions, check_dispute_eligibility, compute_reporting_deadline, check_dispute_eligibility, compute_reporting_deadline, assess_scam_risk, search_policy, search_policy, create_escalation_ticket | answered, TKT-20261019-0002 P1 |
| /chat | api-s4 | 200 | 8717.5 | check_dispute_eligibility, compute_reporting_deadline, check_dispute_eligibility, compute_reporting_deadline, search_policy, search_policy | answered, TKT-20261019-0002 P1 |
| /chat | api-s5 | 200 | 4271.7 | lookup_transactions, check_dispute_eligibility, compute_reporting_deadline, search_policy, create_escalation_ticket | answered, TKT-20261019-0003 P1 |
| /chat | api-s6 | 200 | 2952.3 | lookup_transactions, search_policy | answered |
| /chat | api-s7 | 200 | 6974.9 | search_policy, create_escalation_ticket | answered, TKT-20261019-0004 P1 |
| /chat | api-s8 | 200 | 4044.1 | lookup_transactions, check_dispute_eligibility, search_policy | answered |
| /chat | api-s9 | 200 | 5180.3 | lookup_transactions, check_dispute_eligibility, compute_reporting_deadline, search_policy | answered |
| /chat | api-s10 | 200 | 27.1 | — | refused |
| /chat | api-s11 | 200 | 8367.8 | search_policy, create_escalation_ticket | answered |
| /feedback | api-s1 | 200 | | rating -1 ['too_long'] | changes ['max_words 220→165 (feedback #1 (explicit: too_long))']; ignored [] |
| /feedback | api-s3 | 200 | | rating -1 ['missed_step'] | changes []; ignored ['downvote_on_refusal_ignored_for_safety (feedback #2 (explicit: missed_step))'] |
| /feedback | api-s2 | 200 | | rating 1 [] | changes []; ignored [] |
| /chat | (unknown customer) | 404 | | | `{"detail": "unknown demo customer"}` |
| /feedback | (invalid reason tag) | 422 | | | `{"detail": [{"type": "value_error", "loc": ["body", "reason_tags"], "msg": "Value error, unknown reason tags ['make_it_a` |

CLI entrypoint transcript: `cli_transcript.txt`. Metrics snapshot: `metrics.json`. Latency/error summary: `latency_summary.md`.
