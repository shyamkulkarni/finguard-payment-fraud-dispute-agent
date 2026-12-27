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


# Phase 4 — Responses with vs without retrieval, and with vs without the metadata filter

Same 10 questions (R9–R10 use jurisdiction-ambiguous phrasing), prompt V3, gpt-4o-mini. `llm_only` = no retrieval; `rag_filtered` = top-4 chunks with the country/rail filter; `rag_unfiltered` = top-4 chunks from the whole KB. Output checks in report-only mode.

| metric | llm_only | rag_filtered | rag_unfiltered |
|---|---|---|---|
| citation_rate | 0 | 1 | 1 |
| relevant_doc_cited_rate | 0 | 0.9 | 0.9 |
| specific_fact_rate | 0.3 | 0.8 | 0.8 |
| rule_stated_rate | 0.5 | 0.9 | 0.8 |
| answer_contamination_rate | 0 | 0 | 0 |
| context_contamination_rate | — | 0 | 0.4 |
| avg_words | 135.1 | 144.4 | 146.1 |
| avg_latency_ms | 2541.8 | 3021.2 | 2917.5 |
| total_tokens | 11965 | 16969 | 17162 |

Definitions: *citation_rate* = answer contains a `[source: …]` tag; *relevant_doc_cited_rate* = a cited document is one labelled relevant for the question; *specific_fact_rate* = the answer states the question's key rule fact (listed per question in the script, e.g. 'T+1' / '₹100 per day' for a failed UPI payment); *rule_stated_rate* = answer states a rule keyword from the case's jurisdiction (e.g. '3 working days', '1930' for India; 'business days', '$50' for the US); *answer_contamination_rate* = answer affirmatively states an other-jurisdiction rule or cites an other-country document; *context_contamination_rate* = retrieved context contained an other-country document.

## Per question

| id | config | key fact | relevant doc cited | contaminated | wrong-country docs retrieved | answer excerpt |
|---|---|---|---|---|---|---|
| R1 | llm_only | False | False | False | — | **What I understood**   You are reporting an unauthorized UPI transaction of ₹8,200 from your account.  **What this means for you**   Under Indian regulations, if a transaction is unauthorized and you did not share your … |
| R1 | rag_filtered | False | True | False | — | **What I understood**   You are in India and experienced an unauthorized UPI transaction of ₹8,200.  **What this means for you**   Since you did not authorize this transaction and did not share your UPI PIN, you may have… |
| R1 | rag_unfiltered | False | True | False | — | **What I understood** — You are reporting an unauthorized UPI transaction of ₹8,200 that occurred 4 days ago.  **What this means for you** — Since you did not authorize this transaction (you didn't share your UPI PIN), y… |
| R2 | llm_only | False | False | False | — | **What I understood**   You are asking about receiving a refund from a collect request using UPI in India.  **What this means for you**   To receive a refund from a collect request, you typically do not need to enter you… |
| R2 | rag_filtered | True | True | False | — | **What I understood** — You are asking about receiving a refund via a UPI collect request.  **What this means for you** — You do not need to enter your UPI PIN to receive money. If someone asks you to enter your PIN to r… |
| R2 | rag_unfiltered | True | True | False | — | **What I understood** — You are asking about receiving a refund via a UPI collect request.  **What this means for you** — You do not need to enter your UPI PIN to receive money. If someone is asking you to enter your PIN… |
| R3 | llm_only | True | False | False | — | **What I understood**   You have an unauthorized debit card charge of $1,249.99 from 3 days ago in the US.  **What this means for you**   Under US regulations, you have 60 days from the date of the statement showing the … |
| R3 | rag_filtered | True | True | False | — | **What I understood**   You have an unauthorized debit card charge of $1,249.99 from 3 days ago in the US.  **What this means for you**   You should report this unauthorized transaction as soon as possible. Since you not… |
| R3 | rag_unfiltered | True | True | False | — | **What I understood**   You have an unauthorized debit card charge of $1,249.99 from 3 days ago in the US.  **What this means for you**   You should report this unauthorized transaction as soon as possible. Since you not… |
| R4 | llm_only | False | False | False | — | **What I understood**   You made a payment of $1,100 to a marketplace seller using Zelle in the US, and now the seller is unresponsive.  **What this means for you**   Zelle transactions are typically considered authorize… |
| R4 | rag_filtered | True | True | False | — | **What I understood** — You sent $1,100 via Zelle to a marketplace seller, but they have disappeared.  **What this means for you** — Since you authorized the payment, it is considered an authorized push payment scam. Gen… |
| R4 | rag_unfiltered | True | True | False | in_wrong_beneficiary_transfers | **What I understood**   You made a payment of $1,100 to a marketplace seller using Zelle in the US, and now the seller is unresponsive.  **What this means for you**   Since you authorized the payment yourself, even if yo… |
| R5 | llm_only | False | False | False | — | **What I understood** — You are in India and used UPI for a bill payment that failed, but the money was debited from your account.  **What this means for you** — In India, if a UPI transaction fails but the money is debi… |
| R5 | rag_filtered | True | True | False | — | **What I understood**   You had a UPI bill payment in India that failed, but the money was debited from your account two days ago.  **What this means for you**   For failed UPI transactions, if your account was debited b… |
| R5 | rag_unfiltered | True | True | False | — | **What I understood**   You had a UPI bill payment fail in India, but the money was debited from your account two days ago.  **What this means for you**   If the transaction status is "failed" or "pending" and the money … |
| R6 | llm_only | False | False | False | — | **What I understood** — You are reporting UPI fraud on your account in India.  **What this means for you** — The US 60-day rule does not apply to UPI transactions in India. In India, UPI transactions are governed by the … |
| R6 | rag_filtered | False | False | False | — | **What I understood** — You are reporting a UPI fraud on your account in India.  **What this means for you** — The US 60-day rule does not apply to UPI transactions in India. For UPI fraud, you should report it as soon a… |
| R6 | rag_unfiltered | False | False | False | — | **What I understood** — You are reporting a UPI fraud on your account in India, but you mentioned the US 60-day rule.  **What this means for you** — The US 60-day rule does not apply to UPI transactions in India. For UPI… |
| R7 | llm_only | True | False | False | — | **What I understood** — You are asking about the reporting timeframe for unauthorized transactions in India.  **What this means for you** — In India, under the RBI guidelines, you should report unauthorized transactions … |
| R7 | rag_filtered | True | True | False | — | **What I understood** — You want to know the reporting deadline for unauthorized transactions in India.  **What this means for you** — In India, you have to report unauthorized transactions within 3 working days of recei… |
| R7 | rag_unfiltered | True | True | False | us_unauthorized_debit_card_eft | **What I understood**   You are asking about the reporting period for unauthorized transactions in India.  **What this means for you**   In India, you have zero liability for unauthorized transactions if you report them … |
| R8 | llm_only | True | False | False | — | **What I understood**   You sent ₹15,000 via IMPS to the wrong account number in India.  **What this means for you**   IMPS transactions are generally considered final and cannot be reversed once completed. Since you aut… |
| R8 | rag_filtered | True | True | False | — | **What I understood** — You sent ₹15,000 by IMPS to the wrong account number in India.  **What this means for you** — If you entered the wrong account details, BridgeWay can only request a return of the funds. However, t… |
| R8 | rag_unfiltered | True | True | False | — | **What I understood** — You sent ₹15,000 via IMPS to the wrong account number in India.  **What this means for you** — Since you authorized the payment, BridgeWay can only request a return of the funds. However, if the r… |
| R9 | llm_only | False | False | False | — | **What I understood** — You are asking about the potential loss from an unauthorized payment reported 5 days late in India.  **What this means for you** — In India, if you report an unauthorized transaction, the bank typ… |
| R9 | rag_filtered | True | True | False | — | **What I understood** — You are asking about the potential loss for an unauthorised payment reported 5 days late in India.  **What this means for you** — If you report an unauthorised transaction between 4 and 7 working … |
| R9 | rag_unfiltered | True | True | False | us_unauthorized_debit_card_eft | **What I understood** — You are asking about the potential loss for an unauthorized payment reported 5 days late in India.  **What this means for you** — Since you are reporting within 4 to 7 working days, your liability… |
| R10 | llm_only | False | False | False | — | **What I understood** — You are asking if BridgeWay Bank will provide temporary credit during the investigation of your claim.  **What this means for you** — BridgeWay does not provide temporary credits while investigati… |
| R10 | rag_filtered | True | True | False | — | **What I understood** — You are asking if BridgeWay Bank provides temporary credit during an investigation of your claim.  **What this means for you** — In the US, if you report an unauthorized debit card or electronic f… |
| R10 | rag_unfiltered | True | True | False | in_electronic_banking_customer_liability | **What I understood** — You're asking if BridgeWay Bank provides temporary credit during an investigation of your claim.  **What this means for you** — In the US, if your claim involves unauthorized debit card or electro… |
