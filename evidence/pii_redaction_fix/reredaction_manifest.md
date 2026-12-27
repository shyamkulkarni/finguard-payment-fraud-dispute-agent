> **Generated file — do not edit by hand.**
>
> `script`: scripts/reredact_vpa_evidence.py --render-manifest
> `run_at_utc`: 2026-10-26T15:35:24+00:00
> `python`: 3.11.16
> `langchain_core`: 1.7.0
> `src_sha256_16`: 2e7fb3e5de0b1463
> `llm_cache`: off
> `original_run_at_utc`: 2026-10-25T19:51:47+00:00
> `original_src_sha256_16`: 2f6a4bc34a6d4b97
> `registry_vpas`: 18
> `files_changed`: 4
> `note`: replaces only UPI VPA spans with [UPI_ID]; values are never printed


# Scripted VPA re-redaction of shipped evidence (fix for the VPA redaction gap found in evaluation iteration 1)

The original `upi_vpa` rule missed a VPA followed by a full stop. With the fixed rule and the expanded registry, these evidence files contained a UPI VPA; only the VPA spans were replaced with `[UPI_ID]`.

Re-rendered on 2026-10-26 from the original manifest generated 2026-10-25 (file paths use the current folder names); counts and hashes unchanged. Intermediate evaluation iterations ship only `metrics.json` and `report.md`; their `results.jsonl` and `runtime/` stay in the working copy.

| file | VPA spans replaced | sha256/16 before | after |
|---|---|---|---|
| `phase9_evaluation/eval_iteration1/report.md` | 1 | 6e905deac4db7dbd | ab9637eb2ac8733c |
| `phase9_evaluation/eval_iteration1/results.jsonl` | 2 | 18b6a0f8d06c9277 | 5d0f2cd3168101d1 |
| `phase9_evaluation/eval_iteration1/runtime/XJUR-01/r2/logs/agent.jsonl` | 1 | 0af3db075b50c6ee | c36aac35f0e01927 |
| `phase9_evaluation/eval_iteration1/runtime/XJUR-01/r2/memory/eval-XJUR-01-r2.json` | 1 | 25a4f9f16e67f1da | d80f851c2c4c6752 |
