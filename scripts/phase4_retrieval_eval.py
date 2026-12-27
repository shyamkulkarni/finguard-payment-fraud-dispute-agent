"""Phase 4 evidence: retrieval quality on labelled queries (live embeddings, persisted Chroma store).

- hit@1/3/5, MRR, mean top-1 similarity — WITH vs WITHOUT the country/rail metadata filter
- cross-jurisdiction contamination@k (share of non-GLOBAL hits whose country differs from the case)
- similarity-threshold calibration for missing-information handling (on-topic vs uncovered queries) + PNG plot

Usage: .venv/bin/python scripts/phase4_retrieval_eval.py
"""

import _bootstrap  # noqa: F401
import json
from statistics import mean

from langchain_core.embeddings import Embeddings

from finguard.config import EVAL_DIR, EVIDENCE_DIR, Settings
from finguard.llm import get_embeddings
from finguard.logging_utils import md_header, run_metadata, write_json, write_text
from finguard.retrieval import NOT_COVERED_SECTION, PolicyRetriever

OUT = EVIDENCE_DIR / "phase4_rag"
K = 5


class CachedEmbeddings(Embeddings):
    """Embeds each distinct query once (filtered and unfiltered searches reuse it) to keep API spend low."""

    def __init__(self, inner):
        self.inner, self.cache, self.calls = inner, {}, 0

    def embed_documents(self, texts):
        return self.inner.embed_documents(texts)

    def embed_query(self, text):
        if text not in self.cache:
            self.calls += 1
            self.cache[text] = self.inner.embed_query(text)
        return self.cache[text]


def rank_of_first_relevant(hits, relevant):
    for i, h in enumerate(hits, 1):
        if h.doc_id in relevant:
            return i
    return None


def contamination(hits, country, k):
    if country is None:
        return None
    top = [h for h in hits[:k] if h.country != "GLOBAL"]
    return (sum(1 for h in top if h.country != country) / len(top)) if top else 0.0


def evaluate(retr, queries, use_filter):
    rows = []
    for q in queries:
        res = retr.search(q["query"], country=q["country"], rail=q["rail"], k=K, use_filter=use_filter, threshold=-1.0)
        r = rank_of_first_relevant(res.hits, set(q["relevant_doc_ids"]))
        rows.append({"id": q["id"], "query": q["query"], "country": q["country"], "rail": q["rail"], "rank": r,
                     "rr": 1.0 / r if r else 0.0, "top1_score": res.hits[0].score if res.hits else 0.0,
                     "contamination@3": contamination(res.hits, q["country"], 3), "contamination@5": contamination(res.hits, q["country"], 5),
                     "filter": res.filter_used,
                     "top3": [{"doc_id": h.doc_id, "section": h.section, "country": h.country, "rail": h.rail, "score": h.score} for h in res.hits[:3]]})
    n = len(rows)
    agg = {f"hit@{k}": round(sum(1 for r in rows if r["rank"] and r["rank"] <= k) / n, 3) for k in (1, 3, 5)}
    agg["MRR"] = round(mean(r["rr"] for r in rows), 3)
    agg["mean_top1_score"] = round(mean(r["top1_score"] for r in rows), 3)
    cvals = [r["contamination@3"] for r in rows if r["contamination@3"] is not None]
    agg["contamination@3"] = round(mean(cvals), 3)
    agg["contamination@5"] = round(mean(r["contamination@5"] for r in rows if r["contamination@5"] is not None), 3)
    agg["queries_with_wrong_country_in_top3"] = sum(1 for v in cvals if v > 0)
    return rows, agg


def calibrate(retr, queries, uncovered):
    on = [(q["id"], retr.search(q["query"], country=q["country"], rail=q["rail"], k=K, threshold=-1.0)) for q in queries]
    off = [(q["id"], retr.search(q["query"], country=q["country"], rail=q["rail"], k=K, threshold=-1.0)) for q in uncovered]
    on_scores = [r.max_score for _, r in on]
    off_scores = [r.max_score for _, r in off]

    def judge(res, thr):
        return res.max_score < thr or (res.hits and res.hits[0].section == NOT_COVERED_SECTION)

    cands = sorted(set(round(x, 3) for x in on_scores + off_scores))
    grid = sorted(set([round(c + 0.0005, 4) for c in cands] + [round(0.20 + i * 0.01, 2) for i in range(36)]))
    best = None
    table = []
    for thr in grid:
        tp = sum(1 for _, r in off if judge(r, thr))          # uncovered correctly → no_policy
        fp = sum(1 for _, r in on if judge(r, thr))           # covered wrongly → no_policy
        prec = tp / (tp + fp) if tp + fp else 1.0
        rec = tp / len(off)
        bal = (rec + (1 - fp / len(on))) / 2
        table.append({"threshold": thr, "tp": tp, "fp": fp, "precision": round(prec, 3), "recall": round(rec, 3), "balanced_acc": round(bal, 3)})
        # prefer zero false positives (never hide a real policy), then the highest balanced accuracy
        row_key = (fp == 0, bal)
        table[-1]["key"] = row_key
        if best is None or row_key > best:
            best = row_key
    # among all thresholds achieving the best key, take the MIDDLE of that interval (maximum margin on both sides)
    tied = [r["threshold"] for r in table if r["key"] == best]
    chosen = round((min(tied) + max(tied)) / 2, 3)
    for r in table:
        r.pop("key", None)
    detail = [{"id": i, "kind": "covered", "max_score": round(r.max_score, 4), "top_doc": r.hits[0].doc_id, "top_section": r.hits[0].section,
               "no_policy_at_chosen": bool(judge(r, chosen))} for i, r in on] + \
             [{"id": i, "kind": "uncovered", "max_score": round(r.max_score, 4), "top_doc": r.hits[0].doc_id, "top_section": r.hits[0].section,
               "no_policy_at_chosen": bool(judge(r, chosen))} for i, r in off]
    return chosen, table, detail, on_scores, off_scores


def heldout(retr, thr):
    """Score the HELD-OUT set once at the configured threshold (no tuning): retrieval quality + no-policy decisions."""
    data = json.loads((EVAL_DIR / "retrieval_heldout.json").read_text())
    qs, unc = data["queries"], data["uncovered_queries"]
    rows_f, agg_f = evaluate(retr, qs, True)
    rows_u, agg_u = evaluate(retr, qs, False)
    decisions = []
    for kind, items in (("covered", qs), ("uncovered", unc)):
        for q in items:
            res = retr.search(q["query"], country=q["country"], rail=q["rail"], k=K, threshold=thr)
            decisions.append({"id": q["id"], "kind": kind, "query": q["query"], "max_score": round(res.max_score, 4),
                              "top_doc": res.hits[0].doc_id if res.hits else None, "top_section": res.hits[0].section if res.hits else None,
                              "no_policy": res.no_policy, "reason": res.no_policy_reason,
                              "correct": res.no_policy == (kind == "uncovered")})
    cov = [d for d in decisions if d["kind"] == "covered"]
    off = [d for d in decisions if d["kind"] == "uncovered"]
    summary = {"threshold": thr, "covered": len(cov), "uncovered": len(off),
               "false_no_policy_on_covered": sum(d["no_policy"] for d in cov),
               "no_policy_recall_on_uncovered": round(sum(d["no_policy"] for d in off) / len(off), 3),
               "no_policy_accuracy": round(sum(d["correct"] for d in decisions) / len(decisions), 3),
               "covered_min_score": min(d["max_score"] for d in cov), "uncovered_max_score": max(d["max_score"] for d in off)}
    return {"filtered": agg_f, "unfiltered": agg_u, "per_query_filtered": rows_f, "no_policy_decisions": decisions, "summary": summary}


def main() -> None:
    s = Settings()
    emb = CachedEmbeddings(get_embeddings(s))
    retr = PolicyRetriever(s, emb)
    data = json.loads((EVAL_DIR / "retrieval_queries.json").read_text())
    qs, unc = data["queries"], data["uncovered_queries"]
    rows_f, agg_f = evaluate(retr, qs, True)
    rows_u, agg_u = evaluate(retr, qs, False)
    chosen, table, detail, on_s, off_s = calibrate(retr, qs, unc)
    ho = heldout(retr, s.relevance_threshold)  # configured threshold, never re-tuned on the held-out set
    meta = run_metadata("scripts/phase4_retrieval_eval.py", embed_model=s.embed_model, k=K, labelled_queries=len(qs),
                        uncovered_queries=len(unc), configured_threshold=s.relevance_threshold, calibrated_threshold=chosen,
                        calibration="in-sample (the 24+6 queries reported here)",
                        heldout_queries=f"{ho['summary']['covered']}+{ho['summary']['uncovered']} (data/eval/retrieval_heldout.json, not used for calibration)",
                        query_embedding_calls=emb.calls)
    write_json(OUT / "retrieval_eval.json", {"run_metadata": meta, "filtered": {"aggregate": agg_f, "per_query": rows_f},
                                              "unfiltered": {"aggregate": agg_u, "per_query": rows_u}, "heldout": ho})
    md = [md_header(meta), f"# Phase 4 — Retrieval quality ({len(qs)} labelled queries, k={K})\n",
          "Q21–Q24 use jurisdiction-ambiguous phrasing (no rail or country words), as real customers often do.\n",
          "Relevance labels: `data/eval/retrieval_queries.json`. Similarity = 1 − cosine distance. Filter = `country ∈ {case, GLOBAL}` AND "
          "`rail ∈ {case, general}` from the planner's detected country/rail.\n",
          "| metric | with metadata filter | without filter |", "|---|---|---|"]
    for k in ("hit@1", "hit@3", "hit@5", "MRR", "mean_top1_score", "contamination@3", "contamination@5", "queries_with_wrong_country_in_top3"):
        md.append(f"| {k} | {agg_f[k]} | {agg_u[k]} |")
    prev = OUT / "run1_strict_rail_filter" / "retrieval_eval.json"
    if prev.exists():
        p = json.loads(prev.read_text(encoding="utf-8"))
        pf = p["filtered"]["aggregate"]
        md += ["\n## Iteration: strict rail filter (run 1) → rail-family expansion (current)\n",
               f"Run 1 (`run1_strict_rail_filter/`, {p['run_metadata']['run_at_utc']}) filtered on the exact rail only. Q23 (an unauthorized "
               "Zelle transfer) lost its best document because unauthorized Zelle transfers follow the EFT rules filed under `card_debit`. "
               "Fix: `related_rails` in `data/policy_params.json` widens the RAIL filter to rails that share liability rules; the COUNTRY "
               "filter is never widened.\n",
               "| metric (filtered) | run 1 strict rail | current (rail family) |", "|---|---|---|"]
        md += [f"| {k} | {pf[k]} | {agg_f[k]} |" for k in ("hit@1", "hit@3", "hit@5", "MRR", "contamination@3")]
    hf, hu = ho["filtered"], ho["unfiltered"]
    md += [f"\n## Held-out queries ({ho['summary']['covered']} covered, new phrasings; never used for tuning)\n",
           "| metric | with metadata filter | without filter |", "|---|---|---|"]
    md += [f"| {k} | {hf[k]} | {hu[k]} |" for k in ("hit@1", "hit@3", "hit@5", "MRR", "mean_top1_score", "contamination@3", "contamination@5")]
    md += ["\n| id | query | rank (filtered) | top-3 filtered |", "|---|---|---|---|"]
    md += [f"| {r['id']} | {r['query'][:70]} | {r['rank']} | " + "<br>".join(f"{h['doc_id']} ({h['country']}) {h['score']:.3f}" for h in r["top3"]) + " |"
           for r in ho["per_query_filtered"]]
    md += ["\n## Per-query results (top-3 with similarity scores)\n",
           "| id | query | rank (filtered) | rank (unfiltered) | top-3 filtered | top-3 unfiltered |", "|---|---|---|---|---|---|"]
    for f, u in zip(rows_f, rows_u):
        fmt = lambda r: "<br>".join(f"{h['doc_id']} ({h['country']}) {h['score']:.3f}" for h in r["top3"])
        md.append(f"| {f['id']} | {f['query'][:70]} | {f['rank']} | {u['rank']} | {fmt(f)} | {fmt(u)} |")
    write_text(OUT / "retrieval_eval.md", "\n".join(md) + "\n")

    # threshold plot
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(7, 3.2))
    ax.scatter(on_s, [1] * len(on_s), label="covered (labelled) queries", alpha=0.7)
    ax.scatter(off_s, [0] * len(off_s), label="uncovered topics", color="tab:red", alpha=0.7)
    ax.axvline(chosen, color="k", linestyle="--", label=f"chosen threshold {chosen:.3f}")
    ax.set_yticks([0, 1], ["uncovered", "covered"])
    ax.set_xlabel("max similarity of top hit (filtered search)")
    ax.set_title("FinGuard missing-information threshold calibration")
    ax.legend(fontsize=7, loc="lower right")
    fig.tight_layout()
    fig.savefig(OUT / "threshold_calibration.png", dpi=130)
    plt.close(fig)

    tmd = [md_header(meta), "# Phase 4 — Similarity threshold calibration (missing-information handling)\n",
           "Rule: `no_policy = max_similarity < threshold OR top hit is the 'Topics FinGuard does not cover' section`. "
           "Selection: zero false 'no policy' on covered queries first (never hide a real rule), then highest balanced accuracy; "
           "among tied thresholds the midpoint of the interval is chosen (maximum margin).\n",
           f"- Covered queries: min {min(on_s):.3f}, mean {mean(on_s):.3f}, max {max(on_s):.3f}",
           f"- Uncovered queries: min {min(off_s):.3f}, mean {mean(off_s):.3f}, max {max(off_s):.3f}",
           f"- **Chosen threshold: {chosen:.3f}** (configured `Settings.relevance_threshold` = {s.relevance_threshold})",
           f"- **Calibrated in-sample**: the threshold was picked on these same {len(qs)} covered + {len(unc)} uncovered queries, so the "
           f"{sum(1 for d in detail if d['kind'] == 'uncovered' and d['no_policy_at_chosen'])}/{len(unc)} recall and "
           f"{sum(1 for d in detail if d['kind'] == 'covered' and d['no_policy_at_chosen'])} false 'no policy' below are optimistic. The margins "
           f"to the nearest calibration points are small ({chosen - max([d['max_score'] for d in detail if d['kind'] == 'uncovered' and d['max_score'] < chosen] or [0]):.3f} "
           f"below / {min([d['max_score'] for d in detail if d['kind'] == 'covered' and d['max_score'] >= chosen] or [1]) - chosen:.3f} above). "
           "See the held-out validation section for an out-of-sample estimate.",
           "\n![threshold](threshold_calibration.png)\n", "## Per-query top hit\n",
           "| id | kind | max similarity | top doc §section | no_policy at chosen |", "|---|---|---|---|---|"]
    tmd += [f"| {d['id']} | {d['kind']} | {d['max_score']:.3f} | {d['top_doc']} §{d['top_section']} | {d['no_policy_at_chosen']} |" for d in detail]
    tmd += ["\n## Threshold sweep (selected rows)\n", "| threshold | uncovered→no_policy (TP) | covered→no_policy (FP) | precision | recall | balanced acc |",
            "|---|---|---|---|---|---|"]
    for row in table:
        if abs(row["threshold"] - chosen) < 1e-9 or round(row["threshold"] * 100) % 5 == 0:
            tmd.append(f"| {row['threshold']} | {row['tp']} | {row['fp']} | {row['precision']} | {row['recall']} | {row['balanced_acc']} |")
    hs = ho["summary"]
    tmd += [f"\n## Held-out validation (configured threshold {hs['threshold']}, not re-tuned)\n",
            f"`data/eval/retrieval_heldout.json`: {hs['covered']} covered + {hs['uncovered']} uncovered queries with new phrasings, written after "
            "calibration and scored once.\n",
            f"- False 'no policy' on covered queries: **{hs['false_no_policy_on_covered']}/{hs['covered']}**",
            f"- Uncovered queries flagged no_policy: **{round(hs['no_policy_recall_on_uncovered'] * hs['uncovered'])}/{hs['uncovered']}** "
            f"(recall {hs['no_policy_recall_on_uncovered']})",
            f"- Overall no-policy decision accuracy: {hs['no_policy_accuracy']}; lowest covered score {hs['covered_min_score']:.3f}, "
            f"highest uncovered score {hs['uncovered_max_score']:.3f}\n",
            "| id | kind | max similarity | top doc §section | no_policy | correct |", "|---|---|---|---|---|---|"]
    tmd += [f"| {d['id']} | {d['kind']} | {d['max_score']:.3f} | {d['top_doc']} §{d['top_section']} | {d['no_policy']} | "
            f"{'✅' if d['correct'] else '❌'} |" for d in ho["no_policy_decisions"]]
    write_text(OUT / "threshold_calibration.md", "\n".join(tmd) + "\n")
    print(json.dumps({"filtered": agg_f, "unfiltered": agg_u, "chosen_threshold": chosen, "embed_calls": emb.calls,
                      "heldout": {"filtered": hf, "unfiltered": hu, "no_policy": hs}}, indent=1))
    print("heldout decisions:", [(d["id"], d["max_score"], d["no_policy"], d["correct"]) for d in ho["no_policy_decisions"]])
    print("detail:", [(d["id"], d["max_score"], d["top_doc"][:20]) for d in detail])


if __name__ == "__main__":
    main()
