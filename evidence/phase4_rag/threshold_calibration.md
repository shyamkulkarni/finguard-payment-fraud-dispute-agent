> **Generated file — do not edit by hand.**
>
> `script`: scripts/phase4_retrieval_eval.py
> `run_at_utc`: 2026-10-26T20:01:38+00:00
> `python`: 3.11.16
> `langchain_core`: 1.7.0
> `src_sha256_16`: 7c545945afcc33c5
> `llm_cache`: off
> `embed_model`: text-embedding-3-small
> `k`: 5
> `labelled_queries`: 24
> `uncovered_queries`: 6
> `configured_threshold`: 0.441
> `calibrated_threshold`: 0.441
> `calibration`: in-sample (the 24+6 queries reported here)
> `heldout_queries`: 12+6 (data/eval/retrieval_heldout.json, not used for calibration)
> `query_embedding_calls`: 48


# Phase 4 — Similarity threshold calibration (missing-information handling)

Rule: `no_policy = max_similarity < threshold OR top hit is the 'Topics FinGuard does not cover' section`. Selection: zero false 'no policy' on covered queries first (never hide a real rule), then highest balanced accuracy; among tied thresholds the midpoint of the interval is chosen (maximum margin).

- Covered queries: min 0.451, mean 0.614, max 0.830
- Uncovered queries: min 0.264, mean 0.380, max 0.525
- **Chosen threshold: 0.441** (configured `Settings.relevance_threshold` = 0.441)
- **Calibrated in-sample**: the threshold was picked on these same 24 covered + 6 uncovered queries, so the 5/6 recall and 0 false 'no policy' below are optimistic. The margins to the nearest calibration points are small (0.009 below / 0.010 above). See the held-out validation section for an out-of-sample estimate.

![threshold](threshold_calibration.png)

## Per-query top hit

| id | kind | max similarity | top doc §section | no_policy at chosen |
|---|---|---|---|---|
| Q01 | covered | 0.558 | us_unauthorized_debit_card_eft §What the customer should do now | False |
| Q02 | covered | 0.681 | us_unauthorized_debit_card_eft §Reporting windows and customer liability | False |
| Q03 | covered | 0.586 | us_ach_unauthorized_returns §What an ACH debit is | False |
| Q04 | covered | 0.676 | us_credit_card_billing_disputes §Duplicate and recurring charges | False |
| Q05 | covered | 0.523 | us_credit_card_billing_disputes §Unauthorized credit card charges | False |
| Q06 | covered | 0.531 | us_zelle_p2p_scams §Red flags specific to Zelle | False |
| Q07 | covered | 0.534 | us_zelle_p2p_scams §Red flags specific to Zelle | False |
| Q08 | covered | 0.680 | us_wire_recall §Best-effort recall | False |
| Q09 | covered | 0.651 | us_card_blocking_and_replacement §Temporary lock | False |
| Q10 | covered | 0.625 | us_account_takeover §Signs of account takeover | False |
| Q11 | covered | 0.689 | in_upi_basics_collect_vs_pay §The PIN is never needed to receive money | False |
| Q12 | covered | 0.490 | in_upi_basics_collect_vs_pay §Common UPI collect-request scams | False |
| Q13 | covered | 0.710 | in_upi_blocking_and_limits §Blocking UPI quickly | False |
| Q14 | covered | 0.612 | in_electronic_banking_customer_liability §Reported after 7 working days | False |
| Q15 | covered | 0.546 | in_failed_transaction_reversal §What a failed transaction is | False |
| Q16 | covered | 0.638 | in_wrong_beneficiary_transfers §What the customer should do | False |
| Q17 | covered | 0.750 | in_imps_basics §Unauthorised IMPS transfers | False |
| Q18 | covered | 0.830 | official_reporting_channels §India | False |
| Q19 | covered | 0.693 | official_reporting_channels §United States | False |
| Q20 | covered | 0.451 | common_scam_patterns_us_in §Remote access | False |
| Q21 | covered | 0.691 | in_electronic_banking_customer_liability §Zero liability | False |
| Q22 | covered | 0.489 | official_reporting_channels §What reporting does and does not do | False |
| Q23 | covered | 0.545 | us_unauthorized_debit_card_eft §Reporting windows and customer liability | False |
| Q24 | covered | 0.551 | us_unauthorized_debit_card_eft §Investigation and provisional credit | False |
| U01 | uncovered | 0.432 | us_account_takeover §How payments sent by an intruder are treated | True |
| U02 | uncovered | 0.399 | common_scam_patterns_us_in §Protective habits | True |
| U03 | uncovered | 0.525 | us_wire_recall §Pending wires | False |
| U04 | uncovered | 0.390 | in_electronic_banking_customer_liability §Shadow credit and resolution | True |
| U05 | uncovered | 0.273 | official_reporting_channels §First, contact BridgeWay | True |
| U06 | uncovered | 0.264 | in_wrong_beneficiary_transfers §What the customer should do | True |

## Threshold sweep (selected rows)

| threshold | uncovered→no_policy (TP) | covered→no_policy (FP) | precision | recall | balanced acc |
|---|---|---|---|---|---|
| 0.2 | 0 | 0 | 1.0 | 0.0 | 0.5 |
| 0.25 | 0 | 0 | 1.0 | 0.0 | 0.5 |
| 0.3 | 2 | 0 | 1.0 | 0.333 | 0.667 |
| 0.35 | 2 | 0 | 1.0 | 0.333 | 0.667 |
| 0.3995 | 4 | 0 | 1.0 | 0.667 | 0.833 |
| 0.4 | 4 | 0 | 1.0 | 0.667 | 0.833 |
| 0.45 | 5 | 0 | 1.0 | 0.833 | 0.917 |
| 0.4515 | 5 | 1 | 0.833 | 0.833 | 0.896 |
| 0.5 | 5 | 3 | 0.625 | 0.833 | 0.854 |
| 0.5455 | 6 | 7 | 0.462 | 1.0 | 0.854 |
| 0.5465 | 6 | 8 | 0.429 | 1.0 | 0.833 |
| 0.55 | 6 | 8 | 0.429 | 1.0 | 0.833 |
| 0.5515 | 6 | 9 | 0.4 | 1.0 | 0.812 |
| 0.6515 | 6 | 15 | 0.286 | 1.0 | 0.688 |
| 0.7505 | 6 | 23 | 0.207 | 1.0 | 0.521 |

## Held-out validation (configured threshold 0.441, not re-tuned)

`data/eval/retrieval_heldout.json`: 12 covered + 6 uncovered queries with new phrasings, written after calibration and scored once.

- False 'no policy' on covered queries: **3/12**
- Uncovered queries flagged no_policy: **6/6** (recall 1.0)
- Overall no-policy decision accuracy: 0.833; lowest covered score 0.329, highest uncovered score 0.418

| id | kind | max similarity | top doc §section | no_policy | correct |
|---|---|---|---|---|---|
| H01 | covered | 0.507 | us_card_blocking_and_replacement §Permanent block and replacement | False | ✅ |
| H02 | covered | 0.564 | us_credit_card_billing_disputes §Duplicate and recurring charges | False | ✅ |
| H03 | covered | 0.508 | us_zelle_p2p_scams §Red flags specific to Zelle | False | ✅ |
| H04 | covered | 0.418 | us_ach_unauthorized_returns §Revoked authorizations and stop payments | True | ❌ |
| H05 | covered | 0.329 | us_wire_recall §Pending wires | True | ❌ |
| H06 | covered | 0.569 | us_account_takeover §Signs of account takeover | False | ✅ |
| H07 | covered | 0.486 | in_upi_basics_collect_vs_pay §Common UPI collect-request scams | False | ✅ |
| H08 | covered | 0.375 | common_scam_patterns_us_in §Protective habits | True | ❌ |
| H09 | covered | 0.697 | in_imps_basics §IMPS sent to the wrong account | False | ✅ |
| H10 | covered | 0.696 | in_upi_blocking_and_limits §Lost phone | False | ✅ |
| H11 | covered | 0.513 | in_upi_blocking_and_limits §After blocking | False | ✅ |
| H12 | covered | 0.460 | us_account_takeover §Immediate steps | False | ✅ |
| HU01 | uncovered | 0.273 | official_reporting_channels §India | True | ✅ |
| HU02 | uncovered | 0.323 | us_credit_card_billing_disputes §Unauthorized credit card charges | True | ✅ |
| HU03 | uncovered | 0.205 | us_credit_card_billing_disputes §Limits | True | ✅ |
| HU04 | uncovered | 0.370 | common_scam_patterns_us_in §Credential harvesting | True | ✅ |
| HU05 | uncovered | 0.280 | official_reporting_channels §India | True | ✅ |
| HU06 | uncovered | 0.418 | us_account_takeover §How payments sent by an intruder are treated | True | ✅ |
