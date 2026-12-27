> **Generated file — do not edit by hand.**
>
> `script`: scripts/scan_runtime_pii.py
> `run_at_utc`: 2026-10-26T20:17:14+00:00
> `python`: 3.11.16
> `langchain_core`: 1.7.0
> `src_sha256_16`: 7c545945afcc33c5
> `llm_cache`: off
> `runtime_files`: 3074
> `evidence_files`: 2376
> `shipped_text_files`: 4530
> `registry_strings`: 36
> `secret_regex`: logging_utils.SECRET_GATE_RE


# PII / secret leak scan (`pii_scan_final`)

| check | files scanned | hits |
|---|---|---|
| `find_pii` detector on runtime logs / tickets / memory / feedback stores | 3074 | 0 |
| synthetic PII registry substrings (36 strings) on all evidence | 2376 | 0 |
| API key value + release-gate secret-prefix regex on all shipped text files (src, scripts, tests, data, docs, evidence) | 4530 | 0 |

**Result: PASS — 0 leaks**
