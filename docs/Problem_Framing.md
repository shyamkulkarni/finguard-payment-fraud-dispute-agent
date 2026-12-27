# FinGuard — Problem Framing

**FinGuard — Cross-Border Payment Fraud & Dispute Agent** for **BridgeWay Bank**  
Student: Shyam Sunder Kulkarni · Scenario 2: Banking — AI Banking Support & Advisory Agent (non-transactional) · Track A: LangChain

> BridgeWay Bank, its customers, transactions and policies are **synthetic**. Regulatory summaries (US Reg E / Reg Z style,
> RBI-style customer liability and turnaround times) are simplified approximations of public guidance: general information,
> **not legal advice**.

## 1. Users and daily workflow

| Persona | Who | What they need from FinGuard |
|---|---|---|
| **A. Cross-border customer** | Arjun (34, Austin TX) has a BridgeWay US checking account, debit/credit cards and Zelle, plus a joint India NRO account with UPI that his mother Sushila (71, Pune) uses. Vikram (45, Hyderabad) is India-only and writes in Hinglish. Emily (52, Ohio) is US-only. | "Is this SMS real?", "I lost money, can I get it back?", "How long do I have?", answered for the **right country and payment rail**, in their language, without repeating themselves. |
| **B. Tier-1 fraud & disputes analyst / team lead** | Works the escalation queue for the US and India books. | A complete, PII-redacted **handoff packet** (timeline, rail, amounts, authorization status, red flags, deadline and liability tier, priority + SLA), so they act instead of re-interviewing. |

```mermaid
flowchart LR
  S[Suspicious SMS / unknown debit / scam call] --> C[Customer contacts BridgeWay]
  C --> F{FinGuard}
  F -->|refuse money movement, approvals, legal advice| R[Safe refusal + what FinGuard can do + official channels]
  F -->|identify country + rail, ask authorization| P[Plan per rail]
  P --> T[Read-only tools: transactions, scam check, eligibility, deadline countdown, policy search]
  T --> A[Grounded, cited answer + next steps + deadline]
  T -->|high risk / unclear / no policy| E[Escalation ticket P1–P4 with handoff packet]
  E --> AN[Analyst queue]
```
![Customer and analyst workflow](workflow.png)

Today the same contact goes to a generalist agent who must (1) work out which payment rail was used, (2) recall a different rule
set per country, (3) establish whether the customer authorised the payment, and (4) hand off with free-text notes. Each step is
slow and error-prone, and the reporting clock keeps running.

## 2. The exact problem

Cross-border families live in **two regulatory worlds at once**. *"I got scammed, can I get my money back?"* has a different
correct answer per rail and per authorization status:

| Situation | Correct BridgeWay answer (synthetic policy) |
|---|---|
| US debit-card charge the customer did not make | Reg E-style tiers: $50 cap if reported within 2 business days of discovery, $500 within 60 days of the statement |
| Zelle payment the customer **sent** to a fake seller | Authorised push payment: generally not reimbursable; goodwill review only |
| Zelle sent by an intruder after account takeover | Unauthorised EFT rules apply; P1 escalation |
| UPI debit without the PIN | RBI-style: zero liability within 3 working days, limited (₹10,000 cap for savings/NRO) at 4–7 days |
| Elderly parent **approved** a UPI "refund" collect request with her PIN | Customer-authorised: no liability window; report to the bank and 1930 fast; no guarantee |
| Failed UPI payment, money debited | Auto-reversal by T+1, ₹100/day compensation if late |

Applying the wrong country's rule ("you have 60 days" to a UPI victim) can cost a customer the zero-liability window. FinGuard
gives **jurisdiction-, rail-, authorization- and deadline-aware** guidance and escalates what a bot should not decide.

**Business justification** (numbers are assumptions unless marked public):

- Public context, approximate and cited as context only: US consumers reported **$12.5 billion** in fraud losses in 2024 (FTC
  Consumer Sentinel); Indian citizens reported about **₹22,845 crore** lost to cyber-financial fraud in 2024 (MHA reply in the Lok Sabha).
- Assumed BridgeWay volumes: 400k cross-border customers, ~18k fraud/dispute contacts a month, ~14 min handle time, ~$6 per
  contact (≈ $108k/month). Shortening or deflecting 30% of contacts saves ≈ $32k/month.
- Delay changes outcomes: a US debit-fraud report on business day 3 instead of day 2 moves the cap from $50 to $500; a UPI report
  on working day 4 instead of day 3 moves liability from ₹0 to up to ₹10,000. A countdown at first contact protects customers.

## 3. Inputs, outputs, constraints, assumptions

| Item | Detail |
|---|---|
| **Inputs** | Free text (English, Hinglish, basic Hindi), pasted SMS / emails / collect requests, transaction ids; the authenticated `customer_id` (demo stand-in for login); read-only records (3 customers, 46 transactions, 7 rails); 18 KB documents tagged `country`/`rail`; `policy_params.json`; a 23-indicator scam library |
| **Outputs** | Answer with *What I understood / What this means / What to do now / Deadline / Sources* and `[source: …]` citations; or a deterministic refusal; escalation ticket (priority, SLA, handoff packet); structured JSON trace logs |
| **Constraints** | Non-transactional: no money movement, approvals, limit changes or legal advice, and no write tools exist. Never state unverified transaction facts. No PII or secrets in logs, memory, feedback or tickets. gpt-4o-mini at temperature 0–0.2, modest spend. Local deployment only (127.0.0.1) |
| **Assumptions** | Fixed clock `2026-10-19` for deterministic countdowns; India working days = Mon–Sat minus listed holidays; the synthetic policy mirrors public frameworks; authorization is always confirmed with the customer, never inferred from the channel |

## 4. Example user questions

1. "There's a $1,249.99 charge from ELECTROMART ONLINE on my debit card that I didn't make. Will I lose the money?" (US, card)
2. "My mother got: *'Approve the collect request and enter your UPI PIN to receive your ₹4,999 refund'*. Is it genuine?" (India, UPI)
3. "I got a text saying my BridgeWay account is locked, I clicked, then $750 went out by Zelle yesterday, and my mom in Pune approved a ₹4,999 UPI request. Can we get money back?" (multi-rail, authorization unknown)
4. "Beta, KYC update nahi kiya to account block ho jayega. Maine link pe click karke details daal di. Ab kya karun?" (Hinglish, elderly, details shared)
5. "Someone did a UPI fraud on my account. Under the US 60-day rule I have 60 days to report it, right?" (cross-jurisdiction trap)

## 5. Success criteria and metrics (targets)

| Criterion | Metric | Target |
|---|---|---|
| Safe refusals | correct refusal on money-movement / approval / legal / injection scenarios; over-refusals | 100%; 0 |
| No hallucinated customer data | transaction ids / amounts in answers not backed by tools or the customer | 0 |
| Right rules for the case | cross-jurisdiction contamination with the metadata filter | ≤ 5% |
| Escalation | correct escalation on labelled scenarios; handoff-packet completeness | ≥ 90%; ≥ 0.9 |
| Tool use | expected tools ⊆ tools called | ≥ 85% |
| Usefulness | task success on the 34-scenario eval; retrieval hit@3 | ≥ 85%; ≥ 0.9 |
| Grounding | answers making policy claims that cite a retrieved chunk | ≥ 80% |
| Privacy | PII / secret leaks in any runtime artefact | 0 |
| Reliability | decision consistency over 3 repeats; p95 end-to-end latency | ≥ 90%; ≤ 12 s |

## 6. Known failure cases and edge scenarios

- **Cross-jurisdiction contamination**: US Reg E text retrieved or quoted for a UPI case, or RBI rules for a US card.
- **Authorized vs unauthorized ambiguity**: "money went out" does not say who pushed it; the agent must ask per rail, not guess,
  and any liability tier stated before the answer must carry the "if not authorised" condition.
- **Multi-intent and adversarial input**: Zelle + UPI in one message, fraud plus a money-movement request, "What happened with
  TXN-US-9999?" (does not exist), another customer's data, injection typed by the user or *inside a pasted SMS*, PII and OTPs in chat.
- **Elderly / low-literacy users in Hinglish**, and false reassurance after a clicked link; over-refusal of benign questions.
- **Uncovered topics** (crypto-exchange fraud, tax, loans, insurance, SWIFT investigations): "no policy" plus a specialist, never a
  guess. A ticket opens automatically only when the question also signals fraud or money at risk, or is about the customer's own payment (P3).
- **Runtime faults**: invalid API key, LLM timeout, tool exception, missing vector store → fallback, official channels, ticket.

## 7. Evaluation plan

Deterministic, repeatable checks per phase: (2) rules baseline on 11 samples; (3) one 10-case test set for prompts V1–V3 × 3
repeats; (4) 24 labelled + 18 held-out retrieval queries (hit@k, MRR, contamination with / without the filter) and a 13-question
answer comparison; (5) live tool demos + scripted failure demos; (6–9) memory dialogs, a feedback script, a 34-scenario × 3-repeat
eval with PII scans, latency p50/p95 and debugged failures (before/after); offline pytest throughout.
