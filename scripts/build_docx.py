"""Build docs/Evaluation_Report.docx from docs/Evaluation_Report.md with python-docx (headings, paragraphs, bullet and numbered
lists, tables, code blocks, block quotes; inline **bold** and `code`).

Usage: .venv/bin/python scripts/build_docx.py
"""
import _bootstrap  # noqa: F401
import re
import sys

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.shared import Pt, RGBColor

from finguard.config import ROOT

SRC = ROOT / "docs" / "Evaluation_Report.md"
OUT = ROOT / "docs" / "Evaluation_Report.docx"
EMOJI = {"✅": "✓", "❌": "✗", "👎": "[thumbs-down]", "👍": "[thumbs-up]"}
INLINE = re.compile(r"(\*\*[^*]+\*\*|`[^`]+`|\[[^\]]+\]\([^)]+\)|\*[^*\s][^*]*\*)")


def add_inline(par, text: str, size: float = 9.5) -> None:
    for k, v in EMOJI.items():
        text = text.replace(k, v)
    for part in INLINE.split(text):
        if not part:
            continue
        if part.startswith("**") and part.endswith("**"):
            run = par.add_run(part[2:-2])
            run.bold = True
        elif part.startswith("`") and part.endswith("`"):
            run = par.add_run(part[1:-1])
            run.font.name = "Courier New"
            run.font.color.rgb = RGBColor(0x7A, 0x2B, 0x12)
        elif part.startswith("[") and "](" in part:
            run = par.add_run(part[1:part.index("](")])
            run.underline = True
        elif part.startswith("*") and part.endswith("*") and len(part) > 2:
            run = par.add_run(part[1:-1])
            run.italic = True
        else:
            run = par.add_run(part)
        run.font.size = Pt(size)


def cells(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def build() -> dict:
    doc = Document()
    doc.styles["Normal"].font.name = "Calibri"
    doc.styles["Normal"].font.size = Pt(9.5)
    lines = SRC.read_text(encoding="utf-8").splitlines()
    i, n_tables, n_code = 0, 0, 0
    while i < len(lines):
        line = lines[i]
        if line.startswith("```"):
            j = i + 1
            while j < len(lines) and not lines[j].startswith("```"):
                j += 1
            par = doc.add_paragraph()
            run = par.add_run("\n".join(lines[i + 1:j]))
            run.font.name = "Courier New"
            run.font.size = Pt(7.5)
            n_code += 1
            i = j + 1
            continue
        if line.startswith("|") and i + 1 < len(lines) and re.match(r"^\|?\s*:?-{3,}", lines[i + 1]):
            head = cells(line)
            body = []
            j = i + 2
            while j < len(lines) and lines[j].startswith("|"):
                body.append(cells(lines[j]))
                j += 1
            table = doc.add_table(rows=1 + len(body), cols=len(head))
            table.style = "Table Grid"
            table.alignment = WD_TABLE_ALIGNMENT.CENTER
            for r, row in enumerate([head] + body):
                for c in range(len(head)):
                    cell = table.cell(r, c)
                    cell.text = ""
                    add_inline(cell.paragraphs[0], row[c] if c < len(row) else "", 8)
                    if r == 0:
                        for run in cell.paragraphs[0].runs:
                            run.bold = True
            n_tables += 1
            i = j
            continue
        m = re.match(r"^(#{1,4})\s+(.*)", line)
        if m:
            doc.add_heading(m.group(2).replace("**", ""), level=min(len(m.group(1)) - 1, 3) if len(m.group(1)) > 1 else 0)
        elif re.match(r"^\s*[-*]\s+", line):
            add_inline(doc.add_paragraph(style="List Bullet"), re.sub(r"^\s*[-*]\s+", "", line))
        elif re.match(r"^\s*\d+\.\s+", line):
            add_inline(doc.add_paragraph(style="List Number"), re.sub(r"^\s*\d+\.\s+", "", line))
        elif line.startswith(">"):
            par = doc.add_paragraph()
            add_inline(par, line.lstrip("> ").strip(), 9)
            par.paragraph_format.left_indent = Pt(14)
        elif line.strip():
            # continuation lines of a bullet are appended to the previous paragraph
            if line.startswith("  ") and doc.paragraphs and doc.paragraphs[-1].style.name.startswith("List"):
                add_inline(doc.paragraphs[-1], " " + line.strip())
            else:
                add_inline(doc.add_paragraph(), line.strip())
        i += 1
    doc.save(OUT)
    return {"tables": n_tables, "code_blocks": n_code}


def main() -> int:
    stats = build()
    check = Document(OUT)
    print(f"wrote {OUT.relative_to(ROOT)}: {len(check.paragraphs)} paragraphs, {len(check.tables)} tables "
          f"(source tables {stats['tables']}), {stats['code_blocks']} code blocks")
    return 0 if len(check.tables) == stats["tables"] and stats["tables"] > 0 else 1


if __name__ == "__main__":
    sys.exit(main())
