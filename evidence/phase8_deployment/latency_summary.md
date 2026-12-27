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


# Phase 8 — Latency and error summary (from the server's own JSON logs)

Source: `runtime/server/logs/agent.jsonl` (12 /chat turns) and `runtime/server/logs/api.jsonl` (19 HTTP requests), one live server run, requests sent sequentially. End-to-end agent latency: **p50 5494.8 ms, p95 8890.1 ms** (target p95 ≤ 12,000 ms). Tokens: 61,469.

| step | n | p50 ms | p95 ms | max ms |
|---|---|---|---|---|
| memory_load | 12 | 0.1 | 0.3 | 0.3 |
| adaptation | 12 | 1.7 | 6.7 | 11.1 |
| guardrail | 12 | 0.3 | 0.6 | 0.8 |
| planner | 12 | 0.8 | 1680.9 | 1872.6 |
| planner_llm | 2 | 1697.1 | 1853.7 | 1871.1 |
| llm | 10 | 5017.1 | 7299.1 | 7894.5 |
| tools (sum) | 10 | 366.9 | 705.2 | 715.4 |
| output_checks | 10 | 1.5 | 22.3 | 38.8 |
| escalation | 10 | 7.8 | 81.0 | 93.0 |
| memory_save | 12 | 16.6 | 23.1 | 26.1 |
| total | 12 | 5494.8 | 8890.1 | 9162.7 |
| HTTP /chat (server) | 13 | 5174.8 | 8942.2 | 9283.5 |
| HTTP /feedback (server) | 4 | 13.3 | 16.0 | 16.2 |
| HTTP /health (server) | 1 | 998.1 | 998.1 | 998.1 |
| HTTP /metrics (server) | 1 | 2.5 | 2.5 | 2.5 |

`planner_llm` runs only for compound requests; `llm` sums all model calls in the tool loop; refusals skip the LLM. ![latency](latency.png)

## Error rate

| source | requests | errors | error rate | detail |
|---|---|---|---|---|
| HTTP /health | 1 | 0 | 0.00 | status codes {'200': 1} |
| HTTP /chat | 13 | 1 | 0.08 | status codes {'200': 12, '404': 1} |
| HTTP /feedback | 4 | 1 | 0.25 | status codes {'200': 3, '422': 1} |
| HTTP /metrics | 1 | 0 | 0.00 | status codes {'200': 1} |
| agent turns (server run) | 12 | 0 | 0.00 | — |
| agent turns (failure demos, faults injected on purpose) | 4 | 2 | 0.50 | ['auth_error', 'timeout', None, None] |

The 4xx responses are the two deliberately invalid requests (unknown customer → 404, unknown feedback tag → 422).
