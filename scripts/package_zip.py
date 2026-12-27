"""Build Capstone_Project_ShyamSunderKulkarni.zip from the project root.

Included: src/, scripts/, tests/, data/, docs/, evidence/, the executed notebook, README.md, requirements.txt, pyproject.toml,
.env.example. Excluded (scripts/zip_excludes.txt + caches): .env, .venv/, vectorstore/ (rebuilt by ingest), var/, __pycache__/,
.pytest_cache/, .ipynb_checkpoints/, .agents/, *.zip, the assignment PDF, .DS_Store, *.pyc, backup/, and the bulky history of
intermediate evaluation iterations (only their metrics.json + report.md ship). After writing, the zip is checked by
scripts/validate_package.py (key, secret prefix, local paths / username, process labels, banned words, PII, PDFs, notebook).

Usage: .venv/bin/python scripts/package_zip.py [--out PATH] [--no-validate]
"""
import _bootstrap  # noqa: F401
import argparse
import fnmatch
import sys
import zipfile
from pathlib import Path

from finguard.config import ROOT

ZIP = ROOT / "Capstone_Project_ShyamSunderKulkarni.zip"
ARC_ROOT = "Capstone_Project_ShyamSunderKulkarni"
INCLUDE_DIRS = ["src", "scripts", "tests", "data", "docs", "evidence"]
INCLUDE_FILES = ["Capstone_Project_ShyamSunderKulkarni.ipynb", "README.md", "requirements.txt", "pyproject.toml", ".env.example"]
EXTRA_EXCLUDES = [".DS_Store", "*.pyc", ".ipynb_checkpoints/"]


def excludes() -> list[str]:
    lines = (ROOT / "scripts" / "zip_excludes.txt").read_text(encoding="utf-8").splitlines()
    return [x.strip() for x in lines if x.strip() and not x.startswith("#")] + EXTRA_EXCLUDES


def excluded(rel: str, patterns: list[str]) -> bool:
    parts = rel.split("/")
    for pat in patterns:
        if pat.endswith("/"):
            if pat.rstrip("/") in parts[:-1] or pat.rstrip("/") in parts:
                return True
        elif any(fnmatch.fnmatch(p, pat) for p in parts) or fnmatch.fnmatch(rel, pat):
            return True
    return False


def collect() -> list[str]:
    pats = excludes()
    files = []
    for d in INCLUDE_DIRS:
        for p in sorted((ROOT / d).rglob("*")):
            if p.is_file() and not p.is_symlink():
                rel = p.relative_to(ROOT).as_posix()
                if not excluded(rel, pats):
                    files.append(rel)
    for f in INCLUDE_FILES:
        if not (ROOT / f).is_file():
            raise SystemExit(f"missing required file: {f}")
        files.append(f)
    return files


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ZIP), help="zip path (default: the submission zip in the project root)")
    ap.add_argument("--no-validate", action="store_true", help="skip scripts/validate_package.py")
    a = ap.parse_args(argv)
    out = Path(a.out)
    files = collect()
    if out.exists():
        out.unlink()
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for rel in files:
            z.write(ROOT / rel, f"{ARC_ROOT}/{rel}")
    with zipfile.ZipFile(out) as z:
        bad = z.testzip()
        n = len(z.namelist())
    top = {}
    for rel in files:
        k = rel.split("/")[0] if "/" in rel else rel
        top[k] = top.get(k, 0) + 1
    print(f"wrote {out.name}: {n} files, {out.stat().st_size / 1e6:.1f} MB, integrity {'OK' if bad is None else 'BAD: ' + bad}")
    for k, v in sorted(top.items()):
        print(f"  {k}: {v}")
    if bad is not None:
        return 1
    if a.no_validate:
        return 0
    import validate_package
    return validate_package.main(["--zip", str(out)])


if __name__ == "__main__":
    sys.exit(main())
