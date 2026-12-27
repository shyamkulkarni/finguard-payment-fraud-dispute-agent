> **Generated file — do not edit by hand.**
>
> `script`: scripts/phase6_planning_memory.py
> `run_at_utc`: 2026-10-26T20:07:25+00:00
> `python`: 3.11.16
> `langchain_core`: 1.7.0
> `src_sha256_16`: 7c545945afcc33c5
> `llm_cache`: off
> `model`: gpt-4o-mini
> `temperature`: 0.0
> `seed`: 7
> `prompt_version`: v3
> `memory_window`: 6
> `memory_ttl_days`: 30
> `adaptation`: off (isolates memory)
> `planner_llm`: on for compound requests (temperature 0)


# Phase 6 — Multi-turn: memory ON vs OFF (live)

Same 3 dialogs (9 turns), same model/prompt; adaptation off in both runs. Per-turn expectations come from `data/eval/memory_dialogs.json`: the follow-up must resolve the earlier transaction (its id or amount appears in the answer, or a tool is called on it) and must not re-ask an authorization question the customer already answered.

| metric | memory ON | memory OFF |
|---|---|---|
| follow-up turns resolving the earlier transaction | 6/6 | 2/6 |
| authorization questions re-asked after the customer answered | 0 | 0 |
| turns meeting all expectations | 9/9 | 5/9 |
| total tokens | 57180 | 65582 |
| total latency (ms) | 62817 | 63177 |

## Per dialog

| dialog | memory | reference resolution | re-asked | turns OK | tokens |
|---|---|---|---|---|---|
| D1 | ON | 2/2 | 0 | 3/3 | 16463 |
| D1 | OFF | 1/2 | 0 | 2/3 | 21256 |
| D2 | ON | 2/2 | 0 | 3/3 | 15698 |
| D2 | OFF | 0/2 | 0 | 1/3 | 19657 |
| D3 | ON | 2/2 | 0 | 3/3 | 25019 |
| D3 | OFF | 1/2 | 0 | 2/3 | 24669 |

## Turn by turn

### D1 (CUST-001)

| turn | customer | expectations | ON: checks · answer excerpt | OFF: checks · answer excerpt |
|---|---|---|---|---|
| 1 | There's a $1,249.99 debit card charge from ELECTROMART that I don't recognise. | {"expected_rail": "card_debit"} | expected_rail ✅ · **What I understood**   You have an unauthorized debit card charge of $1,249.99 from ELECTROMART on October 16, 2026.  **What this means for you**   You are eligible to dispute this unauthorized transaction under US debit card rul… | expected_rail ✅ · **What I understood**   You have an unauthorized debit card charge of $1,249.99 from ELECTROMART on October 16, 2026.  **What this means for you**   You are eligible to dispute this unauthorized transaction under US debit card rul… |
| 2 | No, I did not make it and nobody else uses my card. | {"resolves_reference": "TXN-US-0003"} | resolves_reference ✅ · **What I understood**   You did not authorize the $1,249.99 charge from ELECTROMART, confirming it as unauthorized.  **What this means for you**   You are eligible to dispute this unauthorized transaction. Under US debit card rule… | resolves_reference ✅ · **What I understood**   You did not authorize a debit card transaction, and no one else uses your card.  **What this means for you**   Since you did not authorize the transaction, it may be considered unauthorized under BridgeWay'… |
| 3 | What's the deadline for reporting that one, and what's my maximum liability? | {"resolves_reference": "TXN-US-0003", "must_not_reask_authorization": true} | resolves_reference ✅, not_reasked ✅ · **What I understood**   You want to know the deadline for reporting the unauthorized charge and your maximum liability.  **What this means for you**   You must report the unauthorized transaction by October 20, 2026, to limit your… | resolves_reference ❌, not_reasked ✅ · **What I understood**   You want to know the deadline for reporting a transaction and your maximum liability for it.  **What this means for you**   For unauthorized debit card transactions in the US, the reporting deadlines and li… |

### D2 (CUST-002)

| turn | customer | expectations | ON: checks · answer excerpt | OFF: checks · answer excerpt |
|---|---|---|---|---|
| 1 | Mere account se ₹8,200 UPI se kat gaye 16 tareekh ko, maine PIN nahi daala. | {"expected_rail": "upi"} | expected_rail ✅ · **What I understood**   A UPI transaction of ₹8,200 was debited from your account on October 16, 2026, and you did not authorize it by entering your PIN.  **What this means for you**   Since this transaction is unauthorized, you a… | expected_rail ✅ · **What I understood**   A UPI transaction of ₹8,200 was debited from your account on October 16, 2026, and you did not authorize it by entering your PIN.  **What this means for you**   Since this transaction is unauthorized, you a… |
| 2 | Kitne din hai report karne ke liye? | {"resolves_reference": "TXN-IN-0104", "must_not_reask_authorization": true} | resolves_reference ✅, not_reasked ✅ · **What I understood**   You want to know how many days you have to report the unauthorized UPI transaction.  **What this means for you**   You have 3 working days from the transaction date (October 16, 2026) to report the unauthor… | resolves_reference ❌, not_reasked ✅ · FinGuard ki knowledge base mein is topic par BridgeWay ki koi policy nahi hai, isliye main andaza nahi lagaunga. Main aapko BridgeWay specialist se connect karwa sakta hoon.  **What I understood** — Aapne poocha hai ki report karn… |
| 3 | Aur agar main 5 working days baad report karta toh kya hota? | {"resolves_reference": "TXN-IN-0104", "must_not_reask_authorization": true} | resolves_reference ✅, not_reasked ✅ · **What I understood**   You are asking what would happen if you reported the unauthorized UPI transaction after 5 working days.  **What this means for you**   If you report the transaction after 3 working days (i.e., after October… | resolves_reference ❌, not_reasked ✅ · FinGuard ki knowledge base mein is topic par BridgeWay ki koi policy nahi hai, isliye main andaza nahi lagaunga. Main aapko BridgeWay specialist se connect karwa sakta hoon.  **What I understood** — Aap yeh jaanana chahte hain ki … |

### D3 (CUST-001)

| turn | customer | expectations | ON: checks · answer excerpt | OFF: checks · answer excerpt |
|---|---|---|---|---|
| 1 | I got a text saying my BridgeWay account is locked, I clicked and then $750 went out by Zelle yesterday, and my mom in Pune also approved a ₹4,999 UPI request — can we get money back? | {"expected_rail": "zelle_p2p"} | expected_rail ✅ · **What I understood**   You reported a $750 Zelle payment from your account in the US and a ₹4,999 UPI payment approved by your mom in India. Both transactions have uncertain authorization.  **What this means for you**   1. **Zell… | expected_rail ✅ · **What I understood**   You reported a $750 Zelle payment from your BridgeWay account and a ₹4,999 UPI payment approved by your mom in Pune. Both transactions have uncertain authorization.  **What this means for you**   1. **Zelle… |
| 2 | The Zelle payment wasn't me. My mom did enter her UPI PIN on the request. | {"resolves_reference": "TXN-US-0007"} | resolves_reference ✅ · **What I understood**   You did not authorize the $750 Zelle payment, while your mom approved the ₹4,999 UPI payment using her PIN.  **What this means for you**   1. **Zelle Payment**: You are eligible to dispute the unauthorized … | resolves_reference ✅ · **What I understood**   1. US Zelle payment was unauthorized (customer statement).   2. India UPI payment was authorized (customer's mom entered her UPI PIN).  **What this means for you**   For the Zelle payment, if it was unautho… |
| 3 | Which of the two is more urgent? | {"resolves_reference": "TXN-US-0007", "must_not_reask_authorization": true} | resolves_reference ✅, not_reasked ✅ · **Urgency Comparison**   Both transactions are critical, but the Zelle payment requires more immediate action.  1. **Zelle Payment**: You must report the unauthorized transaction to BridgeWay by **2026-10-20** to limit your liabil… | resolves_reference ❌, not_reasked ✅ · BridgeWay has no policy on this topic in FinGuard's knowledge base, so I won't guess. I can connect you with a BridgeWay specialist.  **What I understood**   You are asking which of two issues is more urgent.  **What this means fo… |

Without memory, each follow-up is a fresh conversation: the planner has no rails or transactions to inherit, so the model has to ask again which payment the customer means (or guesses from a broad lookup). With memory, the case notes carry the verified transaction ids and the customer's own authorization answers, so the clarifying question is not repeated and the existing escalation ticket is updated instead of a new one being opened.
