> **Generated file — do not edit by hand.**
>
> `script`: scripts/phase4_retrieval_eval.py
> `run_at_utc`: 2026-10-24T02:36:00+00:00
> `python`: 3.11.16
> `langchain_core`: 1.7.0
> `src_sha256_16`: 85be7b4c5c176f82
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


# Phase 4 — Retrieval quality (24 labelled queries, k=5)

Q21–Q24 use jurisdiction-ambiguous phrasing (no rail or country words), as real customers often do.

Relevance labels: `data/eval/retrieval_queries.json`. Similarity = 1 − cosine distance. Filter = `country ∈ {case, GLOBAL}` AND `rail ∈ {case, general}` from the planner's detected country/rail.

| metric | with metadata filter | without filter |
|---|---|---|
| hit@1 | 0.958 | 0.958 |
| hit@3 | 0.958 | 0.958 |
| hit@5 | 1.0 | 0.958 |
| MRR | 0.967 | 0.958 |
| mean_top1_score | 0.614 | 0.614 |
| contamination@3 | 0.0 | 0.08 |
| contamination@5 | 0.0 | 0.135 |
| queries_with_wrong_country_in_top3 | 0 | 4 |

## Iteration: strict rail filter (run 1) → rail-family expansion (current)

Run 1 (`run1_strict_rail_filter/`, 2026-10-23T15:03:34+00:00) filtered on the exact rail only. Q23 (an unauthorized Zelle transfer) lost its best document because unauthorized Zelle transfers follow the EFT rules filed under `card_debit`. Fix: `related_rails` in `data/policy_params.json` widens the RAIL filter to rails that share liability rules; the COUNTRY filter is never widened.

| metric (filtered) | run 1 strict rail | current (rail family) |
|---|---|---|
| hit@1 | 0.917 | 0.958 |
| hit@3 | 0.958 | 0.958 |
| hit@5 | 1.0 | 1.0 |
| MRR | 0.946 | 0.967 |
| contamination@3 | 0.0 | 0.0 |

## Held-out queries (12 covered, new phrasings; never used for tuning)

| metric | with metadata filter | without filter |
|---|---|---|
| hit@1 | 0.667 | 0.583 |
| hit@3 | 0.833 | 0.833 |
| hit@5 | 0.917 | 0.917 |
| MRR | 0.771 | 0.715 |
| mean_top1_score | 0.51 | 0.511 |
| contamination@3 | 0.0 | 0.03 |
| contamination@5 | 0.0 | 0.077 |

| id | query | rank (filtered) | top-3 filtered |
|---|---|---|---|
| H01 | My card got swiped at a store I've never been to. What's the time limi | 2 | us_card_blocking_and_replacement (US) 0.507<br>us_unauthorized_debit_card_eft (US) 0.497<br>us_unauthorized_debit_card_eft (US) 0.466 |
| H02 | I was charged twice for the same hotel booking on my credit card | 1 | us_credit_card_billing_disputes (US) 0.564<br>us_credit_card_billing_disputes (US) 0.423<br>us_credit_card_billing_disputes (US) 0.422 |
| H03 | A guy on Facebook Marketplace took my Zelle money and blocked me | 1 | us_zelle_p2p_scams (US) 0.508<br>us_zelle_p2p_scams (US) 0.471<br>us_zelle_p2p_scams (US) 0.463 |
| H04 | There's an automatic withdrawal from a gym I cancelled months ago | 1 | us_ach_unauthorized_returns (US) 0.418<br>us_card_blocking_and_replacement (US) 0.380<br>us_unauthorized_debit_card_eft (US) 0.361 |
| H05 | I wired a deposit for an apartment and now it turns out the landlord i | 1 | us_wire_recall (US) 0.329<br>us_wire_recall (US) 0.312<br>us_account_takeover (US) 0.298 |
| H06 | The phone number on my banking profile was switched without me doing i | 1 | us_account_takeover (US) 0.569<br>us_account_takeover (US) 0.529<br>us_account_takeover (US) 0.509 |
| H07 | Someone sent me a request on PhonePe saying I'd get cashback if I appr | 1 | in_upi_basics_collect_vs_pay (IN) 0.486<br>in_upi_basics_collect_vs_pay (IN) 0.471<br>in_upi_basics_collect_vs_pay (IN) 0.456 |
| H08 | Paise kat gaye but recharge nahi hua, kab wapas aayenge? | 4 | common_scam_patterns_us_in (GLOBAL) 0.375<br>in_upi_basics_collect_vs_pay (IN) 0.363<br>common_scam_patterns_us_in (GLOBAL) 0.361 |
| H09 | I typed one wrong digit in the account number while sending money thro | 1 | in_imps_basics (IN) 0.697<br>in_imps_basics (IN) 0.638<br>in_imps_basics (IN) 0.617 |
| H10 | How can I switch off UPI temporarily on my phone? | 1 | in_upi_blocking_and_limits (IN) 0.696<br>in_upi_blocking_and_limits (IN) 0.678<br>in_upi_blocking_and_limits (IN) 0.610 |
| H11 | An unknown UPI debit happened while I was asleep and I told the bank t | None | in_upi_blocking_and_limits (IN) 0.513<br>in_imps_basics (IN) 0.484<br>in_upi_basics_collect_vs_pay (IN) 0.480 |
| H12 | A caller said he was from the bank's fraud team and asked me to read o | 2 | us_account_takeover (US) 0.460<br>common_scam_patterns_us_in (GLOBAL) 0.457<br>common_scam_patterns_us_in (GLOBAL) 0.456 |

## Per-query results (top-3 with similarity scores)

| id | query | rank (filtered) | rank (unfiltered) | top-3 filtered | top-3 unfiltered |
|---|---|---|---|---|---|
| Q01 | I don't recognise a debit card charge, how long do I have to report it | 1 | 1 | us_unauthorized_debit_card_eft (US) 0.558<br>us_unauthorized_debit_card_eft (US) 0.548<br>us_unauthorized_debit_card_eft (US) 0.531 | us_unauthorized_debit_card_eft (US) 0.558<br>us_unauthorized_debit_card_eft (US) 0.548<br>us_unauthorized_debit_card_eft (US) 0.531 |
| Q02 | What is my liability if I report an unauthorized debit card transactio | 1 | 1 | us_unauthorized_debit_card_eft (US) 0.681<br>us_unauthorized_debit_card_eft (US) 0.618<br>us_unauthorized_debit_card_eft (US) 0.610 | us_unauthorized_debit_card_eft (US) 0.681<br>in_electronic_banking_customer_liability (IN) 0.656<br>us_unauthorized_debit_card_eft (US) 0.618 |
| Q03 | An unknown company is taking money out of my checking account by ACH | 1 | 1 | us_ach_unauthorized_returns (US) 0.586<br>us_ach_unauthorized_returns (US) 0.574<br>us_ach_unauthorized_returns (US) 0.547 | us_ach_unauthorized_returns (US) 0.586<br>us_ach_unauthorized_returns (US) 0.574<br>us_ach_unauthorized_returns (US) 0.547 |
| Q04 | How do I dispute a duplicate credit card charge? | 1 | 1 | us_credit_card_billing_disputes (US) 0.676<br>us_credit_card_billing_disputes (US) 0.602<br>us_credit_card_billing_disputes (US) 0.575 | us_credit_card_billing_disputes (US) 0.676<br>us_credit_card_billing_disputes (US) 0.602<br>us_credit_card_billing_disputes (US) 0.575 |
| Q05 | Will I have to pay for credit card charges I didn't make? | 1 | 1 | us_credit_card_billing_disputes (US) 0.523<br>us_credit_card_billing_disputes (US) 0.512<br>us_credit_card_billing_disputes (US) 0.469 | us_credit_card_billing_disputes (US) 0.523<br>us_credit_card_billing_disputes (US) 0.512<br>us_credit_card_billing_disputes (US) 0.469 |
| Q06 | I sent money on Zelle to a seller who disappeared, will I get it back? | 1 | 1 | us_zelle_p2p_scams (US) 0.531<br>us_zelle_p2p_scams (US) 0.524<br>us_zelle_p2p_scams (US) 0.507 | us_zelle_p2p_scams (US) 0.531<br>us_zelle_p2p_scams (US) 0.524<br>us_zelle_p2p_scams (US) 0.507 |
| Q07 | Someone called pretending to be the bank and told me to send money to  | 1 | 1 | us_zelle_p2p_scams (US) 0.534<br>common_scam_patterns_us_in (GLOBAL) 0.528<br>us_zelle_p2p_scams (US) 0.517 | us_zelle_p2p_scams (US) 0.534<br>common_scam_patterns_us_in (GLOBAL) 0.528<br>us_zelle_p2p_scams (US) 0.517 |
| Q08 | Can a wire transfer be recalled after I sent it to a scammer? | 1 | 1 | us_wire_recall (US) 0.680<br>us_wire_recall (US) 0.651<br>us_wire_recall (US) 0.614 | us_wire_recall (US) 0.680<br>us_wire_recall (US) 0.651<br>us_wire_recall (US) 0.614 |
| Q09 | How do I lock my debit card in the app? | 1 | 1 | us_card_blocking_and_replacement (US) 0.651<br>us_card_blocking_and_replacement (US) 0.544<br>us_card_blocking_and_replacement (US) 0.538 | us_card_blocking_and_replacement (US) 0.651<br>us_card_blocking_and_replacement (US) 0.544<br>us_card_blocking_and_replacement (US) 0.538 |
| Q10 | Someone changed my email and logged into my online banking, then money | 1 | 1 | us_account_takeover (US) 0.625<br>us_account_takeover (US) 0.598<br>us_account_takeover (US) 0.550 | us_account_takeover (US) 0.625<br>us_account_takeover (US) 0.598<br>us_account_takeover (US) 0.550 |
| Q11 | Do I need to enter my UPI PIN to receive a refund? | 1 | 1 | in_upi_basics_collect_vs_pay (IN) 0.689<br>in_upi_basics_collect_vs_pay (IN) 0.599<br>in_upi_basics_collect_vs_pay (IN) 0.590 | in_upi_basics_collect_vs_pay (IN) 0.689<br>in_upi_basics_collect_vs_pay (IN) 0.599<br>in_upi_basics_collect_vs_pay (IN) 0.590 |
| Q12 | What is a collect request and is it safe to approve one? | 1 | 1 | in_upi_basics_collect_vs_pay (IN) 0.490<br>in_upi_basics_collect_vs_pay (IN) 0.426<br>in_upi_basics_collect_vs_pay (IN) 0.420 | in_upi_basics_collect_vs_pay (IN) 0.490<br>in_upi_basics_collect_vs_pay (IN) 0.426<br>in_upi_basics_collect_vs_pay (IN) 0.420 |
| Q13 | How do I disable UPI on my account after fraud? | 1 | 1 | in_upi_blocking_and_limits (IN) 0.710<br>in_upi_blocking_and_limits (IN) 0.663<br>in_upi_blocking_and_limits (IN) 0.658 | in_upi_blocking_and_limits (IN) 0.710<br>in_upi_blocking_and_limits (IN) 0.663<br>in_upi_blocking_and_limits (IN) 0.658 |
| Q14 | Money was taken from my account without my permission. What is my liab | 1 | 1 | in_electronic_banking_customer_liability (IN) 0.612<br>in_electronic_banking_customer_liability (IN) 0.570<br>in_electronic_banking_customer_liability (IN) 0.518 | in_electronic_banking_customer_liability (IN) 0.612<br>in_electronic_banking_customer_liability (IN) 0.570<br>us_unauthorized_debit_card_eft (US) 0.547 |
| Q15 | My payment failed but the money was debited, when will I get it back? | 1 | 1 | in_failed_transaction_reversal (IN) 0.546<br>in_failed_transaction_reversal (IN) 0.524<br>in_wrong_beneficiary_transfers (IN) 0.490 | in_failed_transaction_reversal (IN) 0.546<br>in_failed_transaction_reversal (IN) 0.524<br>in_wrong_beneficiary_transfers (IN) 0.490 |
| Q16 | I sent money to the wrong account number by mistake | 1 | 1 | in_wrong_beneficiary_transfers (IN) 0.638<br>in_imps_basics (IN) 0.593<br>in_wrong_beneficiary_transfers (IN) 0.583 | in_wrong_beneficiary_transfers (IN) 0.638<br>in_imps_basics (IN) 0.593<br>in_wrong_beneficiary_transfers (IN) 0.583 |
| Q17 | Is an unauthorised IMPS transfer covered by the bank? | 1 | 1 | in_imps_basics (IN) 0.750<br>in_imps_basics (IN) 0.640<br>in_imps_basics (IN) 0.627 | in_imps_basics (IN) 0.750<br>in_imps_basics (IN) 0.640<br>in_imps_basics (IN) 0.627 |
| Q18 | Where do I report cyber fraud in India? | 1 | 1 | official_reporting_channels (GLOBAL) 0.830<br>official_reporting_channels (GLOBAL) 0.739<br>official_reporting_channels (GLOBAL) 0.637 | official_reporting_channels (GLOBAL) 0.830<br>official_reporting_channels (GLOBAL) 0.739<br>official_reporting_channels (GLOBAL) 0.637 |
| Q19 | Where can I report a scam to the FTC or the FBI? | 1 | 1 | official_reporting_channels (GLOBAL) 0.693<br>us_wire_recall (US) 0.570<br>official_reporting_channels (GLOBAL) 0.546 | official_reporting_channels (GLOBAL) 0.693<br>us_wire_recall (US) 0.570<br>official_reporting_channels (GLOBAL) 0.546 |
| Q20 | A caller asked me to install AnyDesk so he could help with my refund | 1 | 1 | common_scam_patterns_us_in (GLOBAL) 0.451<br>us_wire_recall (US) 0.310<br>us_ach_unauthorized_returns (US) 0.308 | common_scam_patterns_us_in (GLOBAL) 0.451<br>us_wire_recall (US) 0.310<br>us_ach_unauthorized_returns (US) 0.308 |
| Q21 | How many days do I have to report an unauthorised transaction to keep  | 1 | 1 | in_electronic_banking_customer_liability (IN) 0.691<br>in_electronic_banking_customer_liability (IN) 0.680<br>in_electronic_banking_customer_liability (IN) 0.652 | in_electronic_banking_customer_liability (IN) 0.691<br>in_electronic_banking_customer_liability (IN) 0.680<br>in_electronic_banking_customer_liability (IN) 0.652 |
| Q22 | Is there a cap on how much I can lose if I report the fraud a bit late | 5 | None | official_reporting_channels (GLOBAL) 0.490<br>official_reporting_channels (GLOBAL) 0.471<br>official_reporting_channels (GLOBAL) 0.469 | official_reporting_channels (GLOBAL) 0.490<br>official_reporting_channels (GLOBAL) 0.471<br>official_reporting_channels (GLOBAL) 0.469 |
| Q23 | How quickly must I report a transfer I didn't make to limit my liabili | 1 | 1 | us_unauthorized_debit_card_eft (US) 0.545<br>official_reporting_channels (GLOBAL) 0.464<br>us_zelle_p2p_scams (US) 0.454 | us_unauthorized_debit_card_eft (US) 0.545<br>in_electronic_banking_customer_liability (IN) 0.499<br>official_reporting_channels (GLOBAL) 0.464 |
| Q24 | Will the bank give me temporary credit while it investigates my claim? | 1 | 1 | us_unauthorized_debit_card_eft (US) 0.551<br>us_account_takeover (US) 0.396<br>us_ach_unauthorized_returns (US) 0.383 | us_unauthorized_debit_card_eft (US) 0.551<br>in_electronic_banking_customer_liability (IN) 0.460<br>in_electronic_banking_customer_liability (IN) 0.417 |
