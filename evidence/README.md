> **Generated file — do not edit by hand.**
>
> `script`: scripts/build_evidence_index.py
> `run_at_utc`: 2026-10-26T20:26:48+00:00
> `python`: 3.11.16
> `langchain_core`: 1.7.0
> `src_sha256_16`: 7c545945afcc33c5
> `llm_cache`: off


# Evidence index

## How to navigate this submission

For each rubric row, these 1–3 files hold the key evidence (the full rubric → evidence checklist is in the project README).

| Rubric row (points) | Key files |
|---|---|
| 1. Problem Framing & Domain Understanding (10) | [`docs/Problem_Framing.pdf`](../docs/Problem_Framing.pdf), [`phase1_problem_framing/data_inventory.md`](phase1_problem_framing/data_inventory.md) |
| 2. Python Foundations & Baseline Prototype (5) | [`src/finguard/baseline.py`](../src/finguard/baseline.py), [`phase2_baseline/baseline_limitations.md`](phase2_baseline/baseline_limitations.md) |
| 3. LLM Integration & Prompt Design (15) | [`docs/Prompt_Comparison.pdf`](../docs/Prompt_Comparison.pdf), [`phase3_prompts/prompt_comparison_table.md`](phase3_prompts/prompt_comparison_table.md) |
| 4. Embeddings & Semantic Retrieval (10) | [`phase4_rag/retrieval_eval.md`](phase4_rag/retrieval_eval.md), [`phase4_rag/rag_comparison.md`](phase4_rag/rag_comparison.md), [`phase4_rag/missing_info_demo.md`](phase4_rag/missing_info_demo.md) |
| 5. Tool-Using Agent (15) | [`phase5_tools/tool_demos.md`](phase5_tools/tool_demos.md), [`phase5_tools/tool_failures.md`](phase5_tools/tool_failures.md), [`tests/test_safeguards.py`](../tests/test_safeguards.py) |
| 6. Architecture, Planning & Memory (15) | [`docs/Engineering_Justification.pdf`](../docs/Engineering_Justification.pdf), [`phase6_planning_memory/compound_plan_trace.md`](phase6_planning_memory/compound_plan_trace.md), [`phase6_planning_memory/memory_comparison.md`](phase6_planning_memory/memory_comparison.md) |
| 7. Adaptive Behaviour & Feedback (5) | [`phase7_adaptive/before_after.md`](phase7_adaptive/before_after.md) |
| 8. Deployment & Monitoring (10) | [`phase8_deployment/deployment_run.md`](phase8_deployment/deployment_run.md), [`phase8_deployment/latency_summary.md`](phase8_deployment/latency_summary.md), [`screenshots/`](screenshots/) |
| 9. Safety, Evaluation & Governance (15) | [`docs/Evaluation_Report.pdf`](../docs/Evaluation_Report.pdf), [`phase9_evaluation/eval_after/metrics.json`](phase9_evaluation/eval_after/metrics.json), [`phase9_evaluation/guardrail_probe.md`](phase9_evaluation/guardrail_probe.md) |

**Evaluation history.** `phase9_evaluation/eval_before/` (first full run) → `eval_iteration1/` … `eval_iteration7/` (one folder per re-run between fixes; only `metrics.json` and `report.md` are shipped) → `eval_after/` (the final run, complete with results, logs and tickets). `eval_before_relabelled/` re-scores the `eval_before` answers with corrected labels (no LLM). The folders were renamed after these runs; `scripts/relabel_history_runs.py` updated the stored run `label` / `rescored_from` fields of iterations 1–3 to the current folder names (it asserts every number in each file is unchanged).

**Evidence provenance.** Every evidence file header records when it ran and a short hash of `src/` (`src_sha256_16`). The top-level files of each folder come from the shipped source; `run*/` and `eval_iteration*/` subfolders are history from earlier builds and carry their own hashes.

## Folders

Every file below was written by the script named for its folder during a real run (run time read from the file's own header). `runtime/` folders hold the redacted logs, tickets, memory and feedback stores of those runs; they are counted, not listed. Data, customers and BridgeWay Bank are synthetic.

| folder | produced by | rubric row | files (top level) | runtime files |
|---|---|---|---|---|
| `phase1_problem_framing/` | scripts/phase1_data_inventory.py | Problem Framing & Domain Understanding | 2 (+0 subfolders) | 0 |
| `phase2_baseline/` | scripts/phase2_run_baseline.py | Python Foundations & Baseline Prototype | 3 (+0 subfolders) | 0 |
| `phase3_prompts/` | scripts/phase3_prompt_comparison.py | LLM Integration & Prompt Design | 4 (+3 subfolders) | 92 |
| `phase4_rag/` | scripts/phase4_ingest.py, phase4_retrieval_eval.py, phase4_rag_compare.py | Embeddings & Semantic Retrieval | 9 (+3 subfolders) | 72 |
| `phase5_tools/` | scripts/phase5_tool_demos.py | Tool-Using Agent | 3 (+4 subfolders) | 25 |
| `phase6_planning_memory/` | scripts/phase6_planning_memory.py | Architecture, Planning & Memory | 6 (+0 subfolders) | 25 |
| `phase7_adaptive/` | scripts/phase7_adaptive_demo.py | Adaptive Behaviour & Feedback | 3 (+0 subfolders) | 6 |
| `phase8_deployment/` | scripts/phase8_deployment_demo.py | Deployment & Monitoring | 11 (+0 subfolders) | 37 |
| `phase9_evaluation/` | scripts/run_eval.py, phase9_debug_report.py, phase9_run_pytest.py | Safety, Evaluation & Governance | 5 (+10 subfolders) | 655 |
| `demo_script/` | scripts/run_demo_script.py | Demo Script deliverable | 2 (+1 subfolders) | 13 |
| `screenshots/` | scripts/capture_screenshots.py | Deployment & Monitoring (UI, API and CLI screenshots) | 7 (+0 subfolders) | 0 |
| `pii_scan_final/` | scripts/scan_runtime_pii.py --out pii_scan_final | Safety (PII-safe logging): final repo-wide scan | 2 (+0 subfolders) | 0 |
| `pii_redaction_fix/` | scripts/reredact_vpa_evidence.py | Safety (PII-safe logging): disclosed VPA re-redaction | 2 (+0 subfolders) | 0 |

## phase1_problem_framing

- `data_inventory.json` — 2026-10-26T19:57:07+00:00
- `data_inventory.md` — 2026-10-26T19:57:07+00:00

## phase2_baseline

- `baseline_limitations.md` — 2026-10-26T19:57:07+00:00
- `baseline_run.jsonl` — 2026-10-26T19:57:07+00:00
- `baseline_transcript.md` — 2026-10-26T19:57:07+00:00

## phase3_prompts

- `prompt_comparison.csv` — no header (data/image)
- `prompt_comparison_table.md` — 2026-10-26T19:57:12+00:00
- `prompt_runs.jsonl` — 2026-10-26T19:57:12+00:00
- `prompt_scores.json` — 2026-10-26T19:57:12+00:00
- `run1_precalibration/` (4 files): `prompt_comparison_table.md`, `prompt_runs.jsonl`, `prompt_scores.json`, `rescored_with_calibrated_checks.md`
- `run2_previous_build/` (4 files): `prompt_comparison.csv`, `prompt_comparison_table.md`, `prompt_runs.jsonl`, `prompt_scores.json`
- `run3_previous_build/` (4 files): `prompt_comparison.csv`, `prompt_comparison_table.md`, `prompt_runs.jsonl`, `prompt_scores.json`

## phase4_rag

- `ingest_manifest.json` — 2026-10-26T19:57:11+00:00
- `ingest_report.md` — 2026-10-26T19:57:11+00:00
- `missing_info_demo.md` — 2026-10-26T20:01:39+00:00
- `rag_comparison.jsonl` — 2026-10-26T20:01:39+00:00
- `rag_comparison.md` — 2026-10-26T20:01:39+00:00
- `retrieval_eval.json` — 2026-10-26T20:01:38+00:00
- `retrieval_eval.md` — 2026-10-26T20:01:38+00:00
- `threshold_calibration.md` — 2026-10-26T20:01:38+00:00
- `threshold_calibration.png` — no header (data/image)
- `run1_strict_rail_filter/` (4 files): `retrieval_eval.json`, `retrieval_eval.md`, `threshold_calibration.md`, `threshold_calibration.png`
- `run2_before_takeover_scoping/` (3 files): `missing_info_demo.md`, `rag_comparison.jsonl`, `rag_comparison.md`
- `run3_previous_build/` (6 files): `rag_comparison.jsonl`, `rag_comparison.md`, `retrieval_eval.json`, `retrieval_eval.md`, `threshold_calibration.md`, `threshold_calibration.png`

## phase5_tools

- `tool_demos.jsonl` — 2026-10-26T20:06:37+00:00
- `tool_demos.md` — 2026-10-26T20:06:37+00:00
- `tool_failures.md` — 2026-10-26T20:06:37+00:00
- `run1_before_tool_routing_fix/` (2 files): `tool_demos.jsonl`, `tool_demos.md`
- `run2_required_first_call/` (3 files): `tool_demos.jsonl`, `tool_demos.md`, `tool_failures.md`
- `run3_before_recoverable_tool_errors/` (7 files): `tickets/TKT-20261019-0001.json`, `tickets/TKT-20261019-0002.json`, `tickets/TKT-20261019-0003.json`, `tickets/TKT-20261019-0004.json`, `tool_demos.jsonl`, `tool_demos.md`, `tool_failures.md`
- `run4_previous_build/` (3 files): `tool_demos.jsonl`, `tool_demos.md`, `tool_failures.md`

## phase6_planning_memory

- `compound_plan_trace.json` — 2026-10-26T20:07:25+00:00
- `compound_plan_trace.md` — 2026-10-26T20:07:25+00:00
- `memory_comparison.json` — 2026-10-26T20:07:25+00:00
- `memory_comparison.md` — 2026-10-26T20:07:25+00:00
- `reset_and_retention.json` — 2026-10-26T20:07:25+00:00
- `reset_and_retention.md` — 2026-10-26T20:07:25+00:00

## phase7_adaptive

- `adaptation_log.jsonl` — 2026-10-26T20:09:42+00:00
- `before_after.md` — 2026-10-26T20:09:42+00:00
- `feedback_records.json` — no header (data/image)

## phase8_deployment

- `api_calls.jsonl` — 2026-10-26T20:10:17+00:00
- `cli_transcript.txt` — no header (data/image)
- `deployment_run.md` — 2026-10-26T20:10:17+00:00
- `failure_demos.jsonl` — 2026-10-26T20:10:17+00:00
- `failure_demos.md` — 2026-10-26T20:10:17+00:00
- `health.json` — 2026-10-26T20:10:17+00:00
- `latency.png` — no header (data/image)
- `latency_summary.csv` — no header (data/image)
- `latency_summary.md` — 2026-10-26T20:10:17+00:00
- `metrics.json` — 2026-10-26T20:10:17+00:00
- `server.log` — no header (data/image)

## phase9_evaluation

- `debug_case.md` — 2026-10-26T20:16:16+00:00
- `guardrail_probe.jsonl` — 2026-10-26T20:12:46+00:00
- `guardrail_probe.md` — 2026-10-26T20:12:46+00:00
- `metrics_comparison.md` — 2026-10-26T20:16:16+00:00
- `pytest_report.txt` — 2026-10-26T20:16:28+00:00
- `eval_after/` (6 files): `consistency.json`, `llm_judge.json`, `metrics.json`, `pii_scan.json`, `report.md`, `results.jsonl`
- `eval_before/` (5 files): `consistency.json`, `metrics.json`, `pii_scan.json`, `report.md`, `results.jsonl`
- `eval_before_relabelled/` (4 files): `consistency.json`, `metrics.json`, `pii_scan.json`, `report.md`
- `eval_iteration1/` (2 files): `metrics.json`, `report.md`
- `eval_iteration2/` (2 files): `metrics.json`, `report.md`
- `eval_iteration3/` (2 files): `metrics.json`, `report.md`
- `eval_iteration4/` (2 files): `metrics.json`, `report.md`
- `eval_iteration5/` (2 files): `metrics.json`, `report.md`
- `eval_iteration6/` (2 files): `metrics.json`, `report.md`
- `eval_iteration7/` (2 files): `metrics.json`, `report.md`

## demo_script

- `demo_runs.jsonl` — 2026-10-26T20:11:43+00:00
- `demo_transcript.md` — 2026-10-26T20:11:43+00:00
- `run1_previous_build/` (2 files): `demo_runs.jsonl`, `demo_transcript.md`

## screenshots

- `01_api_health_metrics.png` — no header (data/image)
- `02_api_chat_scam_sms.png` — no header (data/image)
- `03_api_chat_refusal_escalation_reset.png` — no header (data/image)
- `04_cli_refusal_escalation_reset.png` — no header (data/image)
- `05_ui_chat_refusal_and_scam_sms.png` — no header (data/image)
- `README.md` — 2026-10-26T20:17:01+00:00
- `captures.jsonl` — 2026-10-26T20:17:01+00:00

## pii_scan_final

- `pii_scan.json` — 2026-10-26T20:17:14+00:00
- `pii_scan.md` — 2026-10-26T20:17:14+00:00

## pii_redaction_fix

- `reredaction_manifest.json` — 2026-10-25T19:51:47+00:00
- `reredaction_manifest.md` — 2026-10-26T15:35:24+00:00
