"""Write evidence/README.md: a "where to start" map (project area → key files), then an index of every evidence folder →
producing script → project area, listing the shipped files that exist with the run time recorded in their header (read from the
files, nothing typed by hand). Files excluded from the zip (scripts/zip_excludes.txt) are not listed or counted.

Usage: .venv/bin/python scripts/build_evidence_index.py
"""

import _bootstrap  # noqa: F401
import json
import re

from finguard.config import EVIDENCE_DIR
from finguard.logging_utils import md_header, run_metadata, write_text
from package_zip import excluded, excludes

FOLDERS = [
    ("phase1_problem_framing", "scripts/phase1_data_inventory.py", "Problem framing & data inventory"),
    ("phase2_baseline", "scripts/phase2_run_baseline.py", "Rules-only baseline prototype"),
    ("phase3_prompts", "scripts/phase3_prompt_comparison.py", "Prompt design (V1 / V2 / V3)"),
    ("phase4_rag", "scripts/phase4_ingest.py, phase4_retrieval_eval.py, phase4_rag_compare.py", "Embeddings & semantic retrieval"),
    ("phase5_tools", "scripts/phase5_tool_demos.py", "Tool-using agent"),
    ("phase6_planning_memory", "scripts/phase6_planning_memory.py", "Planning & memory"),
    ("phase7_adaptive", "scripts/phase7_adaptive_demo.py", "Adaptive behaviour & feedback"),
    ("phase8_deployment", "scripts/phase8_deployment_demo.py", "Deployment & monitoring"),
    ("phase9_evaluation", "scripts/run_eval.py, phase9_debug_report.py, phase9_run_pytest.py", "Safety, evaluation & governance"),
    ("demo_script", "scripts/run_demo_script.py", "Demo script (scripted live walkthrough)"),
    ("screenshots", "scripts/capture_screenshots.py", "Deployment & monitoring (UI, API and CLI screenshots)"),
    ("pii_scan_final", "scripts/scan_runtime_pii.py --out pii_scan_final", "Safety (PII-safe logging): final repo-wide scan"),
    ("pii_redaction_fix", "scripts/reredact_vpa_evidence.py", "Safety (PII-safe logging): disclosed VPA re-redaction"),
]
_TS_MD = re.compile(r"`run_at_utc`: (\S+)")
# project area → 1–3 key files (paths relative to evidence/; "../" = project root)
NAVIGATION = [
    ("Problem framing & domain", ["../docs/Problem_Framing.pdf", "phase1_problem_framing/data_inventory.md"]),
    ("Rules-only baseline", ["../src/finguard/baseline.py", "phase2_baseline/baseline_limitations.md"]),
    ("Prompt design", ["../docs/Prompt_Comparison.pdf", "phase3_prompts/prompt_comparison_table.md"]),
    ("Embeddings & retrieval (RAG)", ["phase4_rag/retrieval_eval.md", "phase4_rag/rag_comparison.md",
                                                 "phase4_rag/missing_info_demo.md"]),
    ("Tool-using agent", ["phase5_tools/tool_demos.md", "phase5_tools/tool_failures.md", "../tests/test_safeguards.py"]),
    ("Architecture, planning & memory", ["../docs/Engineering_Justification.pdf", "phase6_planning_memory/compound_plan_trace.md",
                                                 "phase6_planning_memory/memory_comparison.md"]),
    ("Adaptive behaviour & feedback", ["phase7_adaptive/before_after.md"]),
    ("Deployment & monitoring", ["phase8_deployment/deployment_run.md", "phase8_deployment/latency_summary.md", "screenshots/"]),
    ("Safety, evaluation & governance", ["../docs/Evaluation_Report.pdf", "phase9_evaluation/eval_after/metrics.json",
                                                 "phase9_evaluation/guardrail_probe.md"]),
]


def run_time(p) -> str:
    try:
        head = p.read_text(encoding="utf-8", errors="ignore")[:3000]
    except OSError:
        return ""
    m = _TS_MD.search(head)
    if m:
        return m.group(1)
    if p.suffix in (".json", ".jsonl"):
        try:
            first = json.loads(head.splitlines()[0] if p.suffix == ".jsonl" else p.read_text(encoding="utf-8"))
            meta = first.get("run_metadata") or {}
            return meta.get("original_run_at_utc") or meta.get("run_at_utc", "")
        except (ValueError, IndexError, AttributeError):
            return ""
    return ""


def main() -> None:
    meta = run_metadata("scripts/build_evidence_index.py")
    pats = excludes()

    def shipped(p) -> bool:
        return p.is_file() and not excluded(p.relative_to(EVIDENCE_DIR.parent).as_posix(), pats)
    md = [md_header(meta), "# Evidence index\n", "## Where to start\n",
          "For each area of the project, these 1–3 files hold the key evidence (the project README's \"Where to find things\" "
          "table covers the rest).\n", "| Area | Key files |", "|---|---|"]
    md += [f"| {row} | " + ", ".join(f"[`{f.replace('../', '')}`]({f})" for f in files) + " |" for row, files in NAVIGATION]
    md += ["\n**Evaluation history.** `phase9_evaluation/eval_before/` (first full run) → `eval_iteration1/` … `eval_iteration7/` "
           "(one folder per re-run between fixes; only `metrics.json` and `report.md` are shipped) → `eval_after/` (the final run, "
           "complete with results, logs and tickets). `eval_before_relabelled/` re-scores the `eval_before` answers with corrected "
           "labels (no LLM). The folders were renamed after these runs; `scripts/relabel_history_runs.py` updated the stored run "
           "`label` / `rescored_from` fields of iterations 1–3 to the current folder names (it asserts every number in each file is "
           "unchanged).\n",
           "**Evidence provenance.** Every evidence file header records when it ran and a short hash of `src/` "
           "(`src_sha256_16`). The top-level files of each folder come from the shipped source; `run*/` and `eval_iteration*/` "
           "subfolders are history from earlier builds and carry their own hashes.\n",
           "## Folders\n",
           "Every file below was written by the script named for its folder during a real run (run time read from the file's own "
           "header). `runtime/` folders hold the redacted logs, tickets, memory and feedback stores of those runs; they are counted, not "
           "listed. Data, customers and BridgeWay Bank are synthetic.\n",
           "| folder | produced by | area | files (top level) | runtime files |", "|---|---|---|---|---|"]
    details = []
    for folder, script, area in FOLDERS:
        d = EVIDENCE_DIR / folder
        if not d.exists():
            md.append(f"| `{folder}/` | {script} | {area} | (missing) | |")
            continue
        top = sorted(p for p in d.iterdir() if shipped(p))
        subs = sorted(p for p in d.iterdir() if p.is_dir() and p.name != "runtime" and any(shipped(x) for x in p.rglob("*")))
        rt = sum(1 for p in d.rglob("*") if shipped(p) and "runtime" in p.relative_to(d).parts)
        md.append(f"| `{folder}/` | {script} | {area} | {len(top)} (+{len(subs)} subfolders) | {rt} |")
        details.append(f"\n## {folder}\n")
        details += [f"- `{p.name}` — {run_time(p) or 'no header (data/image)'}" for p in top]
        for sd in subs:
            files = sorted(p for p in sd.rglob("*") if shipped(p) and "runtime" not in p.relative_to(sd).parts)
            details.append(f"- `{sd.name}/` ({len(files)} files): " + ", ".join(f"`{p.relative_to(sd)}`" for p in files[:8])
                           + (" …" if len(files) > 8 else ""))
    write_text(EVIDENCE_DIR / "README.md", "\n".join(md + details) + "\n")
    print("evidence index written:", len(FOLDERS), "folders")


if __name__ == "__main__":
    main()
