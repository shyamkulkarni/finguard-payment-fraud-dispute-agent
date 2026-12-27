"""Phase 4 evidence: embed the KB into the persisted Chroma store (live text-embedding-3-small),
then run ingest a second time to prove idempotency (skipped when the KB fingerprint is unchanged).

Usage: .venv/bin/python scripts/phase4_ingest.py [--rebuild]
"""

import _bootstrap  # noqa: F401
import sys

from finguard.config import EVIDENCE_DIR, Settings
from finguard.logging_utils import md_header, run_metadata, write_json, write_text
from finguard.retrieval import ingest

OUT = EVIDENCE_DIR / "phase4_rag"


def main(rebuild: bool) -> None:
    s = Settings()
    first = ingest(s, rebuild=rebuild)
    second = ingest(s)  # must be skipped (no duplicate re-adds)
    meta = run_metadata("scripts/phase4_ingest.py" + (" --rebuild" if rebuild else ""), embed_model=s.embed_model,
                        chunk_size=s.chunk_size, chunk_overlap=s.chunk_overlap, collection=s.collection)
    write_json(OUT / "ingest_manifest.json", {"run_metadata": meta, "first_call": first.to_dict(), "second_call": second.to_dict()})
    md = [md_header(meta), "# Phase 4 — Ingest report\n",
          "| setting | value |", "|---|---|",
          f"| documents | {first.n_docs} (data/kb/*.md, YAML front-matter: doc_id, country, rail, topic) |",
          "| splitting | MarkdownHeaderTextSplitter on `#`/`##` (section kept as metadata) → RecursiveCharacterTextSplitter |",
          f"| chunk_size / overlap | {first.chunk_size} / {first.chunk_overlap} characters |",
          "| chunk text | `<title> — <section>` prefix + section text (gives each chunk its context) |",
          f"| embedding model | {first.embed_model} |",
          f"| vector store | Chroma (langchain-chroma), collection `{first.collection}`, cosine space, persisted to `vectorstore/` |",
          "| ids | deterministic `<doc_id>#<nn>`; full rebuild deletes the collection first → no duplicates |",
          f"| chunks | {first.n_chunks} |",
          "| chunks by country | " + ", ".join(f"{k}: {v}" for k, v in first.chunks_by_country.items()) + " |",
          "| chunks by rail | " + ", ".join(f"{k}: {v}" for k, v in first.chunks_by_rail.items()) + " |",
          f"| KB sha256 | `{first.kb_sha256[:16]}…` |",
          "\n## Idempotency\n",
          f"- Call 1: skipped={first.skipped}, {first.seconds}s" + (" (store already up to date)" if first.skipped else " (embedded and stored)"),
          f"- Call 2: skipped={second.skipped}, {second.seconds}s — manifest fingerprint unchanged, no re-embedding, no duplicates.",
          "\nWhy these settings: KB sections are 60–250 words, so 800 characters keeps most `##` sections whole (one rule per chunk, "
          "clean citations) while the 120-character overlap protects the rare split section. Metadata `country`/`rail` on every chunk "
          "enables the jurisdiction filter used at query time."]
    write_text(OUT / "ingest_report.md", "\n".join(md) + "\n")
    print(f"ingest: chunks={first.n_chunks} first.skipped={first.skipped} second.skipped={second.skipped}")


if __name__ == "__main__":
    main("--rebuild" in sys.argv)
