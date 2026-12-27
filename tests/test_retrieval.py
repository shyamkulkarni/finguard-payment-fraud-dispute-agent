import json

import pytest

from fakes import fake_embeddings
from finguard.errors import VectorStoreUnavailable
from finguard.retrieval import (MANIFEST_NAME, PolicyRetriever, build_filter, chunk_documents, format_context, ingest,
                                load_kb_documents, parse_front_matter)


def test_front_matter_parsing():
    fm, body = parse_front_matter("---\ndoc_id: x\ncountry: IN\nrail: upi\n---\n# T\nbody")
    assert fm == {"doc_id": "x", "country": "IN", "rail": "upi"} and body.startswith("# T")


def test_chunks_carry_metadata_and_deterministic_ids():
    docs = load_kb_documents()
    chunks = chunk_documents(docs, 800, 120)
    assert len(docs) == 18 and len(chunks) > len(docs)
    ids = [c.metadata["chunk_id"] for c in chunks]
    assert len(ids) == len(set(ids))
    assert ids == [c.metadata["chunk_id"] for c in chunk_documents(load_kb_documents(), 800, 120)]
    for c in chunks:
        assert c.metadata["country"] in ("US", "IN", "GLOBAL") and c.metadata["rail"] and c.metadata["section"]
        assert len(c.page_content) <= 800 + 200  # title/section prefix


def test_build_filter():
    assert build_filter() is None
    assert build_filter("IN") == {"country": {"$in": ["IN", "GLOBAL"]}}
    f = build_filter("IN", "upi")
    assert f == {"$and": [{"country": {"$in": ["IN", "GLOBAL"]}}, {"rail": {"$in": ["imps", "upi", "general"]}}]}
    assert build_filter("US", "card_credit")["$and"][1] == {"rail": {"$in": ["card_credit", "general"]}}
    # related rails come from policy_params (Zelle unauthorized → EFT rules filed under card_debit); country is never widened
    assert build_filter("US", "zelle_p2p")["$and"][1]["rail"]["$in"] == ["card_debit", "zelle_p2p", "general"]
    assert build_filter(["US", "IN"], ["zelle_p2p", "upi"])["$and"][0]["country"]["$in"] == ["IN", "US", "GLOBAL"]


def test_missing_store_raises(tmp_settings):
    with pytest.raises(VectorStoreUnavailable):
        PolicyRetriever(tmp_settings, fake_embeddings())
    with pytest.raises(VectorStoreUnavailable):
        PolicyRetriever(tmp_settings.with_(fault="missing_vector_store"), fake_embeddings())


def test_ingest_idempotent_and_filter_respected(tmp_settings):
    emb = fake_embeddings()
    m1 = ingest(tmp_settings, embeddings=emb)
    assert not m1.skipped and m1.n_docs == 18
    m2 = ingest(tmp_settings, embeddings=emb)
    assert m2.skipped and m2.n_chunks == m1.n_chunks
    m3 = ingest(tmp_settings, embeddings=emb, rebuild=True)
    r = PolicyRetriever(tmp_settings, emb)
    assert r.store._collection.count() == m3.n_chunks  # rebuild → no duplicates
    res = r.search("liability for unauthorised payment", country="IN", rail="upi", k=6, threshold=-1)
    assert res.hits and all(h.country in ("IN", "GLOBAL") and h.rail in ("upi", "imps", "general") for h in res.hits)
    assert res.filter_used is not None
    unf = r.search("liability for unauthorised payment", k=6, use_filter=False, threshold=-1)
    assert unf.filter_used is None
    assert "[source:" in format_context(res.hits)
    manifest = json.loads((tmp_settings.chroma_dir / MANIFEST_NAME).read_text())
    assert manifest["chunk_size"] == 800 and manifest["chunk_overlap"] == 120


def test_threshold_sets_no_policy(tmp_settings):
    emb = fake_embeddings()
    ingest(tmp_settings, embeddings=emb)
    r = PolicyRetriever(tmp_settings, emb)
    res = r.search("anything", k=3, threshold=1.01)
    assert res.no_policy and "threshold" in res.no_policy_reason
