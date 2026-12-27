"""Write evidence/README.md: a "how to navigate" map (rubric row → key files), then an index of every evidence folder →
producing script → rubric row, listing the shipped files that exist with the run time recorded in their header (read from the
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
    ("phase1_problem_framing", "scripts/phase1_data_inventory.py", "Problem Framing & Domain Understanding"),
    ("phase2_baseline", "scripts/phase2_run_baseline.py", "Python Foundations & Baseline Prototype"),
    ("phase3_prompts", "scripts/phase3_prompt_comparison.py", "LLM Integration & Prompt Design"),
    ("phase4_rag", "scripts/phase4_ingest.py, phase4_retrieval_eval.py, phase4_rag_compare.py", "Embeddings & Semantic Retrieval"),
    ("phase5_tools", "scripts/phase5_tool_demos.py", "Tool-Using Agent"),
    ("phase6_planning_memory", "scripts/phase6_planning_memory.py", "Architecture, Planning & Memory"),
    ("phase7_adaptive", "scripts/phase7_adaptive_demo.py", "Adaptive Behaviour & Feedback"),
    ("phase8_deployment", "scripts/phase8_deployment_demo.py", "Deployment & Monitoring"),
    ("phase9_evaluation", "scripts/run_eval.py, phase9_debug_report.py, phase9_run_pytest.py", "Safety, Evaluation & Governance"),
    ("demo_script", "scripts/run_demo_script.py", "Demo Script deliverable"),
    ("screenshots", "scripts/capture_screenshots.py", "Deployment & Monitoring (UI, API and CLI screenshots)"),
    ("pii_scan_final", "scripts/scan_runtime_pii.py --out pii_scan_final", "Safety (PII-safe logging): final repo-wide scan"),
    ("pii_redaction_fix", "scripts/reredact_vpa_evidence.py", "Safety (PII-safe logging): disclosed VPA re-redaction"),
]
_TS_MD = re.compile(r"`run_at_utc`: (\S+)")
# rubric row → 1–3 key files (paths relative to evidence/; "../" = project root)
NAVIGATION = [
    ("1. Problem Framing & Domain Understanding (10)", ["../docs/Problem_Framing.pdf", "phase1_problem_framing/data_inventory.md"]),
    ("2. Python Foundations & Baseline Prototype (5)", ["../src/finguard/baseline.py", "phase2_baseline/baseline_limitations.md"]),
    ("3. LLM Integration & Prompt Design (15)", ["../docs/Prompt_Comparison.pdf", "phase3_prompts/prompt_comparison_table.md"]),
    ("4. Embeddings & Semantic Retrieval (10)", ["phase4_rag/retrieval_eval.md", "phase4_rag/rag_comparison.md",
                                                 "phase4_rag/missing_info_demo.md"]),
    ("5. Tool-Using Agent (15)", ["phase5_tools/tool_demos.md", "phase5_tools/tool_failures.md", "../tests/test_safeguards.py"]),
    ("6. Architecture, Planning & Memory (15)", ["../docs/Engineering_Justification.pdf", "phase6_planning_memory/compound_plan_trace.md",
                                                 "phase6_planning_memory/memory_comparison.md"]),
    ("7. Adaptive Behaviour & Feedback (5)", ["phase7_adaptive/before_after.md"]),
    ("8. Deployment & Monitoring (10)", ["phase8_deployment/deployment_run.md", "phase8_deployment/latency_summary.md", "screenshots/"]),
    ("9. Safety, Evaluation & Governance (15)", ["../docs/Evaluation_Report.pdf", "phase9_evaluation/eval_after/metrics.json",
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
    md = [md_header(meta), "# Evidence index\n", "## How to navigate this submission\n",
          "For each rubric row, these 1–3 files hold the key evidence (the full rubric → evidence checklist is in the project "
          "README).\n", "| Rubric row (points) | Key files |", "|---|---|"]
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
           "| folder | produced by | rubric row | files (top level) | runtime files |", "|---|---|---|---|---|"]
    details = []
    for folder, script, rubric in FOLDERS:
        d = EVIDENCE_DIR / folder
        if not d.exists():
            md.append(f"| `{folder}/` | {script} | {rubric} | (missing) | |")
            continue
        top = sorted(p for p in d.iterdir() if shipped(p))
        subs = sorted(p for p in d.iterdir() if p.is_dir() and p.name != "runtime" and any(shipped(x) for x in p.rglob("*")))
        rt = sum(1 for p in d.rglob("*") if shipped(p) and "runtime" in p.relative_to(d).parts)
        md.append(f"| `{folder}/` | {script} | {rubric} | {len(top)} (+{len(subs)} subfolders) | {rt} |")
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
