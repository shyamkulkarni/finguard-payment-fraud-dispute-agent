"""Build the PDF version of every deliverable in docs/ (Markdown -> HTML -> PDF with xhtml2pdf), then re-open each PDF with
pypdf and check that it has pages and that every table's header row survived into the PDF text.

Usage: .venv/bin/python scripts/build_docs.py [--only Evaluation_Report]
Writes docs/<name>.pdf (and docs/_html/<name>.html is NOT kept; HTML is built in memory) and prints a check table.
"""
import _bootstrap  # noqa: F401
import argparse
import html
import json
import re
import sys
import textwrap
from pathlib import Path

import markdown
from matplotlib import get_data_path
from pypdf import PdfReader
from xhtml2pdf import pisa

from finguard.config import ROOT

DOCS = ROOT / "docs"
DELIVERABLES = ["Problem_Framing", "Demo_Script", "Prompt_Comparison", "Evaluation_Report", "Engineering_Justification",
                "Safety_Ethics_Review"]
FONT_DIR = Path(get_data_path()) / "fonts" / "ttf"  # DejaVu ships with matplotlib (pinned in requirements.txt): has ₹ → ≤ ✓
EMOJI = {"✅": "✓", "❌": "✗", "👎": "[thumbs-down]", "👍": "[thumbs-up]", "⚠️": "!", "⚠": "!"}
CODE_WRAP = 105
DOC_CSS = {"Problem_Framing": "body { font-size: 8.1pt; line-height: 1.22; } td, th { font-size: 7.3pt; padding: 1.5pt 3pt; } "
                              "h2 { margin: 6pt 0 2pt 0; }"}  # the brief asks for 1-2 pages

CSS = f"""
@font-face {{ font-family: DejaVu; src: url('{FONT_DIR / "DejaVuSans.ttf"}'); }}
@font-face {{ font-family: DejaVu; font-weight: bold; src: url('{FONT_DIR / "DejaVuSans-Bold.ttf"}'); }}
@font-face {{ font-family: DejaVu; font-style: italic; src: url('{FONT_DIR / "DejaVuSans-Oblique.ttf"}'); }}
@font-face {{ font-family: DejaVuMono; src: url('{FONT_DIR / "DejaVuSansMono.ttf"}'); }}
@page {{ size: a4 portrait; margin: 1.6cm 1.5cm 1.6cm 1.5cm;
        @frame footer {{ -pdf-frame-content: footer; bottom: 0.6cm; margin-left: 1.5cm; margin-right: 1.5cm; height: 0.6cm; }} }}
body {{ font-family: DejaVu; font-size: 8.6pt; line-height: 1.3; color: #1d1d1d; }}
h1 {{ font-size: 15pt; color: #23406e; margin: 0 0 4pt 0; }}
h2 {{ font-size: 11.5pt; color: #23406e; margin: 9pt 0 3pt 0; border-bottom: 0.5pt solid #9fb3d1; }}
h3 {{ font-size: 9.8pt; color: #23406e; margin: 7pt 0 2pt 0; }}
h4 {{ font-size: 9pt; margin: 5pt 0 2pt 0; }}
p {{ margin: 2pt 0 4pt 0; }}
table {{ border: 0.5pt solid #8a8a8a; margin: 3pt 0 6pt 0; }}
th {{ background-color: #dfe7f3; font-weight: bold; border: 0.5pt solid #8a8a8a; padding: 2pt 3pt; font-size: 7.6pt;
      text-align: left; vertical-align: top; }}
td {{ border: 0.5pt solid #8a8a8a; padding: 2pt 3pt; font-size: 7.6pt; vertical-align: top; }}
code {{ font-family: DejaVuMono; font-size: 7.4pt; color: #7a2b12; }}
pre {{ font-family: DejaVuMono; font-size: 6.9pt; background-color: #f4f4f4; border: 0.5pt solid #cccccc; padding: 4pt;
       margin: 3pt 0 6pt 0; color: #222222; }}
blockquote {{ margin: 3pt 0 5pt 8pt; padding: 2pt 6pt; border-left: 2pt solid #9fb3d1; color: #333333; background-color: #f8fafd; }}
img {{ margin: 4pt 0; }}
ul, ol {{ margin: 2pt 0 4pt 0; }}
li {{ margin: 0 0 1pt 0; }}
.mermaid-note {{ font-size: 7.2pt; color: #555555; }}
#footer {{ font-size: 7pt; color: #777777; text-align: center; }}
"""


def _wrap_code(code: str) -> str:
    out = []
    for line in code.splitlines():
        if len(line) <= CODE_WRAP:
            out.append(line)
        else:
            out.extend(textwrap.wrap(line, CODE_WRAP, subsequent_indent="  ", break_long_words=True, break_on_hyphens=False)
                       or [""])
    return "\n".join(out)


def preprocess(md_text: str) -> str:
    for k, v in EMOJI.items():
        md_text = md_text.replace(k, v)

    def code_block(m: re.Match) -> str:
        lang, body, img = (m.group(1) or "").strip(), m.group(2), m.group(3)
        if lang == "mermaid" and img:  # a rendered PNG follows: the PDF shows the image, the .md keeps the Mermaid source
            return ('\n<p class="mermaid-note">Rendered from the Mermaid / Graphviz source kept in the Markdown version of '
                    'this document.</p>\n\n' + img + "\n")
        note = ""
        if lang == "mermaid":
            note = '<p class="mermaid-note">Mermaid source (renders on GitHub / VS Code).</p>\n'
        return f"\n{note}<pre>{html.escape(_wrap_code(body.rstrip()))}</pre>\n" + (("\n" + img + "\n") if img else "")
    # fenced blocks are turned into <pre> here so long lines can be wrapped (xhtml2pdf does not wrap <pre>)
    md_text = re.sub(r"^```([\w-]*)[ \t]*\n(.*?)^```[ \t]*$(?:\s*\n(!\[[^\]]*\]\([^)]+\)))?", code_block, md_text,
                     flags=re.S | re.M)
    # python-markdown needs a blank line before a list that follows a paragraph line
    out, in_pre = [], False
    for line in md_text.split("\n"):
        if "<pre>" in line:
            in_pre = True
        is_item = re.match(r"^\s{0,3}(?:[-*+]|\d+\.)\s+\S", line)
        prev = out[-1] if out else ""
        if (not in_pre and is_item and prev.strip() and not re.match(r"^\s*(?:[-*+]|\d+\.)\s+", prev)
                and not prev.startswith(("|", " ", "\t", ">"))):
            out.append("")
        out.append(line)
        if "</pre>" in line:
            in_pre = False
    return "\n".join(out)


def md_to_html(name: str) -> str:
    src = (DOCS / f"{name}.md").read_text(encoding="utf-8")
    body = markdown.markdown(preprocess(src), extensions=["tables", "sane_lists"], output_format="html")
    body = body.replace("<table>", '<table repeat="1" width="100%">')
    body = re.sub(r'<img alt="([^"]*)" src="([^"]+)"\s*/?>', _sized_img, body)
    body = re.sub(r"<table[^>]*>.*?</table>", _col_widths, body, flags=re.S)
    css = CSS + DOC_CSS.get(name, "")
    return (f"<html><head><meta charset='utf-8'><style>{css}</style></head><body>"
            f"<div id='footer'>FinGuard capstone — Shyam Sunder Kulkarni — {name.replace('_', ' ')} — page "
            f"<pdf:pagenumber> of <pdf:pagecount></div>{body}</body></html>")


MAX_W_PT, MAX_H_PT = 505.0, 640.0  # A4 frame minus margins


def _col_widths(m: re.Match) -> str:
    """xhtml2pdf splits columns evenly; give each column a width proportional to its text (sqrt-damped, min 8%)."""
    table = m.group(0)
    rows = re.findall(r"<tr>(.*?)</tr>", table, flags=re.S)
    lengths: list[list[int]] = []
    longest: list[list[int]] = []  # longest unbreakable token per cell (xhtml2pdf cannot break inside a word)
    for row in rows:
        cells = [html.unescape(re.sub(r"<[^>]+>", "", c)) for c in re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", row, flags=re.S)]
        lengths.append([len(c) for c in cells])
        longest.append([max((len(w) for w in re.split(r"[\s/]+", c)), default=0) for c in cells])
    if not lengths or not lengths[0]:
        return table
    ncol = len(lengths[0])
    # long paths in table cells: allow a line break after "/" (xhtml2pdf never breaks inside a word)
    table = re.sub(r"<code>([^<]{22,})</code>", lambda c: "<code>" + c.group(1).replace("/", "/ ") + "</code>", table)
    longest = [[min(x, 22) for x in r] for r in longest]
    avg = [sum(r[i] for r in lengths if i < len(r)) / len(lengths) for i in range(ncol)]
    floor = [max([8.0] + [0.95 * r[i] + 1.5 for r in longest if i < len(r)]) for i in range(ncol)]  # ≈ % of frame per char
    weights = [max(a, 4) ** 0.5 for a in avg]
    pct = [max(floor[i], 100 * w / sum(weights)) for i, w in enumerate(weights)]
    pct = [p * 100 / sum(pct) for p in pct]
    it = iter(pct)
    first_row_end = table.index("</tr>")
    head, rest = table[:first_row_end], table[first_row_end:]
    head = re.sub(r"<th(?=[ >])", lambda _: f'<th width="{next(it, 10):.0f}%"', head)
    return head + rest


def _sized_img(m: re.Match) -> str:
    """xhtml2pdf does not scale images to the frame: give each one an explicit size that fits the page."""
    from PIL import Image
    alt, src = m.group(1), m.group(2)
    path = Path(link_callback(src, ""))
    try:
        with Image.open(path) as im:
            w, h = im.size
    except OSError:
        return m.group(0)
    scale = min(MAX_W_PT / w, MAX_H_PT / h, 0.5)  # 150-dpi renders → ≤ 0.5 pt per pixel
    return f'<img alt="{alt}" src="{src}" width="{w * scale:.0f}" height="{h * scale:.0f}"/>'


def link_callback(uri: str, rel: str) -> str:
    if uri.startswith(("http://", "https://")):
        return uri
    p = Path(uri)
    if not p.is_absolute():
        p = (DOCS / uri).resolve()
    return str(p)


def table_headers(name: str) -> list[list[str]]:
    """Header cells of every Markdown table (plain text, as they should appear in the PDF)."""
    heads, lines = [], (DOCS / f"{name}.md").read_text(encoding="utf-8").splitlines()
    for i, line in enumerate(lines[:-1]):
        if line.strip().startswith("|") and re.match(r"^\s*\|?\s*:?-{3,}", lines[i + 1]):
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            plain = [re.sub(r"[*`]|\[([^\]]*)\]\([^)]*\)", lambda m: m.group(1) or "", c).strip() for c in cells]
            for k, v in EMOJI.items():
                plain = [p.replace(k, v) for p in plain]
            heads.append([p for p in plain if p])
            if i + 2 < len(lines) and lines[i + 2].strip().startswith("|"):  # first body row: first 20 chars of each cell
                body = [c.strip() for c in lines[i + 2].strip().strip("|").split("|")]
                body = [re.sub(r"[*`]|\[([^\]]*)\]\([^)]*\)", lambda m: m.group(1) or "", c).strip() for c in body]
                for k, v in EMOJI.items():
                    body = [b.replace(k, v) for b in body]
                heads[-1] = heads[-1] + [b[:20] for b in body if b]
    return heads


def _norm(s: str) -> str:
    return re.sub(r"\s+", "", s).lower()


def verify(name: str) -> dict:
    reader = PdfReader(str(DOCS / f"{name}.pdf"))
    text = _norm("".join(page.extract_text() or "" for page in reader.pages))
    heads = table_headers(name)
    missing = []
    for h in heads:
        miss = [c for c in h if _norm(c) not in text]
        if miss:
            missing.append({"header": h, "missing_cells": miss})
    images = sum(len(page.images) for page in reader.pages)
    return {"doc": name, "pages": len(reader.pages), "tables_in_md": len(heads), "tables_with_header_and_first_row_in_pdf": len(heads) - len(missing),
            "missing": missing, "images": images, "ok": len(reader.pages) > 0 and not missing}


def build(name: str) -> None:
    out = DOCS / f"{name}.pdf"
    with out.open("wb") as fh:
        status = pisa.CreatePDF(md_to_html(name), dest=fh, link_callback=link_callback, encoding="utf-8")
    if status.err:
        raise RuntimeError(f"xhtml2pdf reported {status.err} error(s) for {name}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="")
    args = ap.parse_args()
    names = [n for n in DELIVERABLES if (not args.only or n == args.only) and (DOCS / f"{n}.md").exists()]
    results = []
    for n in names:
        build(n)
        results.append(verify(n))
    print("| doc | pages | tables (md) | tables whose header cells + first-row cells are in the PDF text | embedded images | ok |")
    print("|---|---|---|---|---|---|")
    for r in results:
        print(f"| {r['doc']} | {r['pages']} | {r['tables_in_md']} | {r['tables_with_header_and_first_row_in_pdf']} | {r['images']} | {r['ok']} |")
        for m in r["missing"]:
            print("   missing:", json.dumps(m, ensure_ascii=False))
    return 0 if all(r["ok"] for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
