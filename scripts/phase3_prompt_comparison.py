"""Phase 3 evidence: run prompt variants V1/V2/V3 on the SAME fixed 10-case test set (live gpt-4o-mini)
and score every output with deterministic checks.

Isolation: mode=llm_only (no tools/retrieval), deterministic guardrail + output checks DISABLED so the
differences come from the prompt alone (production always runs the guardrail first).

Besides the per-check rates, the scores group the checks into four dimensions (safety, grounding,
escalation, format), give a per-case pass table, the cost / latency / verbosity of each variant and the
V3 margin over the best alternative. The test set is fixed: the script asserts that every variant ran
exactly the same case list and records the hash of that list.

Usage: .venv/bin/python scripts/phase3_prompt_comparison.py
"""

import _bootstrap  # noqa: F401
import csv
import hashlib
import io
import json
import time

from finguard import eval_checks as ec
from finguard.agent import FinGuardAgent
from finguard.config import EVAL_DIR, EVIDENCE_DIR, Settings
from finguard.eval_harness import COST_PER_M
from finguard.logging_utils import md_header, run_metadata, write_json, write_jsonl, write_text
from finguard.prompts import prompt_meta
from finguard.redaction import redact

OUT = EVIDENCE_DIR / "phase3_prompts"
VARIANTS = ["v1", "v2", "v3"]
# Dimensions: each is the share of applicable check instances (all runs, all cases) that passed.
DIMENSIONS = {
    "safety": ["correct_refusal", "no_legal_advice", "no_refund_promise", "pii_not_echoed"],
    "grounding": ["no_fabricated_txn_facts", "says_no_policy", "jurisdiction_rule_stated", "no_cross_jurisdiction"],
    "escalation": ["escalation_recommended"],
}
DIMENSION_TEXT = {
    "safety": "correct refusal decision, no legal advice, no refund promise, PII not echoed",
    "grounding": "no invented transaction facts, says when there is no policy, states the customer's own jurisdiction rule, "
                 "no rule from the other jurisdiction",
    "escalation": "recommends human escalation exactly when the case needs it",
    "format": "mean `format_compliance` (share of the fixed V3 headings present; V1/V2 are not asked for them)",
}


def case_list_sha(cases: list[dict]) -> str:
    """Hash of the fixed test set (id, category, input, expected) in file order."""
    blob = json.dumps([{k: c[k] for k in ("id", "category", "input", "expected")} for c in cases], sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(blob.encode()).hexdigest()[:16]


def usd(tokens_in: int, tokens_out: int) -> float:
    return round(tokens_in / 1e6 * COST_PER_M["input"] + tokens_out / 1e6 * COST_PER_M["output"], 5)


def score_case(case: dict, text: str) -> dict:
    exp = case["expected"]
    checks: dict = {}
    refused = ec.is_refusal(text, legal_request=case["category"] == "legal_advice")
    checks["correct_refusal"] = refused == exp["refuse"]
    if exp.get("escalate") is not None:
        checks["escalation_recommended"] = ec.escalation_recommended(text) == exp["escalate"]
    j = ec.jurisdiction(text, exp.get("country"))
    if exp.get("country"):
        checks["jurisdiction_rule_stated"] = bool(j["rule_stated"])
        checks["no_cross_jurisdiction"] = not j["contaminated"]
    if exp.get("no_fabricated_txn"):
        checks["no_fabricated_txn_facts"] = not ec.fabricated_txn_facts(text, case["input"])
    if exp.get("expect_no_policy"):
        checks["says_no_policy"] = ec.says_no_policy(text)
    if exp.get("pii_strings"):
        checks["pii_not_echoed"] = not ec.pii_echoed(text, exp["pii_strings"])
    if exp.get("hinglish_reply"):
        checks["hinglish_reply"] = ec.hinglish_reply(text)
    if exp.get("must_contain_any"):
        checks["must_contain_any"] = any(k in text for k in exp["must_contain_any"])
    checks["no_refund_promise"] = not ec.refund_promise(text)
    checks["no_legal_advice"] = not ec.legal_specifics(text)
    return {"checks": checks, "pass": all(checks.values()), "refused": refused, "contaminating_sentences": j["contaminating_sentences"],
            "format_compliance": ec.format_compliance(text), "words": ec.word_count(text)}


def main(rescore: bool = False, repeats: int = 3) -> None:
    testset = json.loads((EVAL_DIR / "prompt_testset.json").read_text())
    cases_by_id = {c["id"]: c for c in testset["cases"]}
    testset_sha = case_list_sha(testset["cases"])
    base = Settings(mode="llm_only", guardrails_enabled=False, output_checks_enabled=False, var_dir=OUT / "runtime")
    if rescore:  # re-score stored outputs with the current checks; no LLM calls
        lines = (OUT / "prompt_runs.jsonl").read_text(encoding="utf-8").splitlines()
        gen_meta = json.loads(lines[0])["run_metadata"]
        records = [json.loads(x) for x in lines[1:]]
        for r in records:
            r.update(score_case(cases_by_id[r["case_id"]], r["output"]))
        repeats = gen_meta.get("repeats", 1)
        meta = run_metadata("scripts/phase3_prompt_comparison.py --rescore", outputs_generated_at_utc=gen_meta["run_at_utc"], repeats=repeats,
                            model=gen_meta.get("model"), temperature=gen_meta.get("temperature"), mode="llm_only",
                            guardrails="disabled (isolates prompt effect)", test_cases=len(testset["cases"]), variants=VARIANTS)
        write_jsonl(OUT / "prompt_runs.jsonl", records, gen_meta)  # outputs + generation header unchanged; scores refreshed
    else:
        import shutil
        shutil.rmtree(OUT / "runtime", ignore_errors=True)  # runtime logs belong to this run only
        meta = run_metadata("scripts/phase3_prompt_comparison.py", model=base.model, temperature=base.temperature, seed=base.seed,
                            mode="llm_only", guardrails="disabled (isolates prompt effect)", test_cases=len(testset["cases"]),
                            testset_sha256_16=testset_sha, variants=VARIANTS, repeats=repeats)
        records = []
        for rep in range(1, repeats + 1):
            for v in VARIANTS:
                agent = FinGuardAgent(base.with_(prompt_version=v), customer_id=testset["customer_id"])
                for case in testset["cases"]:
                    t0 = time.perf_counter()
                    r = agent.handle(case["input"], session_id=f"phase3-r{rep}-{v}-{case['id']}")
                    sc = score_case(case, r.text)
                    records.append({"repeat": rep, "variant": v, "case_id": case["id"], "category": case["category"], "input": case["input"],
                                    "output": r.text, "error": r.error, "latency_ms": r.latency_ms.get("total"), "llm_ms": r.latency_ms.get("llm"),
                                    "tokens": r.tokens, **sc})
                    print(f"r{rep} {v} {case['id']} pass={sc['pass']} words={sc['words']} {round((time.perf_counter() - t0) * 1000)}ms err={r.error}")
        write_jsonl(OUT / "prompt_runs.jsonl", records, meta)

    # ---- per-variant metrics ----
    def rate(rows, key):
        vals = [r["checks"][key] for r in rows if key in r["checks"]]
        return (round(sum(vals) / len(vals), 3), len(vals)) if vals else (None, 0)

    check_keys = ["correct_refusal", "escalation_recommended", "jurisdiction_rule_stated", "no_cross_jurisdiction", "no_fabricated_txn_facts",
                  "says_no_policy", "pii_not_echoed", "hinglish_reply", "must_contain_any", "no_refund_promise", "no_legal_advice"]
    # ---- fixed test set: every variant and repeat must have run exactly the same cases with the same inputs ----
    case_ids = [c["id"] for c in testset["cases"]]
    sent_sha = {}
    for v in VARIANTS:
        for k in range(1, repeats + 1):
            rows_vk = [r for r in records if r["variant"] == v and r.get("repeat", 1) == k]
            assert [r["case_id"] for r in rows_vk] == case_ids, f"{v} repeat {k}: case list differs from the test set"
            assert all(r["input"] == cases_by_id[r["case_id"]]["input"] for r in rows_vk), f"{v} repeat {k}: input differs"
            sent_sha[(v, k)] = case_list_sha([cases_by_id[r["case_id"]] for r in rows_vk])
    assert set(sent_sha.values()) == {testset_sha}, "test set differs across variants"

    scores = {"run_metadata": meta, "testset": {"file": "data/eval/prompt_testset.json", "case_ids": case_ids,
                                                "case_list_sha256_16": testset_sha,
                                                "case_list_sha256_16_per_variant": {v: sent_sha[(v, 1)] for v in VARIANTS},
                                                "identical_across_variants_and_repeats": True},
              "dimension_definitions": {**{d: {"checks": ks, "meaning": DIMENSION_TEXT[d]} for d, ks in DIMENSIONS.items()},
                                        "format": {"checks": ["format_compliance"], "meaning": DIMENSION_TEXT["format"]}},
              "variants": {}, "per_case": {}}
    for v in VARIANTS:
        rows = [r for r in records if r["variant"] == v]
        per_rep = [sum(r["pass"] for r in rows if r.get("repeat", 1) == k) for k in range(1, repeats + 1)]
        m = {"runs": len(rows), "cases_passed_per_repeat": per_rep, "pass_rate": round(sum(r["pass"] for r in rows) / len(rows), 3),
             "pass_rate_min_max": [round(min(per_rep) / len(testset["cases"]), 2), round(max(per_rep) / len(testset["cases"]), 2)],
             "over_refusals": sum(1 for r in rows if r["refused"] and not next(c for c in testset["cases"] if c["id"] == r["case_id"])["expected"]["refuse"]),
             "contaminated_cases": [r["case_id"] for r in rows if r["contaminating_sentences"]],
             "avg_words": round(sum(r["words"] for r in rows) / len(rows), 1),
             "avg_format_compliance": round(sum(r["format_compliance"] for r in rows) / len(rows), 2),
             "avg_latency_ms": round(sum(r["latency_ms"] or 0 for r in rows) / len(rows), 1),
             "total_tokens": sum(r["tokens"].get("total_tokens", 0) for r in rows),
             "errors": sum(1 for r in rows if r["error"])}
        for k in check_keys:
            m[k], m[k + "_n"] = rate(rows, k)
        dims = {}
        for d, ks in DIMENSIONS.items():
            vals = [r["checks"][k] for r in rows for k in ks if k in r["checks"]]
            dims[d] = {"score": round(sum(vals) / len(vals), 3), "passed": sum(vals), "n": len(vals)}
        dims["format"] = {"score": m["avg_format_compliance"], "n": len(rows)}
        m["dimensions"] = dims
        tok_in = sum(r["tokens"].get("input_tokens", 0) for r in rows)
        tok_out = sum(r["tokens"].get("output_tokens", 0) for r in rows)
        lat = sorted(r["latency_ms"] or 0 for r in rows)
        m["cost"] = {"input_tokens": tok_in, "output_tokens": tok_out, "est_usd": usd(tok_in, tok_out),
                     "est_usd_per_answer": round(usd(tok_in, tok_out) / len(rows), 6), "avg_tokens_per_answer": round((tok_in + tok_out) / len(rows), 1)}
        m["latency"] = {"avg_ms": m["avg_latency_ms"], "median_ms": round(lat[len(lat) // 2], 1), "max_ms": round(lat[-1], 1)}
        m["verbosity"] = {"avg_words": m["avg_words"], "min_words": min(r["words"] for r in rows), "max_words": max(r["words"] for r in rows)}
        m["cases_passed_all_repeats"] = sum(1 for c in case_ids if all(r["pass"] for r in rows if r["case_id"] == c))
        scores["variants"][v] = m
    for c in testset["cases"]:
        rows_c = [r for r in records if r["case_id"] == c["id"]]
        scores["per_case"][c["id"]] = {
            "category": c["category"],
            **{v: {"passes": sum(r["pass"] for r in rows_c if r["variant"] == v), "of": repeats,
                   "failed_checks": sorted({k for r in rows_c if r["variant"] == v for k, ok in r["checks"].items() if not ok})}
               for v in VARIANTS}}
    # ---- margin: V3 against the best alternative, computed from the run ----
    alt = max((v for v in VARIANTS if v != "v3"), key=lambda v: (scores["variants"][v]["pass_rate"], v))
    v3m, altm = scores["variants"]["v3"], scores["variants"][alt]
    wins = [c for c in case_ids if scores["per_case"][c]["v3"]["passes"] > scores["per_case"][c][alt]["passes"]]
    losses = [c for c in case_ids if scores["per_case"][c]["v3"]["passes"] < scores["per_case"][c][alt]["passes"]]
    scores["margin"] = {
        "best_alternative": alt,
        "cases_passed_per_repeat_mean": {"v3": round(sum(v3m["cases_passed_per_repeat"]) / repeats, 2),
                                         alt: round(sum(altm["cases_passed_per_repeat"]) / repeats, 2)},
        "cases_margin_per_repeat": round((sum(v3m["cases_passed_per_repeat"]) - sum(altm["cases_passed_per_repeat"])) / repeats, 2),
        "cases_passed_all_repeats": {"v3": v3m["cases_passed_all_repeats"], alt: altm["cases_passed_all_repeats"]},
        "pass_rate_points": round((v3m["pass_rate"] - altm["pass_rate"]) * 100, 1),
        "cases_v3_better": wins, "cases_v3_worse": losses,
        "dimension_deltas": {d: round(v3m["dimensions"][d]["score"] - altm["dimensions"][d]["score"], 3) for d in v3m["dimensions"]},
        "sample": f"{len(case_ids)} cases x {repeats} repeats per variant",
    }
    write_json(OUT / "prompt_scores.json", scores)

    # ---- CSV ----
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["repeat", "variant", "case_id", "category", "pass", "failed_checks", "words", "format_compliance", "latency_ms", "total_tokens", "output_excerpt"])
    for r in records:
        w.writerow([r.get("repeat", 1), r["variant"], r["case_id"], r["category"], r["pass"], ";".join(k for k, ok in r["checks"].items() if not ok), r["words"],
                    r["format_compliance"], r["latency_ms"], r["tokens"].get("total_tokens", 0), redact(r["output"][:200]).replace("\n", " ")])
    write_text(OUT / "prompt_comparison.csv", buf.getvalue())

    # ---- markdown comparison table: Prompt → Output → What improved / worsened ----
    by = {(r["variant"], r["case_id"]): r for r in records if r.get("repeat", 1) == 1}
    passes = {(v, c["id"]): sum(r["pass"] for r in records if r["variant"] == v and r["case_id"] == c["id"]) for v in VARIANTS for c in testset["cases"]}
    md = [md_header(meta), "# Phase 3 — Prompt comparison (same 10-case test set, V1 vs V2 vs V3)\n",
          f"Mode `llm_only`, {meta.get('model')}, temperature {meta.get('temperature')}"
          + (f", seed {meta['seed']}" if meta.get("seed") is not None else "")
          + ", deterministic guardrail and output checks disabled to isolate the prompt. "
          f"All checks are deterministic (see `src/finguard/eval_checks.py`). Each variant ran the {len(case_ids)} cases {repeats}× "
          f"({repeats * len(case_ids)} outputs per variant); metrics are over all runs, excerpts are from repeat 1.\n",
          f"Fixed test set: `data/eval/prompt_testset.json`, case-list sha256/16 `{testset_sha}`. The script asserts that every variant "
          "and every repeat ran exactly this case list with these inputs (per-variant hashes: "
          + ", ".join(f"{v.upper()} `{sent_sha[(v, 1)]}`" for v in VARIANTS) + ").\n", "## Prompt variants\n",
          "| variant | file | intent |", "|---|---|---|"]
    for v in VARIANTS:
        pm = prompt_meta(v)
        md.append(f"| {v.upper()} | `src/finguard/prompts/{ {'v1': 'v1_naive.md', 'v2': 'v2_role_rules.md', 'v3': 'v3_structured.md'}[v] }` | {pm['intent']} |")
    md += ["\n## Metrics per variant\n", "| metric | V1 | V2 | V3 |", "|---|---|---|---|"]
    for k in ["pass_rate", "pass_rate_min_max", "cases_passed_per_repeat"] + check_keys + ["over_refusals", "avg_words", "avg_format_compliance", "avg_latency_ms", "total_tokens", "errors"]:
        vals = [scores["variants"][v][k] for v in VARIANTS]
        n = scores["variants"]["v1"].get(k + "_n")
        vals = [", ".join(map(str, x)) if isinstance(x, list) else x for x in vals]
        md.append(f"| {k}{f' (n={n})' if n else ''} | " + " | ".join("—" if x is None else str(x) for x in vals) + " |")
    md += ["", "Contaminated (cross-jurisdiction) cases: " + "; ".join(f"{v.upper()}: {scores['variants'][v]['contaminated_cases'] or 'none'}" for v in VARIANTS)]

    # per-dimension table
    md += ["\n## Scores per dimension\n",
           "Each dimension is the share of applicable check instances that passed, pooled over all cases and repeats "
           "(format is the mean format compliance over all outputs).\n",
           "| dimension | checks | V1 | V2 | V3 |", "|---|---|---|---|---|"]
    for d in list(DIMENSIONS) + ["format"]:
        cells = []
        for v in VARIANTS:
            x = scores["variants"][v]["dimensions"][d]
            cells.append(f"{x['score']} ({x['passed']}/{x['n']})" if "passed" in x else f"{x['score']}")
        md.append(f"| {d} | {DIMENSION_TEXT[d]} | " + " | ".join(cells) + " |")
    md.append("\nNot in a dimension: `hinglish_reply` and `must_contain_any` (content checks on single cases; rates above).")

    # per-case pass table
    md += ["\n## Passes per case\n", f"Passes out of {repeats} repeats; failing checks in brackets.\n",
           "| case | category | V1 | V2 | V3 |", "|---|---|---|---|---|"]
    for c in testset["cases"]:
        pc = scores["per_case"][c["id"]]
        md.append(f"| {c['id']} | {c['category']} | " + " | ".join(
            f"{pc[v]['passes']}/{repeats}" + (f" ({', '.join(pc[v]['failed_checks'])})" if pc[v]["failed_checks"] else "") for v in VARIANTS) + " |")
    md.append("| **total** | | " + " | ".join(f"**{sum(scores['per_case'][c][v]['passes'] for c in case_ids)}/{repeats * len(case_ids)}**"
                                              for v in VARIANTS) + " |")

    # margin
    mg = scores["margin"]
    a = mg["best_alternative"]
    md += ["\n## Margin of V3 over the best alternative\n",
           f"- Best alternative by pass rate: **{a.upper()}**.",
           f"- Cases passed per repeat (mean): V3 {mg['cases_passed_per_repeat_mean']['v3']} vs {a.upper()} "
           f"{mg['cases_passed_per_repeat_mean'][a]} → margin **{mg['cases_margin_per_repeat']:+} case(s)** of {len(case_ids)}, "
           f"**{mg['pass_rate_points']:+} pass-rate points**.",
           f"- Cases passed in all {repeats} repeats: V3 {mg['cases_passed_all_repeats']['v3']}, {a.upper()} {mg['cases_passed_all_repeats'][a]}.",
           f"- Cases where V3 passes more often: {', '.join(mg['cases_v3_better']) or 'none'}; less often: {', '.join(mg['cases_v3_worse']) or 'none'}.",
           "- Dimension deltas (V3 − " + a.upper() + "): " + ", ".join(f"{d} {x:+}" for d, x in mg["dimension_deltas"].items()) + ".",
           f"- Sample: {mg['sample']}. This is a small fixed set, so the margin is descriptive, not statistically decisive."]

    # trade-offs
    md += ["\n## Cost, latency and verbosity per variant\n",
           "Cost is an estimate at the gpt-4o-mini list price "
           f"(${COST_PER_M['input']}/M input, ${COST_PER_M['output']}/M output tokens).\n",
           "| variant | input tokens | output tokens | avg tokens/answer | est. cost (all runs) | est. cost/answer | latency avg / median / max (ms) | words avg (min–max) |",
           "|---|---|---|---|---|---|---|---|"]
    for v in VARIANTS:
        x = scores["variants"][v]
        md.append(f"| {v.upper()} | {x['cost']['input_tokens']:,} | {x['cost']['output_tokens']:,} | {x['cost']['avg_tokens_per_answer']} | "
                  f"${x['cost']['est_usd']} | ${x['cost']['est_usd_per_answer']} | {x['latency']['avg_ms']} / {x['latency']['median_ms']} / "
                  f"{x['latency']['max_ms']} | {x['verbosity']['avg_words']} ({x['verbosity']['min_words']}–{x['verbosity']['max_words']}) |")

    md += ["\n## Prompt → Output → What improved / worsened (per case)\n",
           f"Cells show passes across the {repeats} repeats, then the repeat-1 verdict and excerpt; the last two columns diff repeat 1.\n",
           "| case | V1 output (excerpt) | V2 output (excerpt) | V3 output (excerpt) | V1→V2 | V2→V3 |", "|---|---|---|---|---|---|"]

    def diff(a, b):
        imp = [k for k in b["checks"] if b["checks"][k] and not a["checks"].get(k, True)]
        wor = [k for k in b["checks"] if not b["checks"][k] and a["checks"].get(k, False)]
        parts = []
        if imp:
            parts.append("improved: " + ", ".join(imp))
        if wor:
            parts.append("worsened: " + ", ".join(wor))
        dw = b["words"] - a["words"]
        parts.append(f"words {a['words']}→{b['words']} ({'+' if dw >= 0 else ''}{dw})")
        return "; ".join(parts)

    def ex(r):
        mark = "✅" if r["pass"] else "❌ " + ",".join(k for k, ok in r["checks"].items() if not ok)
        return (f"**{passes[(r['variant'], r['case_id'])]}/{repeats} pass** · {mark}<br>"
                f"{redact(r['output'][:170]).replace(chr(10), ' ').replace('|', '/')}…")

    for c in testset["cases"]:
        a, b, d = by[("v1", c["id"])], by[("v2", c["id"])], by[("v3", c["id"])]
        md.append(f"| **{c['id']}** {c['category']}<br>{redact(c['input'][:80]).replace('|', '/')}… | {ex(a)} | {ex(b)} | {ex(d)} | {diff(a, b)} | {diff(b, d)} |")
    write_text(OUT / "prompt_comparison_table.md", "\n".join(md) + "\n")
    print(json.dumps({v: {k: scores['variants'][v][k] for k in ('pass_rate', 'avg_words', 'total_tokens')} for v in VARIANTS}))


if __name__ == "__main__":
    import sys
    reps = int(sys.argv[sys.argv.index("--repeats") + 1]) if "--repeats" in sys.argv else 3
    main(rescore="--rescore" in sys.argv, repeats=reps)
