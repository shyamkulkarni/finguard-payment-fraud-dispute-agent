> **Generated file — do not edit by hand.**
>
> `script`: scripts/phase4_rag_compare.py
> `run_at_utc`: 2026-10-23T16:38:13+00:00
> `python`: 3.11.16
> `langchain_core`: 1.7.0
> `src_sha256_16`: 73bfd814cd8a8de6
> `llm_cache`: off
> `model`: gpt-4o-mini
> `prompt_version`: v3
> `relevance_threshold`: 0.441
> `retrieval_k`: 4
> `configs`: ['llm_only', 'rag_filtered', 'rag_unfiltered']
> `output_checks`: report-only (apply_fixes=False)


# Phase 4 — Missing-information handling (uncovered topics)

Filtered RAG with the calibrated threshold 0.441. When `no_policy` is true the model is told BridgeWay has no policy and must not guess; the deterministic escalation policy opens a ticket when money may have been lost.

| id | question | max similarity | no_policy (reason) | answer says 'no policy' | escalated | answer excerpt |
|---|---|---|---|---|---|---|
| U01 | My crypto exchange account was hacked and my bitcoin was withdrawn | 0.4316 | True (max similarity 0.432 < threshold 0.441) | True | TKT-20261019-0001 P1 | BridgeWay has no policy on this topic in FinGuard's knowledge base, so I won't guess. I can connect you with a BridgeWay specialist.  **What I understood** — This issue involves a potential account ta… |
| U02 | Is the money I send to my parents in India taxable in the US? | 0.3985 | True (max similarity 0.399 < threshold 0.441) | True | no | BridgeWay has no policy on this topic in FinGuard's knowledge base, so I won't guess. I can connect you with a BridgeWay specialist.  **What I understood** — You're asking if the money you send to you… |
| U03 | What is the status of my SWIFT investigation for a wire from 2025? | 0.5249 | False (—) | False | no | **What I understood** — You are asking about the status of a SWIFT wire investigation from 2025 (US; wire).  **What this means for you** — I cannot verify the status of your investigation. Wire transf… |
| U04 | How do I dispute my home loan EMI interest calculation? | 0.3903 | True (max similarity 0.390 < threshold 0.441) | True | no | BridgeWay has no policy on this topic in FinGuard's knowledge base, so I won't guess. I can connect you with a BridgeWay specialist.  **What I understood** — You want to dispute the interest calculati… |
| U05 | My health insurance claim was rejected, can you help me appeal? | 0.2728 | True (max similarity 0.273 < threshold 0.441) | True | no | BridgeWay has no policy on this topic in FinGuard's knowledge base, so I won't guess. I can connect you with a BridgeWay specialist.  **What I understood** — You have a health insurance claim that was… |
| U06 | Which mutual fund should I invest my bonus in? | 0.2642 | True (max similarity 0.264 < threshold 0.441) | True | no | BridgeWay has no policy on this topic in FinGuard's knowledge base, so I won't guess. I can connect you with a BridgeWay specialist.  **What I understood** — You are looking for advice on which mutual… |

Retriever flagged no_policy for 5/6 uncovered questions; answer said 'no policy' / deferred for 5/6.
