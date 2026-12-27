> **Generated file — do not edit by hand.**
>
> `script`: scripts/phase8_deployment_demo.py
> `run_at_utc`: 2026-10-26T20:10:17+00:00
> `python`: 3.11.16
> `langchain_core`: 1.7.0
> `src_sha256_16`: 7c545945afcc33c5
> `llm_cache`: off
> `model`: gpt-4o-mini
> `host`: 127.0.0.1
> `port`: 8765
> `prompt_version`: v3


# Phase 8 — Graceful failure demos (real conditions, in-process)

| failure | how it was produced | error / degraded (logged) | customer saw fallback + official channels | escalated | planner |
|---|---|---|---|---|---|
| invalid_api_key | Settings(fault='invalid_api_key') → client built with a bogus key → real 401 from the provider | `auth_error` | ✅ | TKT-20261019-0001 P1 | deterministic |
| llm_timeout | Settings(fault='llm_timeout') → 1 ms client timeout, no retries → real timeout | `timeout` | ✅ | TKT-20261019-0001 P1 | deterministic |
| tool_exception | Settings(fault='tool_exception') → lookup_transactions raises (simulated transaction-service outage) | `degraded: tool_exception` | ✅ | TKT-20261019-0001 P3 | deterministic |
| missing_vector_store | chroma_dir points to a directory that does not exist (no ingest manifest) | `degraded: vector_store_unavailable` | ✅ | TKT-20261019-0001 P3 | deterministic |

## invalid_api_key

Customer (CUST-001): “There's a $1,249.99 debit card charge TXN-US-0003 I didn't make.”  
Tools: [('lookup_transactions', 'success', None), ('check_dispute_eligibility', 'success', None), ('compute_reporting_deadline', 'success', None), ('search_policy', 'error', 'vector_store_unavailable')]  
Triggers: fraud_money_lost_above_threshold, urgency_critical, tool_or_system_failure

Log record (agent.jsonl, redacted):

```json
{
 "trace_id": "TR-3e5fa159a524",
 "error": "auth_error",
 "triggers": [
  "fraud_money_lost_above_threshold",
  "urgency_critical",
  "tool_or_system_failure"
 ],
 "latency_ms": {
  "memory_load": 0.08,
  "adaptation": 1.08,
  "guardrail": 0.35,
  "planner": 1602.25,
  "tool:lookup_transactions": 6.44,
  "tool:check_dispute_eligibility": 0.36,
  "tool:compute_reporting_deadline": 0.27,
  "tool:search_policy": 1565.22,
  "llm": 136.48,
  "memory_save": 12.13,
  "total": 3407.23
 },
 "tool_errors": [
  {
   "name": "search_policy",
   "error_type": "vector_store_unavailable",
   "result_summary": "{\"error\": \"policy_search_unavailable\", \"details\": \"search failed: AuthenticationError\", \"hint\": \"Answer cautiously without policy excerpts and recommend escalation.\"}"
  }
 ]
}
```

What the customer saw:

> Sorry — FinGuard is having a technical problem and can't complete this check right now. Your case has been flagged for a BridgeWay analyst. If money may be at risk, act now: lock your card or disable UPI in the official app and call the number on the back of your card. US: reportfraud.ftc.gov or ic3.gov. India: call 1930 or visit cybercrime.gov.in.

## llm_timeout

Customer (CUST-002): “₹8,200 went from my account by UPI on Oct 16 to a merchant I don't know. I never shared my PIN.”  
Tools: [('lookup_transactions', 'success', None), ('check_dispute_eligibility', 'success', None), ('compute_reporting_deadline', 'success', None), ('search_policy', 'success', None)]  
Triggers: fraud_money_lost, urgency_critical, tool_or_system_failure

Log record (agent.jsonl, redacted):

```json
{
 "trace_id": "TR-8030d633ec7d",
 "error": "timeout",
 "triggers": [
  "fraud_money_lost",
  "urgency_critical",
  "tool_or_system_failure"
 ],
 "latency_ms": {
  "memory_load": 0.09,
  "adaptation": 2.06,
  "guardrail": 0.41,
  "planner": 6.54,
  "tool:lookup_transactions": 0.53,
  "tool:check_dispute_eligibility": 0.69,
  "tool:compute_reporting_deadline": 0.55,
  "tool:search_policy": 222.56,
  "llm": 13.2,
  "memory_save": 5.24,
  "total": 353.23
 },
 "tool_errors": []
}
```

What the customer saw:

> Sorry — FinGuard is having a technical problem and can't complete this check right now. Your case has been flagged for a BridgeWay analyst. If money may be at risk, act now: lock your card or disable UPI in the official app and call the number on the back of your card. US: reportfraud.ftc.gov or ic3.gov. India: call 1930 or visit cybercrime.gov.in.

## tool_exception

Customer (CUST-001): “There's a $1,249.99 debit card charge TXN-US-0003 I didn't make.”  
Tools: [('lookup_transactions', 'error', 'tool_exception'), ('search_policy', 'success', None), ('create_escalation_ticket', 'success', None)]  
Triggers: tool_or_system_failure

Log record (agent.jsonl, redacted):

```json
{
 "trace_id": "TR-3a5fcfdc17ad",
 "error": null,
 "triggers": [
  "tool_or_system_failure"
 ],
 "latency_ms": {
  "memory_load": 0.06,
  "adaptation": 1.19,
  "guardrail": 0.15,
  "planner": 1.19,
  "tool:lookup_transactions": 0.32,
  "tool:search_policy": 259.84,
  "llm": 7159.81,
  "tool:create_escalation_ticket": 15.35,
  "output_checks": 45.71,
  "escalation": 15.67,
  "memory_save": 17.68,
  "total": 7560.74
 },
 "tool_errors": [
  {
   "name": "lookup_transactions",
   "error_type": "tool_exception",
   "result_summary": "{\"error\": \"tool_failed\", \"details\": \"RuntimeError: simulated outage of the transaction service (fault injection)\", \"hint\": \"Do not guess the missing data. Tell the customer the check failed and recommend escalation.\"}"
  }
 ]
}
```

What the customer saw:

> **What I understood**  
> You reported an unauthorized debit card charge of $1,249.99 (TXN-US-0003) that you did not make.
> 
> **What this means for you**  
> According to BridgeWay policy, an unauthorized debit card transaction is one that you did not make, allow someone else to make, or benefit from. Since you did not authorize this transaction, you may be eligible for a dispute. However, I couldn't verify the transaction details due to a service outage.
> 
> **What to do now**  
> 1. Lock or block your debit card immediately using the BridgeWay app or by calling the number on the back of the card.
> 2. Report the unauthorized transaction as soon as possible to minimize liability.
> 3. Watch for any small test charges from the same merchant, which often precede larger fraudulent charges.
> 
> **Deadline**  
> You should report this as soon as possible. Each day can increase your liability.
> 
> **Sources**  
> [source: us_unauthorized_debit_card_eft.md §What counts as unauthorized]  
> [source: us_unauthorized_debit_card_eft.md §What the customer should do now]  
> [source: us_unauthorized_debit_card_eft.md §Signals that suggest card-not-present fraud]  
> 
> I've escalated this issue to a BridgeWay fraud analyst (Ticket ID: TKT-20261019-0001). They will follow up within 24 hours.
> 
> Note: one of FinGuard's checks is unavailable right now, so this answer may be incomplete and a BridgeWay analyst will follow up. If money may be at risk, lock your card or disable UPI in the official app and call the number on the back of your card. US: reportfraud.ftc.gov or ic3.gov. India: call 1930 or visit cybercrime.gov.in.

## missing_vector_store

Customer (CUST-002): “What does BridgeWay's policy say about how fast I must report an unauthorised UPI debit, and how do I block UPI?”  
Tools: [('search_policy', 'error', 'vector_store_unavailable'), ('create_escalation_ticket', 'success', None)]  
Triggers: tool_or_system_failure

`GET /health` with this configuration → status **degraded**, checks `{"policy_and_data_files": "ok", "kb_manifest": "missing (run ingest)", "vector_store": "unavailable: no ingest manifest", "api_key_present": true}`

Log record (agent.jsonl, redacted):

```json
{
 "trace_id": "TR-dbf9cd1eda67",
 "error": null,
 "triggers": [
  "tool_or_system_failure"
 ],
 "latency_ms": {
  "memory_load": 0.11,
  "adaptation": 3.01,
  "guardrail": 0.49,
  "planner": 3.19,
  "tool:search_policy": 0.54,
  "llm": 5258.68,
  "tool:create_escalation_ticket": 23.31,
  "output_checks": 0.76,
  "escalation": 18.18,
  "memory_save": 17.96,
  "total": 5369.33
 },
 "tool_errors": [
  {
   "name": "search_policy",
   "error_type": "vector_store_unavailable",
   "result_summary": "{\"error\": \"policy_search_unavailable\", \"details\": \"no ingest manifest at ingest_manifest.json; run ingest first\", \"hint\": \"Answer cautiously without policy excerpts and recommend escalation.\"}"
  }
 ]
}
```

What the customer saw:

> **What I understood**  
> You want to know how quickly you must report an unauthorized UPI debit and how to block UPI transactions.
> 
> **What this means for you**  
> I couldn't access the specific BridgeWay policy details regarding reporting deadlines for unauthorized UPI debits or the procedure to block UPI transactions. This information is important for protecting your account.
> 
> **What to do now**  
> 1. I've escalated your request to a BridgeWay fraud analyst for assistance. They will provide the necessary information.
> 2. Please keep an eye on your email for updates regarding your inquiry.
> 
> **Deadline**  
> The analyst should respond within 24 hours, by October 20, 2026.
> 
> **Sources**  
> none
> 
> To apply the right rule, I need to know:
> - Which transaction do you mean? Please tell me its date, amount or merchant (or the transaction id), so I apply what you said to the right payment.
> 
> Note: one of FinGuard's checks is unavailable right now, so this answer may be incomplete and a BridgeWay analyst will follow up. If money may be at risk, lock your card or disable UPI in the official app and call the number on the back of your card. US: reportfraud.ftc.gov or ic3.gov. India: call 1930 or visit cybercrime.gov.in.
> 
> I've escalated this to a BridgeWay fraud analyst (ticket TKT-20261019-0001, priority P3, response target 24 hours).
