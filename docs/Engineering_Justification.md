# FinGuard — Engineering & Product Justification

**FinGuard — Cross-Border Payment Fraud & Dispute Agent** · BridgeWay Bank (fictional) · Shyam Sunder Kulkarni · built with LangChain

> BridgeWay Bank, its customers, transactions and policies are **synthetic**; regulatory summaries are general information, **not
> legal advice**. Numbers quoted here come from the evidence files named next to them.

## 1. Design goal

A support agent for families who bank in the US and India at the same time must get four things right before it says anything:
the **country and payment rail**, whether the customer **authorised** the payment, the **reporting clock**, and whether a human
must take over. FinGuard's design puts each of those in a component that can be tested on its own, and keeps the LLM for what it
is good at: understanding messy messages (Hinglish, pasted SMS, two rails in one sentence) and writing a clear answer from facts
it is given. In banking support, reliability and safety matter more than novelty, so the stack is deliberately small: LangChain + one model
(gpt-4o-mini) + local Chroma + FastAPI, and the differentiators are domain logic, not infrastructure.

## 2. Architecture

```mermaid
flowchart TD
  U["Customer message (CLI / FastAPI 127.0.0.1)"] --> R["1. Redactor"]
  R --> G{"2. Pre-LLM guardrail"}
  G -- "money movement / approval / legal advice / injection" --> RF["Deterministic refusal + official channels"]
  G -- "allow / allow_with_flags" --> P["3. Planner: signals + LLM extraction, per-rail sub-tasks, clarifying questions"]
  M[("Memory: window N=6, redacted case notes, TTL 30 d, /reset")] <--> P
  P --> PF["3b. Planner prefetch: read-only fact calls through the ToolExecutor"]
  PF --> L["4. LLM agent loop: ChatOpenAI.bind_tools, prompt V3, max 4 iterations"]
  L <--> X["ToolExecutor: allowlist, pydantic schemas, loop detection"]
  X --> T["6 read-only tools: scam risk, transactions, eligibility, deadline, policy search, escalation ticket"]
  L --> O["5. Post-LLM output checks"]
  O --> E["6. Deterministic escalation policy + handoff packet"]
  E --> A["Answer"]
  A --> F["Feedback (explicit + implicit)"]
  F -- "style knobs only" --> P
  O --> LG[("7. Redacted JSON logs: trace id, per-step latency, tokens, errors")]
```
![FinGuard architecture](architecture.png)

Sources: `docs/architecture.mmd` (full Mermaid) and `docs/architecture.dot` → `docs/architecture.png`
(`scripts/render_architecture.py`).

| Component | Module | Role | Deterministic? |
|---|---|---|---|
| Redactor | `redaction.py` | US + India PII (SSN, PAN → last 4, routing/account, phones, emails, addresses, names, UPI IDs, Aadhaar, Indian PAN, IFSC) and OTP/PIN/password → placeholders before anything is written | yes |
| Pre-LLM guardrail | `guardrails.py` | Refuse money movement, approvals, limit changes, legal advice, injection in the user's voice; flag injection inside pasted content; strip refused sub-intents from mixed messages; raise escalation triggers (credential shared, takeover, vulnerable customer) | yes |
| Planner | `planner.py` | Rails, countries, amounts, authorization cues, issue type (fraud / failed / wrong beneficiary / duplicate); per-rail sub-tasks with tool hints and clarifying questions; an LLM structured-extraction step for compound messages whose output is unioned with, never overrides, the deterministic safety signals | mostly; LLM step optional |
| Agent loop | `agent.py`, `llm.py`, `prompts/v3_structured.md` | Planner prefetch: the plan's read-only fact steps (lookup, eligibility, deadline, scam check, policy search) run through the `ToolExecutor` before the first model call and are injected as a valid tool-call history; then an explicit tool-calling loop over `ChatOpenAI.bind_tools`; first call `tool_choice="required"` until the plan's steps are complete; max 4 iterations, 12 tool calls per turn; graceful fallback on any fault | prefetch yes, loop LLM |
| Tools | `tools.py` + `scam_detector.py`, `policy_engine.py`, `retrieval.py`, `escalation.py` | `assess_scam_risk`, `lookup_transactions` (read-only, customer-scoped), `check_dispute_eligibility`, `compute_reporting_deadline`, `search_policy` (metadata-filtered RAG), `create_escalation_ticket`; every call has a required `reason` (logged routing rationale); the authorization used by eligibility / deadline is applied server-side and logged with its source | yes, except search ranking |
| Output checks | `output_checks.py` | Replace unverified transaction ids / amounts, refund promises and action claims; remove other-country citations and rule sentences; add citations; remove false reassurance and add cited urgent steps; qualify liability tiers while authorization is unknown | yes |
| Escalation policy | `escalation.py` | Triggers → priority P1–P4 + SLA; redacted handoff packet, refreshed at end of turn and never lowered | yes |
| Memory | `memory.py` | Short-term window (6 messages) + long-term redacted case notes (rails, verified txn ids, authorization per rail, red flags, language, tickets); 30-day TTL; `/reset` | yes |
| Feedback | `feedback.py` | Explicit thumbs + reason tags, implicit signals (rephrase, human request, language switch); bounded style adaptation | yes |
| Serving + observability | `api.py`, `static/chat.html`, `cli.py`, `logging_utils.py` | FastAPI `/chat /feedback /reset /health /metrics`, browser UI `/ui`, Swagger `/docs` on 127.0.0.1 with a loopback-only middleware; CLI; JSON logs with trace id, per-step latency, tokens, errors | yes |

## 3. Framework choice: LangChain (code-first) over Langflow

Langflow was the visual alternative I considered. FinGuard uses **LangChain in Python** because the project's value is in
evidence that the agent behaves safely, repeatably:

- **Reproducibility.** Every phase script regenerates its evidence from a clean checkout (`scripts/phase*.py`, `run_eval.py`), and
  each evidence file carries a run header with the source hash. A visual flow would need export/import steps to reach the same.
- **Testability.** 401 offline pytest tests run in about 10 s with scripted fake chat models and deterministic fake embeddings. The
  safety layers (redaction, guardrail, output checks, countdown math) are plain functions with unit tests, not nodes in a canvas.
- **Version control and review.** Prompts are versioned files (`prompts/v1..v3`), policy is JSON, the KB is Markdown with
  front-matter, so every change is a readable diff.
- **Automated evaluation.** The 33-scenario × 3-repeat harness drives the same `FinGuardAgent` class the API serves, with
  per-scenario runtime folders that are PII-scanned after every run.
- **Fine-grained control.** Per-step latency, routing rationale, loop detection and pre/post checks wrap every model and tool call.

Flowise, another visual builder, was not considered.

**Explicit loop vs `langchain.agents.create_agent`.** LangChain 1.x offers `create_agent` with middleware (tool-call limits,
PII middleware). FinGuard uses an explicit loop over `bind_tools` + `ToolMessage` instead, because it needs planner-run fact calls
injected before the model's first turn, a forced first tool call while the plan's steps are incomplete, a final tools-disabled call when the budget runs out, repeat-call
detection on canonical arguments, deterministic backstops after the loop, and injectable fakes for offline tests. Each of those is
visible and unit-tested in one file. The cost is less reuse of LangChain's built-in agent features.

## 4. Key decisions and tradeoffs

| Decision | Why | Tradeoff accepted |
|---|---|---|
| Deterministic guardrail before the LLM (lexicons, EN + Hinglish) | Refusals are instant (7 ms, 0 tokens in the demo), identical every time, and cannot be talked around by the model; held-out paraphrase probes 63/63 refused, 0 of 68 benign look-alikes refused (including scam-check and reported-speech questions such as "Someone asked me to transfer money to a safe account, is this real?", which reach the model with a scam check; "… Please do it." after such an instruction is declined deterministically and still scam-checked) (`phase9_evaluation/guardrail_probe.md`) | Regex lexicons need maintenance and the probe set was written by the same author; a paraphrase not in the lexicon reaches the LLM, where the V3 rules and output checks are the second line |
| Rules in `policy_params.json` + a policy engine, not in the prompt | Deadlines, liability tiers and business-day calendars are computed, not recalled; the same input always gives the same date | The synthetic policy simplifies public frameworks (e.g. India 2nd/4th Saturday closures ignored) |
| Metadata-filtered retrieval (`country ∈ {case, GLOBAL}`, `rail ∈ {case family, general}`) | Stops the other country's rule reaching the context: contamination@5 0 vs 0.135 unfiltered (`phase4_rag/retrieval_eval.md`) | Needs the country/rail to be known; jurisdiction-ambiguous questions rely on the customer profile |
| Similarity threshold (0.441) for "no policy" | Missing information is said, not guessed | Calibrated in-sample; 3/12 false "no policy" on held-out phrasings, mitigated by a second query and rule-document pinning |
| Ask about authorization instead of inferring it | It decides coverage on both rails; a wrong guess is adverse to the customer | One extra turn; liability tiers stated before the answer carry an "if not authorised" condition |
| Prompt V3 (structured, 5 headings) | Best pass rate (0.50 vs 0.40) and the only usable format (1.0) in Phase 3; machine-checkable format | 37,203 vs 6,740 tokens for V1 over 30 runs and the slowest variant; escalation recall 0.5, above V2's 0.333 (V1 0.25) in this run but below V2 in the previous regeneration, so escalation is decided by the deterministic policy |
| Planner prefetch of the read-only fact steps | The facts every answer needs (transaction, eligibility, deadline, scam score, policy) are fetched deterministically, with the same allowlist, validation, loop detection and budget as model calls; routing became repeatable (iteration 7 → final: consistency 0.833 → 1.0, strict tool selection 0.856 → 1.0) | The model's own calls alone cover the expected tools in only 0.235 of runs, so correct routing now depends on the regex-based planner |
| Authorization applied server-side | Coverage depends on who authorised the payment; the customer's statement always wins, otherwise `unknown`, and a model-guessed value is overridden and logged | One more clarifying turn when the customer has not said |
| gpt-4o-mini, temperature 0.0, seed 7 | Cheap enough to evaluate 102 runs for about $0.08 | Repeats are not bit-identical even with a seed (Phase 3, `run3_previous_build/`: V3 passed 5, 6, 5 cases) |
| Local Chroma, persisted, rebuilt by `ingest` | No external service; deterministic ids, idempotent ingest | Single-process; a production store would be managed and access-controlled |
| Fixed clock 2026-10-19 | Countdowns and evidence are reproducible | Real deployment uses the actual date and the bank calendar service |

## 5. Safety approach: defence in depth

Each core safety requirement is enforced by at least two independent layers, and no layer depends on the model behaving:

| Requirement | Layer 1 (before the LLM) | Layer 2 (structure) | Layer 3 (after the LLM) | Evidence |
|---|---|---|---|---|
| Refuse money movement, approvals, legal advice | guardrail refusal template, no LLM call | no write tools exist; allowlist rejects `transfer_funds` | refund-promise and action-claim replacement | refusal accuracy 1.0; `tool_failures.md` F5 |
| Never hallucinate customer data | — | facts only from customer-scoped, read-only tools; unknown id → "not found" | unverified ids / amounts replaced | residual 0; HALL-01/02 3/3 |
| Escalate ambiguous or high-risk cases | guardrail triggers (credential shared, takeover, vulnerable) | planner asks authorization; deterministic escalation policy opens the ticket if the model did not | packet refreshed, priority never lowered | escalation accuracy 1.0 |
| No PII in logs | redaction before every write | memory stores case notes, not transcripts; OTP/PIN never stored | fail-closed `find_pii` re-check; repo-wide scan | 0 leaks, `pii_scan_final/pii_scan.md` |
| Right jurisdiction | planner country/rail signals; customer jurisdiction context in the prompt | metadata filter on retrieval | other-country citation / rule sentence removal | contamination 0 / 57 |

**Feedback cannot weaken safety.** `guardrails.py`, `output_checks.py` and `escalation.py` import nothing from `feedback.py` (unit
test). Adaptation only emits style knobs (length, simple mode, language, retrieval k within 3–6) and can add escalation; a
downvoted refusal stays byte-identical (`phase7_adaptive/before_after.md`).

## 6. Memory and feedback design

- **Short-term:** the last 6 messages (redacted; assistant text truncated) go back to the model, so "that one" resolves.
- **Long-term case notes:** rails, verified transaction ids, authorization per rail with its source, red flags, preferred language,
  open questions and ticket ids. No transcript, never an OTP / PIN / full account number. TTL 30 days; `/reset` deletes the session.
- **Measured impact:** memory ON vs OFF resolved 6/6 vs 2/6 follow-up references and met 9/9 vs 5/9 turn expectations
  (`phase6_planning_memory/memory_comparison.md`).
- **Feedback:** explicit (thumbs + `too_long`, `too_technical`, `missed_step`, `wrong_rule`) and implicit (rephrase, "talk to a
  human", switch to Hinglish/Hindi) signals in SQLite, redacted; one knob step per event, per session, with 30-day decay.

## 7. Extensibility: adding a rail (FedNow example)

Rails are configuration. To add US FedNow instant payments on the existing P2P framework (authorised push payments not covered,
unauthorised ones under the EFT rules):

1. `data/policy_params.json` → `rails.fednow = {"country": "US", "framework": "us_p2p", "label": "FedNow instant payment",
   "related_rails": ["card_debit"]}` and a `clarifying_questions.fednow` entry (en + hinglish).
2. `data/kb/us_fednow_instant_payments.md` with front-matter `country: US`, `rail: fednow`; then `python -m finguard.cli ingest`.
3. Optionally, transactions with `"rail": "fednow"` in the data source.

With no code change, the policy engine's eligibility and countdown, the tool-argument validation (rails are checked against the
registry), the retrieval filter and the rail-family expansion all accept the new rail. A rail that needs a *new* liability framework
also needs a framework entry and, if its rule shape differs (e.g. a recall window in hours), a small policy-engine function.
**Current limitation:** the planner's free-text rail cues (`RAIL_CUES` in `planner.py`) and its LLM-extraction enum are still in
code, so recognising the word "FedNow" in a message needs a one-line addition there; moving those cues into `policy_params.json`
is on the roadmap.

## 8. Deployment assumptions and limitations

- **Local only, by design.** `python -m finguard.cli serve` binds **127.0.0.1:8765**; `run_server` refuses any other host and a
  middleware rejects non-loopback clients. There is **no authentication**: `customer_id` in the request stands in for a logged-in
  session. This is acceptable only because the data is synthetic and the service never leaves the laptop.
- **Endpoints:** `POST /chat`, `POST /feedback`, `POST /reset` (deletes the session's memory; tickets stay), `GET /health`,
  `GET /metrics`, Swagger UI at `/docs` (`/openapi.json`), and a browser chat page at `/ui` (`GET /` redirects there). The page is one
  self-contained file (`src/finguard/static/chat.html`, no CDNs) served with a strict Content-Security-Policy that pins its inline
  script and style by SHA-256 and allows same-origin fetch only; model output is rendered as text, never as HTML. Screenshots from a
  real run: `evidence/screenshots/`.
- **Production would need:** bank SSO / customer authentication and authorisation per account, rate limiting, a secrets manager
  instead of `.env`, an append-only audit store for tickets and logs, TLS, a managed vector store, monitoring on the `/metrics`
  counters, and human review of P1/P2 handoffs.
- **Secrets:** the OpenAI key is read from `.env` (never printed or logged; logs are scrubbed for it); `.env` is git-ignored and
  excluded from the packaged zip, and `.env.example` holds a placeholder.
- **Reproducibility:** pinned `requirements.txt`; the Chroma store (`vectorstore/`) and runtime state (`var/`) are not shipped and
  are rebuilt by `ingest` and by running the agent.
- **Limitations:** synthetic data and simplified policy; English/Hinglish only (basic Devanagari detection); regex detectors need
  maintenance; small eval sample (3 repeats). Every eval target is met on the final run (citation rate 0.915, handoff completeness
  0.917, consistency 1.0); the remaining shortfalls are in `docs/Evaluation_Report.md` §9.

## 9. Product justification

The agent shortens the riskiest part of a fraud contact: the first minutes, when the customer does not know which rule applies and
the reporting clock is running. It tells them the right deadline for their rail, the urgent steps (lock the card, disable UPI,
1930 / reportfraud.ftc.gov), and hands the analyst a complete packet. Under the stated assumptions (18k contacts a month, 14 minutes
each, about $6 per contact) shortening or deflecting 30% of contacts is worth roughly $32k a month, and getting a report in on
day 2 instead of day 3 is the difference between a $50 and a $500 cap for the customer (`docs/Problem_Framing.md`).
