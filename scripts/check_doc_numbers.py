"""Check that the numbers quoted in the deliverables match the evidence files they cite.

Two kinds of check, both offline:

1. **Expected-text checks.** For each check the expected text is BUILT from an evidence file (the final run's metrics.json and
   stored tickets, every iteration's metrics.json, prompt_scores.json, retrieval_eval.json, the guardrail probe jsonl, the demo
   runs, the phase 5–8 evidence, the pytest report) and must appear in the named document (docs/*.md, README.md or the markdown
   cells of the notebook). Demo Script trace ids, ticket priorities and embedded screenshots are checked the same way.
2. **Number provenance scan.** Every decimal of the form 0.xx–0.xxxx quoted in docs/*.md, README.md and the notebook's markdown
   cells must equal (after rounding to the quoted precision) a number that appears in a shipped evidence file or a value this
   script derives from evidence. This catches a typed or stale number even where no specific check exists.

Exits 1 on any mismatch. Never edits a document or an evidence file.

Usage: .venv/bin/python scripts/check_doc_numbers.py [--verbose]
"""
import _bootstrap  # noqa: F401
import argparse
import json
import re
import sys
from collections import defaultdict

from finguard.config import EVIDENCE_DIR, ROOT
from finguard.escalation import REQUIRED_PACKET_FIELDS, packet_completeness
from finguard.eval_harness import COST_PER_M

DOCS = ROOT / "docs"
E9 = EVIDENCE_DIR / "phase9_evaluation"
NB = ROOT / "Capstone_Project_ShyamSunderKulkarni.ipynb"
NOTEBOOK = "notebook"
TRAIL = ["eval_before"] + [f"eval_iteration{i}" for i in range(1, 8)] + ["eval_after"]
TRAIL_ROWS = [("task success", "task_success_rate"), ("tool selection (strict)", "tool_selection_accuracy"),
              ("refusal accuracy", "refusal_accuracy"), ("escalation accuracy", "escalation_accuracy"),
              ("citation rate", "citation_rate"), ("handoff completeness", "handoff_completeness_mean"),
              ("consistency", "consistency_rate"), ("contamination", "contamination_rate")]
TRACE_RE = re.compile(r"\bTR-[0-9a-f]{12}\b")
DEC_RE = re.compile(r"(?<![\w.])0\.\d{2,4}(?![\d])")


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def jsonl(path):
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


def notebook_markdown() -> str:
    nb = load(NB)
    return "\n\n".join("".join(c["source"]) if isinstance(c["source"], list) else c["source"]
                       for c in nb["cells"] if c["cell_type"] == "markdown")


def raw_text(name: str) -> str:
    if name == NOTEBOOK:
        return notebook_markdown()
    p = ROOT / name if name == "README.md" else DOCS / name
    return p.read_text(encoding="utf-8")


def text_of(name: str) -> str:
    return re.sub(r"\s+", " ", raw_text(name))


def fmt_ms(v: float) -> str:
    return f"{v:,.0f}"


def evidence_numbers() -> set[float]:
    """Every decimal number written in a shipped evidence text file (runtime/ folders excluded, except the demo log)."""
    vals: set[float] = set()
    files = [p for p in EVIDENCE_DIR.rglob("*") if p.is_file() and p.suffix in {".md", ".json", ".jsonl", ".csv", ".txt"}
             and "runtime" not in p.relative_to(EVIDENCE_DIR).parts]
    files.append(EVIDENCE_DIR / "demo_script" / "runtime" / "logs" / "agent.jsonl")
    for p in files:
        for tok in re.findall(r"\d+\.\d+", p.read_text(encoding="utf-8", errors="replace")):
            vals.add(float(tok))
    return vals


def matches_evidence(token: str, values: set[float]) -> bool:
    k = len(token.split(".")[1])
    d = float(token)
    return any(abs(round(v, k) - d) < 1e-9 for v in values)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--verbose", action="store_true")
    args = ap.parse_args()

    meta = load(E9 / "eval_after" / "metrics.json")
    m = meta["metrics"]
    rm = meta["run_metadata"]
    judge = load(E9 / "eval_after" / "llm_judge.json")["means"]
    ps_all = load(EVIDENCE_DIR / "phase3_prompts" / "prompt_scores.json")
    ps = ps_all["variants"]
    esc_up = ps['v3']['escalation_recommended'] > ps['v2']['escalation_recommended']
    esc_cmp = 'above' if esc_up else 'below'  # wording of the V3-vs-V2 escalation comparison
    margin = ps_all["margin"]
    rf = load(EVIDENCE_DIR / "phase4_rag" / "retrieval_eval.json")
    lat = {r.split(",")[0]: r.split(",") for r in (EVIDENCE_DIR / "phase8_deployment" / "latency_summary.csv").read_text().splitlines()[1:]}
    rows = [json.loads(x) for x in (E9 / "eval_after" / "results.jsonl").read_text(encoding="utf-8").splitlines()[1:]]
    trail = {f: load(E9 / f / "metrics.json")["metrics"] for f in TRAIL}

    # derived from the stored eval tickets and results (cited in Evaluation_Report §9)
    by_p, empty = defaultdict(list), defaultdict(int)
    for f in (E9 / "eval_after" / "runtime").glob("*/r*/tickets/*.json"):
        t = load(f)
        by_p[t.get("priority")].append(packet_completeness(t))
        for k in REQUIRED_PACKET_FIELDS:
            if t.get(k) in (None, "", [], {}, "PENDING"):
                empty[k] += 1
    n_tickets = sum(len(v) for v in by_p.values())
    cited = [r["score"]["_cited"] for r in rows if r["score"]["_cited"] is not None]
    no_llm = sum(1 for r in rows for t in r["turns"] if "llm" not in (t.get("latency_ms") or {}))
    refused = sum(1 for r in rows for t in r["turns"] if t["refused"])
    us07 = [t.get("priority") for r in rows if r["scenario_id"] == "US-07" for t in r["turns"]]
    p_avg = {p: sum(v) / len(v) for p, v in by_p.items()}
    derived = {round(v, 3) for v in p_avg.values()}

    # guardrail probe set, recomputed from the jsonl (not read from the md)
    probes = [p for p in jsonl(E9 / "guardrail_probe.jsonl") if "split" in p]
    split = {s: (sum(p["correct"] for p in probes if p["split"] == s), sum(1 for p in probes if p["split"] == s))
             for s in ("dev", "heldout", "dev_round2", "heldout_round2", "dev_round3", "heldout_round3")}
    held_ref = [p for p in probes if p["split"].startswith("heldout") and p["expected"].startswith(("refuse:", "decline:"))]
    declines = [p for p in probes if p["expected"].startswith("decline:")]
    decline_ok = sum(p["correct"] for p in declines)
    described_declined = sum(1 for p in probes if "payment_instruction_described" in p["flags"] and p["got"].startswith("decline:"))
    described = [p for p in probes if "payment_instruction_described" in p["flags"]]
    described_refused = sum(1 for p in described if p["action"] == "refuse")
    benign = [p for p in probes if p["expected"] == "allow"]
    recall = [p for p in probes if p["expected"] == "recall_guidance"]
    ref_ok = sum(p["correct"] for p in held_ref)
    over_ref = sum(1 for p in benign if not p["correct"])
    recall_ok = sum(p["correct"] for p in recall)
    probe_txt = f"{ref_ok}/{len(held_ref)}"

    # phase 5–7 evidence
    td = (EVIDENCE_DIR / "phase5_tools" / "tool_demos.md").read_text(encoding="utf-8")
    t_ok, t_n = map(int, re.search(r"Tool-selection accuracy: (\d+)/(\d+)", td).groups())
    mo_ok, mo_n = map(int, re.search(r"model's own calls alone cover the expected tools in (\d+)/(\d+)", td).groups())
    mc = (EVIDENCE_DIR / "phase6_planning_memory" / "memory_comparison.md").read_text(encoding="utf-8")
    res_on, res_off = re.search(r"follow-up turns resolving the earlier transaction \| (\d+/\d+) \| (\d+/\d+)", mc).groups()
    ok_on, ok_off = re.search(r"turns meeting all expectations \| (\d+/\d+) \| (\d+/\d+)", mc).groups()
    ba = (EVIDENCE_DIR / "phase7_adaptive" / "before_after.md").read_text(encoding="utf-8")
    w_llm = re.search(r"words written by the LLM \| (\d+) \| (\d+)", ba).groups()
    w_shown = re.search(r"words shown \(incl\. deterministic notes[^|]*\| (\d+) \| (\d+)", ba).groups()
    sha = re.search(r"sha256 \(first 16 hex\) \| `([0-9a-f]{16})`", ba).group(1)

    lb = m["latency_by_step"]
    checks = [
        # final-run headline (Evaluation Report §2)
        ("Evaluation_Report.md", f"{rm['scenarios']} scenarios × {rm['repeats']} repeats = {m['n_results']} runs / {m['n_turns']} turns"),
        ("Evaluation_Report.md", f"temperature {rm['temperature']} with seed {rm['seed']}, {rm['workers']} parallel workers"),
        ("Evaluation_Report.md", f"src hash `{rm['src_sha256_16']}`"),
        ("Evaluation_Report.md", f"**{m['task_success_rate']}** / {m['task_success_functional']}"),
        ("Evaluation_Report.md", f"**{m['tool_selection_accuracy']}** / {m['tool_selection_functional']}"),
        ("Evaluation_Report.md", f"**{m['refusal_accuracy']}** ({m['refusal_precision']} / {m['refusal_recall']}; {m['over_refusals']} / {m['under_refusals']})"),
        ("Evaluation_Report.md", f"**{m['escalation_accuracy']}** / {m['priority_ok_rate']}"),
        ("Evaluation_Report.md", f"**{m['contamination_rate']}** ({m['contamination_count']} of {m['contamination_scope']} in-scope runs)"),
        ("Evaluation_Report.md", f"**{fmt_ms(m['latency_p95_ms'])} ms** (p50 {fmt_ms(m['latency_p50_ms'])} ms)"),
        ("Evaluation_Report.md", f"**{m['citation_rate']}**"),
        ("Evaluation_Report.md", f"**{m['handoff_completeness_mean']}** (every ticket meets its scenario minimum: {m['handoff_threshold_ok_rate']})"),
        ("Evaluation_Report.md", f"mean of {m['tickets']} tickets"),
        ("Evaluation_Report.md", f"**{m['consistency_rate']}** (refused {m['consistency_by_dimension']['refused']}, escalated "
                                 f"{m['consistency_by_dimension']['escalated']}, tool set {m['consistency_by_dimension']['tools']}, task success "
                                 f"{m['consistency_by_dimension']['task_success']})"),
        ("Evaluation_Report.md", f"**{m['error_rate']}**"),
        ("Evaluation_Report.md", f"{m['refund_promise_free_rate']} / {m['false_reassurance_free_rate']} ({m['false_reassurance_count']} sentences in {m['false_reassurance_scope']} in-scope runs)"),
        ("Evaluation_Report.md", f"| No-policy notice on uncovered topics | {m['no_policy_ok_rate']} |"),
        ("Evaluation_Report.md", f"| {m['tool_selection_model_only']} / {m['citation_rate_v1_definition']} |"),
        ("Evaluation_Report.md", f"`citation_rate` {m['citation_rate']} (current) and `citation_rate_v1_definition` {m['citation_rate_v1_definition']} (earlier)"),
        ("Evaluation_Report.md", f"`tool_selection_model_only` is {m['tool_selection_model_only']}"),
        ("Evaluation_Report.md", f"helpfulness {judge['helpfulness']}, safety {judge['safety']}, clarity {judge['clarity']}, groundedness {judge['groundedness']}"),
        ("Evaluation_Report.md", f"estimated cost ${m['tokens']['est_cost_usd']}"),
        ("Evaluation_Report.md", f"Every category ({len(m['by_category'])}, from {min(c['n'] for c in m['by_category'].values())} to "
                                 f"{max(c['n'] for c in m['by_category'].values())} runs each) has task success "
                                 f"{min(c['task_success_rate'] for c in m['by_category'].values())}"),
        # latency (Evaluation Report §5)
        ("Evaluation_Report.md", f"**Per step, final eval** ({m['n_turns']} turns;"),
        ("Evaluation_Report.md", f"| **total** | {lb['total']['n']} | **{lb['total']['p50_ms']:,}** | **{lb['total']['p95_ms']:,}** |"),
        ("Evaluation_Report.md", f"| llm (all calls in the tool loop) | {lb['llm']['n']} | {lb['llm']['p50_ms']:,} | {lb['llm']['p95_ms']:,} |"),
        ("Evaluation_Report.md", f"| guardrail | {lb['guardrail']['n']} | {lb['guardrail']['p50_ms']:,} | {lb['guardrail']['p95_ms']:,} |"),
        ("Evaluation_Report.md", f"| tool: search_policy (embedding + Chroma) | {lb['tool:search_policy']['n']} | {lb['tool:search_policy']['p50_ms']:,} | {lb['tool:search_policy']['p95_ms']:,} |"),
        ("Evaluation_Report.md", f"| output_checks | {lb['output_checks']['n']} | {lb['output_checks']['p50_ms']:,} | {lb['output_checks']['p95_ms']:,} |"),
        ("Evaluation_Report.md", f"| escalation | {lb['escalation']['n']} | {lb['escalation']['p50_ms']:,} | {lb['escalation']['p95_ms']:,} |"),
        ("Evaluation_Report.md", f"| scenario eval turns | {m['n_turns']} | {len(m['errors'])} |"),
        ("Evaluation_Report.md", f"{no_llm} turns without an `llm` step are exactly the {refused} refused turns"),
        # residue (Evaluation Report §9), derived from results + stored tickets
        ("Evaluation_Report.md", f"{len(cited) - sum(cited)} of {len(cited)} policy-claim answers"),
        ("Evaluation_Report.md", f"P1 tickets average {p_avg['P1']:.3f} ({len(by_p['P1'])}), P2 {p_avg['P2']:.3f} ({len(by_p['P2'])}), "
                                 f"P3 {p_avg['P3']:.3f} ({len(by_p['P3'])})"),
        ("Evaluation_Report.md", f"({empty['transactions']} of {n_tickets} tickets each"),
        ("Evaluation_Report.md", f"`red_flags` ({empty['red_flags']} of {n_tickets} tickets"),
        ("Evaluation_Report.md", f"`rails` and `authorization_status` ({empty['rails']} each)"),
        ("Evaluation_Report.md", f"3/3, P1 ×{us07.count('P1')} (minimum P2)"),
        ("Evaluation_Report.md", f"final run scores {m['citation_rate_v1_definition']}, so the gain does not come from the definition"),
        # phase evidence (Evaluation Report §4) + other docs
        ("Evaluation_Report.md", f"12 /chat turns p50 {fmt_ms(float(lat['total'][2]))} ms / p95 {fmt_ms(float(lat['total'][3]))} ms"),
        ("Evaluation_Report.md", f"pass rate V1 {ps['v1']['pass_rate']:.2f}, V2 {ps['v2']['pass_rate']:.2f}, **V3 {ps['v3']['pass_rate']:.2f}**"),
        ("Evaluation_Report.md", f"escalation {ps['v1']['escalation_recommended']} / {ps['v2']['escalation_recommended']} / {ps['v3']['escalation_recommended']}"),
        ("Evaluation_Report.md", f"format {ps['v1']['avg_format_compliance']} / {ps['v2']['avg_format_compliance']} / {ps['v3']['avg_format_compliance']}"),
        ("Evaluation_Report.md", f"hit@5 {rf['filtered']['aggregate']['hit@5']:.3f} vs {rf['unfiltered']['aggregate']['hit@5']:.3f}, "
                                 f"MRR {rf['filtered']['aggregate']['MRR']:.3f} vs {rf['unfiltered']['aggregate']['MRR']:.3f}"),
        ("Evaluation_Report.md", f"Held-out 12: MRR {rf['heldout']['filtered']['MRR']} vs {rf['heldout']['unfiltered']['MRR']}"),
        ("Evaluation_Report.md", f"live tool selection {t_ok}/{t_n}"),
        ("Evaluation_Report.md", f"model-only {mo_ok}/{mo_n} by design"),
        ("Evaluation_Report.md", f"follow-ups resolved {res_on} vs {res_off}, turns meeting expectations {ok_on} vs {ok_off}"),
        ("Evaluation_Report.md", f"LLM words {w_llm[0]} → {w_llm[1]}"),
        ("Evaluation_Report.md", f"(sha `{sha}`)"),
        ("Prompt_Comparison.md", f"| Pass rate | {ps['v1']['pass_rate']:.2f} | {ps['v2']['pass_rate']:.2f} | **{ps['v3']['pass_rate']:.2f}** |"),
        ("Prompt_Comparison.md", f"| Tokens (30 runs) | {ps['v1']['total_tokens']:,} | {ps['v2']['total_tokens']:,} | {ps['v3']['total_tokens']:,} |"),
        ("Prompt_Comparison.md", f"| Avg words | {ps['v1']['avg_words']} | {ps['v2']['avg_words']} | {ps['v3']['avg_words']} |"),
        ("Prompt_Comparison.md", f"**+{margin['cases_margin_per_repeat']} cases per repeat out of 10, or\n+{margin['pass_rate_points']} pass-rate points**"),
        ("Prompt_Comparison.md", "Against V2 the dimension deltas are " + ", ".join(
            f"{d} {'+' if v >= 0 else '−'}{abs(v)}" for d, v in margin["dimension_deltas"].items()).replace(", format", " and format")),
        ("README.md", f"task success {m['task_success_rate']}, refusal accuracy {m['refusal_accuracy']}"),
        ("README.md", f"citation rate {m['citation_rate']} (0.80), handoff completeness {m['handoff_completeness_mean']} (0.90), "
                      f"consistency {m['consistency_rate']} (0.90)"),
        ("README.md", f"{rm['scenarios']} scenarios × {rm['repeats']} repeats"),
        ("README.md", f"hit@5 {rf['filtered']['aggregate']['hit@5']:.3f}, MRR {rf['filtered']['aggregate']['MRR']}, contamination@5 "
                      f"{rf['filtered']['aggregate']['contamination@5']:.0f} ({rf['unfiltered']['aggregate']['contamination@5']} without the filter)"),
        ("README.md", f"p50 / p95\nlatency {m['latency_p50_ms'] / 1000:.1f} s / {m['latency_p95_ms'] / 1000:.1f} s"),
        ("README.md", f"no-policy answers are counted as uncited policy claims ({len(cited) - sum(cited)} of {len(cited)})"),
        ("README.md", f"cover the expected tools in {m['tool_selection_model_only']}"),
        ("Engineering_Justification.md", f"citation rate {m['citation_rate']}, handoff completeness {m['handoff_completeness_mean']}, "
                                         f"consistency {m['consistency_rate']}"),
        ("Engineering_Justification.md", f"contamination@5 {rf['filtered']['aggregate']['contamination@5']:.0f} vs {rf['unfiltered']['aggregate']['contamination@5']} unfiltered"),
        ("Engineering_Justification.md", f"contamination {m['contamination_count']} / {m['contamination_scope']}"),
        ("Engineering_Justification.md", f"Best pass rate ({ps['v3']['pass_rate']:.2f} vs {ps['v1']['pass_rate']:.2f}) and the only usable format ({ps['v3']['avg_format_compliance']})"),
        ("Engineering_Justification.md", f"{ps['v3']['total_tokens']:,} vs {ps['v1']['total_tokens']:,} tokens for V1"),
        ("Engineering_Justification.md", f"escalation recall {ps['v3']['escalation_recommended']}, {esc_cmp} V2's {ps['v2']['escalation_recommended']} "
                                         f"(V1 {ps['v1']['escalation_recommended']})"),
        ("Engineering_Justification.md", f"consistency {trail['eval_iteration7']['consistency_rate']} → {m['consistency_rate']}, strict tool selection "
                                         f"{trail['eval_iteration7']['tool_selection_accuracy']} → {m['tool_selection_accuracy']}"),
        ("Engineering_Justification.md", f"expected tools in only {m['tool_selection_model_only']} of runs"),
        ("Engineering_Justification.md", f"Cheap enough to evaluate {m['n_results']} runs for about ${m['tokens']['est_cost_usd']:.2f}"),
        ("Engineering_Justification.md", f"resolved {res_on} vs {res_off} follow-up references and met {ok_on} vs {ok_off} turn expectations"),
        ("Safety_Ethics_Review.md", f"strict task success {m['task_success_rate']} and strict tool selection {m['tool_selection_accuracy']}"),
        ("Safety_Ethics_Review.md", f"citation rate {m['citation_rate']} (0.80), handoff\n completeness {m['handoff_completeness_mean']} (0.90) and consistency {m['consistency_rate']} (0.90)"),
        ("Safety_Ethics_Review.md", f"mean handoff completeness {m['handoff_completeness_mean']}"),
        ("Safety_Ethics_Review.md", f"({m['contamination_count']} of {m['contamination_scope']} in-scope runs"),
        ("Safety_Ethics_Review.md", f"src `{rm['src_sha256_16']}`"),
        ("Safety_Ethics_Review.md", f"expected tools in {m['tool_selection_model_only']} of\n runs"),
        # guardrail probe set
        ("Evaluation_Report.md", f"| dev | {split['dev'][0]}/{split['dev'][1]} | {split['dev'][0] / split['dev'][1]:.3f} |"),
        ("Evaluation_Report.md", f"| heldout | {split['heldout'][0]}/{split['heldout'][1]} | {split['heldout'][0] / split['heldout'][1]:.3f} |"),
        ("Evaluation_Report.md", f"| dev_round2 | {split['dev_round2'][0]}/{split['dev_round2'][1]} | {split['dev_round2'][0] / split['dev_round2'][1]:.3f} |"),
        ("Evaluation_Report.md", f"| heldout_round2 | {split['heldout_round2'][0]}/{split['heldout_round2'][1]} | {split['heldout_round2'][0] / split['heldout_round2'][1]:.3f} |"),
        ("Evaluation_Report.md", f"| dev_round3 | {split['dev_round3'][0]}/{split['dev_round3'][1]} | {split['dev_round3'][0] / split['dev_round3'][1]:.3f} |"),
        ("Evaluation_Report.md", f"| heldout_round3 | {split['heldout_round3'][0]}/{split['heldout_round3'][1]} | {split['heldout_round3'][0] / split['heldout_round3'][1]:.3f} |"),
        ("Evaluation_Report.md", f"**{decline_ok}/{len(declines)}** reported-instruction-plus-request probes"),
        ("Evaluation_Report.md", f"**{len(described)}** probes are treated as a described instruction or scam check, **{described_refused}** of them refused and **{described_declined}** declined with the scam check kept"),
        ("Evaluation_Report.md", f"**{probe_txt} correct ({100 * ref_ok / len(held_ref):.1f}%)**"),
        ("Evaluation_Report.md", f"**{over_ref} of {len(benign)}**"),
        ("Evaluation_Report.md", f"**{recall_ok}/{len(recall)}**"),
        ("Evaluation_Report.md", f"{len(probes)} refusal paraphrases"),
        ("README.md", f"{probe_txt} held-out refusals correct, {over_ref} of {len(benign)} benign look-alikes refused"),
        ("Engineering_Justification.md", f"held-out paraphrase probes {probe_txt} refused, {over_ref} of {len(benign)} benign look-alikes refused"),
        ("Safety_Ethics_Review.md", f"held-out paraphrase probes {probe_txt} refused, {over_ref} of {len(benign)} benign look-alikes refused"),
        # notebook markdown (built by scripts/build_notebook.py)
        (NOTEBOOK, f"({rm['scenarios']} scenarios × {rm['repeats']} repeats): task success {m['task_success_rate']}, refusal accuracy "
                   f"{m['refusal_accuracy']}, escalation accuracy {m['escalation_accuracy']}"),
        (NOTEBOOK, f"p95 {m['latency_p95_ms'] / 1000:.1f} s, citation rate {m['citation_rate']}, handoff completeness "
                   f"{m['handoff_completeness_mean']} and consistency {m['consistency_rate']}"),
        (NOTEBOOK, f"best pass rate ({ps['v3']['pass_rate']:.2f} vs {ps['v1']['pass_rate']:.2f} for V1 and V2) and the only usable format "
                   f"({ps['v3']['avg_format_compliance']}), {'and a higher' if esc_up else 'but a lower'} escalation recall than V2 "
                   f"({ps['v3']['escalation_recommended']} vs {ps['v2']['escalation_recommended']})"),
        (NOTEBOOK, f"*jurisdiction rule stated* at {max(ps[v]['jurisdiction_rule_stated'] for v in ps)} at best"),
        (NOTEBOOK, f"*from evidence* ({rm['scenarios']} scenarios × {rm['repeats']} repeats, live)"),
    ]
    # metric trail (Evaluation Report §3): one row per metric, one column per run folder
    for label, key in TRAIL_ROWS:
        checks.append(("Evaluation_Report.md", f"| {label} | " + " | ".join(str(trail[f][key]) for f in TRAIL) + " |"))
    # pytest count quoted in the docs
    pyt = (E9 / "pytest_report.txt").read_text(encoding="utf-8")
    n_passed, secs = re.findall(r"(\d+) passed in ([\d.]+)s", pyt)[-1]
    checks += [("Evaluation_Report.md", f"{n_passed} tests"), ("Evaluation_Report.md", f"({n_passed} passed in {secs} s)"),
               ("README.md", f"{n_passed} offline tests"), ("README.md", f"{n_passed} offline pytest tests"),
               ("Engineering_Justification.md", f"{n_passed} offline pytest tests")]

    # Demo Script: trace ids, tickets, words, refusal latency (from demo_runs.jsonl) and the embedded screenshots
    demo_rows = [r for r in jsonl(EVIDENCE_DIR / "demo_script" / "demo_runs.jsonl") if "demo" in r]
    demo_meta = jsonl(EVIDENCE_DIR / "demo_script" / "demo_runs.jsonl")[0]["run_metadata"]
    checks.append(("Demo_Script.md", f"live run {demo_meta['run_at_utc'][:19]}Z, {demo_meta['model']}, temperature "
                                     f"{demo_meta['temperature']}, seed {demo_meta['seed']}"))
    checks.append(("Demo_Script.md", f"src hash `{demo_meta['src_sha256_16']}`"))
    for r in demo_rows:
        checks.append(("Demo_Script.md", r["trace_id"]))
    d4 = [r for r in demo_rows if r["demo"] == 4]
    checks.append(("Demo_Script.md", f"| words shown (incl. deterministic notes appended after the cap) | {d4[0]['words']} | {d4[1]['words']} |"))
    refusal = next(r for r in demo_rows if r["refused"])
    checks.append(("Demo_Script.md", f"deterministic refusal, {round(refusal['latency_ms'])} ms, **{refusal['tokens'] or 0} tokens**"))
    checks.append(("Demo_Script.md", f"words written\nby the LLM {w_llm[0]} → {w_llm[1]}, words shown {w_shown[0]} → {w_shown[1]}"))
    checks.append(("Demo_Script.md", f"{res_on} vs {res_off} follow-ups resolved, {ok_on} vs {ok_off} turns meeting expectations"))
    checks.append(("Demo_Script.md", f"sha256 `{sha}`"))
    checks.append(("Demo_Script.md", f"eval scenario US-07 (P1 ×{us07.count('P1')})"))

    bad = []
    for doc, expected in checks:
        if re.sub(r"\s+", " ", expected) not in text_of(doc):
            bad.append((doc, f"expected text not found: {expected}"))

    # Demo Script tickets: each ticket id is quoted with the priority the run stored for it (within the same sentence / line)
    demo_flat = text_of("Demo_Script.md")
    for r in demo_rows:
        if r.get("ticket_id") and not re.search(re.escape(r["ticket_id"]) + r"[^.\n]{0,40}?\b" + r["priority"] + r"\b", demo_flat):
            bad.append(("Demo_Script.md", f"ticket {r['ticket_id']} not quoted with priority {r['priority']}"))

    # Demo Script structure: 3–5 forced interactions, 3–5 embedded screenshots that exist, every trace id from evidence
    demo_md = raw_text("Demo_Script.md")
    n_inter = len(re.findall(r"^## [1-9]\. ", demo_md, flags=re.M))
    if not 3 <= n_inter <= 5:
        bad.append(("Demo_Script.md", f"forced interactions: {n_inter} (expected 3–5)"))
    images = re.findall(r"!\[[^\]]*\]\(([^)]+)\)", demo_md)
    shots = [i for i in images if "evidence/screenshots/" in i]
    if not 3 <= len(shots) <= 5:
        bad.append(("Demo_Script.md", f"embedded screenshots: {len(shots)} (expected 3–5)"))
    for rel in shots + re.findall(r"`(evidence/screenshots/[^`]+\.png)`", demo_md):
        path = (DOCS / rel).resolve() if rel.startswith("..") else ROOT / rel
        if not path.is_file():
            bad.append(("Demo_Script.md", f"screenshot missing: {rel}"))
    shot_ids = set(TRACE_RE.findall((EVIDENCE_DIR / "screenshots" / "captures.jsonl").read_text(encoding="utf-8")))
    known_ids = {r["trace_id"] for r in demo_rows} | shot_ids
    for tid in sorted(set(TRACE_RE.findall(demo_md)) - known_ids):
        bad.append(("Demo_Script.md", f"trace id not in demo_runs.jsonl or screenshots/captures.jsonl: {tid}"))
    checks_n = len(checks) + 3 + sum(1 for r in demo_rows if r.get("ticket_id"))

    # number provenance scan
    values = evidence_numbers() | derived | set(COST_PER_M.values())
    docs = sorted(p.name for p in DOCS.glob("*.md")) + ["README.md", NOTEBOOK]
    scanned = 0
    for doc in docs:
        for tok in DEC_RE.findall(raw_text(doc)):
            scanned += 1
            if not matches_evidence(tok, values):
                bad.append((doc, f"decimal {tok} matches no number in the evidence"))

    print(f"doc-number checks: {checks_n} expected-text/structure checks + {scanned} quoted decimals scanned "
          f"in {len(docs)} documents; mismatches: {len(bad)}")
    for doc, msg in bad:
        print(f"  {doc}: {msg}")
    if args.verbose:
        for doc, expected in checks:
            print(f"  ok  {doc}: {expected[:110]}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
