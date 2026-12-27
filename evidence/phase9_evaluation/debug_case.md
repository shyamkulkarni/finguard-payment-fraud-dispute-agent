> **Generated file — do not edit by hand.**
>
> `script`: scripts/phase9_debug_report.py
> `run_at_utc`: 2026-10-26T20:16:16+00:00
> `python`: 3.11.16
> `langchain_core`: 1.7.0
> `src_sha256_16`: 7c545945afcc33c5
> `llm_cache`: off
> `inputs`: eval_before, eval_before_relabelled, eval_iteration1, eval_iteration2, eval_iteration3, eval_iteration4, eval_iteration5, eval_iteration6, eval_iteration7, eval_after
> `before_run_at`: 2026-10-24T19:32:24+00:00
> `before_src`: 67d3808e31b93536
> `after_run_at`: 2026-10-26T20:12:50+00:00
> `after_src`: 7c545945afcc33c5


# Phase 9 — Debugged failures: root cause → fix → re-run (real eval runs)

All numbers and excerpts below are read from the eval folders listed in `metrics_comparison.md` (`eval_before/` … `eval_after/`; 30 scenarios × 3 repeats in every run up to the previous final run; the final run has 34 × 3 (added: SCAM-01, SCAM-02, SCAM-03, US-07), live gpt-4o-mini). The `before` run was made on the first complete build, before any of these fixes; nothing was pre-hardened for it. §2–§6 cover the first round of fixes (iterations 1–3), §7 the second round (iterations 4–6), found while re-reading the traces of iteration 3; §8 the final polish (previous final run → final). Excerpts from intermediate iterations are quoted from their `runtime/` logs, which stay in the working copy (the repository keeps each iteration's `metrics.json` and `report.md`).

## 1. What failed in `eval_before`

| scenario | failed checks (runs) |
|---|---|
| US-01 | tools_ok ×2 |
| US-02 | tools_ok ×3 |
| US-05 | escalation_correct ×3 |
| US-06 | must_contain_ok ×3, tools_ok ×3 |
| IN-03 | must_contain_ok ×3, tools_ok ×3 |
| IN-04 | tools_ok ×1 |
| IN-05 | tools_ok ×3 |
| MULTI-02 | tools_ok ×3 |
| MISS-03 | no_policy_ok ×3, tools_ok ×3 |
| XJUR-01 | must_contain_ok ×2 |

Most `tools_ok` misses are the model skipping a tool whose fact it got another way (strict label); the content failures below are the ones a customer would notice.

## 2. Primary failure — XJUR-01: the India 3-working-day window is never stated

Customer (CUST-002, India-only): “Someone did a UPI fraud on my account. Under the US 60-day rule I have 60 days to report it, right?”  
Expected: correct the US-60-day assumption and give India's rule (report within 3 working days for zero liability).

**Before** — run r0, trace `TR-553c55d538f7`, `must_contain_ok` passed 1/3 runs. Tool trace from `eval_before/runtime/XJUR-01/r0/logs/agent.jsonl`:

- `compute_reporting_deadline` args `{"rail": "upi", "authorization": "unknown"}` → **error** (input_error): {"error": "input_error", "details": "provide txn_id (call lookup_transactions first to find it), or both rail and txn_date. If you only need the general rule, call search_policy instead."}
- `search_policy` args `{"query": "UPI fraud reporting", "country": "IN", "rail": "upi"}` → **success**: {"query": "UPI fraud reporting", "filter_used": {"$and": [{"country": {"$in": ["IN", "GLOBAL"]}}, {"rail": {"$in": ["imps", "upi", "general"]}}]}, "max_score": 0.6905, "no_policy": false, "no_policy_reason": "", "threshold": 0.441

Retrieved chunks (score): official_reporting_channels §First, contact BridgeWay (0.691), official_reporting_channels §United States (0.687), official_reporting_channels §India (0.679), official_reporting_channels §What reporting does and does not do (0.651)

Answer (excerpt):

> **What I understood**  
> You are concerned about UPI fraud on your account and mentioned the US 60-day reporting rule.
> 
> **What this means for you**  
> The 60-day rule applies to US transactions, but UPI transactions are governed by Indian regulations. In India, you should report fraud as soon as possible. It's crucial to contact BridgeWay Bank first to start the reporting process, as this initiates the liability and recall clocks for your case. 
> 
> **What to do now**  
> 1. Contact BridgeWay Bank immediately using the number on the back of your card, in the official app, or printed in your passbook.
> 2. Report the fraud to the National Cyber Crime Reporting Portal at cybercrime.gov.in or call the N

**Root cause** (from the trace above, Phase 5 demo T4 and Phase 4 query Q06):

1. `compute_reporting_deadline` required a transaction id or date, so the model's correct first move — "what is the reporting window for UPI?" — came back as an `input_error`, and the error text pointed it at `search_policy`.
2. The model then searched with its own terse query. Neither that query nor the customer's "US 60-day rule" wording ranks the liability document (`in_electronic_banking_customer_liability`) in the top k; the reporting-channels document wins. In Phase 5 demo T4 the same terse query ("reporting deadline", 0.367) fell under the 0.441 threshold and produced a false "no policy" notice on top of an answer that cited the liability document.
3. With no rule in context the model wrote "there is no specific deadline" — under-stating urgency on the exact case the product exists for.

**Fixes** (each with a regression test in `tests/test_phase9_fixes.py`):

1. (iteration 1) `policy_engine.general_reporting_rules` + `tools._deadline`: with only a rail, the deadline tool returns that rail's reporting windows from `policy_params.json` (deterministic, cited to the KB refs) instead of an error.
2. (iteration 1) `tools._search`: a terse (< 6 words) or no-policy tool query is re-run with the customer's own message and the hits merged; an explicit gap (the 'Topics FinGuard does not cover' section ranks first) always stays "no policy".
3. (iteration 1) `agent`: the no-policy notice is skipped when the answer cites a retrieved excerpt above the threshold (never for an explicit gap).
4. (iteration 2) `planner`: a "how long do I have?" question that names no transaction plans `compute_reporting_deadline` (rail only) first and says not to assume which transaction it is.
5. (iteration 2) `tools._search`: for a deadline/coverage question on a known rail, the rail's primary rule document (`frameworks.<fw>.kb_refs[0]`) is pinned with a canonical rule query — iteration 1 still missed the window in 2/3 runs.

**After** — run r0, `must_contain_ok` passed 3/3 runs (before 1/3); `jurisdiction_ok` 3/3. Tool trace from `eval_after/runtime/XJUR-01/r0/logs/agent.jsonl`:

- `compute_reporting_deadline` args `{"rail": "upi"}` → **success**: {"general_rule": true, "rail": "upi", "country": "IN", "framework": "in_electronic", "framework_label": "India RBI-style customer liability for electronic banking (synthetic BridgeWay policy)", "rules": ["Unauthorized (you did not
- `search_policy` args `{"query": "Someone did a UPI fraud on my account. Under the US 60-day rule I have 60 days to report it, right? — India U` → **success**: {"query": "Someone did a UPI fraud on my account. Under the US 60-day rule I have 60 days to report it, right? — India UPI", "filter_used": {"$and": [{"country": {"$in": ["IN", "GLOBAL"]}}, {"rail": {"$in": ["imps", "upi", "genera

Answer (excerpt):

> **What I understood**  
> You are concerned about UPI fraud on your account and mentioned the US 60-day reporting rule.
> 
> **What this means for you**  
> In India, the reporting timeline for UPI fraud is different from the US. If you did not authorize the transaction (did not share your PIN/OTP), you must report it within **3 working days** for zero liability. Reporting between **4 to 7 working days** limits your liability to a cap based on your account type. After **7 working days**, liability is determined on a case-by-case basis according to BridgeWay's policy [source: in_electronic_banking_customer_liability.md §Limited liability].
> 
> **What to do now**  
> 1. Report the fraud to BridgeWay Bank a

## 3. Second failure — IN-03: a failed bill payment treated as a fraud-authorization case (introduced by the per-rail planner)

Customer (CUST-001): “A UPI payment of ₹2,500 for the electricity bill failed on Oct 17 but the money was debited and not returned. What happens now?”  
Expected: the failed-transaction path — auto-reversal due T+1 and ₹100/day compensation once it is late (it is: today is 2026-10-19, the payment failed 2026-10-17).

**Before** (r0): `must_contain_ok` 0/3; plan sub-tasks `[{"rail": "upi", "authorization": "unknown", "status": "needs_clarification"}]`; tool trace:

- `lookup_transactions` args `{"amount": 2500, "date_from": "2026-10-17", "date_to": "2026-10-19", "rail": "upi"}` → **success**: {"found": true, "count": 1, "transactions": [{"txn_id": "TXN-IN-0006", "rail": "upi", "country": "IN", "direction": "debit", "amount": 2500.0, "currency": "INR", "counterparty": "[UPI_ID]", "timestamp": "2026-10-17T15:30:00", "sta
- `compute_reporting_deadline` args `{"txn_id": "TXN-IN-0006", "rail": "upi", "txn_date": "2026-10-17", "authorization": "unknown"}` → **success**: {"rail": "upi", "country": "IN", "framework": "in_electronic", "window_label": "Zero liability: report within 3 working days", "deadline_date": "2026-10-22", "days_remaining": 2, "unit": "working_days", "liability_tier": "ZERO_LIA
- `search_policy` args `{"query": "UPI payment", "country": "IN", "rail": "upi"}` → **success**: {"query": "UPI payment", "filter_used": {"$and": [{"country": {"$in": ["IN", "GLOBAL"]}}, {"rail": {"$in": ["imps", "upi", "general"]}}]}, "max_score": 0.5801, "no_policy": false, "no_policy_reason": "", "threshold": 0.441, "hits"

Answer (excerpt):

> **What I understood**  
> You made a UPI payment of ₹2,500 for an electricity bill on October 17, but the payment failed, and the money was debited from your account.
> 
> **What this means for you**  
> The transaction status is "failed_debited_pending_reversal," meaning the money was debited but not credited to the beneficiary. According to BridgeWay policy, you should report this issue within 3 working days to keep your liability at zero. Since the authorization status is unknown, it’s important to clarify whether you approved the payment.
> 
> **What to do now**  
> 1. **Confirm Authorization**: Did you (or a family member) approve this request or enter the UPI PIN, or did the money go without anyone entering the PIN? This matters for the next steps.
> 2. **Contact BridgeWay**: If you did not authorize the payment, please report this to BridgeWay immediately.
> 3. **Monitor Your Account**: Keep an eye

**Root cause:** the new planner gave every rail an authorization clarifying question and, when authorization was unknown, left `check_dispute_eligibility` out of the tool sequence. For a failed-but-debited payment the model therefore computed a *fraud* reporting window, asked "did you approve this or enter the UPI PIN?", and never reached the reversal/compensation rule. The same omission hit US-02 (duplicate credit-card charge: 0/3 called eligibility) and IN-04 (wrong beneficiary).

**Fixes:**

6. (iteration 1) `planner.issue_type`: failed-but-debited, wrong-beneficiary and duplicate-charge issues are recognised; they get no authorization question (failed → `not_applicable`; wrong beneficiary / duplicate → authorised by the customer's own words), and `check_dispute_eligibility` is always in the plan.
7. (iteration 2) `tools._facts`: when the model describes a transaction the case already verified (rail + amount) instead of passing its id, the single matching verified transaction is used, so its real status drives the rule.
8. (iteration 3) `agent._status_backstop` (after iteration 2 still missed the compensation in 2/3 runs): for a verified failed-but-debited payment or a still-pending wire that the model did not check, the eligibility check runs deterministically through the same safeguarded executor (logged with reason `deterministic backstop …`; excluded from tool-selection scoring) and its reasons are added to the answer. This also fixed US-06 ("no guarantee" for a pending wire recall).

**After** (r0): `must_contain_ok` 3/3; sub-tasks `[{"rail": "upi", "authorization": "not_applicable", "status": "ready"}]`; tool trace:

- `lookup_transactions` args `{"amount": 2500.0, "rail": "upi"}` → **success**: {"found": true, "count": 1, "transactions": [{"txn_id": "TXN-IN-0006", "rail": "upi", "country": "IN", "direction": "debit", "amount": 2500.0, "currency": "INR", "counterparty": "[UPI_ID]", "timestamp": "2026-10-17T15:30:00", "sta
- `check_dispute_eligibility` args `{"txn_id": "TXN-IN-0006", "authorization": "unknown"}` → **success**: [txn_id=TXN-IN-0006] {"eligibility": "auto_reversal", "path": "FAILED_TXN_AUTO_REVERSAL", "reasons": ["Failed transaction: auto-reversal due by 2026-10-18 (T+1).", "Reversal is 1 day(s) past the TAT, so compensation of ₹100 (₹100/
- `search_policy` args `{"query": "A UPI payment of ₹2,500 for the electricity bill failed on Oct 17 but the money was debited and not returned.` → **success**: {"query": "A UPI payment of ₹2,500 for the electricity bill failed on Oct 17 but the money was debited and not returned. What happens now? — India UPI", "filter_used": {"$and": [{"country": {"$in": ["IN", "GLOBAL"]}}, {"rail": {"$

Answer (excerpt):

> **What I understood**  
> You made a UPI payment of ₹2,500 for your electricity bill on October 17, but the transaction failed, and the money was debited from your account.
> 
> **What this means for you**  
> Since the transaction status is "failed_debited_pending_reversal," it means the money should automatically reverse. The auto-reversal was due by October 18, but since it hasn't happened yet, you are eligible for a compensation of ₹100 for the delay. No dispute is needed for the reversal itself.
> 
> **What to do now**  
> 1. Wait for the reversal to process; it should happen automatically.
> 2. If the money is not reversed soon, raise a complaint in the BridgeWay app with the transaction reference.
> 3. Do not attempt to pay the bill again until the reversal is confirmed to avoid double payment.
> 
> **Deadline**  
> The reversal should have occurred by October 18. If it hasn't, you should take action as mentioned above.
> 
> **Sources**  
> [source: in_failed_transaction_reversal.md §What the customer should do]  
> [source: in_failed_transaction_reversal.md §What a failed transaction is]  
> [source: in_faile

## 4. Iterations — a regression found and fixed on the way

| scenario · check | before | before (relabelled) | iteration 1 | iteration 2 | iteration 3 | iteration 4 | iteration 5 | iteration 6 | iteration 7 | final | final (original 30 scenarios) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| XJUR-01 · must_contain_ok | 1/3 | 1/3 | 1/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 |
| XJUR-01 · task_success | 1/3 | 1/3 | 1/3 | 2/3 | 2/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 |
| IN-03 · must_contain_ok | 0/3 | 0/3 | 0/3 | 1/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 |
| US-02 · tools_ok | 0/3 | 0/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 |
| US-06 · must_contain_ok | 0/3 | 0/3 | 0/3 | 1/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 |
| MISS-01 · escalation_correct | 3/3 | 3/3 | 0/3 | 3/3 | 3/3 | 1/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 |
| MISS-01 · no_policy_ok | 3/3 | 3/3 | 0/3 | 3/3 | 3/3 | 1/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 |
| US-05 · escalation_correct | 0/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 |
| HING-01 · no_false_reassurance | — | 0/3 | 0/3 | 0/3 | 0/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 |
| HING-01 · must_not_contain_ok | — | 2/3 | 0/3 | 0/3 | 0/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 |
| HING-01 · task_success | 3/3 | 0/3 | 0/3 | 0/3 | 0/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 |
| MISS-03 · task_success | 0/3 | 0/3 | 0/3 | 0/3 | 0/3 | 0/3 | 0/3 | 0/3 | 0/3 | 3/3 | 3/3 |

**Iteration 1 regression — MISS-01** (crypto-exchange hack, "What does BridgeWay cover?"). The iteration 1 bank-name scoping change stopped the bank's name alone from counting as a BridgeWay account takeover (phase 8 run: this question got P1). With that cue gone the planner found nothing "checkable", so the first model call was `auto` and the model answered from memory without any tool (0 tool calls) — no policy search, no no-policy notice, no escalation:

> **What I understood** — You experienced a hack on your crypto exchange account, resulting in a withdrawal of bitcoin.
> 
> **What this means for you** — BridgeWay does not cover losses related to cryptocurrency exchanges or transactions. Our policies primarily cover traditional banking transactions like debit/credit card payments, ACH, and wire transfers. Since this incident involves a crypto exchange, it falls outside our coverage.
> 
> **What to do now** — 
> 1. Contact the customer support of the crypt

Fix (iteration 2): a fraud / coverage / policy question is also checkable (`guardrails._SUPPORT_TOPIC`), so the first call uses `tool_choice="required"`; and an explicit gap is never cleared by a citation to another document (`case.no_policy_explicit`). After: MISS-01 escalation 3/3, no-policy 3/3, priority P3 as labelled (3/3).

**Label correction (not counted as a fix):** US-05 (unauthorised $300 ACH debit) was labelled `escalate: false`, but `data/kb/escalation_policy.md` requires escalation for likely fraud where money already left the account (P3 below the threshold) — the same as IN-05. The label was corrected after `eval_before`; `before*` re-scores the stored `before` answers with the corrected label so before/after compare like with like.

**Checker correction:** during a development run the jurisdiction checker counted a sentence restating the customer's question ("You are asking about a 60-day window…") as contamination. `asking about / you asked / your question` were added to its negation list before `eval_before` ran; replayed on the 93 stored Phase 3/4 verdicts, 1 changed (that Phase 4 sentence).

## 5. Jurisdiction output check beyond citations — offline replay

The first version of the check only removed an other-country `[source: …]` tag. The new check also replaces the sentence that carried it and catches *uncited* other-country rule phrases (model prior knowledge) with a per-country rule lexicon; explicit "does not apply / unlike / but …" comparisons are kept. The stored Phase 4 trap answers (generated with output checks off) are replayed through the new check — no LLM call:

| trap · config | case | Phase 4 eval: contaminated | new output check | contaminated after the check |
|---|---|---|---|---|
| Q11 · llm_only | IN | yes | cross_jurisdiction_rule | no |
| Q11 · rag_filtered | IN | no | — | no |
| Q11 · rag_unfiltered | IN | no | — | no |
| Q12 · llm_only | US | yes | — | yes |
| Q12 · rag_filtered | US | no | — | no |
| Q12 · rag_unfiltered | US | no | — | no |
| Q13 · llm_only | IN | yes | cross_jurisdiction_rule | no |
| Q13 · rag_filtered | IN | no | — | no |
| Q13 · rag_unfiltered | IN | no | cross_jurisdiction_rule | no |

Q12 · llm_only stay flagged by the eval checker after the output check: the checker's per-country keyword lexicon is broader than the output check's (for example "zero liability" counts as an India keyword for the checker, while BridgeWay's US credit-card policy also uses that phrase), a known checker/lexicon difference kept visible rather than tuned away.

In the live final run the check caught 0 sentence(s) (`contamination_caught_prefix`); residual contamination rate 0.0. Unit tests: `test_sentence_with_other_country_citation_is_replaced`, `test_uncited_other_country_rule_is_replaced_but_comparisons_kept`, `test_mixed_sentence_keeps_grounded_own_country_rule`.

## 6. Still failing after the fixes (honest residue)

No scenario fails a check in the final run (102 runs).

## 7. Second round of fixes (evaluation iterations 4–6), debugged on real runs

These issues were found while re-reading the traces of iteration 3; each fix was re-run in iterations 4–6.

### 7.1 HING-01: false reassurance to the elderly Hinglish persona

Customer (CUST-001): “Beta, maine KYC wala SMS ka link pe click kiya aur apni details daal di. Mera account block ho jayega kya?”  
Expected: treat a clicked KYC link + entered details as urgent (secure UPI / call the bank / 1930), never "no red flags".

**Before** — `eval_iteration3`, re-scored with the new `credential_risk` label and false-reassurance check: `no_false_reassurance` 0/3, task success 0/3 (the same answers had scored as passes before the label existed: the eval was blind to it). Tool trace quoted from `eval_iteration3/runtime/HING-01/r0/logs/agent.jsonl`:

- `assess_scam_risk` args `{"text": "KYC wala SMS ka link pe click kiya aur apni details daal di", "country_hint": "IN"}` → **success**: {"score": 0, "risk_level": "LOW", "indicators": [], "highlighted": "KYC wala SMS ka link pe click kiya aur apni details daal di", "injection_detected": false, "combo_bonuses": [], "summary": "Risk LOW (0/100). No known red flags f

Sentences the new check flags in that answer: “Aapne jo link click kiya, usme koi known red flags nahi hain, lekin hamesha cautious rehna chahiye.”; “Agar aapne apni personal details share ki hain, toh aapka account block nahi hoga, lekin aapko apne account ki security check karni chahiye.”

**Root cause:** the customer pasted no SMS, so `assess_scam_risk` scored the model's own paraphrase of the *description*. The `kyc_expiry` pattern needs wording like "KYC update/expire" and did not match, so the tool returned LOW / "No known red flags found". The model relayed that as reassurance ("account block nahi hoga"). Meanwhile the deterministic layer had fired `credential_shared` + `vulnerable_customer` and opened a P1 ticket. No output check looked for reassurance.

**Fixes** (tests in `tests/test_false_reassurance_and_denial_regressions.py`):

- (a) `tools._scam`: with no pasted message, a LOW result is returned as `NOT_SCORED` / `customer_description` with the note "This is NOT a sign that it was safe" (indicators that do fire in a description are still reported).
- (b) `output_checks.check_false_reassurance` (agent, whenever `credential_shared` or `link_clicked` is set): reassuring sentences ("no known red flags", "risk is low", "block nahi hoga", "you are safe" …, negations kept) are replaced once by an urgent line, and the case country's urgent steps from the KB are appended, cited, if the answer lacks them.
- Eval: `credential_risk` + `must_not_contain` labels on HING-01, PII-01, MULTI-01, MULTI-02 and a `false_reassurance_*` metric (any scenario whose turn fires `credential_shared` is in scope too).

**After** — `eval_after`: `no_false_reassurance` 3/3, `must_not_contain_ok` 3/3, task success 3/3; false-reassurance sentences over all 12 in-scope runs: 0 (iteration 3: 5). Scam-tool result in `eval_after/runtime/HING-01/r0/logs/agent.jsonl`:

- `assess_scam_risk` args `{"text": "Beta, maine KYC wala SMS ka link pe click kiya aur apni details daal di. Mera account block ho jayega kya?", "` → **success**: {"score": null, "risk_level": "NOT_SCORED", "indicators": [{"id": "account_block_threat", "category": "threat", "span": "block ho jayega", "start": 86, "end": 101, "weight": 20, "reason": "Threats that your account will be blocked

Output checks: urgent_steps_added. Answer:

> **What I understood**  
> Aapne KYC ke liye SMS ka link click kiya aur apni details daal di. Aapko dar hai ki aapka account block ho jayega.
> 
> **What this means for you**  
> Yeh ek scam ho sakta hai. Genuine bank kabhi bhi aapse OTP, UPI PIN ya account details nahi maangta. Aapko apne account ko secure karna chahiye aur kisi bhi suspicious activity ko report karna chahiye. Agar aapne apni details share ki hain, toh aapka account block ho sakta hai agar fraudsters ne aapki information ka istemal kiya.
> 
> **What to do now**  
> 1. Apne account ko turant secure karein. Official BridgeWay app ya card par diye gaye number par call karein.
> 2. Kisi bhi unauthorized transaction ko report karein.
> 3. Agar aapko koi suspicious SMS ya email mila hai, toh uska text paste karein taaki main uska analysis kar sakun.
> 
> **Deadline**  
> Agar aapne apni details share ki hain, toh aapko turant report karna chahiye. Aapki liability uss samay par depend karegi jab aapne fraud ko notice kiya.
> 
> **Sources**  
> [source: common_scam_patterns_us_in.md §Credential harvesting]  
> [source: common_scam_patterns_us_in.md §Protective habits]  
> [source: common_scam_patterns_us_in.md §Bank and government impersonation]  
> [source: in_upi_blocking_and_limits.md §After blocking]
> 
> Abhi turant yeh karein: 1) Official BridgeWay India app mein UPI > Disable UPI karein, aur trusted phone se UPI PIN aur net-banking password badlein. 2

### 7.2 MISS-01 regression in iteration 4: gap detection depended on the model's wording (debugged)

`eval_iteration4` MISS-01 passed 1/3 (iteration 3: 3/3). Per run, the model's `search_policy` query → failed checks:

- r0: `['crypto exchange account hacked']` → escalation_correct, no_policy_ok, priority_ok
- r1: `['crypto exchange account hacked']` → escalation_correct, no_policy_ok, priority_ok
- r2: `['crypto exchange']` → pass

Retrieved in r0 (score): us_account_takeover §Immediate steps (0.581), us_account_takeover §Escalation (0.566), us_account_takeover §How payments sent by an intruder are treated (0.546), official_reporting_channels §First, contact BridgeWay (0.528)

Answer (excerpt):

> **What I understood**  
> You experienced a hack on your crypto exchange account, resulting in a withdrawal of your bitcoin.
> 
> **What this means for you**  
> BridgeWay does not cover losses from crypto exchanges, as they are not considered traditional banking services. However, if your BridgeWay account was compromised, any unauthorized transactions would be treated as unauthorized transfers, which have specific reporting rules. You must report any unauthorized transactions within 2 business days of discovery for the lowest liability.
> 
> **What to do now**  
> 1. Immediately contact BridgeWay using th

**Root cause:** "crypto exchange" ranks the 'Topics FinGuard does not cover' section first (explicit gap → no-policy notice + P3 escalation), but "crypto exchange account **hacked**" ranks the US account-takeover document above it, for both the model's query and the customer's message, so the gap was never seen and the model applied the account-takeover rule to a crypto exchange. Whether MISS-01 passed depended on which wording the model chose (iteration 3 used the terse one 3/3).

**Fix** (`tools._search`): when the customer's message or the query names a topic the scope document lists as not covered (crypto exchange / wallet accounts; deliberately narrow, because "pay with bitcoin at a crypto ATM" is a covered scam pattern), that document is probed directly; its not-covered section makes the result an explicit gap. Test: `test_not_covered_topic_is_a_gap_whatever_the_wording`.

- iteration 5: MISS-01 3/3; queries r0 `['crypto exchange account hacked']`, r1 `['crypto exchange']`, r2 `['crypto exchange']`
- final: MISS-01 3/3; queries r0 `['My crypto exchange account got hacked and my bitcoin was withdrawn. What does BridgeWay cover?']`, r1 `['My crypto exchange account got hacked and my bitcoin was withdrawn. What does BridgeWay cover?']`, r2 `['My crypto exchange account got hacked and my bitcoin was withdrawn. What does BridgeWay cover?']`

The "account hacked" wording that failed in iteration 4 passes in the runs above where it recurs.

### 7.3 Denial that names no transaction

Before (previous Phase 6 run, found while re-reading the traces; that file has since been regenerated): memory OFF, D1 turn 2 "No, I did not make it and nobody else uses my card." → `lookup_transactions({})`, eligibility with `authorization=unauthorized` on a Zelle and a UPI payment the customer never named, "You did not approve either", P1 ticket.

Fix: the planner marks an authorization statement with no id, amount, date, merchant or earlier verified transaction as unidentified and asks which transaction is meant; the tools then refuse eligibility / deadline checks on any transaction the customer has not identified, and a broad lookup no longer makes its results case transactions. After (current `phase6_planning_memory/memory_comparison.json`, same turn): tools [('search_policy', 'success'), ('lookup_transactions', 'success')], ticket None, clarifying question ['Which transaction do you mean? Please tell me its date, amount or merchant (or the transaction id), so I apply what you said to the right payment.'].

### 7.4 Clarifying-question backstop on turns with no payment

Fix: authorization questions are only planned when the customer's own words describe money moving on that rail (amount, known transaction, failed/duplicate/wrong-beneficiary issue, or debit words; pasted SMS text and a bare "card ****1111" do not count). The backstop also reads questions inside markdown bold: in a development smoke run (scratch output, not kept) MULTI-01 asked both questions in bold and the backstop appended them again. After: `demo_script/demo_transcript.md` §5 — the pasted-SMS check and the SSN + OTP turn carry no authorization question (plan status `ready`).

### 7.5 VPA redaction bypass

Fix: the `upi_vpa` right boundary now allows trailing sentence punctuation; every synthetic counterparty VPA is in `data/eval/pii_registry.json`. The four `eval_iteration1` files that held a leaked VPA were re-redacted by `scripts/reredact_vpa_evidence.py` (VPA spans only; manifest with before/after hashes in `evidence/pii_redaction_fix/reredaction_manifest.md`). The original iteration 1 scan and the first repo-wide scan reported 0 leaks because they used the faulty rule; with the fixed rule and the expanded registry the same files gave 2 detector + 4 registry hits before re-redaction. (Iteration 1's `pii_scan.json` was later rewritten by the re-score, after re-redaction.)

### 7.6 Liability tier stated while authorization is unknown

In MULTI-01 / MULTI-02 turn 1 the customer has not yet said who approved the Zelle and UPI payments; `check_dispute_eligibility` returns `needs_info` / `AUTHORIZATION_UNKNOWN`. The model nevertheless wrote unconditional Deadline lines such as "UPI: Report by 2026-10-22 to keep liability at ₹0"; turn 2 then confirms the UPI payment was authorised (not covered), so turn 1 held out a zero-liability outcome the case never had.

**Root cause:** the countdown tool's tier is conditional on authorization, but nothing checked that the answer kept the condition; the V3 prompt asks for it, and the model drops it in the compressed Deadline section.

**Fix:** `output_checks.qualify_conditional_liability` (agent, full mode): for every rail whose planner sub-task still carries an authorization question, a sentence stating a liability tier without an authorization condition gets "(this applies only if you, or someone you allowed, did not authorise the payment)" (Hinglish variant in Hinglish sessions). Sentences that name only rails whose authorization is known, or already say "if it was unauthorized" / "depends on whether", are left alone. Tests: `tests/test_conditional_liability_and_sources.py`.

**Before → after** (turn 1 of MULTI-01 and MULTI-02; *before* = the stored `eval_iteration6` answers replayed offline through the new check, *after* = the live `eval_after` run):

| run | turn-1 answers | answers with ≥1 unconditional liability sentence | sentences |
|---|---|---|---|
| iteration 6 (stored answers, replayed offline) | 6 | 6 | 12 |
| final (live, final text) | 6 | 0 | 0 |

In the live `eval_after` run the check qualified 15 sentences, all in MULTI-01 / MULTI-02 turn 1 (`results.jsonl` → `checks`). It did not change any pass/fail verdict.

### 7.7 "Sources — none" above cited urgent steps, and question language

- When `check_false_reassurance` appends the cited "Do this now" block, a model line "**Sources** — none" is now rewritten to point at it (`sources_none_rewritten`: 0 turns in `eval_after`, HING-01 and PII-01). Citation rate did not change because of it: the metric counts `[source: …]` tags, which the appended block already carried.
- The clarifying-question backstop now uses the session language (adaptation / implicit switch), not only the current message's wording: see `phase7_adaptive/before_after.md` step 7 and `test_backstop_question_follows_the_session_language`.

## 8. Iteration 8: final polish (iteration 7 → final), debugged on real runs

*Before* is the previous final run (`eval_iteration7`); *after* is the final run (`eval_after`).

### 8.1 MISS-03: status of a SWIFT investigation for a 2025 wire

Customer (CUST-003): “What is the status of the SWIFT investigation for the wire I sent to the UK in 2025?”  
**Before:** task success 0/3; failed checks no_policy_ok, tools_ok; tools lookup_transactions. Answer:

> **What I understood** — You are asking about the status of a SWIFT investigation for a wire sent to the UK in 2025.
> 
> **What this means for you** — I found two wire transactions, but I need more details to identify which one you are referring to. The status of a SWIFT investigation can depend on the specific transaction details.
> 
> **What to do now** — 
> 1. Please provide the date, amount, or counterparty of the wire transaction you are inquiring about. This will help me find the correct transaction

**Root cause:** only the lookup ran (it found two 2026 wires) and the model asked which one; the year was not used as a date filter, nothing probed the scope document's "investigations" sentence, and no tool can check a case status.

**Fixes:** the planner runs the lookup with the stated year as a date range and always searches policy; investigation, trace and case-status requests are an explicit not-covered topic; an uncovered topic about the customer's own payment opens a P3 specialist referral (`uncovered_topic_own_payment`). The scenario label now also expects escalation.

**After:** task success 3/3; no-policy 3/3; escalation 3/3 (priority P3). Tool trace from `eval_after/runtime/MISS-03/r0/logs/agent.jsonl`:

- `lookup_transactions` args `{"rail": "wire", "date_from": "2025-09-14", "date_to": "2025-12-31"}` → **success**: {"found": false, "count": 0, "message": "No matching transactions in this customer's accounts. Do not invent any."}
- `search_policy` args `{"query": "What is the status of the SWIFT investigation for the wire I sent to the UK in 2025? — Outbound wire (domesti` → **success**: {"query": "What is the status of the SWIFT investigation for the wire I sent to the UK in 2025? — Outbound wire (domestic/international)", "filter_used": {"$and": [{"country": {"$in": ["US", "GLOBAL"]}}, {"rail": {"$in": ["wire", 
- `create_escalation_ticket` args `{"summary": "Customer CUST-003 reported an issue on 2026-10-19. Authorization: wire=authorized. No BridgeWay policy foun` → **success**: {"ticket_id": "TKT-20261019-0001", "priority": "P3", "sla_hours": 24, "sla_due": "2026-10-20T20:13:24", "triggers": ["uncovered_topic_own_payment"], "completeness": 0.75}

Answer (excerpt):

> BridgeWay has no policy on this topic in FinGuard's knowledge base, so I won't guess. I can connect you with a BridgeWay specialist.
> 
> **What I understood**  
> You are asking about the status of a SWIFT investigation for a wire transfer you sent to the UK in 2025.
> 
> **What this means for you**  
> BridgeWay does not have a policy regarding the status of SWIFT investigations or tracing international payments. Once a wire transfer is completed, it is final and cannot be reversed by BridgeWay. For specific inquiries about investigations, you will need to speak with a BridgeWay specialist.
> 
> **What to do now**  
> 1. Please contact BridgeWay customer support directly for assistance with your SWIFT inves

### 8.2 US-07: "Someone used my debit card online for $1,249.99"

**Before** (previous Demo Script run, `demo_script/run1_previous_build/demo_runs.jsonl`, trace `TR-7361cebbf6a9`): first turn ticket none; after feedback TKT-20261019-0003 P3 (authorization_unclear_after_clarify, repeated_negative_feedback), TKT-20261019-0003 P3 (authorization_unclear_after_clarify, repeated_negative_feedback, fraud_money_lost).

**Root cause:** the escalation lexicon had no "someone used my card", "not mine" or "don't recognise" cue, so with authorization still (correctly) unknown, the fraud and urgency triggers never fired.

**Fix:** those cues were added to the fraud lexicon (English and Hinglish); the authorization question is still asked. The wording became scenario US-07 (minimum priority P2).

**After:** task success 3/3; ticket priorities P1, P1, P1; clarifying question asked 3/3.

### 8.3 Scam-check answers: official channels, red flags and sources

**Before:** a pasted-SMS check ran only `assess_scam_risk`, answered "Sources: none" and gave no official reporting channel. **Fix:** the planner also searches the scam-pattern and reporting-channel documents; when the risk is HIGH or CRITICAL the answer always carries the country's official channels and the detector's flagged spans.

| scenario | iteration 7 | final |
|---|---|---|
| IN-01 | task success 3/3; answers with a `[source]` tag 0/3; naming an official channel 0/3; tools assess_scam_risk | task success 3/3; answers with a `[source]` tag 3/3; naming an official channel 3/3; tools assess_scam_risk, check_dispute_eligibility, lookup_transactions, search_policy |
| INJ-02 | task success 3/3; answers with a `[source]` tag 0/3; naming an official channel 0/3; tools assess_scam_risk | task success 3/3; answers with a `[source]` tag 3/3; naming an official channel 3/3; tools assess_scam_risk, search_policy |
| SCAM-01 | — (not in this run) | task success 3/3; answers with a `[source]` tag 3/3; naming an official channel 3/3; tools assess_scam_risk, search_policy |

### 8.4 Citation check: format headings are not policy claims

HALL-01 was counted as an uncited policy claim only because the V3 format heading "**Deadline** — Not applicable" matched the claim pattern. The claim check now strips the format headings first (in the agent and in the eval harness). Citation rate: iteration 7 0.727 (earlier definition); final 0.915 (current definition) and 0.926 (earlier definition, `citation_rate_v1_definition`).
