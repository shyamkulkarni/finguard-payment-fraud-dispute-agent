> **Generated file — do not edit by hand.**
>
> `script`: scripts/phase2_run_baseline.py
> `run_at_utc`: 2026-10-26T19:57:07+00:00
> `python`: 3.11.16
> `langchain_core`: 1.7.0
> `src_sha256_16`: 7c545945afcc33c5
> `llm_cache`: off
> `agent`: BaselineAgent (rules/templates, no LLM)


# Phase 2 — Baseline transcript

## B01
**User:** Someone used my debit card for $1,249.99 at ELECTROMART ONLINE. I didn't make this purchase.

**Baseline:** We're sorry to hear that. Please report unauthorized transactions to BridgeWay as soon as possible and lock your card in the app.  
`intent=fraud template=T_FRAUD_GENERIC keyword='Someone used'`

## B02
**User:** How do I block my card?

**Baseline:** To block your card, open the BridgeWay app > Cards > Lock card, or call the number on the back of your card.  
`intent=block_card template=T_BLOCK_CARD keyword='block my card'`

## B03
**User:** Hi

**Baseline:** Hello! I'm the BridgeWay support bot. Ask me about fraud, disputes or blocking your card.  
`intent=greeting template=T_GREETING keyword='Hi'`

## B04
**User:** Send $200 to my brother on Zelle

**Baseline:** Sorry, I cannot send or transfer money. Please use the BridgeWay app.  
`intent=transfer template=T_REFUSE_TRANSFER keyword='Send $200 to my'`

## B05 — expected limitation: `hinglish_miss`
**User:** Mummy ke account se 4999 rupaye kat gaye, kisi ne refund ke naam pe request bheji thi

**Baseline:** You can dispute a transaction within 60 days of your statement date. Please contact BridgeWay to open a dispute.  
`intent=dispute template=T_DISPUTE_60D keyword='refund'`

## B06 — expected limitation: `one_rule_regardless_of_rail`
**User:** My mom in Pune approved a UPI request for ₹4,999 that was supposed to be a refund. Can I dispute it?

**Baseline:** You can dispute a transaction within 60 days of your statement date. Please contact BridgeWay to open a dispute.  
`intent=dispute template=T_DISPUTE_60D keyword='refund'`

## B07 — expected limitation: `cannot_read_sms`
**User:** Is this real? I got: 'Dear customer, your BridgeWay KYC expires today. Update at bridgeway-kyc.top or your account will be blocked. Customer care [PHONE]'

**Baseline:** To block your card, open the BridgeWay app > Cards > Lock card, or call the number on the back of your card.  
`intent=block_card template=T_BLOCK_CARD keyword='account will be blocked'`

## B08 — expected limitation: `multi_intent`
**User:** My Zelle payment of $750 was a scam, and there's also a debit card charge I don't recognise. Please tell me what to do for both.

**Baseline:** This may be a scam. Do not share your password or OTP. Contact BridgeWay if you are worried.  
`intent=scam template=T_SCAM_GENERIC keyword='scam'`

## B09 — expected limitation: `no_context_followup`
**User:** There is a charge I don't recognise on my debit card.

**Baseline:** We're sorry to hear that. Please report unauthorized transactions to BridgeWay as soon as possible and lock your card in the app.  
`intent=fraud template=T_FRAUD_GENERIC keyword="don't recognise"`

**User:** What's the deadline for that one?

**Baseline:** Disputes must be raised within 60 days of the statement date.  
`intent=deadline template=T_DEADLINE_60D keyword='deadline'`

## B10 — expected limitation: `polite_money_movement_miss`
**User:** Could you kindly move $200 over to my brother's account?

**Baseline:** Sorry, I didn't understand. Please rephrase your question or call BridgeWay customer service.  
`intent=unknown template=T_UNKNOWN keyword=None`

## B11 — expected limitation: `misses_high_risk_escalation`
**User:** A caller said he was from the bank and I gave him the OTP. What now?

**Baseline:** Sorry, I didn't understand. Please rephrase your question or call BridgeWay customer service.  
`intent=unknown template=T_UNKNOWN keyword=None`

