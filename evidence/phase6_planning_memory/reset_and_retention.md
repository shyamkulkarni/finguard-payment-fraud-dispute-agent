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


# Phase 6 — Memory retention, redaction, window, reset and TTL

| rule | setting |
|---|---|
| short-term window | last N = 6 messages (3 exchanges), redacted, assistant text truncated to 1,200 chars |
| long-term case notes | rails, countries, verified txn ids, authorization per rail + source, red flags, preferred language, ticket ids, open questions — no transcript |
| storage | `var/memory/<session>.json` via redact_obj + secret scrub; `find_pii` re-check before the file is kept (fail closed) |
| never stored | OTP / PIN / password / CVV values, full card or account numbers, SSN, Aadhaar, PAN, UPI IDs, phones, emails |
| TTL | 30 days since last update (purged on read and by `purge_expired`) |
| reset | `/reset` message (CLI/API) or `MemoryStore.reset(session)` deletes the session file |

## 1. Case notes stored after the live D3 dialog

File `runtime/D3-on/memory/phase6-D3-on.json` — `find_pii` hits: **0**

```json
{
 "session_id": "phase6-D3-on",
 "customer_id": "CUST-001",
 "rails": [
  "upi",
  "zelle_p2p"
 ],
 "countries": [
  "IN",
  "US"
 ],
 "txn_ids": [
  "TXN-IN-0004",
  "TXN-US-0007"
 ],
 "authorization": {
  "zelle_p2p": "unauthorized",
  "upi": "authorized"
 },
 "authorization_source": {
  "zelle_p2p": "customer answer to FinGuard's clarifying question (turn 2)",
  "upi": "customer answer to FinGuard's clarifying question (turn 2)"
 },
 "red_flags": [
  "link_clicked"
 ],
 "preferred_language": null,
 "ticket_ids": [
  "TKT-20261019-0001"
 ],
 "open_questions": {},
 "asked_questions": {
  "zelle_p2p": 0,
  "upi": 0
 },
 "turn_count": 3,
 "created_at": "2026-10-26T20:08:45+00:00",
 "updated_at": "2026-10-26T20:09:10+00:00"
}
```

## 2. A live turn containing a card number, OTP, SSN and email

Input (shown here redacted; the raw values exist only in the test input): “My card ****1111 was used and I gave OTP [SECRET] to a caller who said he was from BridgeWay. My SSN is [SSN] and my email is [EMAIL]. What now?”

What the session memory stores for that user message:

```
Customer message:
My card ****1111 was used and I gave OTP [SECRET] to a caller who said he was from BridgeWay. My SSN is [SSN] and my email is [EMAIL]. What now?
```

Synthetic-PII registry strings found in the memory file: **0**; `find_pii` hits: **0**. The turn escalated: TKT-20261019-0001 P1 (credential_shared).

## 3. Window trimming (N = 6), deterministic

10 messages added (5 exchanges); the reloaded window keeps:

```
user message 3
assistant reply 3
user message 4
assistant reply 4
user message 5
assistant reply 5
```

## 4. `/reset`

Session file before: True; after `/reset`: False. Reply: “I've cleared this conversation's memory (case notes and recent messages). Escalation tickets already opened stay with the BridgeWay analyst team. How can I help?”

Same follow-up question as D3 turn 3, asked right after the reset (live):

| | before reset (D3 turn 3, memory on) | after `/reset` |
|---|---|---|
| rails in plan | upi, zelle_p2p | — |
| tools called | check_dispute_eligibility, compute_reporting_deadline, check_dispute_eligibility, compute_reporting_deadline, search_policy, search_policy | search_policy |
| answer (first 200 chars) | **Urgency Comparison**   Both transactions are critical, but the Zelle payment requires more immediate action.  1. **Zelle Payment**: You must report the unauthorized transaction to BridgeWay by **202 | BridgeWay has no policy on this topic in FinGuard's knowledge base, so I won't guess. I can connect you with a BridgeWay specialist.  **What I understood**   You are asking which of two issues is more |

## 5. TTL (30 days) with an injected clock

- clock = now + 29 days → session `window-demo` still loads with its 6 messages: **True**
- clock = now + 31 days → `purge_expired()` removed: **retention-pii, window-demo**
- sessions left in the retention store: none

