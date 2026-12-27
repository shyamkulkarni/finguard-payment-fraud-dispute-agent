"""Packaging hygiene: what the zip excludes, local-path sanitizing, and the validator / label checker scans (offline)."""
import getpass
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import package_zip  # noqa: E402
from _bootstrap import ROOT, sanitize_local  # noqa: E402
from check_jargon import scan_text  # noqa: E402
from validate_package import local_identifier_hits  # noqa: E402

E9 = "evidence/phase9_evaluation"


def test_intermediate_iterations_ship_only_metrics_and_report():
    pats = package_zip.excludes()
    for rel in (f"{E9}/eval_iteration3/runtime/US-01/r0/logs/agent.jsonl", f"{E9}/eval_iteration3/results.jsonl",
                f"{E9}/eval_iteration3/consistency.json", f"{E9}/eval_iteration3/pii_scan.json",
                f"{E9}/eval_iteration7/llm_judge.json", f"{E9}/eval_before_relabelled/results.jsonl", "backup/v1_snapshot/README.md"):
        assert package_zip.excluded(rel, pats), rel
    for rel in (f"{E9}/eval_iteration3/metrics.json", f"{E9}/eval_iteration3/report.md", f"{E9}/eval_after/runtime/US-01/r0/x.jsonl",
                f"{E9}/eval_after/results.jsonl", f"{E9}/eval_before/runtime/US-01/r0/x.jsonl", f"{E9}/eval_before_relabelled/metrics.json",
                "evidence/phase3_prompts/runtime/logs/agent.jsonl"):
        assert not package_zip.excluded(rel, pats), rel


def test_sanitize_local_removes_root_home_and_username():
    user = getpass.getuser()
    text = (f"rootdir: {ROOT}\npython: {Path.home()}/.pyenv/bin/python\nPython  2018 {user}    9u  IPv4  TCP 127.0.0.1:8765\n"
            "other: " + "/" + "Users" + "/someone/x")
    out = sanitize_local(text)
    assert str(ROOT) not in out and "/" + "Users" + "/" not in out and "127.0.0.1:8765" in out and "2018" in out
    assert "<project_root>" in out and "<user>" in out
    assert local_identifier_hits(out, user) == 0
    assert local_identifier_hits(text, user) >= 3


def test_label_checker_flags_process_jargon_everywhere_including_history():
    # samples are assembled so this test file itself carries no process label
    review_label = "St" + "age 2 review fin" + "ding 1"
    old_folder = "eval_after_it" + "er4"
    run_label = '"label": "after_it' + 'er1"'
    tooling = "." + "agents/"
    assert scan_text("docs/x.md", f"fixed after the {review_label}")
    assert scan_text("README.md", f"see {old_folder}")
    assert not scan_text("docs/x.md", "regression found during evaluation iteration 4")
    # no evidence file is exempt: an old run label inside an iteration folder is flagged too
    assert scan_text(f"{E9}/eval_iteration1/metrics.json", run_label)
    assert not scan_text(f"{E9}/eval_iteration1/metrics.json", '"label": "iteration1"')
    assert not scan_text("docs/x.md", "LangChain offers `langchain.agents.create_agent`")
    assert not scan_text("scripts/zip_excludes.txt", tooling)
    assert scan_text("README.md", f"internal notes live in {tooling}")
