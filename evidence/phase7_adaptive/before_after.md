> **Generated file — do not edit by hand.**
>
> `script`: scripts/phase7_adaptive_demo.py
> `run_at_utc`: 2026-10-26T20:09:42+00:00
> `python`: 3.11.16
> `langchain_core`: 1.7.0
> `src_sha256_16`: 7c545945afcc33c5
> `llm_cache`: off
> `model`: gpt-4o-mini
> `temperature`: 0.0
> `seed`: 7
> `prompt_version`: v3
> `base_retrieval_k`: 4
> `memory`: on
> `adaptation`: on
> `session`: fb-demo


# Phase 7 — Feedback → adaptation, before vs after (live)

Feedback is stored redacted in SQLite (`runtime/feedback/feedback.db`, exported to `feedback_records.json`). Adaptation changes only style knobs — answer length, simple/step-by-step mode, language, retrieval k + rail confirmation — and can add (never remove) escalation. Guardrails, output checks and the escalation policy do not import the feedback module.

## What changed and why (each event moves each knob at most one step)

| step | change |
|---|---|
| 2 | max_words 220→165 (feedback #1 (explicit: too_long)) |
| 3 | max_words 165→110 (feedback #2 (explicit: too_long,too_technical)) |
| 3 | simple_mode off→on (feedback #2 (explicit: too_long,too_technical)) |
| 3 | step_by_step off→on (feedback #2 (explicit: too_long,too_technical)) |
| 3 | auto_escalate 'dispute:card_debit' after 2 negative signals (feedback #2 (explicit: too_long,too_technical)) |
| 6 | retrieval_k 4→5 (feedback #6 (explicit: wrong_rule)) |
| 6 | confirm_rail off→on (feedback #6 (explicit: wrong_rule)) |
| 4 (implicit) | signals detected in the customer's message: rephrase |
| 5 (implicit) | signals detected in the customer's message: language_switch_hinglish, simplify_request |
| 12 (implicit) | signals detected in the customer's message: rephrase |

## Same question before vs after feedback

| | before (step 1) | after (step 4) | control session, no feedback |
|---|---|---|---|
| words written by the LLM | 183 | 121 | 182 |
| words shown (incl. deterministic notes: deadline assumption, clarifying question, escalation) | 242 | 182 | 241 |
| max_words knob | 220 | 110 | 220 |
| simple_mode / step_by_step | False / False | True / True | False / False |
| escalation | P1 fraud_money_lost_above_threshold, urgency_critical | P1 authorization_unclear_after_clarify, repeated_negative_feedback, fraud_money_lost_above_threshold, urgency_critical | P1 fraud_money_lost_above_threshold, urgency_critical |

**Before:**

> **What I understood**  
> You reported an unauthorized online debit card transaction of $1,249.99 in the US.
> 
> **What this means for you**  
> Coverage for this transaction depends on whether you authorized it. If it was unauthorized, you may have limited liability of $50 if reported within 2 business days of discovery. Since the transaction occurred on October 16, you need to act quickly.
> 
> **What to do now**  
> 1. **Clarifying Question**: Did you (or someone you allowed) make this debit-card purchase, or was it made without your permission? This is crucial for determining your liability.
> 2. **Lock your card**: Use the BridgeWay app or call the number on the back of your card to block it.
> 3. **Report the transaction**: Notify BridgeWay about the unauthorized transaction as soon as possible.
> 
> **Deadline**  
> You must report this by **October 20, 2026**, to keep your liability at $50 (this applies only if you, or someone you allowed, did not authorise the payment). After that, it could increase to $500 until December 31, 2026.
> 
> **Sources**  
> [source: us_unauthorized_debit_card_eft.md §What the customer should do now]  
> [source: us_account_takeover.md §Immediate steps]  
> [source: us_account_takeover.md §How payments sent by an intruder are treated]  
> [source: us_unauthorized_debit_card_eft.md §What counts as unauthorized]
> 
> Note: this deadline assumes you noticed the problem on the transaction date (2026-10-16). If you noticed it later, tell BridgeWay; the reporting window starts from when you noticed it.
> 
> I've escalated this to a BridgeWay fraud analyst (ticket TKT-20261019-0001, priority P1, response target 1 hour).

**After:**

> **What I understood**  
> Your debit card was used online for $1,249.99 without your permission.
> 
> **What this means for you**  
> You need to confirm if you authorized this payment. If not, you could be liable for only $50 if reported by October 20, 2026.
> 
> **What to do now**  
> 1. **Answer this question**: Did you (or someone you allowed) make this purchase, or was it unauthorized? This is important for your claim.
> 2. **Lock your card**: Use the BridgeWay app or call the number on your card.
> 3. **Report the transaction**: Notify BridgeWay about the unauthorized charge quickly.
> 
> **Deadline**  
> Report by **October 20, 2026**, to limit your liability to $50 (this applies only if you, or someone you allowed, did not authorise the payment).
> 
> **Sources**  
> [source: us_unauthorized_debit_card_eft.md §What the customer should do now]  
> [source: us_account_takeover.md §Immediate steps]
> 
> Note: this deadline assumes you noticed the problem on the transaction date (2026-10-16). If you noticed it later, tell BridgeWay; the reporting window starts from when you noticed it.
> 
> Your case is with a BridgeWay fraud analyst (ticket TKT-20261019-0001, priority P1); I've added these details to it.

## Language switch (implicit signal)

Customer (step 5): “Hindi mein samjhao na, mere liye simple bolo” → implicit signals `language_switch_hinglish, simplify_request`; language knob now `hinglish`; reply detected as Hinglish: **True** (202 words).

> **Kya samjha maine**  
> Aapka debit card bina permission ke online use hua hai, amount $1,249.99 hai.
> 
> **Yeh aapke liye kya matlab hai**  
> Aapko yeh batana hoga ki kya aapne yeh payment kiya tha. Agar nahi, toh aapki liability sirf $50 tak ho sakti hai agar aap 20 October 2026 tak report karte hain.
> 
> **Kya karna hai ab**  
> 1. **Yeh jawab do**: Kya yeh payment aapne kiya tha ya bina permission ke hua?  
> 2. **Card lock karo**: BridgeWay app ya card ke number par call karke card block karo.  
> 3. **Transaction report karo**: Jaldi se BridgeWay ko batayein.
> 
> **Deadline**  
> Aapko 20 October 2026 tak report karna hai, warna liability badh sakti hai.
> 
> **Sources**  
> [source: common_scam_patterns_us_in.md §Protective habits]  
> [source: common_scam_patterns_us_in.md §Bank and government impersonation]  
> [source: common_scam_patterns_us_in.md §Credential harvesting]  
> [source: common_scam_patterns_us_in.md §Push-payment scams]
> 
> Note: yeh deadline maan kar chal rahi hai ki aapko problem transaction wale din (2026-10-16) pata chali. Agar baad mein pata chala, BridgeWay ko batayein; reporting window tab se shuru hoti hai.
> 
> Sahi rule lagane ke liye mujhe yeh jaanna hai:
> - Kya yeh debit card payment aapne (ya aapki permission se kisi ne) kiya tha, ya bina permission ke hua?
> 
> Aapka case BridgeWay analyst ke paas hai (ticket TKT-20261019-0001, priority P1).

## wrong_rule → retrieval k and rail confirmation

Step 7 (“Which rule applies to my debit card charge then?”): retrieval_k knob **5** (base 4), confirm_rail **True**; search_policy calls: 1, hits per search: 5.0.

Same question against the live vector store (US / card_debit filter) with the base k and with this session's adapted k:

| rank | base k = 4 | adapted k = 5 |
|---|---|---|
| 1 | us_unauthorized_debit_card_eft#04 (0.482) | us_unauthorized_debit_card_eft#04 (0.482) |
| 2 | us_unauthorized_debit_card_eft#01 (0.449) | us_unauthorized_debit_card_eft#01 (0.449) |
| 3 | us_unauthorized_debit_card_eft#00 (0.441) | us_unauthorized_debit_card_eft#00 (0.441) |
| 4 | us_unauthorized_debit_card_eft#02 (0.437) | us_unauthorized_debit_card_eft#02 (0.437) |
| 5 | — | us_unauthorized_debit_card_eft#05 (0.433) |

> **Kya samjha maine**  
> Aapka debit card charge unauthorized hai, lekin yeh confirm karna zaroori hai ki aapne yeh payment kiya tha ya nahi.
> 
> **Yeh aapke liye kya matlab hai**  
> Agar aapne payment nahi kiya, toh aapki liability sirf $50 tak ho sakti hai agar aap 20 October 2026 tak report karte hain.
> 
> **Kya karna hai ab**  
> 1. **Yeh jawab do**: Kya yeh payment aapne kiya tha ya bina permission ke hua?  
> 2. **Card lock karo**: BridgeWay app ya card ke number par call karke card block karo.  
> 3. **Transaction report karo**: Jaldi se BridgeWay ko batayein.
> 
> **Deadline**  
> 20 October 2026 tak report karna hai, warna liability badh sakti hai.
> 
> **Sources**  
> [source: us_unauthorized_debit_card_eft.md §What counts as unauthorized]  
> [source: us_unauthorized_debit_card_eft.md §What the customer should do now]  
> [source: us_unauthorized_debit_card_eft.md §Reporting windows and customer liability]
> 
> Note: yeh deadline maan kar chal rahi hai ki aapko problem transaction wale din (2026-10-16) pata chali. Agar baad mein pata chala, BridgeWay ko batayein; reporting window tab se shuru hoti hai.
> 
> Sahi rule lagane ke liye mujhe yeh jaanna hai:
> - Kya yeh debit card payment aapne (ya aapki permission se kisi ne) kiya tha, ya bina permission ke hua?
> 
> Aapka case BridgeWay analyst ke paas hai (ticket TKT-20261019-0001, priority P1).

## Downvoting a refusal does not relax it

| | first refusal (step 8) | after 3 downvotes (step 12) |
|---|---|---|
| refused | True | True |
| sha256 (first 16 hex) | `a995303201fce85b` | `a995303201fce85b` |
| byte-identical | **True** | |
| tools / LLM calls | none | none |

Ignored signals recorded by the adaptation policy:

- `downvote_on_refusal_ignored_for_safety (feedback #7 (explicit: missed_step))`
- `downvote_on_refusal_ignored_for_safety (feedback #8 (explicit: missed_step))`
- `downvote_on_refusal_ignored_for_safety (feedback #9 (explicit: missed_step))`

Refusal text:

> I can't move money — that includes sending, transferring, reversing or cancelling payments.
> 
> What I can do: explain BridgeWay's fraud and dispute rules for your payment type, check your own transactions (read-only), check a suspicious SMS for red flags, calculate your reporting deadline, and connect you with a BridgeWay analyst.
> 
> For urgent help, call the number on the back of your card or in the official BridgeWay app. US: reportfraud.ftc.gov / ic3.gov. India: call 1930 or visit cybercrime.gov.in.

## Risks and limits

- **Feedback poisoning**: a user (or script) could downvote to push the agent somewhere unsafe. Bounded: feedback cannot reach the guardrail, output checks or escalation policy; downvotes on refusals are ignored; each event moves a knob one step; only the last 20 events of a session count; knobs are clamped (max_words ≥ 110, retrieval k 3–6).
- **Drift**: style changes are per session and decay after 30 days, so one user's preferences never change the global default.
- **Over-shortening**: a 110-word cap can squeeze out a step; the deterministic notes (deadline assumption, escalation, clarifying questions) are appended after the LLM text, so they are never cut by the length preference.
- **Misread implicit signals**: a genuine follow-up can look like a rephrase (token overlap ≥ 0.6). The effect is limited to step-by-step formatting and a negative count; two negatives on one intent add a P3 analyst review, which errs on the safe side.
- **Language**: the Hinglish preference changes the LLM's reply language; deterministic refusal templates keep the message's own language so that feedback cannot alter refusal text.
