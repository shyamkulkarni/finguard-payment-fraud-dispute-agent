> **Generated file — do not edit by hand.**
>
> `script`: scripts/phase4_ingest.py --rebuild
> `run_at_utc`: 2026-10-26T19:57:11+00:00
> `python`: 3.11.16
> `langchain_core`: 1.7.0
> `src_sha256_16`: 7c545945afcc33c5
> `llm_cache`: off
> `embed_model`: text-embedding-3-small
> `chunk_size`: 800
> `chunk_overlap`: 120
> `collection`: finguard_kb


# Phase 4 — Ingest report

| setting | value |
|---|---|
| documents | 18 (data/kb/*.md, YAML front-matter: doc_id, country, rail, topic) |
| splitting | MarkdownHeaderTextSplitter on `#`/`##` (section kept as metadata) → RecursiveCharacterTextSplitter |
| chunk_size / overlap | 800 / 120 characters |
| chunk text | `<title> — <section>` prefix + section text (gives each chunk its context) |
| embedding model | text-embedding-3-small |
| vector store | Chroma (langchain-chroma), collection `finguard_kb`, cosine space, persisted to `vectorstore/` |
| ids | deterministic `<doc_id>#<nn>`; full rebuild deletes the collection first → no duplicates |
| chunks | 87 |
| chunks by country | GLOBAL: 22, IN: 29, US: 36 |
| chunks by rail | ach: 5, card_credit: 6, card_debit: 6, general: 46, imps: 4, upi: 9, wire: 5, zelle_p2p: 6 |
| KB sha256 | `1509d3052e7fa208…` |

## Idempotency

- Call 1: skipped=False, 4.0s (embedded and stored)
- Call 2: skipped=True, 0.012s — manifest fingerprint unchanged, no re-embedding, no duplicates.

Why these settings: KB sections are 60–250 words, so 800 characters keeps most `##` sections whole (one rule per chunk, clean citations) while the 120-character overlap protects the rare split section. Metadata `country`/`rail` on every chunk enables the jurisdiction filter used at query time.
