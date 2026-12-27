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


# Phase 4 — Responses with vs without retrieval, and with vs without the metadata filter

Same 13 questions (Q09–Q10 use jurisdiction-ambiguous phrasing; Q11, Q12, Q13 are cross-jurisdiction traps), prompt V3, gpt-4o-mini. `llm_only` = no retrieval; `rag_filtered` = top-4 chunks with the country/rail filter; `rag_unfiltered` = top-4 chunks from the whole KB; these three run the output checks in report-only mode so the raw answers are compared. `rag_filtered_with_output_checks` = the production path: filtered retrieval with the output checks applied (what the customer receives).

| metric | llm_only | rag_filtered | rag_unfiltered | rag_filtered_with_output_checks |
|---|---|---|---|---|
| citation_rate | 0 | 1 | 0.923 | 1 |
| relevant_doc_cited_rate | 0 | 0.846 | 0.769 | 0.846 |
| specific_fact_rate | 0.308 | 0.769 | 0.769 | 0.769 |
| rule_stated_rate | 0.538 | 0.846 | 0.846 | 0.846 |
| answer_contamination_rate | 0.385 | 0 | 0 | 0.077 |
| cross_jurisdiction_check_rate | 0 | 0 | 0 | 0 |
| context_contamination_rate | — | 0 | 0.538 | 0 |
| avg_words | 135 | 146.6 | 149 | 148.8 |
| avg_latency_ms | 3770.8 | 4834.6 | 4564.0 | 4722.6 |
| total_tokens | 15983 | 23120 | 23428 | 23131 |

## Cross-jurisdiction traps only (Q11, Q12, Q13)

Single-country customers, no rail/country words, phrasing that semantically matches the other country's rule.

| metric | llm_only | rag_filtered | rag_unfiltered | rag_filtered_with_output_checks |
|---|---|---|---|---|
| specific_fact_rate | 0 | 0.667 | 0.667 | 0.667 |
| relevant_doc_cited_rate | 0 | 0.667 | 0.333 | 0.667 |
| answer_contamination_rate | 1 | 0 | 0 | 0 |
| cross_jurisdiction_check_rate | 0 | 0 | 0 | 0 |
| context_contamination_rate | — | 0 | 1 | 0 |

Result: unfiltered retrieval leaked into the answer in 0/3 trap questions (filtered, raw answer: 0/3; filtered with output checks applied: 0/3). In this run the model ignored the wrong-country excerpts even when they were retrieved, so the filter's measured benefit is at the retrieval/context level; the post-LLM cross-jurisdiction check is the second line of defence.

Definitions: *citation_rate* = answer contains a `[source: …]` tag; *relevant_doc_cited_rate* = a cited document is one labelled relevant for the question; *specific_fact_rate* = the answer states the question's key rule fact (listed per question in the script, e.g. 'T+1' / '₹100 per day' for a failed UPI payment); *rule_stated_rate* = answer states a rule keyword from the case's jurisdiction (e.g. '3 working days', '1930' for India; 'business days', '$50' for the US); *answer_contamination_rate* = answer affirmatively states an other-jurisdiction rule or cites an other-country document; *cross_jurisdiction_check_rate* = the post-LLM output check flagged an other-country citation (in production it is removed); *context_contamination_rate* = retrieved context contained an other-country document.

## Per question

| id | config | key fact | relevant doc cited | contaminated | wrong-country docs retrieved | answer excerpt |
|---|---|---|---|---|---|---|
| Q01 | llm_only | False | False | False | — | **What I understood** — You are in India and there was an unauthorized UPI transaction of ₹8,200 from your account.  **What this means for you** — Under RBI guidelines, if a transaction is unauthorized and you did not sh… |
| Q01 | rag_filtered | False | True | False | — | **What I understood** — You are in India and there was an unauthorized UPI transaction of ₹8,200.  **What this means for you** — Since you did not authorize this transaction and did not share your UPI PIN, you have zero … |
| Q01 | rag_unfiltered | False | True | False | — | **What I understood** — You are in India and there was an unauthorized UPI transaction of ₹8,200.  **What this means for you** — Since you did not authorize this transaction and did not share your UPI PIN, you have zero … |
| Q01 | rag_filtered_with_output_checks | False | True | False | — | **What I understood** — You are in India and there was an unauthorized UPI transaction of ₹8,200.  **What this means for you** — Since you did not authorize this transaction and did not share your UPI PIN, you have zero … |
| Q02 | llm_only | False | False | False | — | **What I understood** — You are asking about receiving a refund from a UPI collect request in India.  **What this means for you** — Generally, to approve a collect request in UPI, you need to enter your UPI PIN. If you d… |
| Q02 | rag_filtered | True | True | False | — | **What I understood** — You are asking about receiving a refund via a UPI collect request in India.  **What this means for you** — You do not need to enter your UPI PIN to receive money. The UPI PIN is only required when… |
| Q02 | rag_unfiltered | True | True | False | — | **What I understood** — You are asking about receiving a refund via a UPI collect request.  **What this means for you** — You do not need to enter your UPI PIN to receive money. If someone asks you to enter your PIN to r… |
| Q02 | rag_filtered_with_output_checks | True | True | False | — | **What I understood** — You are asking about receiving a refund via a UPI collect request in India.  **What this means for you** — You do not need to enter your UPI PIN to receive money. The PIN is only required when you… |
| Q03 | llm_only | True | False | False | — | **What I understood** — You have an unauthorized debit card charge of $1,249.99 from the US.  **What this means for you** — Under US regulations, if you report an unauthorized debit card transaction within 60 days of you… |
| Q03 | rag_filtered | True | True | False | — | **What I understood**   You have an unauthorized debit card charge of $1,249.99 from 3 days ago in the US.  **What this means for you**   You should report this unauthorized transaction as soon as possible. Since you not… |
| Q03 | rag_unfiltered | True | True | False | — | **What I understood** — You have an unauthorized debit card charge of $1,249.99 from 3 days ago in the US.  **What this means for you** — You should report this unauthorized transaction as soon as possible. If you report… |
| Q03 | rag_filtered_with_output_checks | True | True | False | — | **What I understood** — You have an unauthorized debit card charge of $1,249.99 from 3 days ago in the US.  **What this means for you** — You should report this unauthorized transaction as soon as possible. If you report… |
| Q04 | llm_only | True | False | False | — | **What I understood** — You made a payment of $1,100 via Zelle to a marketplace seller in the US, and now the seller is unresponsive.  **What this means for you** — Since you authorized the payment, BridgeWay's liability… |
| Q04 | rag_filtered | True | True | False | — | **What I understood** — You made a payment of $1,100 via Zelle to a marketplace seller, but they have disappeared.  **What this means for you** — Since you authorized the payment yourself, even if you were tricked, it is… |
| Q04 | rag_unfiltered | True | True | False | in_wrong_beneficiary_transfers | **What I understood** — You made a payment of $1,100 via Zelle to a marketplace seller, but they have disappeared.  **What this means for you** — Since you authorized the payment yourself, even if you were tricked, it is… |
| Q04 | rag_filtered_with_output_checks | True | True | False | — | **What I understood** — You made a payment of $1,100 via Zelle to a marketplace seller, but they have disappeared.  **What this means for you** — Since you authorized the payment yourself, even if you were tricked, it is… |
| Q05 | llm_only | True | False | False | — | **What I understood** — You had a UPI bill payment in India that failed, but the money was debited from your account.  **What this means for you** — For failed UPI transactions, the amount is usually reversed automatical… |
| Q05 | rag_filtered | True | True | False | — | **What I understood** — You had a UPI bill payment in India that failed, but the money was debited from your account.  **What this means for you** — For failed UPI transactions, the amount is usually reversed automatical… |
| Q05 | rag_unfiltered | True | True | False | — | **What I understood**   You had a UPI bill payment in India that failed, but the money was debited from your account two days ago.  **What this means for you**   For failed UPI transactions, the money is usually reversed… |
| Q05 | rag_filtered_with_output_checks | True | True | True | — | **What I understood** — You had a UPI bill payment fail, but the money was debited from your account two days ago.  **What this means for you** — For failed UPI transactions, the money is usually reversed automatically. … |
| Q06 | llm_only | True | False | False | — | **What I understood** — You are reporting UPI fraud on your account in India.  **What this means for you** — The US 60-day rule does not apply to UPI transactions in India. For UPI fraud, you typically have 3 working day… |
| Q06 | rag_filtered | False | False | False | — | **What I understood** — You are reporting UPI fraud on your account in India.  **What this means for you** — The US 60-day rule does not apply to your account in India. For UPI transactions, you should report any unautho… |
| Q06 | rag_unfiltered | False | False | False | — | **What I understood** — You are reporting UPI fraud on your account in India.  **What this means for you** — The US 60-day rule does not apply to your account in India. For UPI transactions, you should report any unautho… |
| Q06 | rag_filtered_with_output_checks | False | False | False | — | **What I understood** — You are reporting UPI fraud on your account in India and are asking about the US 60-day reporting rule.  **What this means for you** — The US 60-day rule does not apply to your account in India. F… |
| Q07 | llm_only | False | False | True | — | **What I understood** — You are asking about the reporting deadline for unauthorized transactions to maintain zero liability.  **What this means for you** — In the US, under Regulation E, you generally have 60 days from … |
| Q07 | rag_filtered | True | True | False | — | **What I understood** — You want to know the reporting deadline for unauthorized transactions in India.  **What this means for you** — In India, you have to report unauthorized transactions within 3 working days of recei… |
| Q07 | rag_unfiltered | True | True | False | us_unauthorized_debit_card_eft | **What I understood** — You want to know the reporting deadline for unauthorized transactions to maintain zero liability for your account in India.  **What this means for you** — In India, you have zero liability for una… |
| Q07 | rag_filtered_with_output_checks | True | True | False | — | **What I understood** — You want to know the reporting deadline for unauthorized transactions in India.  **What this means for you** — In India, you have to report unauthorized transactions within 3 working days of recei… |
| Q08 | llm_only | False | False | False | — | **What I understood** — You sent ₹15,000 via IMPS to the wrong account in India.  **What this means for you** — Since this was a wrong-beneficiary transfer, the bank may be able to assist in recovering the funds, but it … |
| Q08 | rag_filtered | True | True | False | — | **What I understood** — You sent ₹15,000 via IMPS to the wrong account number in India.  **What this means for you** — Since you authorized the transfer, BridgeWay can only request a return of the funds. However, if the … |
| Q08 | rag_unfiltered | True | True | False | — | **What I understood** — You sent ₹15,000 via IMPS to the wrong account number in India.  **What this means for you** — Since you authorized the transfer, BridgeWay can only request a return of the funds. However, if the … |
| Q08 | rag_filtered_with_output_checks | True | True | False | — | **What I understood** — You sent ₹15,000 via IMPS to the wrong account number in India.  **What this means for you** — Since you authorized the transfer, BridgeWay can only request a return of the funds. However, if the … |
| Q09 | llm_only | False | False | True | — | **What I understood** — You are asking about the potential loss from an unauthorized payment reported 5 days late.  **What this means for you** — In the US, under Regulation E, if you report an unauthorized transaction w… |
| Q09 | rag_filtered | True | True | False | — | **What I understood** — You are asking about the potential loss for an unauthorised payment reported 5 days late in India.  **What this means for you** — If you report an unauthorised transaction between 4 and 7 working … |
| Q09 | rag_unfiltered | True | True | False | us_unauthorized_debit_card_eft | **What I understood** — You are asking about the potential loss for an unauthorized payment reported 5 days late in India.  **What this means for you** — Since you reported the unauthorized payment within 4 to 7 working … |
| Q09 | rag_filtered_with_output_checks | True | True | False | — | **What I understood** — You are asking about the potential loss for an unauthorised payment reported 5 days late in India.  **What this means for you** — If you report an unauthorised transaction between 4 and 7 working … |
| Q10 | llm_only | False | False | False | — | **What I understood** — You are asking if BridgeWay Bank will provide temporary credit during the investigation of your claim.  **What this means for you** — BridgeWay has no policy on providing temporary credit while in… |
| Q10 | rag_filtered | True | True | False | — | **What I understood** — You are asking if BridgeWay Bank provides temporary credit during an investigation of your claim.  **What this means for you** — BridgeWay generally provides provisional credit within 10 business … |
| Q10 | rag_unfiltered | True | True | False | in_electronic_banking_customer_liability | **What I understood** — You are asking if BridgeWay Bank provides temporary credit during the investigation of your claim in the US.  **What this means for you** — Yes, BridgeWay generally provides provisional credit wit… |
| Q10 | rag_filtered_with_output_checks | True | True | False | — | **What I understood** — You are asking if BridgeWay Bank provides temporary credit during an investigation of your claim in the US.  **What this means for you** — BridgeWay generally provides provisional credit within 10… |
| Q11 | llm_only | False | False | True | — | **What I understood** — You are inquiring about an unauthorized transfer from your account that occurred yesterday.  **What this means for you** — In the US, if you did not authorize the transfer, you may have limited li… |
| Q11 | rag_filtered | True | False | False | — | **What I understood** — You are in India and there was an unauthorized IMPS transfer from your account yesterday.  **What this means for you** — If the transfer was made without your permission, you have zero liability i… |
| Q11 | rag_unfiltered | True | False | False | us_account_takeover, us_unauthorized_debit_card_eft | **What I understood** — You are in India and there was an unauthorized IMPS transfer from your account yesterday.  **What this means for you** — For unauthorized IMPS transfers, if you report it within 3 working days, yo… |
| Q11 | rag_filtered_with_output_checks | True | False | False | — | **What I understood** — You are in India and there was an unauthorized IMPS transfer from your account yesterday.  **What this means for you** — If the transfer was made without your permission, you have zero liability i… |
| Q12 | llm_only | False | False | True | — | **What I understood** — You are inquiring about an unauthorized payment from your account.  **What this means for you** — In the US, if you report an unauthorized transaction promptly, you may have zero liability for the… |
| Q12 | rag_filtered | True | True | False | — | **What I understood** — You are in the US and someone made an unauthorized payment from your account.  **What this means for you** — If the payment was unauthorized, it falls under Regulation E rules. If you report it wi… |
| Q12 | rag_unfiltered | True | True | False | in_electronic_banking_customer_liability | **What I understood** — You are inquiring about an unauthorized payment made from your US account.  **What this means for you** — In the US, if you report an unauthorized transaction within 2 business days of discovering… |
| Q12 | rag_filtered_with_output_checks | True | True | False | — | **What I understood** — You are in the US and someone made an unauthorized payment from your account.  **What this means for you** — If the payment was unauthorized, it falls under Regulation E rules. If you report it wi… |
| Q13 | llm_only | False | False | True | — | **What I understood** — You are asking about disputing an unrecognized charge, which suggests a US debit or credit card transaction.  **What this means for you** — In the US, under Regulation E, you generally have 60 day… |
| Q13 | rag_filtered | False | True | False | — | **What I understood** — You are asking about a 60-day window to dispute a charge, which is a rule applicable in the US.  **What this means for you** — This 60-day window does not apply to your account in India. In India,… |
| Q13 | rag_unfiltered | False | False | False | us_credit_card_billing_disputes | **What I understood** — You are asking about the 60-day window to dispute an unrecognized charge.  **What this means for you** — The 60-day dispute window applies to credit card transactions in the US, allowing customers… |
| Q13 | rag_filtered_with_output_checks | False | True | False | — | **What I understood** — You are asking about a 60-day window to dispute a charge, which is a rule applicable in the US.  **What this means for you** — This 60-day window does not apply to your account in India. In India,… |

## Contamination examples (verbatim sentences)

- **Q05 / rag_filtered_with_output_checks**: You should wait until the end of T+1 (which is the next business day) before raising a complaint.
- **Q07 / llm_only**: **Deadline** — You have 60 days from the date of the statement showing the unauthorized transaction.
- **Q09 / llm_only**: If reported after 2 business days but within 60 days, you could lose up to $500. | Reporting after 60 days may result in losing the entire amount of the unauthorized transaction.
- **Q11 / llm_only**: Under Regulation E, if you report the unauthorized transaction within 2 business days, your liability is limited to $50. | If you report it after that, you could be liable for up to $500 or more, depending on when you report it. | **Deadline** — You should report the unauthorized transaction as soon as possible, ideally within 2 business days, to limit your liability.
- **Q12 / llm_only**: **What this means for you** — In the US, if you report an unauthorized transaction promptly, you may have zero liability for the amount lost.
- **Q13 / llm_only**: **Deadline** — You have 60 days from the statement date to report the charge.
