"""Knowledge-base ingest + metadata-filtered semantic retrieval (Chroma, cosine space).

Pipeline: KB markdown (YAML front-matter: country, rail, topic) → Markdown header
split (# / ##) → RecursiveCharacterTextSplitter(chunk_size, overlap) → OpenAI
text-embedding-3-small → persisted Chroma collection with deterministic ids.
Search applies a country/rail metadata filter (case value + GLOBAL/general) so US
rules are never retrieved for an India case and vice versa. A similarity
threshold plus the "Topics FinGuard does not cover" section drive the
missing-information path (no_policy=True).
"""

from __future__ import annotations

import hashlib
import json
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Optional, Sequence, Union

from .config import KB_DIR, Settings
from .errors import VectorStoreUnavailable

MANIFEST_NAME = "ingest_manifest.json"
NOT_COVERED_SECTION = "Topics FinGuard does not cover"
FilterValue = Union[str, Sequence[str], None]


# --------------------------------------------------------------- documents --
def parse_front_matter(text: str) -> tuple[dict, str]:
    import yaml
    if not text.startswith("---"):
        return {}, text
    _, fm, body = text.split("---", 2)
    return (yaml.safe_load(fm) or {}), body.strip()


def load_kb_documents(kb_dir: Path = KB_DIR):
    from langchain_core.documents import Document
    docs = []
    for path in sorted(Path(kb_dir).glob("*.md")):
        meta, body = parse_front_matter(path.read_text(encoding="utf-8"))
        meta = {k: str(v) for k, v in meta.items()}
        meta.setdefault("doc_id", path.stem)
        meta["source"] = path.name
        docs.append(Document(page_content=body, metadata=meta))
    return docs


def chunk_documents(docs, chunk_size: int = 800, overlap: int = 120):
    from langchain_core.documents import Document
    from langchain_text_splitters import MarkdownHeaderTextSplitter, RecursiveCharacterTextSplitter
    header_splitter = MarkdownHeaderTextSplitter(headers_to_split_on=[("#", "h1"), ("##", "h2")], strip_headers=False)
    char_splitter = RecursiveCharacterTextSplitter(chunk_size=chunk_size, chunk_overlap=overlap)
    chunks = []
    for doc in docs:
        i = 0
        for sec in header_splitter.split_text(doc.page_content):
            section = sec.metadata.get("h2") or sec.metadata.get("h1") or "Overview"
            for piece in char_splitter.split_text(sec.page_content):
                meta = {k: doc.metadata[k] for k in ("doc_id", "title", "country", "rail", "topic", "source", "source_type") if k in doc.metadata}
                meta.update(section=section, chunk_id=f"{doc.metadata['doc_id']}#{i:02d}")
                # Title + section prefix gives each chunk context for embedding.
                chunks.append(Document(page_content=f"{doc.metadata.get('title', '')} — {section}\n{piece}", metadata=meta))
                i += 1
    return chunks


def kb_fingerprint(kb_dir: Path, chunk_size: int, overlap: int, embed_model: str) -> str:
    h = hashlib.sha256(f"{chunk_size}|{overlap}|{embed_model}".encode())
    for p in sorted(Path(kb_dir).glob("*.md")):
        h.update(p.name.encode())
        h.update(p.read_bytes())
    return h.hexdigest()


@dataclass
class IngestManifest:
    collection: str
    embed_model: str
    chunk_size: int
    chunk_overlap: int
    kb_sha256: str
    n_docs: int
    n_chunks: int
    chunks_by_country: dict
    chunks_by_rail: dict
    chunk_ids: list
    ingested_at_utc: str
    seconds: float
    skipped: bool = False

    def to_dict(self) -> dict:
        return asdict(self)


def _counts(chunks, key: str) -> dict:
    out: dict[str, int] = {}
    for c in chunks:
        out[c.metadata.get(key, "?")] = out.get(c.metadata.get(key, "?"), 0) + 1
    return dict(sorted(out.items()))


def _open_store(settings: Settings, embeddings, create: bool):
    from langchain_chroma import Chroma
    return Chroma(collection_name=settings.collection, embedding_function=embeddings,
                  persist_directory=str(settings.chroma_dir), create_collection_if_not_exists=create,
                  collection_configuration={"hnsw": {"space": "cosine"}} if create else None)


def ingest(settings: Settings, rebuild: bool = False, embeddings=None, kb_dir: Path = KB_DIR) -> IngestManifest:
    """Embed the KB into Chroma. Skips if the KB fingerprint is unchanged (no duplicate re-adds)."""
    from .llm import get_embeddings
    t0 = time.perf_counter()
    manifest_path = Path(settings.chroma_dir) / MANIFEST_NAME
    fp = kb_fingerprint(kb_dir, settings.chunk_size, settings.chunk_overlap, settings.embed_model)
    if manifest_path.exists() and not rebuild:
        old = json.loads(manifest_path.read_text(encoding="utf-8"))
        if old.get("kb_sha256") == fp:
            old.update(skipped=True, seconds=round(time.perf_counter() - t0, 3))
            return IngestManifest(**{k: old[k] for k in IngestManifest.__dataclass_fields__})
    docs = load_kb_documents(kb_dir)
    chunks = chunk_documents(docs, settings.chunk_size, settings.chunk_overlap)
    emb = embeddings or get_embeddings(settings)
    Path(settings.chroma_dir).mkdir(parents=True, exist_ok=True)
    store = _open_store(settings, emb, create=True)
    store.delete_collection()  # full rebuild → no duplicates
    store = _open_store(settings, emb, create=True)
    ids = [c.metadata["chunk_id"] for c in chunks]
    store.add_documents(chunks, ids=ids)
    manifest = IngestManifest(settings.collection, settings.embed_model, settings.chunk_size, settings.chunk_overlap, fp,
                              len(docs), len(chunks), _counts(chunks, "country"), _counts(chunks, "rail"), ids,
                              datetime.now(timezone.utc).isoformat(timespec="seconds"), round(time.perf_counter() - t0, 3))
    manifest_path.write_text(json.dumps(manifest.to_dict(), indent=2), encoding="utf-8")
    return manifest


# ---------------------------------------------------------------- retrieval --
def _as_list(v: FilterValue) -> list[str]:
    if v is None or v == "" or v == []:
        return []
    return [v] if isinstance(v, str) else [x for x in v if x]


def expand_rails(rails: list[str]) -> list[str]:
    """Add rails that share liability rules (policy_params.rails[*].related_rails) — config-driven, same country only."""
    from .policy_engine import rail_registry
    reg = rail_registry()
    out = list(rails)
    for r in rails:
        out += [x for x in reg.get(r, {}).get("related_rails", []) if reg.get(x, {}).get("country") == reg.get(r, {}).get("country")]
    return list(dict.fromkeys(out))


def build_filter(country: FilterValue = None, rail: FilterValue = None) -> Optional[dict]:
    """country ∈ {case countries + GLOBAL} (never widened); rail ∈ {case rails + related rails + general}."""
    conds = []
    countries = [c for c in _as_list(country) if c != "GLOBAL"]
    rails = expand_rails([r for r in _as_list(rail) if r != "general"])
    if countries:
        conds.append({"country": {"$in": sorted(set(countries)) + ["GLOBAL"]}})
    if rails:
        conds.append({"rail": {"$in": sorted(set(rails)) + ["general"]}})
    if not conds:
        return None
    return conds[0] if len(conds) == 1 else {"$and": conds}


@dataclass
class Hit:
    doc_id: str
    chunk_id: str
    source: str
    country: str
    rail: str
    section: str
    score: float
    text: str

    def to_dict(self, max_chars: Optional[int] = None) -> dict:
        d = asdict(self)
        if max_chars:
            d["text"] = d["text"][:max_chars]
        return d

    @property
    def tag(self) -> str:
        return f"[source: {self.doc_id}.md §{self.section}]"


@dataclass
class RetrievalResult:
    query: str
    hits: list[Hit] = field(default_factory=list)
    filter_used: Optional[dict] = None
    max_score: float = 0.0
    no_policy: bool = False
    no_policy_reason: str = ""
    threshold: float = 0.0

    def to_dict(self, max_chars: int = 400) -> dict:
        return {"query": self.query, "filter_used": self.filter_used, "max_score": round(self.max_score, 4),
                "no_policy": self.no_policy, "no_policy_reason": self.no_policy_reason, "threshold": self.threshold,
                "hits": [h.to_dict(max_chars) for h in self.hits]}


class PolicyRetriever:
    """Read-only access to the persisted KB. Never creates an empty store at query time."""

    def __init__(self, settings: Settings, embeddings=None):
        from .llm import get_embeddings
        self.settings = settings
        if settings.fault == "missing_vector_store":
            raise VectorStoreUnavailable("vector store disabled by fault injection (missing_vector_store)")
        manifest = Path(settings.chroma_dir) / MANIFEST_NAME
        if not manifest.exists():
            raise VectorStoreUnavailable(f"no ingest manifest at {manifest.name}; run ingest first")
        try:
            self.store = _open_store(settings, embeddings or get_embeddings(settings), create=False)
            n = self.store._collection.count()
        except VectorStoreUnavailable:
            raise
        except Exception as exc:  # chromadb raises various NotFound/ValueError types
            raise VectorStoreUnavailable(f"vector store unavailable: {type(exc).__name__}") from exc
        if n == 0:
            raise VectorStoreUnavailable("vector store collection is empty; run ingest")

    def search(self, query: str, country: FilterValue = None, rail: FilterValue = None, k: Optional[int] = None,
               use_filter: Optional[bool] = None, threshold: Optional[float] = None,
               doc_ids: Optional[Sequence[str]] = None) -> RetrievalResult:
        """`doc_ids` restricts the search to specific KB documents (used to pin a rail's own rule document)."""
        k = k or self.settings.retrieval_k
        use_filter = self.settings.use_metadata_filter if use_filter is None else use_filter
        thr = self.settings.relevance_threshold if threshold is None else threshold
        flt = build_filter(country, rail) if use_filter else None
        if doc_ids:
            cond = {"doc_id": {"$in": list(doc_ids)}}
            flt = cond if flt is None else {"$and": (flt["$and"] if "$and" in flt else [flt]) + [cond]}
        try:
            pairs = self.store.similarity_search_with_score(query, k=k, filter=flt) if flt else \
                self.store.similarity_search_with_score(query, k=k)
        except Exception as exc:
            raise VectorStoreUnavailable(f"search failed: {type(exc).__name__}") from exc
        hits = [Hit(d.metadata.get("doc_id", ""), d.metadata.get("chunk_id", ""), d.metadata.get("source", ""),
                    d.metadata.get("country", ""), d.metadata.get("rail", ""), d.metadata.get("section", ""),
                    round(1.0 - float(dist), 4), d.page_content) for d, dist in pairs]
        max_score = max((h.score for h in hits), default=0.0)
        reason = ""
        if not hits:
            reason = "no results"
        elif max_score < thr:
            reason = f"max similarity {max_score:.3f} < threshold {thr:.3f}"
        elif hits[0].section == NOT_COVERED_SECTION:
            reason = "top hit is the 'Topics FinGuard does not cover' section"
        return RetrievalResult(query, hits, flt, max_score, bool(reason), reason, thr)


def format_context(hits: Iterable[Hit], max_chars: int = 900) -> str:
    blocks = [f"{h.tag} (similarity {h.score:.2f}; {h.country}/{h.rail})\n{h.text[:max_chars]}" for h in hits]
    return "\n\n".join(blocks) if blocks else "(no policy excerpts)"
