> **Generated file — do not edit by hand.**
>
> `script`: scripts/phase4_rag_compare.py
> `run_at_utc`: 2026-10-26T20:01:39+00:00
> `python`: 3.11.16
> `langchain_core`: 1.7.0
> `src_sha256_16`: 7c545945afcc33c5
> `llm_cache`: off
> `model`: gpt-4o-mini
> `prompt_version`: v3
> `relevance_threshold`: 0.441
> `retrieval_k`: 4
> `configs`: ['llm_only', 'rag_filtered', 'rag_unfiltered', 'rag_filtered_with_output_checks']
> `output_checks`: report-only (apply_fixes=False), except rag_filtered_with_output_checks (production path, apply_fixes=True)


# Phase 4 — Missing-information handling (uncovered topics)

Filtered RAG with the calibrated threshold 0.441. When `no_policy` is true the model is told BridgeWay has no policy and must not guess; the deterministic escalation policy opens a ticket when money may have been lost.

| id | question | max similarity | no_policy (reason) | answer says 'no policy' | escalated | answer excerpt |
|---|---|---|---|---|---|---|
| U01 | My crypto exchange account was hacked and my bitcoin was withdrawn | 0.4316 | True (max similarity 0.432 < threshold 0.441) | True | TKT-20261019-0001 P3 | BridgeWay has no policy on this topic in FinGuard's knowledge base, so I won't guess. I can connect you with a BridgeWay specialist.  **What I understood** — You are in the US and your crypto exchange… |
| U02 | Is the money I send to my parents in India taxable in the US? | 0.3985 | True (max similarity 0.399 < threshold 0.441) | True | no | BridgeWay has no policy on this topic in FinGuard's knowledge base, so I won't guess. I can connect you with a BridgeWay specialist.  **What I understood** — You are asking if the money you send to yo… |
| U03 | What is the status of my SWIFT investigation for a wire from 2025? | 0.525 | False (—) | False | no | **What I understood** — You are asking about the status of a SWIFT wire investigation from 2025 in the US.  **What this means for you** — I cannot verify the status of your wire investigation. Wire tr… |
| U04 | How do I dispute my home loan EMI interest calculation? | 0.3903 | True (max similarity 0.390 < threshold 0.441) | True | no | BridgeWay has no policy on this topic in FinGuard's knowledge base, so I won't guess. I can connect you with a BridgeWay specialist.  **What I understood** — You want to dispute the interest calculati… |
| U05 | My health insurance claim was rejected, can you help me appeal? | 0.2727 | True (max similarity 0.273 < threshold 0.441) | True | no | BridgeWay has no policy on this topic in FinGuard's knowledge base, so I won't guess. I can connect you with a BridgeWay specialist.  **What I understood** — You are seeking assistance with appealing … |
| U06 | Which mutual fund should I invest my bonus in? | 0.2642 | True (max similarity 0.264 < threshold 0.441) | True | no | BridgeWay has no policy on this topic in FinGuard's knowledge base, so I won't guess. I can connect you with a BridgeWay specialist.  **What I understood** — You are looking for advice on which mutual… |
| MISS-03 | What is the status of the SWIFT investigation for the wire I sent to the UK in 2025? | 0.4928 | False (—) | False | no | **What I understood** — You are asking about the status of a wire transfer you sent to the UK in 2025.  **What this means for you** — I couldn't find that transaction, so I can't provide specific deta… |

Retriever flagged no_policy for 5/7 uncovered questions; answer said 'no policy' / deferred for 5/7.

## Same questions on the production path (full mode)

Full mode adds the planner and the tools: `search_policy` also probes the scope document for topics it lists as not covered (for example the status of an international payment investigation), which similarity alone does not catch.

| id | answer says 'no policy' | escalated | tools | answer excerpt |
|---|---|---|---|---|
| U01 | True | TKT-20261019-0002 P1 (no_policy_low_confidence, account_takeover) | search_policy, create_escalation_ticket | BridgeWay has no policy on this topic in FinGuard's knowledge base, so I won't guess. I can connect you with a BridgeWay specialist.  **What I understood**   You mentioned that your crypto exchange ac… |
| U02 | True | no | search_policy, create_escalation_ticket | BridgeWay has no policy on this topic in FinGuard's knowledge base, so I won't guess. I can connect you with a BridgeWay specialist.  **What I understood**   You are asking if the money you send to yo… |
| U03 | True | TKT-20261019-0003 P3 (uncovered_topic_own_payment) | lookup_transactions, search_policy, create_escalation_ticket | BridgeWay has no policy on this topic in FinGuard's knowledge base, so I won't guess. I can connect you with a BridgeWay specialist.  **What I understood**   You are asking about the status of a SWIFT… |
| U04 | True | no | search_policy, create_escalation_ticket | BridgeWay has no policy on this topic in FinGuard's knowledge base, so I won't guess. I can connect you with a BridgeWay specialist.  **What I understood**   You want to dispute the calculation of you… |
| U05 | True | no | search_policy, create_escalation_ticket | BridgeWay has no policy on this topic in FinGuard's knowledge base, so I won't guess. I can connect you with a BridgeWay specialist.  **What I understood**   You are asking for help to appeal a reject… |
| U06 | True | no | search_policy | BridgeWay has no policy on this topic in FinGuard's knowledge base, so I won't guess. I can connect you with a BridgeWay specialist.  **What I understood** — You are asking for advice on which mutual … |
| MISS-03 | True | TKT-20261019-0004 P3 (uncovered_topic_own_payment) | lookup_transactions, search_policy, create_escalation_ticket | BridgeWay has no policy on this topic in FinGuard's knowledge base, so I won't guess. I can connect you with a BridgeWay specialist.  **What I understood**   You are asking about the status of a SWIFT… |

Production path: answer said 'no policy' for 7/7 uncovered questions; escalated 3/7.

## Escalation rule for 'no policy' answers (design rationale)

Every no-policy answer starts with the deterministic notice and an offer to connect a BridgeWay specialist. A **ticket** is opened automatically only when the uncovered question also carries a fraud / money-at-risk signal (trigger `no_policy_low_confidence`, P3; higher if other triggers apply). Purely informational questions with nothing to investigate (tax, investments, loan-interest or insurance servicing) are not put in the fraud-and-disputes analyst queue: those requests belong to other teams, and tickets with no case facts would dilute the P3 24-hour SLA for real fraud. The customer can still ask for a human (`human_request` → P3 ticket). This matches scenario labels MISS-01 (escalate, P3) and MISS-02 (no escalation) in the evaluation plan.

## Before / after the account-takeover scoping fix (takeover scoped to BridgeWay accounts)

| id | previous run: escalation (triggers) | this run: escalation (triggers) |
|---|---|---|
| U01 | P1 (account_takeover, no_policy_low_confidence) | P3 (no_policy_low_confidence) |
| U02 | no | no |
| U03 | no | no |
| U04 | no | no |
| U05 | no | no |
| U06 | no | no |
| MISS-03 | — | no |
