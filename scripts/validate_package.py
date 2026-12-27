"""Validate the built submission zip on a fresh unzip in a temp directory (no network, no LLM call).

Checks:
  1. zip integrity, one top-level folder, required deliverables present, no excluded paths (.env, .venv, caches, …);
  2. the API key value from `.env` (read at check time, compared silently, never printed) appears in no member;
  3. no secret-prefix token (`logging_utils.SECRET_GATE_RE` and an explicit key-shaped pattern) in any member;
  4. no absolute local path (a macOS home prefix) and not the OS username (read at run time) in any text member or in the
     extracted text of PDFs / DOCX;
  5. no internal process labels (`check_jargon.scan_text`, same allowlist);
  6. banned words: the old project's brand and product words nowhere; the deprecated framework name only in
     docs/Engineering_Justification.*;
  7. no unredacted synthetic PII (`find_pii` + data/eval/pii_registry.json) in evidence, docs and notebook outputs;
  8. PDF page counts (Problem_Framing 1–2 pages) and every PDF opens;
  9. the notebook has no error outputs and no unexecuted code cell.
Prints counts and file names only, removes the temp directory, exits 1 on any failure.

Usage: .venv/bin/python scripts/validate_package.py [--zip Capstone_Project_ShyamSunderKulkarni.zip]
"""

import argparse
import getpass
import json
import re
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

import _bootstrap  # noqa: F401
from check_jargon import file_text, scan_text
from finguard.config import ROOT
from finguard.logging_utils import SECRET_GATE_RE
from finguard.redaction import find_pii

ARC = "Capstone_Project_ShyamSunderKulkarni"
DEFAULT_ZIP = ROOT / f"{ARC}.zip"
# banned words are assembled so this file does not contain them
BANNED_ANYWHERE = ["orna" + "tiva", "jew" + "el", "week" + "20"]
BANNED_EXCEPT_EJ = "flow" + "ise"
LOCAL_PATH = "/" + "Users" + "/"
KEY_SHAPED = re.compile(r"(?<![A-Za-z0-9])s" + r"k-[A-Za-z0-9_\-]{8,}")
REQUIRED = [f"docs/{d}.{ext}" for d in ("Problem_Framing", "Demo_Script", "Prompt_Comparison", "Evaluation_Report",
                                       "Engineering_Justification") for ext in ("md", "pdf")] + [
    "docs/Evaluation_Report.docx", "docs/architecture.png", "Capstone_Project_ShyamSunderKulkarni.ipynb", "README.md",
    "requirements.txt", ".env.example", "pyproject.toml", "src/finguard/agent.py", "evidence/README.md",
    "evidence/phase9_evaluation/eval_after/metrics.json"] + [
    f"evidence/{p}" for p in ("phase1_problem_framing", "phase2_baseline", "phase3_prompts", "phase4_rag", "phase5_tools",
                              "phase6_planning_memory", "phase7_adaptive", "phase8_deployment", "phase9_evaluation", "demo_script")]
FORBIDDEN_PARTS = {".env", ".venv", "__pycache__", ".pytest_cache", ".ipynb_checkpoints", ".agents", "vectorstore", "var", "backup"}
BINARY = (".png", ".jpg", ".jpeg", ".gif", ".db", ".sqlite", ".bin", ".pickle")


def read_key() -> str:
    env = ROOT / ".env"
    if not env.exists():
        return ""
    for line in env.read_text(encoding="utf-8").splitlines():
        if line.strip().startswith("OPENAI_API_KEY="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    return ""


def local_identifier_hits(text: str, user: str | None = None) -> int:
    """Occurrences of an absolute macOS home path or of the OS username (word-bounded) in one text."""
    user = getpass.getuser() if user is None else user
    n = text.count(LOCAL_PATH)
    if user:
        n += len(re.findall(rf"(?<![\w.-]){re.escape(user)}(?![\w-])", text))
    return n


def member_text(p: Path) -> str:
    if p.suffix.lower() in BINARY:
        return p.read_bytes().decode("latin-1")  # raw bytes: scanned for the key value only
    return file_text(p)


def notebook_report(p: Path) -> tuple[str, int, int]:
    nb = json.loads(p.read_text(encoding="utf-8"))
    out, errors, unexecuted = [], 0, 0
    for c in nb["cells"]:
        if c.get("cell_type") == "code" and c.get("source") and c.get("execution_count") is None:
            unexecuted += 1
        for o in c.get("outputs", []):
            if o.get("output_type") == "error":
                errors += 1
            t = o.get("text", "")
            out.append(t if isinstance(t, str) else "".join(t))
            for v in (o.get("data") or {}).values():
                out.append(v if isinstance(v, str) else "".join(v) if isinstance(v, list) else "")
    return "\n".join(out), errors, unexecuted


def validate(zip_path: Path) -> dict:
    res: dict = {"zip": zip_path.name, "checks": {}, "details": {}}
    key = read_key()
    user = getpass.getuser()
    tmp = Path(tempfile.mkdtemp(prefix="finguard_pkg_"))
    try:
        with zipfile.ZipFile(zip_path) as z:
            res["checks"]["zip_integrity"] = z.testzip() is None
            names = [n for n in z.namelist() if not n.endswith("/")]
            z.extractall(tmp)
        tree = tmp / ARC
        rels = [n[len(ARC) + 1:] for n in names if n.startswith(ARC + "/")]
        res["files"] = len(rels)
        res["checks"]["one_top_level_folder"] = len(rels) == len(names)
        missing = [r for r in REQUIRED if not (tree / r).exists()]
        res["checks"]["required_present"] = not missing
        bad_paths = [r for r in rels if set(r.split("/")) & FORBIDDEN_PARTS or r.endswith((".zip", ".pyc"))]
        res["checks"]["no_excluded_paths"] = not bad_paths
        hits: dict[str, list[str]] = {k: [] for k in ("key_value", "secret_prefix", "local_path_or_username", "jargon", "banned_word",
                                                      "framework_word_outside_EJ", "pii", "unreadable")}
        registry = json.loads((tree / "data/eval/pii_registry.json").read_text(encoding="utf-8"))["strings"]
        nb_errors = nb_unexecuted = 0
        for r in rels:
            p = tree / r
            try:
                txt = member_text(p)
            except Exception:  # noqa: BLE001 - reported as a failure, never skipped silently
                hits["unreadable"].append(r)
                continue
            if key and key in txt:
                hits["key_value"].append(r)
            if p.suffix.lower() in BINARY:
                continue
            if SECRET_GATE_RE.search(txt) or KEY_SHAPED.search(txt):
                hits["secret_prefix"].append(r)
            if local_identifier_hits(txt, user):
                hits["local_path_or_username"].append(r)
            if scan_text(r, txt):
                hits["jargon"].append(r)
            low = txt.lower()
            if any(b in low for b in BANNED_ANYWHERE) and r not in ("scripts/validate_package.py",):
                hits["banned_word"].append(r)
            if BANNED_EXCEPT_EJ in low and not r.startswith("docs/Engineering_Justification."):
                hits["framework_word_outside_EJ"].append(r)
            # PII: everything a run wrote (evidence incl. runtime), the docs and the notebook outputs; data/ and tests/ hold
            # the synthetic PII inputs on purpose and are not scanned
            if r.startswith(("evidence/", "docs/")) or r.endswith(".ipynb"):
                scan = txt
                if r.endswith(".ipynb"):
                    scan, e, u = notebook_report(p)
                    nb_errors += e
                    nb_unexecuted += u
                kinds = [m.kind for m in find_pii(scan)]
                if r.startswith("docs/"):  # the docs name the fictional personas on purpose (Problem_Framing §1)
                    kinds = [k for k in kinds if k != "name"]
                if kinds or any(s in scan for s in registry):
                    hits["pii"].append(r)
        res["checks"]["no_api_key_value"] = not hits["key_value"]
        res["checks"]["key_compared"] = bool(key)
        res["checks"]["no_secret_prefix_token"] = not hits["secret_prefix"]
        res["checks"]["no_local_path_or_username"] = not hits["local_path_or_username"]
        res["checks"]["no_process_jargon"] = not hits["jargon"]
        res["checks"]["no_banned_words"] = not hits["banned_word"]
        res["checks"]["framework_word_only_in_EJ"] = not hits["framework_word_outside_EJ"]
        res["checks"]["no_unredacted_pii"] = not hits["pii"]
        res["checks"]["all_members_readable"] = not hits["unreadable"]
        res["checks"]["notebook_no_errors"] = nb_errors == 0 and nb_unexecuted == 0
        pages = {}
        from pypdf import PdfReader
        for r in rels:
            if r.startswith("docs/") and r.endswith(".pdf"):
                try:
                    pages[r] = len(PdfReader(str(tree / r)).pages)
                except Exception:  # noqa: BLE001
                    pages[r] = 0
        res["checks"]["pdfs_open"] = all(n > 0 for n in pages.values())
        res["checks"]["problem_framing_1_to_2_pages"] = 1 <= pages.get("docs/Problem_Framing.pdf", 0) <= 2
        res["details"] = {"missing": missing, "excluded_paths": bad_paths[:20], "pdf_pages": pages,
                          "notebook_errors": nb_errors, "notebook_unexecuted": nb_unexecuted,
                          **{k: v[:20] for k, v in hits.items() if v}}
        res["counts"] = {k: len(v) for k, v in hits.items()}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    res["checks"]["temp_removed"] = not tmp.exists()
    res["passed"] = all(res["checks"].values())
    return res


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--zip", default=str(DEFAULT_ZIP))
    a = ap.parse_args(argv)
    res = validate(Path(a.zip))
    print(f"validate {res['zip']}: {res.get('files')} files")
    for k, v in res["checks"].items():
        print(f"  {'PASS' if v else 'FAIL'}  {k}")
    print("  hit counts (files):", res.get("counts"))
    for k, v in res["details"].items():
        if v and k not in ("pdf_pages",):
            print(f"  {k}: {v}")
    print("  pdf pages:", res["details"].get("pdf_pages"))
    print("OVERALL:", "PASS" if res["passed"] else "FAIL")
    return 0 if res["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
