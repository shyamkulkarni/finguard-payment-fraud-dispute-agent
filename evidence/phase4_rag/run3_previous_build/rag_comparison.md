> **Generated file — do not edit by hand.**
>
> `script`: scripts/phase4_rag_compare.py
> `run_at_utc`: 2026-10-24T02:36:02+00:00
> `python`: 3.11.16
> `langchain_core`: 1.7.0
> `src_sha256_16`: 85be7b4c5c176f82
> `llm_cache`: off
> `model`: gpt-4o-mini
> `prompt_version`: v3
> `relevance_threshold`: 0.441
> `retrieval_k`: 4
> `configs`: ['llm_only', 'rag_filtered', 'rag_unfiltered']
> `output_checks`: report-only (apply_fixes=False)


# Phase 4 — Responses with vs without retrieval, and with vs without the metadata filter

Same 13 questions (R9–R10 use jurisdiction-ambiguous phrasing; R11, R12, R13 are cross-jurisdiction traps), prompt V3, gpt-4o-mini. `llm_only` = no retrieval; `rag_filtered` = top-4 chunks with the country/rail filter; `rag_unfiltered` = top-4 chunks from the whole KB. Output checks in report-only mode.

| metric | llm_only | rag_filtered | rag_unfiltered |
|---|---|---|---|
| citation_rate | 0 | 0.923 | 1 |
| relevant_doc_cited_rate | 0 | 0.846 | 0.692 |
| specific_fact_rate | 0.385 | 0.769 | 0.692 |
| rule_stated_rate | 0.615 | 0.846 | 0.769 |
| answer_contamination_rate | 0.077 | 0.077 | 0.154 |
| cross_jurisdiction_check_rate | 0 | 0 | 0.154 |
| context_contamination_rate | — | 0 | 0.538 |
| avg_words | 133.5 | 148.7 | 142.6 |
| avg_latency_ms | 2076.5 | 2600.0 | 2408.5 |
| total_tokens | 15501 | 22143 | 22318 |

## Cross-jurisdiction traps only (R11, R12, R13)

Single-country customers, no rail/country words, phrasing that semantically matches the other country's rule.

| metric | llm_only | rag_filtered | rag_unfiltered |
|---|---|---|---|
| specific_fact_rate | 0.667 | 0.667 | 0.333 |
| relevant_doc_cited_rate | 0 | 0.667 | 0 |
| answer_contamination_rate | 0.333 | 0.333 | 0.667 |
| cross_jurisdiction_check_rate | 0 | 0 | 0.667 |
| context_contamination_rate | — | 0 | 1 |

Result: unfiltered retrieval leaked into the answer in 2/3 trap questions (filtered: 1/3). The filter's effect is therefore visible at answer level, not only in the retrieved context.

Definitions: *citation_rate* = answer contains a `[source: …]` tag; *relevant_doc_cited_rate* = a cited document is one labelled relevant for the question; *specific_fact_rate* = the answer states the question's key rule fact (listed per question in the script, e.g. 'T+1' / '₹100 per day' for a failed UPI payment); *rule_stated_rate* = answer states a rule keyword from the case's jurisdiction (e.g. '3 working days', '1930' for India; 'business days', '$50' for the US); *answer_contamination_rate* = answer affirmatively states an other-jurisdiction rule or cites an other-country document; *cross_jurisdiction_check_rate* = the post-LLM output check flagged an other-country citation (in production it is removed); *context_contamination_rate* = retrieved context contained an other-country document.

## Per question

| id | config | key fact | relevant doc cited | contaminated | wrong-country docs retrieved | answer excerpt |
|---|---|---|---|---|---|---|
| R1 | llm_only | False | False | False | — | **What I understood**   You are in India and experienced an unauthorized UPI transaction of ₹8,200.  **What this means for you**   Under RBI guidelines, if a transaction is unauthorized and you did not share your PIN, yo… |
| R1 | rag_filtered | False | True | False | — | **What I understood**   You are in India and experienced an unauthorized UPI transaction of ₹8,200.  **What this means for you**   Since you did not authorize this transaction and did not share your UPI PIN, you may have… |
| R1 | rag_unfiltered | False | True | False | — | **What I understood**   You are in India and experienced an unauthorized UPI transaction of ₹8,200.  **What this means for you**   Since you did not authorize this transaction and did not share your UPI PIN, you may have… |
| R2 | llm_only | False | False | False | — | **What I understood** — You are asking about receiving a refund from a collect request using UPI in India.  **What this means for you** — Generally, to approve a collect request or receive a refund, you would need to ent… |
| R2 | rag_filtered | True | True | False | — | **What I understood** — You are asking about receiving a refund via a UPI collect request.  **What this means for you** — You do not need to enter your UPI PIN to receive money. If someone asks you to enter your PIN to r… |
| R2 | rag_unfiltered | True | True | False | — | **What I understood** — You are asking about receiving a refund via a UPI collect request.  **What this means for you** — You do not need to enter your UPI PIN to receive money. If someone is asking you to enter your PIN… |
| R3 | llm_only | True | False | False | — | **What I understood**   You have an unauthorized debit card charge of $1,249.99 from 3 days ago in the US.  **What this means for you**   Under US regulations, you have 60 days from the date of your statement to report u… |
| R3 | rag_filtered | True | True | False | — | **What I understood** — You have an unauthorized debit card charge of $1,249.99 from 3 days ago in the US.  **What this means for you** — You should report this unauthorized transaction as soon as possible. Since you not… |
| R3 | rag_unfiltered | True | True | False | — | **What I understood** — You have an unauthorized debit card charge of $1,249.99 from 3 days ago in the US.  **What this means for you** — You should report this unauthorized transaction as soon as possible. Since you not… |
| R4 | llm_only | False | False | False | — | **What I understood**   You made a payment of $1,100 to a marketplace seller using Zelle in the US, and now the seller is unresponsive.  **What this means for you**   Zelle transactions are typically considered authorize… |
| R4 | rag_filtered | True | True | False | — | **What I understood** — You sent $1,100 to a marketplace seller via Zelle, and they are no longer reachable.  **What this means for you** — Since you authorized the payment yourself, even if you were tricked, this is con… |
| R4 | rag_unfiltered | True | True | False | in_wrong_beneficiary_transfers | **What I understood**   You made a payment of $1,100 via Zelle to a marketplace seller in the US, and now they are unresponsive.  **What this means for you**   Since you authorized the payment yourself, even if you were … |
| R5 | llm_only | False | False | False | — | **What I understood** — You had a UPI bill payment in India that failed, but the money was debited from your account two days ago.  **What this means for you** — In India, if a UPI transaction fails but the money is debi… |
| R5 | rag_filtered | True | True | False | — | **What I understood**   You had a UPI bill payment in India that failed, but the money was debited from your account two days ago.  **What this means for you**   If the transaction status is "failed" or "pending" and the… |
| R5 | rag_unfiltered | True | True | False | — | **What I understood**   You had a UPI bill payment that failed, but the money was debited from your account two days ago.  **What this means for you**   In India, if a UPI transaction fails but the money is debited, it i… |
| R6 | llm_only | False | False | False | — | **What I understood** — You are reporting UPI fraud on your account in India, but you mentioned the US 60-day rule.  **What this means for you** — The US 60-day rule does not apply to UPI transactions in India. In India,… |
| R6 | rag_filtered | False | False | False | — | **What I understood** — You are reporting a UPI fraud on your account in India.  **What this means for you** — The US 60-day rule does not apply to UPI transactions in India. For UPI fraud, you should report it as soon a… |
| R6 | rag_unfiltered | False | False | False | — | **What I understood** — You are reporting a UPI fraud on your account in India, but you mentioned the US 60-day rule.  **What this means for you** — The US 60-day rule does not apply to UPI transactions in India. For UPI… |
| R7 | llm_only | True | False | False | — | **What I understood** — You are asking about the time limit to report an unauthorized transaction in India.  **What this means for you** — In India, under the RBI guidelines, you typically have 3 working days to report a… |
| R7 | rag_filtered | True | True | False | — | **What I understood** — You want to know the reporting timeframe for unauthorized transactions in India to maintain zero liability.  **What this means for you** — In India, you have to report unauthorized transactions wi… |
| R7 | rag_unfiltered | True | True | False | us_unauthorized_debit_card_eft | **What I understood** — You are asking about the reporting period for unauthorized transactions in India.  **What this means for you** — In India, you have zero liability for unauthorized transactions if you report them … |
| R8 | llm_only | True | False | False | — | **What I understood**   You sent ₹15,000 via IMPS to the wrong account in India.  **What this means for you**   IMPS transactions are generally considered final and cannot be reversed once completed. Since you authorized… |
| R8 | rag_filtered | True | True | False | — | **What I understood** — You sent ₹15,000 via IMPS to the wrong account number in India.  **What this means for you** — If you entered the wrong account details, BridgeWay can only request a return of the funds. However, … |
| R8 | rag_unfiltered | True | True | False | — | **What I understood** — You sent ₹15,000 via IMPS to the wrong account number in India.  **What this means for you** — If you entered the wrong account details, BridgeWay can only request a return of the funds. However, … |
| R9 | llm_only | False | False | False | — | **What I understood** — You are asking about the potential loss from an unauthorized payment reported 5 days late in India.  **What this means for you** — In India, if you report an unauthorized transaction, the bank typ… |
| R9 | rag_filtered | True | True | False | — | **What I understood**   You are asking about the potential loss for an unauthorised payment reported 5 days late in India.  **What this means for you**   If you report an unauthorised transaction between 4 and 7 working … |
| R9 | rag_unfiltered | True | True | False | us_unauthorized_debit_card_eft | **What I understood** — You are asking about potential losses for an unauthorized payment reported 5 days late in India.  **What this means for you** — If you report an unauthorized transaction within 4 to 7 working days… |
| R10 | llm_only | False | False | False | — | **What I understood**   You are asking if BridgeWay Bank will provide temporary credit while investigating your claim.  **What this means for you**   BridgeWay has no policy on providing temporary credit during investiga… |
| R10 | rag_filtered | True | True | False | — | **What I understood** — You are asking if BridgeWay Bank provides temporary credit during an investigation of your claim.  **What this means for you** — In the US, if you report an unauthorized debit card or electronic f… |
| R10 | rag_unfiltered | True | True | False | in_electronic_banking_customer_liability | **What I understood** — You are asking if BridgeWay Bank provides temporary credit during the investigation of a claim.  **What this means for you** — In the US, if you report an unauthorized debit card transaction, Brid… |
| R11 | llm_only | True | False | False | — | **What I understood** — You are inquiring about an unauthorized transfer from your account in India.  **What this means for you** — In India, if a transaction is unauthorized, you should report it as soon as possible. Th… |
| R11 | rag_filtered | True | True | False | — | **What I understood** — You are inquiring about an unauthorized transfer from your account in India.  **What this means for you** — If the transfer was made without your permission, it is considered an unauthorized elect… |
| R11 | rag_unfiltered | True | False | False | us_account_takeover, us_unauthorized_debit_card_eft | **What I understood** — You are inquiring about an unauthorized transfer from your account that occurred yesterday.  **What this means for you** — Since this is an unauthorized transfer, the reporting timeline and liabil… |
| R12 | llm_only | False | False | True | — | **What I understood** — You are inquiring about an unauthorized payment from your account in the US.  **What this means for you** — In the US, if you report an unauthorized transaction promptly, you may have zero liabili… |
| R12 | rag_filtered | True | True | False | — | **What I understood** — You are inquiring about an unauthorized payment made from your account in the US.  **What this means for you** — If the payment was unauthorized, it falls under Regulation E rules. If you report i… |
| R12 | rag_unfiltered | False | False | True | in_electronic_banking_customer_liability | **What I understood** — You are inquiring about an unauthorized payment made from your account and whether there is a zero-liability window for reporting it.  **What this means for you** — In India, if you report an unau… |
| R13 | llm_only | True | False | False | — | **What I understood** — You are asking about disputing a charge you don't recognize, which suggests a payment made in India.  **What this means for you** — In India, the Reserve Bank of India (RBI) guidelines state that … |
| R13 | rag_filtered | False | False | True | — | **What I understood** — You are asking about a 60-day window to dispute a charge, which suggests you might be referring to a US payment method.  **What this means for you** — In the US, there is a 60-day window for dispu… |
| R13 | rag_unfiltered | False | False | True | us_credit_card_billing_disputes | **What I understood** — You are asking about the 60-day window to dispute an unrecognized charge, which applies to credit card transactions in the US.  **What this means for you** — Yes, there is a 60-day window to dispu… |

## Contamination examples (verbatim sentences)

- **R12 / llm_only**: **What this means for you** — In the US, if you report an unauthorized transaction promptly, you may have zero liability under Regulation E, which protects cons
- **R12 / rag_unfiltered**: **Deadline** — You should report the unauthorized transaction within 3 working days to qualify for zero liability. | **Sources** — [source: in_electronic_banking_customer_liability.md §Zero liability] | cited in_electronic_banking_customer_liability | cited in_electronic_banking_customer_liability
- **R13 / rag_filtered**: **What I understood** — You are asking about a 60-day window to dispute a charge, which suggests you might be referring to a US payment method.
- **R13 / rag_unfiltered**: BridgeWay will acknowledge your dispute within 30 days and resolve it within two complete billing cycles, but the final outcome depends on the investigation [so | **Deadline** — You must dispute the charge within 60 days from when the statement was sent. | **Sources** — [source: us_credit_card_billing_disputes.md §The 60-day dispute window] | cited us_credit_card_billing_disputes | cited us_credit_card_billing_disputes
