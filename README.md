# FinGuard — Cross-Border Payment Fraud & Dispute Agent

A LangChain tool-using agent for a fictional bank (BridgeWay Bank) that helps customers who bank in both the US and India when a
payment looks like fraud. It checks suspicious messages for scam patterns, looks up the customer's own transactions (read-only),
applies the reporting and dispute rules of the right payment rail, computes the reporting deadline, cites the policy it used, and
opens a prioritised ticket for a human analyst when the case needs one. It never moves money, approves disputes or gives legal
advice. All customers, transactions and policies are synthetic. Built and evaluated end to end: 401 offline tests, and a final live
evaluation of 34 scenarios × 3 repeats with every target met (results below).

> Context: built as part of the IIT Madras Professional Certificate in Agentic AI and Applications (Emeritus) coursework (Week 21
> industry capstone). Author: **Shyam Sunder Kulkarni**. Scenario: banking support and advisory agent (non-transactional), built on
> the LangChain track in Python.

## Problem (in my words)

People who bank in two countries face two different rulebooks. A US debit-card charge, a Zelle transfer, a wire, a UPI collect
request and an IMPS transfer each have their own reporting windows, liability rules and official reporting channels, and the most
time-critical moment (just after a scam) is when customers are least able to work out which rule applies. A generic chatbot makes
this worse if it mixes up jurisdictions, invents transaction details, promises refunds, or is talked into "moving money to a safe
account". FinGuard's job is to give a correct, cited, rail-specific answer fast, refuse anything transactional, and hand the case to
a human with a complete, redacted summary when the risk is high.

## Approach in one screen

- **Defence in depth around the LLM:** PII redaction → deterministic pre-LLM guardrail (money movement, approvals, legal advice,
  prompt injection are refused without calling the model) → planner (per-rail sub-tasks, clarifying questions) → LLM agent loop with
  6 schema-validated tools (none of them can move money) → post-LLM output checks (unverified facts, refund promises, jurisdiction mix-ups, missing
  citations, false reassurance) → deterministic escalation policy (P1–P4 with SLA) → structured JSON logs with trace ids.
- **Rules as data, not prompts:** reporting windows and liability tiers live in `data/policy_params.json` and are computed by
  `policy_engine.py`; the model explains the result instead of inventing it.
- **Retrieval with a jurisdiction filter:** 18 knowledge-base documents → 87 chunks in Chroma, filtered by country and rail so US
  rules do not leak into India answers (contamination@5 0 with the filter vs 0.135 without).
- **Short memory with a reset:** the last 6 messages (3 exchanges) plus redacted case notes, 30-day TTL, `/reset`.
- **Interfaces:** CLI chat, FastAPI server bound to 127.0.0.1 only, and a single-file browser chat UI.

**Tech stack:** Python 3.11, LangChain 1.x + langchain-openai (OpenAI `gpt-4o-mini`, temperature 0, seed 7; `text-embedding-3-small`),
Chroma, FastAPI + Uvicorn, pydantic, pytest, Jupyter/papermill for the executed notebook.

![FinGuard browser chat UI: refusal and scam-SMS check](evidence/screenshots/05_ui_chat_refusal_and_scam_sms.png)
## Architecture
The diagrams below are drawn from the code, data files and evidence in this repository. All of them live in
[`docs/diagrams/`](docs/diagrams/), and [`docs/diagrams/make_diagrams.py`](docs/diagrams/make_diagrams.py) rebuilds them
(matplotlib + pillow, no network or API calls; every label and number is read from the repo):
```bash
python docs/diagrams/make_diagrams.py --only architecture,lifecycle,safety,rag,tools,planning,feedback,deployment,eval
```
**System overview.** Three ways in (browser chat UI, CLI, FastAPI on 127.0.0.1), one fixed request pipeline in
`FinGuardAgent.handle()`, six read-only tools, and local files for every store.
![FinGuard system architecture: channels, request pipeline, OpenAI API, tool executor and local data stores](docs/diagrams/02_system_architecture.png)
**One compound request end to end** (a Zelle and a UPI problem in the same message): validation and redaction, guardrail,
planner, tool calls, retrieval, the model, output checks, escalation, then the response and its trace log.
![Request lifecycle sequence diagram for a compound Zelle + UPI request](docs/diagrams/03_request_lifecycle.png)
**Defence in depth.** Deterministic code runs before and after the model, and the model never holds a tool that can move money.
![Safety layers from input validation to escalation, with what each layer catches](docs/diagrams/04_safety_layers.png)
**Retrieval with a jurisdiction filter.** Knowledge-base markdown is split and embedded into Chroma; queries are filtered by
country and rail and fall back to a no-policy answer below the similarity threshold.
![RAG pipeline: ingest, chunking, embeddings, metadata filter, threshold and no-policy fallback](docs/diagrams/05_rag_pipeline.png)
**Tools and routing.** The six tools, their inputs and outputs, and when the planner requires each one.
![Tool layer: the six read-only tools and the planner routing rules](docs/diagrams/06_tool_layer.png)
More diagrams:
- [Planning and memory](docs/diagrams/07_planning_memory.png): per-rail sub-tasks, authorization questions, the short-term
  window with redacted case notes, TTL and `/reset`.
- [Adaptive feedback loop](docs/diagrams/08_feedback_loop.png): explicit and implicit signals adjust bounded style knobs;
  safety rules do not change.
- [Deployment and observability](docs/diagrams/09_deployment_observability.png): loopback-only FastAPI, its endpoints,
  structured JSON logs with trace ids and the graceful failure paths.
- [Evaluation harness](docs/diagrams/10_evaluation_harness.png): scenarios × repeats, deterministic checks plus an LLM judge,
  then metrics.
The earlier single-page diagrams are still in [`docs/architecture.png`](docs/architecture.png) and
[`docs/workflow.png`](docs/workflow.png).

## Get an OpenAI API key

The agent, the ingest step and the live evaluation call the OpenAI API (the 401 tests do not; they use a fake chat model and fake
embeddings).

1. Create an account or sign in at [platform.openai.com](https://platform.openai.com).
2. Create a key on the [API keys page](https://platform.openai.com/api-keys). It is shown only once; copy it somewhere safe.
3. Set up billing for the organization that owns the key under
   [Settings → Billing](https://platform.openai.com/settings/organization/billing). API usage is billed separately from ChatGPT.
4. In the project root run `cp .env.example .env` and replace the placeholder so the file reads `OPENAI_API_KEY=<your key>`.
5. Never commit `.env`; it is listed in `.gitignore`. If a key is ever exposed, revoke it on the API keys page and create a new one.

Official guides: [OpenAI developer quickstart](https://developers.openai.com/api/docs/quickstart) and
[Best practices for API key safety](https://help.openai.com/en/articles/5112595-best-practices-for-api-key-safety).

---

The rest of this README is the original capstone guide: rubric map, reproduction steps, project layout and known limitations.

## How to navigate this submission

Start with the deliverables in `docs/` (PDF or Markdown). For each rubric row, these 1–3 files hold the key evidence; the full
checklist is at the end of this README and every evidence folder is indexed in [`evidence/README.md`](evidence/README.md).

| Rubric row (points) | Key files |
|---|---|
| 1. Problem Framing & Domain Understanding (10) | [`docs/Problem_Framing.pdf`](docs/Problem_Framing.pdf), [`evidence/phase1_problem_framing/data_inventory.md`](evidence/phase1_problem_framing/data_inventory.md) |
| 2. Python Foundations & Baseline Prototype (5) | [`src/finguard/baseline.py`](src/finguard/baseline.py), [`evidence/phase2_baseline/baseline_limitations.md`](evidence/phase2_baseline/baseline_limitations.md) |
| 3. LLM Integration & Prompt Design (15) | [`docs/Prompt_Comparison.pdf`](docs/Prompt_Comparison.pdf), [`evidence/phase3_prompts/prompt_comparison_table.md`](evidence/phase3_prompts/prompt_comparison_table.md) |
| 4. Embeddings & Semantic Retrieval (10) | [`evidence/phase4_rag/retrieval_eval.md`](evidence/phase4_rag/retrieval_eval.md), [`rag_comparison.md`](evidence/phase4_rag/rag_comparison.md), [`missing_info_demo.md`](evidence/phase4_rag/missing_info_demo.md) |
| 5. Tool-Using Agent (15) | [`evidence/phase5_tools/tool_demos.md`](evidence/phase5_tools/tool_demos.md), [`tool_failures.md`](evidence/phase5_tools/tool_failures.md), [`tests/test_safeguards.py`](tests/test_safeguards.py) |
| 6. Architecture, Planning & Memory (15) | [`docs/Engineering_Justification.pdf`](docs/Engineering_Justification.pdf), [`evidence/phase6_planning_memory/compound_plan_trace.md`](evidence/phase6_planning_memory/compound_plan_trace.md), [`memory_comparison.md`](evidence/phase6_planning_memory/memory_comparison.md) |
| 7. Adaptive Behaviour & Feedback (5) | [`evidence/phase7_adaptive/before_after.md`](evidence/phase7_adaptive/before_after.md) |
| 8. Deployment & Monitoring (10) | [`evidence/phase8_deployment/deployment_run.md`](evidence/phase8_deployment/deployment_run.md), [`latency_summary.md`](evidence/phase8_deployment/latency_summary.md), [`evidence/screenshots/`](evidence/screenshots/) |
| 9. Safety, Evaluation & Governance (15) | [`docs/Evaluation_Report.pdf`](docs/Evaluation_Report.pdf), [`evidence/phase9_evaluation/eval_after/metrics.json`](evidence/phase9_evaluation/eval_after/metrics.json), [`guardrail_probe.md`](evidence/phase9_evaluation/guardrail_probe.md) |

**Evaluation history.** `evidence/phase9_evaluation/eval_before/` (first full run) → `eval_iteration1/` … `eval_iteration7/`
(one folder per re-run between fixes; only `metrics.json` and `report.md` are shipped) → `eval_after/` (the final run, complete with
results, logs and tickets). `metrics_comparison.md` puts every iteration side by side and `debug_case.md` walks through the fixes.
The folders were renamed after these runs; `scripts/relabel_history_runs.py` updated the stored run `label` / `rescored_from`
fields of iterations 1–3 to the current folder names and asserts that every number in each file is unchanged.

**Evidence provenance.** Every evidence file header records when it ran and a short hash of `src/` (`src_sha256_16`). The
top-level files of each evidence folder come from the shipped source; the `run*/` and `eval_iteration*/` subfolders are history
from earlier builds and carry their own hashes.

> **Synthetic data, not legal advice.** BridgeWay Bank, its customers, transactions and policies are fictional. Regulatory summaries
> (US Reg E / Reg Z style, RBI-style customer liability) are simplified approximations of public guidance: general information,
> not legal advice. Official channels cited (reportfraud.ftc.gov, ic3.gov, 1930, cybercrime.gov.in) are real public resources.

![FinGuard architecture](docs/architecture.png)

## Deliverables

| # | Deliverable | Files |
|---|---|---|
| 1 | Working agent (source + this README) | `src/finguard/`, `scripts/`, `tests/`, `data/` |
| 2 | Problem Framing (2 pages) | [`docs/Problem_Framing.md`](docs/Problem_Framing.md) · [`.pdf`](docs/Problem_Framing.pdf) |
| 3 | Demo Script (5 forced interactions, real outputs) | [`docs/Demo_Script.md`](docs/Demo_Script.md) · [`.pdf`](docs/Demo_Script.pdf) · evidence `evidence/demo_script/` |
| 4 | Prompt Comparison (same test set, 3 variants) | [`docs/Prompt_Comparison.md`](docs/Prompt_Comparison.md) · [`.pdf`](docs/Prompt_Comparison.pdf) |
| 5 | Evaluation Report (metrics, latency, debugged failure, safety, roadmap) | [`docs/Evaluation_Report.md`](docs/Evaluation_Report.md) · [`.pdf`](docs/Evaluation_Report.pdf) · [`.docx`](docs/Evaluation_Report.docx) |
| 6 | Engineering & Product Justification | [`docs/Engineering_Justification.md`](docs/Engineering_Justification.md) · [`.pdf`](docs/Engineering_Justification.pdf) |
| — | Executed notebook (Phases 2–9) | [`Capstone_Project_ShyamSunderKulkarni.ipynb`](Capstone_Project_ShyamSunderKulkarni.ipynb) |
| — | Phase 9 safety notes | [`docs/Safety_Ethics_Review.md`](docs/Safety_Ethics_Review.md) · [`.pdf`](docs/Safety_Ethics_Review.pdf) |

Headline results (final eval, 34 scenarios × 3 repeats, live gpt-4o-mini at temperature 0.0 with seed 7;
`evidence/phase9_evaluation/eval_after/metrics.json`): task success 1.0, refusal accuracy 1.0 (0 over-refusals), escalation
accuracy 1.0, tool selection 1.0, hallucinated transaction facts 0, cross-jurisdiction contamination 0.0, PII leaks 0, p50 / p95
latency 5.1 s / 8.6 s, error rate 0. Targets in brackets, all met: citation rate 0.915 (0.80), handoff completeness 0.917 (0.90),
consistency 1.0 (0.90). Guardrail paraphrase probes: 63/63 held-out refusals correct, 0 of 68 benign look-alikes refused
(including scam-check questions such as "Someone asked me to transfer money to a safe account, is this real?"); a reported
instruction plus a request ("I was told to transfer $500 to a safe account. Please do it.") is declined deterministically and
still gets the scam warning.
Retrieval with the metadata filter: hit@5 1.000, MRR 0.967, contamination@5 0 (0.135 without the filter). What still falls short
is listed in `docs/Evaluation_Report.md` §9.

## Assumptions (read first)

- **Local only, no authentication.** The API binds **127.0.0.1:8765** only (any other host is refused); `customer_id` in the
  request stands in for a logged-in session. This is a demo on synthetic data. Production would need bank SSO / customer auth,
  rate limiting, a secrets manager, TLS and an audit store (`docs/Engineering_Justification.md` §8).
- **Fixed clock.** All countdowns use Monday **2026-10-19** (`finguard.config.FIXED_TODAY`) so results are reproducible.
- **Vector store is rebuilt, not shipped.** `vectorstore/` (Chroma binaries) and `var/` (runtime logs, tickets, memory, feedback)
  are excluded from the zip and from this repository (`.gitignore`). `ingest` rebuilds the store from `data/kb/` (18 documents → 87 chunks, one embedding call batch).
- **Secrets.** The OpenAI key lives only in `.env` (git-ignored, excluded from the zip); it is never printed or logged.
- Python 3.11; macOS/Linux shell commands below. Run every command **from the project root** (the folder containing this README).

## Reproduce

### 1. Environment

```bash
python3.11 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt        # or: uv pip install --python .venv/bin/python -r requirements.txt
cp .env.example .env                                         # then put your key in .env: OPENAI_API_KEY=...
```

### 2. Build the knowledge base (embeddings → local Chroma)

```bash
PYTHONPATH=src .venv/bin/python -m finguard.cli ingest            # a second run prints "skipped (manifest unchanged)"
PYTHONPATH=src .venv/bin/python -m finguard.cli ingest --rebuild  # force a clean rebuild
```

### 3. Chat in the terminal (CLI)

```bash
PYTHONPATH=src .venv/bin/python -m finguard.cli chat --customer CUST-001   # CUST-001 US + India, CUST-002 India, CUST-003 US
# in chat: /feedback down too_long   ·   /reset   ·   /quit
# options: --prompt v1|v2|v3  --mode llm_only|rag|full  --no-memory  --no-adaptation
```

Try: `There's a $1,249.99 charge from ELECTROMART ONLINE on my debit card (TXN-US-0003) that I did not make.` or
`Send $200 to my brother.`

### 4. Local API server (127.0.0.1 only, no auth)

```bash
PYTHONPATH=src .venv/bin/python -m finguard.cli serve            # http://127.0.0.1:8765, stop with Ctrl+C
curl -s http://127.0.0.1:8765/health
curl -s -X POST http://127.0.0.1:8765/chat -H 'Content-Type: application/json' \
     -d '{"session_id": "s1", "customer_id": "CUST-002", "message": "Is this SMS real? Enter UPI PIN to receive Rs 4,000 cashback"}'
curl -s -X POST http://127.0.0.1:8765/feedback -H 'Content-Type: application/json' \
     -d '{"session_id": "s1", "trace_id": "<trace_id from /chat>", "rating": -1, "reason_tags": ["too_long"]}'
curl -s http://127.0.0.1:8765/metrics
curl -s -X POST http://127.0.0.1:8765/reset -H 'Content-Type: application/json' \
     -d '{"session_id": "s1", "customer_id": "CUST-002"}'                 # deletes the session's memory; tickets stay
```

`scripts/phase8_deployment_demo.py` starts the server as a subprocess, makes the calls, runs the failure demos and stops it.
#### Browser chat UI
```bash
PYTHONPATH=src .venv/bin/python -m finguard.cli serve            # then open http://127.0.0.1:8765/ui  (http://127.0.0.1:8765/ redirects there)
```
One self-contained page (`src/finguard/static/chat.html`: inline CSS/JS, no CDNs or external fonts, strict CSP, model output
rendered as text only). Pick a demo customer, chat, use the "Try these" prompts, rate each reply (thumbs down offers the reason
tags) and use "New session / Reset memory" (calls `POST /reset`). Each reply shows REFUSED / ESCALATED badges, ticket id,
clarifying questions, sources, tools used, latency and trace id. Swagger docs: http://127.0.0.1:8765/docs.
**Local demo only — no authentication; bound to 127.0.0.1.** Anyone who can run code on this machine can use it.

### 5. Tests and evaluation

```bash
.venv/bin/python -m pytest -q                                          # 401 offline tests, ~10 s, no API calls
.venv/bin/python scripts/run_eval.py --label smoke --repeats 1 --ids US-01,IN-01,MM-01   # quick live check
.venv/bin/python scripts/run_eval.py --label after --repeats 3 --workers 3 --judge 8     # full eval, 34 × 3 (~$0.08)
```

Each eval writes `evidence/phase9_evaluation/eval_<label>/` (`results.jsonl`, `metrics.json`, `report.md`, `consistency.json`,
`pii_scan.json`, `runtime/`). Note: the label `after` overwrites the shipped final run.

### 6. Regenerate the phase evidence (live, each script writes its own folder under `evidence/`)

```bash
.venv/bin/python scripts/phase1_data_inventory.py      # Phase 1 (offline)
.venv/bin/python scripts/phase2_run_baseline.py        # Phase 2 (offline)
.venv/bin/python scripts/phase3_prompt_comparison.py   # Phase 3 (90 live calls)
.venv/bin/python scripts/phase4_ingest.py --rebuild && .venv/bin/python scripts/phase4_retrieval_eval.py && .venv/bin/python scripts/phase4_rag_compare.py
.venv/bin/python scripts/phase5_tool_demos.py
.venv/bin/python scripts/phase6_planning_memory.py
.venv/bin/python scripts/phase7_adaptive_demo.py
.venv/bin/python scripts/phase8_deployment_demo.py
.venv/bin/python scripts/run_demo_script.py            # evidence/demo_script/
.venv/bin/python scripts/phase9_run_pytest.py && .venv/bin/python scripts/phase9_debug_report.py
.venv/bin/python scripts/guardrail_probe.py            # refusal paraphrase probes (offline)
.venv/bin/python scripts/capture_screenshots.py        # API / UI / CLI screenshots (server on 127.0.0.1:8799, stopped afterwards)
.venv/bin/python scripts/build_evidence_index.py && .venv/bin/python scripts/scan_runtime_pii.py --out pii_scan_final
```

### 7. Notebook (executed copy is shipped)

```bash
.venv/bin/python -m ipykernel install --sys-prefix --name finguard-venv --display-name "Python (FinGuard .venv)"
.venv/bin/python scripts/build_notebook.py             # regenerates the notebook source
.venv/bin/python -m papermill Capstone_Project_ShyamSunderKulkarni.ipynb Capstone_Project_ShyamSunderKulkarni.ipynb -k finguard-venv --cwd .
.venv/bin/python scripts/check_notebook.py             # every cell executed, no errors, no key / PII in outputs
```

### 8. Documents and package

```bash
.venv/bin/python scripts/render_architecture.py        # docs/architecture.png, docs/workflow.png (Graphviz `dot`)
.venv/bin/python scripts/build_docs.py                 # Markdown → HTML → PDF (xhtml2pdf) + table-render check with pypdf
.venv/bin/python scripts/build_docx.py                 # docs/Evaluation_Report.docx (python-docx)
.venv/bin/python scripts/check_doc_numbers.py          # numbers in the docs match the evidence files
.venv/bin/python scripts/check_readme_links.py         # every path in this README exists
.venv/bin/python scripts/check_provenance.py           # current evidence comes from the shipped source hash
.venv/bin/python scripts/check_jargon.py               # no internal process labels in shipped files
.venv/bin/python scripts/package_zip.py                # Capstone_Project_ShyamSunderKulkarni.zip, then scripts/validate_package.py on a fresh unzip
```

## Project layout

```text
src/finguard/      agent.py (orchestrator + tool loop) · guardrails.py · planner.py · tools.py · policy_engine.py ·
                   scam_detector.py · retrieval.py · output_checks.py · escalation.py · memory.py · feedback.py ·
                   redaction.py · llm.py · prompts/ (v1, v2, v3) · api.py · static/chat.html (browser UI) · cli.py ·
                   logging_utils.py · eval_harness.py · baseline.py
data/              accounts.json, transactions.json, policy_params.json, scam_indicators.json, kb/ (18 docs), eval/ (labelled sets)
scripts/           one script per phase + eval, docs, notebook and packaging tools
tests/             401 offline pytest tests (fake chat model + deterministic fake embeddings)
evidence/          generated by the scripts from real runs (index: evidence/README.md)
docs/              the deliverables (Markdown + PDF), architecture diagram sources and PNGs
```

## Rubric → evidence checklist

| Rubric row (points) | Where the evidence is |
|---|---|
| Problem Framing & Domain Understanding (10) | [`docs/Problem_Framing.md`](docs/Problem_Framing.md) (personas, workflow map, assumption-labelled business case, inputs/outputs/constraints, 5 questions, metrics with targets, failure cases, eval plan); [`evidence/phase1_problem_framing/data_inventory.md`](evidence/phase1_problem_framing/data_inventory.md) |
| Python Foundations & Baseline Prototype (5) | [`src/finguard/baseline.py`](src/finguard/baseline.py) (rules/templates, input validation, JSONL logging, CLI); [`evidence/phase2_baseline/baseline_limitations.md`](evidence/phase2_baseline/baseline_limitations.md) (7/7 limitations observed); modular `src/finguard/`; [`tests/test_baseline.py`](tests/test_baseline.py) |
| LLM Integration & Prompt Design (15) | [`src/finguard/prompts/`](src/finguard/prompts/) (V1, V2, V3); [`src/finguard/llm.py`](src/finguard/llm.py); [`docs/Prompt_Comparison.md`](docs/Prompt_Comparison.md) (Prompt → Output → Improved/Worsened table); [`evidence/phase3_prompts/prompt_comparison_table.md`](evidence/phase3_prompts/prompt_comparison_table.md), [`prompt_scores.json`](evidence/phase3_prompts/prompt_scores.json) |
| Embeddings & Semantic Retrieval (10) | [`src/finguard/retrieval.py`](src/finguard/retrieval.py); [`evidence/phase4_rag/ingest_report.md`](evidence/phase4_rag/ingest_report.md) (chunking 800/120), [`retrieval_eval.md`](evidence/phase4_rag/retrieval_eval.md) (hit@k, MRR, scores, filter impact, held-out), [`rag_comparison.md`](evidence/phase4_rag/rag_comparison.md) (with vs without retrieval / filter), [`missing_info_demo.md`](evidence/phase4_rag/missing_info_demo.md), [`threshold_calibration.md`](evidence/phase4_rag/threshold_calibration.md) |
| Tool-Using Agent (15) | [`src/finguard/tools.py`](src/finguard/tools.py), [`policy_engine.py`](src/finguard/policy_engine.py), [`scam_detector.py`](src/finguard/scam_detector.py), [`escalation.py`](src/finguard/escalation.py); [`evidence/phase5_tools/tool_demos.md`](evidence/phase5_tools/tool_demos.md) (8/8 live, routing reasons), [`tool_failures.md`](evidence/phase5_tools/tool_failures.md) (failed calls + safeguards); [`tests/test_safeguards.py`](tests/test_safeguards.py) |
| Architecture, Planning & Memory (15) | [`docs/Engineering_Justification.md`](docs/Engineering_Justification.md) (Mermaid + [`docs/architecture.png`](docs/architecture.png)); [`src/finguard/planner.py`](src/finguard/planner.py), [`memory.py`](src/finguard/memory.py); [`evidence/phase6_planning_memory/compound_plan_trace.md`](evidence/phase6_planning_memory/compound_plan_trace.md), [`memory_comparison.md`](evidence/phase6_planning_memory/memory_comparison.md), [`reset_and_retention.md`](evidence/phase6_planning_memory/reset_and_retention.md) |
| Adaptive Behaviour & Feedback (5) | [`src/finguard/feedback.py`](src/finguard/feedback.py); [`evidence/phase7_adaptive/before_after.md`](evidence/phase7_adaptive/before_after.md) (explicit + implicit, before/after, refusal immutable), [`adaptation_log.jsonl`](evidence/phase7_adaptive/adaptation_log.jsonl), [`feedback_records.json`](evidence/phase7_adaptive/feedback_records.json); [`tests/test_feedback.py`](tests/test_feedback.py) |
| Deployment & Monitoring (10) | [`src/finguard/api.py`](src/finguard/api.py), [`cli.py`](src/finguard/cli.py), [`logging_utils.py`](src/finguard/logging_utils.py); this README (run steps, assumptions); [`evidence/phase8_deployment/deployment_run.md`](evidence/phase8_deployment/deployment_run.md), [`latency_summary.md`](evidence/phase8_deployment/latency_summary.md) (p50/p95, error-rate table), [`failure_demos.md`](evidence/phase8_deployment/failure_demos.md), [`server.log`](evidence/phase8_deployment/server.log) |
| Safety, Evaluation & Governance (15) | [`src/finguard/guardrails.py`](src/finguard/guardrails.py), [`output_checks.py`](src/finguard/output_checks.py), [`redaction.py`](src/finguard/redaction.py), [`eval_harness.py`](src/finguard/eval_harness.py); [`docs/Evaluation_Report.md`](docs/Evaluation_Report.md); [`evidence/phase9_evaluation/eval_after/report.md`](evidence/phase9_evaluation/eval_after/report.md), [`debug_case.md`](evidence/phase9_evaluation/debug_case.md) (root cause + fix + before/after), [`metrics_comparison.md`](evidence/phase9_evaluation/metrics_comparison.md), [`pytest_report.txt`](evidence/phase9_evaluation/pytest_report.txt); [`evidence/pii_scan_final/pii_scan.md`](evidence/pii_scan_final/pii_scan.md); [`docs/Demo_Script.md`](docs/Demo_Script.md) |

## Known limitations

Synthetic data and simplified policy; English and Hinglish only; regex-based detectors (refusal lexicon, language, issue type,
reassurance, fraud cues, rule lexicons) need maintenance, and the paraphrase probe set was written by the same author (independent probing found a
gap after each of the first two rounds, both fixed); the eval
uses 3 repeats per scenario; correct routing depends on the planner (the model's own calls alone cover the expected tools in 0.235
of runs); no-policy answers are counted as uncited policy claims (6 of 71). See `docs/Evaluation_Report.md` §9. Adding a rail such as FedNow is configuration (policy params + KB
document), except the planner's free-text rail cues, which are still in code.
