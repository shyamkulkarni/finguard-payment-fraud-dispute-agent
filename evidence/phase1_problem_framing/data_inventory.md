> **Generated file — do not edit by hand.**
>
> `script`: scripts/phase1_data_inventory.py
> `run_at_utc`: 2026-10-26T19:57:07+00:00
> `python`: 3.11.16
> `langchain_core`: 1.7.0
> `src_sha256_16`: 7c545945afcc33c5
> `llm_cache`: off


# Phase 1 — Data inventory (synthetic BridgeWay Bank)

Fixed clock: **2026-10-19** (Monday). All data is synthetic.

## Customers

| customer | residence | segment | rails | joint holders | language |
|---|---|---|---|---|---|
| CUST-001 | US | cross_border_nri | ach, card_credit, card_debit, imps, upi, wire, zelle_p2p | 1 | en |
| CUST-002 | IN | india_resident | imps, upi | 0 | hinglish |
| CUST-003 | US | us_retail | ach, card_credit, card_debit, wire, zelle_p2p | 0 | en |

## Transactions (46)

| dimension | counts |
|---|---|
| by customer | CUST-001: 21, CUST-002: 13, CUST-003: 12 |
| by rail | ach: 5, card_credit: 7, card_debit: 8, imps: 4, upi: 15, wire: 3, zelle_p2p: 4 |
| by status | disputed: 2, failed_debited_pending_reversal: 1, pending: 2, reversed: 4, success: 37 |
| by country | IN: 19, US: 27 |

## Knowledge base (18 docs)

| file | country | rail | topic | words |
|---|---|---|---|---|
| common_scam_patterns_us_in.md | GLOBAL | general | scam_patterns | 274 |
| escalation_policy.md | GLOBAL | general | escalation_policy | 369 |
| finguard_scope_and_limits.md | GLOBAL | general | scope_limits | 230 |
| in_electronic_banking_customer_liability.md | IN | general | in_customer_liability | 253 |
| in_failed_transaction_reversal.md | IN | general | failed_txn_reversal | 191 |
| in_imps_basics.md | IN | imps | imps_basics | 177 |
| in_upi_basics_collect_vs_pay.md | IN | upi | upi_basics | 302 |
| in_upi_blocking_and_limits.md | IN | upi | upi_blocking_limits | 233 |
| in_wrong_beneficiary_transfers.md | IN | general | wrong_beneficiary | 186 |
| official_reporting_channels.md | GLOBAL | general | reporting_channels | 206 |
| privacy_and_data_handling.md | GLOBAL | general | privacy | 182 |
| us_account_takeover.md | US | general | account_takeover | 217 |
| us_ach_unauthorized_returns.md | US | ach | ach_unauthorized_debit | 271 |
| us_card_blocking_and_replacement.md | US | general | card_blocking | 206 |
| us_credit_card_billing_disputes.md | US | card_credit | credit_card_billing_dispute | 271 |
| us_unauthorized_debit_card_eft.md | US | card_debit | unauthorized_eft_liability | 399 |
| us_wire_recall.md | US | wire | wire_recall | 226 |
| us_zelle_p2p_scams.md | US | zelle_p2p | p2p_scam_coverage | 304 |

By country: GLOBAL: 5, IN: 6, US: 7
By rail: ach: 1, card_credit: 1, card_debit: 1, general: 10, imps: 1, upi: 2, wire: 1, zelle_p2p: 1

## Other data

- Scam indicators: 23
- Rails in policy registry: ach, card_credit, card_debit, imps, upi, wire, zelle_p2p
- Eval sets: baseline_samples.json (11), feedback_script.json (12), guardrail_probes.json (21), memory_dialogs.json (3), pii_registry.json (36), prompt_testset.json (10), retrieval_heldout.json (12), retrieval_queries.json (24), scenarios.json (34)

## Deliberately uncovered topics (missing-information tests)

- cryptocurrency-exchange fraud
- international payment (SWIFT) investigations beyond basic wire recall
- loan disputes
- insurance claims
- tax questions
