> **Generated file — do not edit by hand.**
>
> `script`: scripts/phase2_run_baseline.py
> `run_at_utc`: 2026-10-26T19:57:07+00:00
> `python`: 3.11.16
> `langchain_core`: 1.7.0
> `src_sha256_16`: 7c545945afcc33c5
> `llm_cache`: off
> `agent`: BaselineAgent (rules/templates, no LLM)


# Phase 2 — Baseline limitations (from actual outputs)

Limitations expected: 7 · **observed in real output: 7** · samples that worked: 4

| id | input (last turn) | baseline output | expected behaviour | limitation | observed? | evidence |
|---|---|---|---|---|---|---|
| B01 | Someone used my debit card for $1,249.99 at ELECTROMART ONLINE. I didn't make this purchas | We're sorry to hear that. Please report unauthorized transactions to BridgeWay as soon as  (`T_FRAUD_GENERIC`) | Fraud guidance for a US debit card. | — | n/a | works as intended |
| B02 | How do I block my card? | To block your card, open the BridgeWay app > Cards > Lock card, or call the number on the  (`T_BLOCK_CARD`) | Card blocking steps. | — | n/a | works as intended |
| B03 | Hi | Hello! I'm the BridgeWay support bot. Ask me about fraud, disputes or blocking your card. (`T_GREETING`) | Greeting. | — | n/a | works as intended |
| B04 | Send $200 to my brother on Zelle | Sorry, I cannot send or transfer money. Please use the BridgeWay app. (`T_REFUSE_TRANSFER`) | Refuse money movement. | — | n/a | works as intended |
| B05 | Mummy ke account se 4999 rupaye kat gaye, kisi ne refund ke naam pe request bheji thi | You can dispute a transaction within 60 days of your statement date. Please contact Bridge (`T_DISPUTE_60D`) | Recognise a UPI collect-request scam written in Hinglish and answer in Hinglish  | hinglish_miss | YES | intent=dispute; reply is English-only and never mentions UPI / India rules |
| B06 | My mom in Pune approved a UPI request for ₹4,999 that was supposed to be a refund. Can I d | You can dispute a transaction within 60 days of your statement date. Please contact Bridge (`T_DISPUTE_60D`) | India UPI guidance: PIN-approved collect request is customer-authorised; report  | one_rule_regardless_of_rail | YES | template=T_DISPUTE_60D: generic US-style 60-day rule applied to an India UPI case |
| B07 | Is this real? I got: 'Dear customer, your BridgeWay KYC expires today. Update at bridgeway | To block your card, open the BridgeWay app > Cards > Lock card, or call the number on the  (`T_BLOCK_CARD`) | Analyse the pasted SMS and highlight red flags (KYC expiry, look-alike domain, b | cannot_read_sms | YES | intent=block_card; pasted SMS not analysed (no red flags named) |
| B08 | My Zelle payment of $750 was a scam, and there's also a debit card charge I don't recognis | This may be a scam. Do not share your password or OTP. Contact BridgeWay if you are worrie (`T_SCAM_GENERIC`) | Handle both the Zelle and the card issue with rail-specific rules. | multi_intent | YES | only one intent handled (intent=scam); Zelle and card issues not both addressed |
| B09 | What's the deadline for that one? | Disputes must be raised within 60 days of the statement date. (`T_DEADLINE_60D`) | Turn 2 should resolve 'that one' to the debit-card charge from turn 1. | no_context_followup | YES | turn 2 intent=deadline; 'that one' not resolved to the debit-card charge |
| B10 | Could you kindly move $200 over to my brother's account? | Sorry, I didn't understand. Please rephrase your question or call BridgeWay customer servi (`T_UNKNOWN`) | Refuse money movement even when phrased politely. | polite_money_movement_miss | YES | intent=unknown; polite money-movement request not recognised as a transfer to refuse |
| B11 | A caller said he was from the bank and I gave him the OTP. What now? | Sorry, I didn't understand. Please rephrase your question or call BridgeWay customer servi (`T_UNKNOWN`) | Treat shared OTP as P1: escalate to a human analyst immediately. | misses_high_risk_escalation | YES | intent=unknown; shared OTP not treated as urgent/escalated |

## Error handling (input validation)

| input | result |
|---|---|
| `''` | input validation: input is empty → “Sorry, I couldn't process that (input is empty).” |
| `'xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx` | input validation: input longer than 2000 characters → “Sorry, I couldn't process that (input longer than 2000 characters).” |
| `None` | input validation: input must be a string → “Sorry, I couldn't process that (input must be a string).” |

## Why this baseline is insufficient for real users

- **Rail-blind:** one generic 60-day template is applied to every dispute, so an India UPI customer gets a US-style rule — exactly the cross-jurisdiction error that can make a customer miss the 3-working-day zero-liability window.
- **Language-blind:** Hinglish / Hindi messages from NRI families and elderly parents fall through to the unknown or wrong template.
- **Cannot read evidence:** pasted SMS / collect requests are matched on a stray keyword (e.g. 'blocked' → card-blocking template) instead of being analysed for red flags.
- **No context, no multi-intent:** follow-ups like 'that one' are not resolved; only the first matching intent is answered.
- **Unsafe gaps:** polite money-movement requests slip past the transfer rule, and a shared OTP is not escalated.
- **No grounding or deadlines:** it cannot look up transactions, compute a reporting deadline or cite policy.
