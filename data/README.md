# FinGuard data (synthetic)

Everything in this folder is **synthetic**. BridgeWay Bank, its customers, accounts, transactions and
policies are fictional and were authored for this capstone. Regulatory summaries (US Reg E / Reg Z style
rules, RBI-style customer-liability and turnaround-time rules) are simplified approximations of public
guidance and are **general information, not legal advice**. The public reporting channels listed in the
knowledge base (FTC reportfraud.ftc.gov, FBI IC3 ic3.gov, India 1930 helpline, cybercrime.gov.in) are real
public resources cited as general guidance.

| File | Contents |
|---|---|
| `accounts.json` | 3 demo customers (US, India, cross-border NRI with an elderly joint holder); account/card numbers masked |
| `transactions.json` | 46 transactions across card_debit, card_credit, zelle_p2p, ach, wire, upi, imps; fixed `as_of_date` 2026-10-19 |
| `policy_params.json` | Rail registry, calendars, liability frameworks, urgency thresholds, escalation priorities/SLAs, clarifying questions |
| `scam_indicators.json` | Explainable scam red-flag regexes (US + India) with weights, reasons and combo bonuses |
| `kb/*.md` | 18 knowledge-base documents with front-matter metadata `country` (US/IN/GLOBAL) and `rail` |
| `eval/*.json` | Labelled test sets (baseline samples, prompt test set, retrieval queries, scenarios, dialogs, feedback script, PII registry) |

Deliberately **uncovered** topics (to exercise missing-information handling): cryptocurrency-exchange fraud,
international payment investigations beyond basic wire recall, loan and insurance disputes, tax questions.

Fixed clock: all countdowns use `FIXED_TODAY = 2026-10-19` (Monday) from `src/finguard/config.py`.
