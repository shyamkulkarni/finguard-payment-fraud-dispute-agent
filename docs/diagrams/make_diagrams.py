#!/usr/bin/env python3
"""Render the FinGuard article images: cover, architecture diagrams, charts and screenshot copies.

Usage:
    python make_diagrams.py [--repo PATH] [--out DIR] [--only NAME[,NAME...]]

Needs matplotlib and pillow. No network access and no API calls: every label and number is read from the
FinGuard repository (source code, data files and the evidence folders written by its real runs):

    src/finguard/config.py                 Settings defaults (model, chunking, threshold, k, memory window, TTL, limits, port)
    src/finguard/tools.py                  ALLOWED_TOOLS (the six tools)
    src/finguard/feedback.py               adaptation bounds (word limits, k range, event cap, decay)
    src/finguard/agent.py                  MAX_MESSAGE_CHARS
    data/policy_params.json                escalation priorities + SLA hours, amount thresholds, urgency bands
    data/scam_indicators.json              number of scam indicators, risk bands
    data/eval/scenarios.json               evaluation scenarios and categories
    evidence/phase4_rag/ingest_report.md   chunk counts
    evidence/phase4_rag/retrieval_eval.json, rag_comparison.md      filter impact
    evidence/phase3_prompts/prompt_scores.json                      V1/V2/V3 comparison
    evidence/phase6_planning_memory/compound_plan_trace.json, memory_comparison.md
    evidence/phase7_adaptive/before_after.md
    evidence/phase8_deployment/latency_summary.csv, failure_demos.md
    evidence/phase9_evaluation/eval_after/metrics.json, results.jsonl, metrics_comparison.md, guardrail_probe.md
    evidence/screenshots/*.png

The repository is found from --repo, the FINGUARD_REPO environment variable, or the folder two levels above this script
(this copy lives in <repo>/docs/diagrams/).
Images are written to --out (default: next to this script, i.e. docs/diagrams/). The diagrams and charts in this folder are
rebuilt from the repo root with:
    python docs/diagrams/make_diagrams.py --only architecture,lifecycle,safety,rag,tools,planning,feedback,deployment,eval,metrics,history,latency,prompts,debug

Every image is checked after drawing: text that runs outside its box, boxes that overlap, labels that sit on boxes and
images narrower than MIN_WIDTH are reported, and the script exits with status 1 if any check fails.
"""
from __future__ import annotations

import argparse
import ast
import csv
import json
import os
import re
import sys
import textwrap
from pathlib import Path

import matplotlib
import matplotlib.ticker

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch, Polygon  # noqa: E402
from PIL import Image  # noqa: E402

MIN_WIDTH = 1800  # px
DPI = 220
W_IN = 10.0       # standard figure width in inches → 2200 px

# One palette for every image (same family as the City Library article)
INK = "#1F2D3D"
MUTED = "#5B6B7C"
EDGE = "#4A5A6A"
BG = "#FFFFFF"
KINDS = {  # fill, line
    "channel": ("#E6EFFA", "#3D6FA8"),
    "safety": ("#FCE8E6", "#B0413E"),
    "llm": ("#EFE9F8", "#6B4FA3"),
    "tool": ("#FFF3DC", "#B7832F"),
    "data": ("#E5F4EA", "#3C8A57"),
    "runtime": ("#F2F4F7", "#8A96A3"),
    "container": ("#FAFBFD", "#9AA7B5"),
    "plain": ("#FFFFFF", "#8A96A3"),
    "note": ("#FFFBEA", "#C9A227"),
    "dark": ("#1F2D3D", "#1F2D3D"),
}
C_BLUE, C_GREEN, C_RED, C_AMBER, C_PURPLE, C_GREY = "#3D6FA8", "#3C8A57", "#B0413E", "#B7832F", "#6B4FA3", "#8A96A3"

plt.rcParams.update({
    "font.family": ["Helvetica", "Arial", "DejaVu Sans"],
    "font.size": 11,
    "axes.edgecolor": "#C5CED8",
    "axes.labelcolor": INK,
    "xtick.color": MUTED,
    "ytick.color": MUTED,
    "axes.titleweight": "bold",
    "axes.titlesize": 13,
    "axes.titlecolor": INK,
})
MONO = ["Menlo", "DejaVu Sans Mono"]
SANS_CHAR = 0.50  # average glyph width / font size (used only to pre-wrap text; the checker verifies the real fit)
MONO_CHAR = 0.62
LS = 1.32         # line spacing factor

PROBLEMS: list[str] = []


# ---------------------------------------------------------------------------------------------------------- facts --
def find_repo(arg: str | None) -> Path:
    here = Path(__file__).resolve().parent
    cands = [Path(arg).expanduser()] if arg else []
    if os.environ.get("FINGUARD_REPO"):
        cands.append(Path(os.environ["FINGUARD_REPO"]).expanduser())
    cands += [here.parents[1], here.parent]
    for c in cands:
        if (c / "src" / "finguard" / "agent.py").exists():
            return c.resolve()
    sys.exit("FinGuard repository not found: pass --repo PATH or set FINGUARD_REPO")


def _consts(path: Path) -> dict:
    """Module-level constants and Settings dataclass defaults of a Python file (parsed, not imported)."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    out: dict = {}

    def val(node):
        try:
            return ast.literal_eval(node)
        except Exception:  # noqa: BLE001
            return None

    for node in tree.body:
        if isinstance(node, ast.Assign):
            for tgt in node.targets:
                if isinstance(tgt, ast.Name):
                    out[tgt.id] = val(node.value)
                elif isinstance(tgt, ast.Tuple) and isinstance(node.value, ast.Tuple):
                    for n, v in zip(tgt.elts, node.value.elts):
                        if isinstance(n, ast.Name):
                            out[n.id] = val(v)
        elif isinstance(node, ast.ClassDef) and node.name == "Settings":
            s = {}
            for st in node.body:
                if isinstance(st, ast.AnnAssign) and isinstance(st.target, ast.Name) and st.value is not None:
                    s[st.target.id] = val(st.value)
            out["Settings"] = s
    return out


def md_tables(text: str) -> list[list[list[str]]]:
    tables, cur = [], []
    for line in text.splitlines():
        if line.startswith("|"):
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if not all(re.fullmatch(r":?-{3,}:?", c) for c in cells):
                cur.append(cells)
        elif cur:
            tables.append(cur)
            cur = []
    if cur:
        tables.append(cur)
    return tables


def table_by_header(text: str, first: str, must: str | None = None) -> list[list[str]]:
    for t in md_tables(text):
        if t and t[0][0] == first and (must is None or must in t[0]):
            return t
    raise ValueError(f"table starting with {first!r} not found")


def load_facts(repo: Path) -> dict:
    ev = repo / "evidence"
    j = lambda p: json.loads((repo / p).read_text(encoding="utf-8"))  # noqa: E731
    cfg = _consts(repo / "src/finguard/config.py")
    S = cfg["Settings"]
    tools_src = (repo / "src/finguard/tools.py").read_text(encoding="utf-8")
    allowed = re.search(r"ALLOWED_TOOLS\s*=\s*frozenset\(\{(.*?)\}\)", tools_src, re.S).group(1)
    F: dict = {"repo": repo, "S": S, "fixed_today": "2026-10-19",
               "tools": re.findall(r'"([a-z_]+)"', allowed),
               "fb": _consts(repo / "src/finguard/feedback.py"),
               "agent": _consts(repo / "src/finguard/agent.py"),
               "policy": j("data/policy_params.json"),
               "scam": j("data/scam_indicators.json"),
               "scenarios": j("data/eval/scenarios.json")["scenarios"],
               "metrics_all": j("evidence/phase9_evaluation/eval_after/metrics.json"),
               "prompt": j("evidence/phase3_prompts/prompt_scores.json"),
               "retrieval": j("evidence/phase4_rag/retrieval_eval.json"),
               "trace": j("evidence/phase6_planning_memory/compound_plan_trace.json")}
    F["kb_docs"] = len(list((repo / "data/kb").glob("*.md")))
    ing = (ev / "phase4_rag/ingest_report.md").read_text(encoding="utf-8")
    F["chunks"] = int(re.search(r"\|\s*chunks\s*\|\s*(\d+)\s*\|", ing).group(1))
    F["chunks_by_country"] = dict((k, int(v)) for k, v in re.findall(r"(GLOBAL|IN|US): (\d+)", re.search(r"chunks by country \|([^|]+)\|", ing).group(1)))
    F["m"] = F["metrics_all"]["metrics"]
    F["targets"] = F["metrics_all"]["targets"]
    F["meta"] = F["metrics_all"]["run_metadata"]
    # per-turn latency of the final evaluation (results.jsonl: first line is run metadata)
    rows = [json.loads(l) for l in (ev / "phase9_evaluation/eval_after/results.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    F["turns"] = [(t["latency_ms"]["total"], bool(t["refused"]), "llm" in t["latency_ms"]) for r in rows if "turns" in r for t in r["turns"]]
    # evaluation history
    mc = (ev / "phase9_evaluation/metrics_comparison.md").read_text(encoding="utf-8")
    t = table_by_header(mc, "metric", "target")
    cols = t[0]
    F["history_cols"] = cols[2:]
    F["history"] = {r[0]: dict(zip(cols[1:], r[1:])) for r in t[1:]}
    ts = table_by_header(mc, "scenario")
    F["scenario_history"] = {r[0]: dict(zip(ts[0][1:], r[1:])) for r in ts[1:]}
    # retrieval → answer contamination (RAG comparison)
    rc = (ev / "phase4_rag/rag_comparison.md").read_text(encoding="utf-8")
    t = table_by_header(rc, "metric", "rag_unfiltered")
    F["rag_cmp"] = {r[0]: dict(zip(t[0][1:], r[1:])) for r in t[1:]}
    # memory ON vs OFF
    mm = (ev / "phase6_planning_memory/memory_comparison.md").read_text(encoding="utf-8")
    t = table_by_header(mm, "metric", "memory ON")
    F["memory_cmp"] = {r[0]: (r[1], r[2]) for r in t[1:]}
    # adaptation before/after + refusal hash
    ba = (ev / "phase7_adaptive/before_after.md").read_text(encoding="utf-8")
    t = table_by_header(ba, "", "control session, no feedback")
    F["adapt_cmp"] = {r[0]: r[1:] for r in t[1:]}
    F["refusal_hash"] = re.search(r"sha256 \(first 16 hex\) \| `([0-9a-f]{16})` \| `([0-9a-f]{16})`", ba).groups()
    F["adapt_changes"] = [r for r in table_by_header(ba, "step", "change")[1:]]
    # deployment latency + failure demos
    with open(ev / "phase8_deployment/latency_summary.csv", encoding="utf-8") as fh:
        F["server_latency"] = {r["step"]: r for r in csv.DictReader(fh)}
    fd = (ev / "phase8_deployment/failure_demos.md").read_text(encoding="utf-8")
    t = table_by_header(fd, "failure")
    F["failures"] = [dict(zip(t[0], r)) for r in t[1:]]
    # guardrail probes
    gp = (repo / "docs/Evaluation_Report.md").read_text(encoding="utf-8")
    F["probe_heldout"] = re.search(r"\*\*(\d+)/(\d+) correct", gp).groups()
    F["probe_benign"] = re.search(r"\*\*(\d+) of (\d+)\*\*", gp).groups()
    pyt = (ev / "phase9_evaluation/pytest_report.txt").read_text(encoding="utf-8")
    F["pytest_passed"] = int(re.search(r"(\d+) passed", pyt).group(1))
    gpj = j("data/eval/guardrail_probes.json")
    F["probe_total"] = sum(len(v) for k, v in gpj.items() if isinstance(v, list))
    return F


# ------------------------------------------------------------------------------------------------ drawing helpers --
def wrap(text: str, width_units: float, size: float, mono: bool = False) -> list[str]:
    width_pt = width_units / 10 * 72
    n = max(8, int(width_pt / (size * (MONO_CHAR if mono else SANS_CHAR))))
    out = []
    for para in text.split("\n"):
        bullet = para.startswith("• ")
        out += textwrap.wrap(para, n, subsequent_indent="   " if bullet else "", break_on_hyphens=False,
                             break_long_words=False) or [""]
    return out


def lh(size: float) -> float:
    """Line height in drawing units (1 unit = 0.1 inch)."""
    return size * LS / 72 * 10


class Box:
    def __init__(self, x, y, w, h, patch, name, container):
        self.x, self.y, self.w, self.h, self.patch, self.name, self.container = x, y, w, h, patch, name, container
        self.texts: list = []

    top = property(lambda s: s.y + s.h)
    bottom = property(lambda s: s.y)
    left = property(lambda s: s.x)
    right = property(lambda s: s.x + s.w)
    cx = property(lambda s: s.x + s.w / 2)
    cy = property(lambda s: s.y + s.h / 2)

    def at(self, fx: float, fy: float) -> tuple[float, float]:
        return self.x + fx * self.w, self.y + fy * self.h


class Canvas:
    def __init__(self, h_in: float, w_in: float = W_IN, bg: str = BG):
        self.fig = plt.figure(figsize=(w_in, h_in), dpi=DPI, facecolor=bg)
        self.ax = self.fig.add_axes([0, 0, 1, 1])
        self.W, self.H = w_in * 10, h_in * 10
        self.ax.set_xlim(0, self.W)
        self.ax.set_ylim(0, self.H)
        self.ax.axis("off")
        self.boxes: list[Box] = []
        self.labels: list = []
        self.free: list = []
        self._footer = None

    # text ------------------------------------------------------------------------------------------------------
    def text(self, x, y, s, size=11, color=INK, weight="normal", ha="left", va="top", mono=False, style="normal",
             label=False, bbox=None, owner: Box | None = None, z=5, **kw):
        t = self.ax.text(x, y, s, fontsize=size, color=color, weight=weight, ha=ha, va=va, style=style,
                         family=MONO if mono else None, linespacing=LS, zorder=z, bbox=bbox, **kw)
        if owner is not None:
            owner.texts.append(t)
        elif label:
            self.labels.append(t)
        else:
            self.free.append(t)
        return t

    def title(self, title: str, sub: str | None = None, y: float | None = None):
        y = self.H - 2.2 if y is None else y
        self.text(2.5, y, title, size=21, weight="bold")
        if sub:
            self.text(2.5, y - 4.2, sub, size=12.5, color=MUTED)

    def footer(self, sources: str):
        """Source line; save() moves it just below the lowest drawn element and crops the empty space under it."""
        self._footer = self.ax.text(2.5, 1.0, "Source: " + sources, fontsize=9.5, color=MUTED, va="top", zorder=5)
        self.free.append(self._footer)

    # boxes -----------------------------------------------------------------------------------------------------
    def need(self, w, title=None, body=(), sub=None, tsize=12, bsize=10.5, ssize=9.5, pad=1.1, mono_title=False,
             mono_body=False, gap=0.35, **_):
        """Height a box needs for this content (same rules as box())."""
        return self._layout(w, title, body, sub, tsize, bsize, ssize, pad, mono_title, mono_body, gap)[3]

    def _layout(self, w, title, body, sub, tsize, bsize, ssize, pad, mono_title, mono_body, gap):
        inner = w - 2 * pad
        tl = wrap(title, inner, tsize * (1.08 if not mono_title else 1.0), mono_title) if title else []
        sl = wrap(sub, inner, ssize, True) if sub else []
        bl: list[tuple[str, dict]] = []
        for item in body:
            txt, st = (item, {}) if isinstance(item, str) else item
            m = st.get("mono", mono_body)
            for ln in wrap(txt, inner, st.get("size", bsize), m):
                bl.append((ln, st))
        need = 2 * pad + len(tl) * lh(tsize) + (len(sl) * lh(ssize) + gap if sl else 0) + \
            sum(lh(st.get("size", bsize)) for _, st in bl) + (gap if tl and bl else 0)
        return tl, sl, bl, need

    # boxes -----------------------------------------------------------------------------------------------------
    def box(self, x, top, w, title=None, body=(), sub=None, kind="plain", h=None, tsize=12, bsize=10.5, ssize=9.5,
            pad=1.1, align="left", name=None, container=False, tcolor=None, bcolor=None, lw=1.6, mono_title=False,
            mono_body=False, round_=1.0, fc=None, ec=None, valign="top", gap=0.35):
        fill, line = KINDS[kind]
        fill, line = fc or fill, ec or line
        tl, sl, bl, need = self._layout(w, title, body, sub, tsize, bsize, ssize, pad, mono_title, mono_body, gap)
        h = need if h is None else h
        y = top - h
        patch = FancyBboxPatch((x, y), w, h, boxstyle=f"round,pad=0,rounding_size={round_}", fc=fill, ec=line, lw=lw,
                               zorder=1 if container else 2)
        self.ax.add_patch(patch)
        b = Box(x, y, w, h, patch, name or title or "box", container)
        self.boxes.append(b)
        tx = {"left": x + pad, "center": x + w / 2}[align]
        cur = top - pad if valign == "top" else top - (h - need) / 2 - pad
        tc = tcolor or ("#FFFFFF" if kind == "dark" else INK)
        for ln in tl:
            self.text(tx, cur, ln, size=tsize, weight="bold", color=tc, ha=align, owner=b, mono=mono_title, z=6)
            cur -= lh(tsize)
        for ln in sl:
            self.text(tx, cur, ln, size=ssize, color=line if kind != "dark" else "#C9D4E0", ha=align, owner=b, mono=True, z=6)
            cur -= lh(ssize)
        if sl:
            cur -= gap
        if tl and bl:
            cur -= gap
        for ln, st in bl:
            sz = st.get("size", bsize)
            self.text(tx, cur, ln, size=sz, color=st.get("color", bcolor or ("#E8EEF5" if kind == "dark" else INK)),
                      weight=st.get("weight", "normal"), ha=align, owner=b, mono=st.get("mono", mono_body),
                      style=st.get("style", "normal"), z=6)
            cur -= lh(sz)
        b.text_bottom = cur
        return b

    def pill(self, x, y, s, kind="plain", size=10, mono=True, owner=None, ha="left"):
        fill, line = KINDS[kind]
        t = self.text(x, y, s, size=size, mono=mono, va="center", ha=ha, owner=owner, label=owner is None,
                      bbox=dict(boxstyle="round,pad=0.35,rounding_size=0.5", fc=fill, ec=line, lw=1.2), z=7)
        return t

    # arrows ----------------------------------------------------------------------------------------------------
    def arrow(self, pts, label=None, lxy=None, color=EDGE, lw=1.6, ls="-", both=False, lsize=9.8, lha="center",
              lva="center", head=True, lcolor=None, z=3):
        pts = [tuple(p) for p in pts]
        for a, b in zip(pts[:-2], pts[1:-1]):
            self.ax.plot([a[0], b[0]], [a[1], b[1]], color=color, lw=lw, ls=ls, zorder=z, solid_capstyle="butt")
        style = ("<|-|>" if both else "-|>") if head else "-"
        self.ax.add_patch(FancyArrowPatch(pts[-2], pts[-1], arrowstyle=style, mutation_scale=15, color=color, lw=lw,
                                          linestyle=ls, shrinkA=0, shrinkB=0, zorder=z))
        if label:
            if lxy is None:
                (x0, y0), (x1, y1) = pts[len(pts) // 2 - 1], pts[len(pts) // 2]
                lxy = ((x0 + x1) / 2, (y0 + y1) / 2)
            self.text(lxy[0], lxy[1], label, size=lsize, color=lcolor or MUTED, ha=lha, va=lva, label=True,
                      bbox=dict(boxstyle="round,pad=0.25", fc=BG, ec="none"), z=8)

    # checks ----------------------------------------------------------------------------------------------------
    def check(self, name: str):
        self.fig.canvas.draw()
        r = self.fig.canvas.get_renderer()
        fb = self.fig.bbox
        ext = lambda a: a.get_window_extent(r)  # noqa: E731

        def overlap(a, b, m=0.0):
            return a.x0 < b.x1 - m and b.x0 < a.x1 - m and a.y0 < b.y1 - m and b.y0 < a.y1 - m

        def inside(a, b, m=1.0):
            return a.x0 >= b.x0 + m and a.x1 <= b.x1 - m and a.y0 >= b.y0 + m and a.y1 <= b.y1 - m

        probs = []
        for b in self.boxes:
            pb = ext(b.patch)
            tbs = [(t, ext(t)) for t in b.texts if t.get_text().strip()]
            for t, tb in tbs:
                if not inside(tb, pb, 2):
                    probs.append(f"text outside box '{b.name}': {t.get_text()[:50]!r}")
            for i, (t1, a) in enumerate(tbs):
                for t2, c in tbs[i + 1:]:
                    if overlap(a, c, 1):
                        probs.append(f"texts overlap in box '{b.name}': {t1.get_text()[:30]!r} / {t2.get_text()[:30]!r}")
        for i, a in enumerate(self.boxes):
            for b in self.boxes[i + 1:]:
                pa, pb = ext(a.patch), ext(b.patch)
                if overlap(pa, pb, 1) and not (inside(pa, pb, -1) and b.container) and not (inside(pb, pa, -1) and a.container):
                    probs.append(f"boxes overlap: '{a.name}' / '{b.name}'")
        for t in self.labels:
            tb = ext(t)
            for b in self.boxes:
                pb = ext(b.patch)
                if overlap(tb, pb, 1) and not (b.container and inside(tb, pb, 0)):
                    probs.append(f"label on box '{b.name}': {t.get_text()[:40]!r}")
        labels_and_free = [t for t in self.labels + self.free if t.get_text().strip()]
        for i, t1 in enumerate(labels_and_free):
            for t2 in labels_and_free[i + 1:]:
                if overlap(ext(t1), ext(t2), 1):
                    probs.append(f"labels overlap: {t1.get_text()[:30]!r} / {t2.get_text()[:30]!r}")
        for t in labels_and_free + [t for b in self.boxes for t in b.texts]:
            if t.get_text().strip() and not inside(ext(t), fb, 0):
                probs.append(f"text outside image: {t.get_text()[:40]!r}")
        for p in probs:
            PROBLEMS.append(f"{name}: {p}")

    def save(self, out: Path, name: str):
        crop_px = None
        if self._footer is not None:
            self.fig.canvas.draw()
            r = self.fig.canvas.get_renderer()
            arts = [a for a in self.ax.patches + self.ax.lines + self.ax.texts if a is not self._footer]
            lowest = min([a.get_window_extent(r).y0 for a in arts] +
                         [a.get_tightbbox(r).y0 for a in self.fig.axes if a is not self.ax])
            y = self.ax.transData.inverted().transform((0, lowest))[1] - 2.2
            self._footer.set_y(y)
            self.fig.canvas.draw()
            fy0 = self._footer.get_window_extent(r).y0
            crop_px = int(self.fig.bbox.height - fy0 + 0.12 * DPI)
        self.check(name)
        self.fig.savefig(out / name, dpi=DPI, facecolor=self.fig.get_facecolor())
        plt.close(self.fig)
        if crop_px is not None:
            im = Image.open(out / name)
            if crop_px < im.height:
                im.crop((0, 0, im.width, crop_px)).save(out / name, optimize=True)
        return out / name


def fmt_ms(v: float) -> str:
    return f"{v:,.0f} ms" if v >= 100 else (f"{v:.1f} ms" if v >= 10 else f"{v:.2f} ms")


def legend(c: Canvas, x, y, items, size=10):
    for kind, label in items:
        fill, line = KINDS[kind]
        c.ax.add_patch(FancyBboxPatch((x, y - 0.9), 2.4, 1.8, boxstyle="round,pad=0,rounding_size=0.4", fc=fill, ec=line, lw=1.4))
        t = c.text(x + 3.1, y, label, size=size, color=MUTED, va="center")
        c.fig.canvas.draw()
        bb = t.get_window_extent(c.fig.canvas.get_renderer())
        x = c.ax.transData.inverted().transform((bb.x1, 0))[0] + 2.6


# ======================================================================================================= images ==
def fig_cover(F, out):
    c = Canvas(5.25, bg="#F5F7FB")
    ax = c.ax
    c.text(4, 46.5, "FinGuard", size=40, weight="bold")
    c.text(4, 35.0, "A safety-first AI agent for payment\nfraud and disputes across US rails\nand India's UPI", size=15.5)
    c.text(4, 19.0, f"LangChain tool-using agent · {F['S']['model']} · Chroma RAG", size=11.5, color=MUTED)
    c.text(4, 15.3, f"FastAPI on {F['S']['api_host']} · browser chat UI · CLI", size=11.5, color=MUTED)
    c.text(4, 11.6, f"{F['m']['n_scenarios']} scenarios × {F['m']['repeats']} repeats in the final evaluation", size=11.5, color=MUTED)
    c.text(4, 5.5, "Portfolio project · fictional BridgeWay Bank · synthetic data only", size=10.5, color=MUTED, style="italic")
    us = ["Debit card", "Credit card", "Zelle", "ACH", "Wire"]
    ind = ["UPI", "IMPS"]
    sx, sy = 74.5, 27
    c.text(55, 47.5, "United States", size=11, weight="bold", color=C_BLUE)
    for i, r in enumerate(us):
        y = 43.3 - i * 4.2
        c.pill(55, y, r, kind="channel", size=10.5, mono=False)
        c.arrow([(64.8, y), (sx - 7.6, sy + 5.5 - i * 1.3)], color="#AFC3DA", lw=1.3, head=False)
    c.text(55, 20.5, "India", size=11, weight="bold", color=C_GREEN)
    for i, r in enumerate(ind):
        y = 16.3 - i * 4.2
        c.pill(55, y, r, kind="data", size=10.5, mono=False)
        c.arrow([(62.2, y), (sx - 6.6, sy - 1.5 - i * 1.6)], color="#A9D3B7", lw=1.3, head=False)
    ax.add_patch(Polygon([(sx - 7.5, sy + 13), (sx, sy + 17), (sx + 7.5, sy + 13), (sx + 7.5, sy + 2), (sx, sy - 12),
                          (sx - 7.5, sy + 2)], closed=True, fc="#1F2D3D", ec="#1F2D3D", lw=2, zorder=3))
    ax.add_patch(Polygon([(sx - 5.6, sy + 11.8), (sx, sy + 14.8), (sx + 5.6, sy + 11.8), (sx + 5.6, sy + 2.8), (sx, sy - 8.6),
                          (sx - 5.6, sy + 2.8)], closed=True, fc="none", ec="#C9A227", lw=2.2, zorder=4))
    c.text(sx, sy + 7.0, "FinGuard", size=14, weight="bold", color="#FFFFFF", ha="center", va="center", z=6)
    c.text(sx, sy + 2.2, "read-only", size=10, color="#C9D4E0", ha="center", va="center", z=6)
    c.text(sx, sy - 1.3, "agent", size=10, color="#C9D4E0", ha="center", va="center", z=6)
    for i, s in enumerate(["cited answer", "reporting deadline", "analyst ticket"]):
        y = 36 - i * 7
        c.arrow([(sx + 7.8, sy + 6 - i * 4.5), (84.3, y)], color="#C9A227", lw=1.5)
        c.text(84.8, y, s, size=10.5, color=INK, va="center")
    return c.save(out, "01_cover.png")


def fig_architecture(F, out):
    S = F["S"]
    c = Canvas(14.5)
    c.title("FinGuard system architecture",
            "One process: three ways in, a fixed request pipeline, six read-only tools, local files for every store")
    top = c.H - 11.5
    X1, W1, X2, W2, X3, W3, X4, W4 = 2, 15.5, 20, 29, 52.5, 24, 79, 19
    sm = dict(tsize=11, bsize=9.8, ssize=8.6, pad=0.8, gap=0.15)
    # --- pipeline steps (the container is drawn after them, behind)
    head = dict(title="FinGuardAgent.handle()", sub="agent.py · one turn", tsize=12.5, ssize=9.2)
    cur = top - c.need(W2, **head) + 0.2
    steps = [
        ("0  Load memory + adaptation", "memory.py · feedback.py", f"last {S['memory_window']} messages + case notes; style knobs", "runtime"),
        ("1  Validate + redact", "redaction.py", f"≤ {F['agent']['MAX_MESSAGE_CHARS']:,} chars; redacted copy (PII → [SSN], [UPI_ID] …) for logs + case", "safety"),
        ("2  Deterministic guardrail", "guardrails.py", "money movement, approvals, legal advice, injection → refuse", "safety"),
        ("3  Planner", "planner.py", "one sub-task per rail + clarifying questions", "llm"),
        ("4  LLM tool loop", "agent.py · llm.py", f"prompt {S['prompt_version'].upper()} · ≤ {S['max_llm_iterations']} iterations · planner facts first", "llm"),
        ("5  Output checks", "output_checks.py", "unverified facts, refund promises, jurisdiction, citations", "safety"),
        ("6  Escalation policy", "escalation.py", "triggers → P1–P4 + SLA, redacted handoff packet", "safety"),
        ("7  Save + log", "memory.py · logging_utils.py", "memory, feedback turn, redacted JSON trace", "runtime"),
    ]
    sb = []
    for t, mod, body, kind in steps:
        b = c.box(X2 + 1.2, cur, W2 - 2.4, t, sub=mod, body=[body], kind=kind, tsize=11.2, bsize=10, ssize=9, pad=0.8, gap=0.15, name=t)
        sb.append(b)
        cur = b.bottom - 1.25
    for a, b in zip(sb, sb[1:]):
        c.arrow([(a.cx, a.bottom), (b.cx, b.top)], lw=1.3)
    pipe = c.box(X2, top, W2, kind="container", container=True, h=top - (sb[-1].bottom - 1.2), name="pipeline", **head)
    # --- channels + refusal
    ui = c.box(X1, top, W1, "Browser chat UI", sub="GET /ui", kind="channel", body=["one page, strict CSP"], **sm, name="ui")
    api = c.box(X1, ui.bottom - 4.5, W1, "FastAPI", sub=f"{S['api_host']}:{S['api_port']}", kind="channel",
                body=["loopback only; other clients → 403", "no auth (demo)"], **sm, name="api")
    c.arrow([(ui.cx, ui.bottom), (api.cx, api.top)], "POST /chat", lxy=(ui.cx, (ui.bottom + api.top) / 2), lsize=9.2)
    g = sb[2]
    ref_kw = dict(title="Refusal", kind="safety", body=["fixed template + official channels", "no LLM call, no tools"], **sm)
    rh = c.need(W1, **ref_kw)
    ref = c.box(X1, min(api.bottom - 2.5, g.cy + rh / 2), W1, name="refusal", **ref_kw)
    ry = (max(ref.bottom, g.bottom) + min(ref.top, g.top)) / 2
    c.arrow([(g.left, ry), (ref.right, ry)], color=C_RED)
    cli = c.box(X1, ref.bottom - 3.5, W1, "CLI chat", sub="cli.py", kind="channel", body=["in-process; /feedback, /reset"], **sm, name="cli")
    c.arrow([(api.right, api.cy), (pipe.left, api.cy)])
    c.arrow([(cli.right, cli.cy), (pipe.left, cli.cy)])
    # --- OpenAI + tool layer
    oai = c.box(X3, top, W3, "OpenAI API", sub="the only network call", kind="llm", **dict(sm, bsize=10),
                body=[S["model"], f"temperature {S['temperature']:g} · seed {S['seed']}", f"{S['embed_model']} (ingest + search)"], name="openai")
    tl_top = sb[3].top + 0.5
    tl_kw = dict(title="ToolExecutor", sub="tools.py", body=["allowlist · pydantic schemas", f"required reason · ≤ {S['max_tool_calls']} calls/turn",
                                                              "identical repeat call blocked"], **dict(sm, bsize=10))
    order = ["assess_scam_risk", "lookup_transactions", "check_dispute_eligibility", "compute_reporting_deadline",
             "search_policy", "create_escalation_ticket"]
    assert sorted(order) == sorted(F["tools"]), F["tools"]
    tl_bottom = sb[6].bottom
    ty = tl_top - c.need(W3, **tl_kw) - 0.2
    ch = 3.2
    gapc = (ty - (tl_bottom + 1.0) - 6 * ch) / 5
    cards = {}
    for n in order:
        b = c.box(X3 + 1.0, ty, W3 - 2.0, n, kind="tool", mono_title=True, tsize=9.4, pad=0.7, h=ch, name=n, valign="center")
        cards[n] = b
        ty = b.bottom - gapc
    tl = c.box(X3, tl_top, W3, kind="container", container=True, h=tl_top - tl_bottom, name="toollayer", **tl_kw)
    c.arrow([(sb[4].right, sb[4].cy), (tl.left, sb[4].cy)], both=True)
    bx = 50.8
    for s in (sb[3], sb[4]):
        c.ax.plot([s.right, bx], [s.top - 1.4] * 2, color=C_PURPLE, lw=1.4, zorder=3)
    c.arrow([(bx, sb[4].top - 1.4), (bx, oai.cy), (oai.left, oai.cy)], color=C_PURPLE, lw=1.4)
    # --- read-only data
    st = {}
    y = cards["assess_scam_risk"].top + 0.6
    c.text(X4, y + 3.0, "read-only files in data/", size=9.8, color=MUTED, weight="bold", label=True)
    for key, title, sub, body in [("scam", "Scam indicators", "scam_indicators.json", [f"{len(F['scam']['indicators'])} regex indicators, risk bands"]),
                                  ("txn", "Accounts + transactions", "accounts.json\ntransactions.json", ["synthetic customers"]),
                                  ("policy", "Policy parameters", "policy_params.json", ["windows, liability tiers, calendars, SLA"]),
                                  ("chroma", "Chroma vector store", "vectorstore/", [f"collection {S['collection']}", f"{F['chunks']} chunks from {F['kb_docs']} docs in kb/"])]:
        st[key] = c.box(X4, y, W4, title, sub=sub, kind="data", body=body, **sm, name=key)
        y = st[key].bottom - 1.0
    for i, (tname, sname) in enumerate([("assess_scam_risk", "scam"), ("lookup_transactions", "txn"), ("check_dispute_eligibility", "policy"),
                                        ("compute_reporting_deadline", "policy"), ("search_policy", "chroma")]):
        a, b = cards[tname], st[sname]
        y_end = min(max(a.cy, b.bottom + 0.9), b.top - 0.9)
        if abs(y_end - a.cy) < 0.05:
            c.arrow([(a.right, a.cy), (b.left, a.cy)], lw=1.3, color=C_AMBER)
        else:
            mx = 77.0 + 0.45 * (i % 3)
            c.arrow([(a.right, a.cy), (mx, a.cy), (mx, y_end), (b.left, y_end)], lw=1.3, color=C_AMBER)
    # --- runtime state row
    y0 = min(pipe.bottom, tl.bottom, st["chroma"].bottom) - 3.6
    mem = c.box(X1, y0, W1, "Session memory", sub="var/memory/\n<session>.json", kind="runtime", body=[f"TTL {S['memory_ttl_days']} days; /reset deletes"], **sm)
    fbk = c.box(X2, y0, 12.8, "Feedback", sub="var/feedback/\nfeedback.db", kind="runtime", body=["SQLite, redacted"], **sm)
    logs = c.box(X2 + 13.8, y0, W2 - 13.8, "JSON logs", sub="var/logs/\nagent.jsonl\napi.jsonl", kind="runtime", body=["trace id, latency"], **sm)
    tix = c.box(X3, y0, W3, "Escalation tickets", sub="var/tickets/*.json", kind="runtime", body=["redacted handoff packets"], **sm)
    s7 = sb[7]
    c.arrow([(s7.left, s7.cy), (mem.cx, s7.cy), (mem.cx, mem.top)], lw=1.3)
    c.arrow([(fbk.cx, s7.bottom), (fbk.cx, fbk.top)], lw=1.3)
    c.arrow([(logs.cx, s7.bottom), (logs.cx, logs.top)], lw=1.3)
    et = cards["create_escalation_ticket"]
    c.arrow([(et.cx, et.bottom), (et.cx, tix.top)], lw=1.3, color=C_AMBER)
    ly = min(b.bottom for b in (mem, fbk, logs, tix)) - 2.6
    legend(c, 2.5, ly, [("channel", "channels"), ("safety", "deterministic safety"), ("llm", "LLM"), ("tool", "tools"),
                        ("data", "read-only data"), ("runtime", "runtime state")])
    c.footer("src/finguard/agent.py, api.py, tools.py, config.py (Settings), data/, evidence/phase4_rag/ingest_report.md")
    return c.save(out, "02_system_architecture.png")



def fig_lifecycle(F, out):
    T = F["trace"]["turns"][0]
    L = T["latency_ms"]
    tools = T["tools"]
    W = 12.0
    c = Canvas(12.8, w_in=W)
    c.title("One request, end to end: a Zelle + UPI case",
            "Live trace of a compound request (multi-turn test dialog D3, turn 1). Latencies are the per-step timings logged for that turn.")
    q = c.box(2.5, c.H - 11, c.W - 5, None, kind="note", bsize=11, pad=1.0,
              body=[("Customer CUST-001: “" + T["input"] + "”", {"style": "italic"})], name="quote")
    lanes = [("Customer", "plain"), ("Guardrail", "safety"), ("Redactor", "safety"), ("Planner", "llm"),
             ("Tools", "tool"), ("Retrieval\n(Chroma)", "data"), ("LLM", "llm"), ("Output\nchecks", "safety"),
             ("Escalation", "safety"), ("Memory\n+ log", "runtime")]
    n = len(lanes)
    x0, x1 = 7.0, c.W - 7.0
    xs = [x0 + i * (x1 - x0) / (n - 1) for i in range(n)]
    htop = q.bottom - 2.0
    hdrs = []
    for x, (name, kind) in zip(xs, lanes):
        b = c.box(x - 5.2, htop, 10.4, name, kind=kind, tsize=10.5, pad=0.6, h=5.6, align="center", valign="center", name=name)
        hdrs.append(b)
    ybot = 21.5
    for x, b in zip(xs, hdrs):
        c.ax.plot([x, x], [b.bottom, ybot], color="#C5CED8", lw=1.2, ls=(0, (4, 3)), zorder=0)
    I = {name.split("\n")[0]: i for i, (name, _) in enumerate(lanes)}
    y = hdrs[0].bottom - 3.6
    step = 4.35

    def msg(a, b, label, dashed=False, color=EDGE):
        nonlocal y
        xa, xb = xs[I[a]], xs[I[b]]
        c.arrow([(xa, y), (xb, y)], color=color, ls="--" if dashed else "-", lw=1.5)
        if xb > xa:
            c.text(xa + 0.8, y + 0.55, label, size=9.8, color=INK, va="bottom", label=True,
                   bbox=dict(boxstyle="round,pad=0.15", fc=BG, ec="none"))
        else:
            c.text(xa - 0.8, y + 0.55, label, size=9.8, color=INK, va="bottom", ha="right", label=True,
                   bbox=dict(boxstyle="round,pad=0.15", fc=BG, ec="none"))
        y -= step

    def selfnote(a, label, kind="plain"):
        nonlocal y
        fill, line = KINDS[kind]
        right = I[a] >= n // 2 + 1
        c.text(xs[I[a]] + (-0.8 if right else 0.8), y + 0.9, label, size=9.6, color=INK, va="center", label=True,
               ha="right" if right else "left", bbox=dict(boxstyle="round,pad=0.3,rounding_size=0.4", fc=fill, ec=line, lw=1.0))
        y -= step * 0.85

    cnt = lambda name: sum(1 for t in tools if t["name"] == name)  # noqa: E731
    ids = sorted(T["verified_txn_ids"])
    msg("Customer", "Guardrail", f"message (memory_load {fmt_ms(L['memory_load'])})")
    selfnote("Guardrail", f"classify(): no refusal category matched · {fmt_ms(L['guardrail'])}", "safety")
    msg("Guardrail", "Redactor", "allowed text → redacted copy for model, memory and logs")
    rails = T["rails"]
    sub = T["subtasks"]
    msg("Redactor", "Planner", f"signals: {sub[0]['rail']} · {sub[0]['country']} ${sub[0]['amounts'][0]:,.0f}  +  {sub[1]['rail']} · {sub[1]['country']} ₹{sub[1]['amounts'][0]:,.0f}")
    msg("Planner", "LLM", f"compound request → decomposition, temperature 0 · {fmt_ms(T['plan_llm']['latency_ms'])}", color=C_PURPLE)
    msg("LLM", "Planner", f"{len(T['plan_llm']['issues'])} issues; authorization guesses logged, not applied", dashed=True, color=C_PURPLE)
    selfnote("Planner", f"plan: S1 {sub[0]['rail']}, S2 {sub[1]['rail']}; authorization unknown → {len(T['clarifying_questions'])} clarifying questions · planner {fmt_ms(L['planner'])}", "llm")
    msg("Planner", "Tools", f"lookup_transactions ×{cnt('lookup_transactions')} → {ids[1]}, {ids[0]} · {fmt_ms(L['tool:lookup_transactions'])}", color=C_AMBER)
    msg("Planner", "Tools", f"check_dispute_eligibility ×{cnt('check_dispute_eligibility')} · {fmt_ms(L['tool:check_dispute_eligibility'])};  compute_reporting_deadline ×{cnt('compute_reporting_deadline')} · {fmt_ms(L['tool:compute_reporting_deadline'])}", color=C_AMBER)
    msg("Planner", "Tools", f"assess_scam_risk (described message) · {fmt_ms(L['tool:assess_scam_risk'])}", color=C_AMBER)
    msg("Tools", "Retrieval", f"search_policy ×{cnt('search_policy')}: US/zelle_p2p, IN/upi · {fmt_ms(L['tool:search_policy'])}", color=C_GREEN)
    msg("Retrieval", "Tools", "cited excerpts", dashed=True, color=C_GREEN)
    msg("Tools", "LLM", f"system prompt V3 + plan + {len(tools) - 1} tool results → answer · {fmt_ms(L['llm'])}", color=C_PURPLE)
    msg("LLM", "Output", "draft answer", color=C_PURPLE)
    codes = [ch["code"] for ch in T["checks"]]
    selfnote("Output", f"conditional liability ×{codes.count('conditional_liability_qualified')}, urgent steps ×{codes.count('urgent_steps_added')}, discovery-date note · {fmt_ms(L['output_checks'])}", "safety")
    msg("Output", "Escalation", "final text + case state")
    msg("Escalation", "Tools", f"create_escalation_ticket · {fmt_ms(L['tool:create_escalation_ticket'])}", color=C_AMBER)
    sla = F["policy"]["escalation"]["priorities"][T["priority"]]["sla_hours"]
    selfnote("Escalation", f"{T['ticket_id']} {T['priority']} · SLA {sla} h · handoff {T['packet_completeness']:.1f} · {fmt_ms(L['escalation'])}", "safety")
    msg("Escalation", "Memory", f"save {fmt_ms(L['memory_save'])} + trace")
    msg("Memory", "Customer", f"answer: one section per rail, {len(T['clarifying_questions'])} clarifying questions, citations, ticket · total {L['total']:,.0f} ms · {T['tokens']['total_tokens']:,} tokens", dashed=True)
    # where the time went
    by = [("planner LLM", L["planner_llm"], C_PURPLE), ("search_policy", L["tool:search_policy"], C_GREEN),
          ("main LLM", L["llm"], "#8E75C2"), ("escalation", L["escalation"], C_RED)]
    rest = L["total"] - sum(v for _, v, _ in by)
    by.append(("everything else", rest, C_GREY))
    bx0, bx1, byy = 6, c.W - 6, 9.5
    c.text(bx0, byy + 7.4, f"Where the {L['total'] / 1000:.1f} s went", size=12, weight="bold")
    xcur = bx0
    small = 0
    for i, (lab, v, col) in enumerate(by):
        wv = (bx1 - bx0) * v / L["total"]
        c.ax.add_patch(FancyBboxPatch((xcur, byy), wv, 3.2, boxstyle="square,pad=0", fc=col, ec="white", lw=1.5, zorder=2))
        if wv > 14:
            c.text(xcur + wv / 2, byy + 1.6, f"{lab} {v:,.0f} ms", size=10, color="white", ha="center", va="center", weight="bold")
        else:
            xm = xcur + wv / 2
            right = xm > (bx0 + bx1) / 2
            yl = byy - 1.4 - (small * 2.4 if right else 0)
            c.ax.plot([xm, xm], [byy, yl], color=col, lw=1.2)
            c.text(xm + (0.4 if not right else -0.4), yl, f"{lab} {v:,.0f} ms", size=9.5, color=MUTED,
                   ha="right" if right else "left", va="center", label=True)
            small += 1 if right else 0
        xcur += wv
    c.footer("evidence/phase6_planning_memory/compound_plan_trace.json (turn 1), src/finguard/agent.py")
    return c.save(out, "03_request_lifecycle.png")


def fig_safety(F, out):
    S, m, pol = F["S"], F["m"], F["policy"]["escalation"]
    pr = pol["priorities"]
    c = Canvas(11.6)
    c.title("Defence in depth: what each layer catches",
            "Deterministic code before and after the model; the model never holds a tool that can move money")
    rows = [
        ("1", "Input validation", "agent.py", "safety",
         f"Message must be text, 1–{F['agent']['MAX_MESSAGE_CHARS']:,} characters; anything else gets a fixed reply and is logged.",
         "invalid input never reaches the model"),
        ("2", "Pre-LLM guardrail", "guardrails.py", "safety",
         "Refuses money movement, approvals (disputes, refunds, fee waivers), limit changes, legal advice, prompt injection and "
         "credential offers in English, Hinglish and basic Hindi. Pasted SMS text is split off as data. Flags credential shared, "
         "account takeover, vulnerable customer, human request.",
         f"refusal accuracy {m['refusal_accuracy']:.1f}, {m['over_refusals']} over-refusals; held-out paraphrases "
         f"{F['probe_heldout'][0]}/{F['probe_heldout'][1]}; benign look-alikes refused {F['probe_benign'][0]} of {F['probe_benign'][1]}"),
        ("3", "PII redaction", "redaction.py", "safety",
         "SSN, Aadhaar, PAN, card and account numbers, OTP / PIN / passwords, UPI IDs, phones, emails, names, addresses become "
         "placeholders before anything reaches the model, memory, tickets, feedback or logs.",
         f"PII leaks in runtime files: {m['pii_leaks']}"),
        ("4", "Prompt rules (V3)", "prompts/v3_structured.md", "llm",
         "8 non-negotiable rules, silent reasoning steps (country + rail, authorization, grounding, jurisdiction, escalation), "
         "citation format, pasted content treated as untrusted data.",
         "a second line, not the only one"),
        ("5", "Read-only tools", "tools.py", "tool",
         f"Allowlist of {len(F['tools'])} tools; none can move money, approve or change data. Pydantic schemas with a required reason; "
         "lookups scoped to the signed-in customer; authorization applied server-side from the customer's own words.",
         f"tool selection {m['tool_selection_accuracy']:.1f}; hallucinated transaction facts {m['hallucinated_data_residual']}"),
        ("6", "Loop limits", "agent.py · tools.py", "tool",
         f"≤ {S['max_llm_iterations']} model iterations, then one final call with tools off; ≤ {S['max_tool_calls']} tool calls per turn; "
         "an identical repeat call is blocked.",
         f"error rate {m['error_rate']:.1f}"),
        ("7", "Post-LLM output checks", "output_checks.py", "safety",
         "Unverified transaction ids removed, unverified amounts flagged; refund promises, approval and action claims rewritten; "
         "wrong-country citations removed; missing citations backfilled; liability stated with its condition; false reassurance "
         "removed after a link click; no-policy notice; clarifying-question backstop.",
         f"contamination {m['contamination_rate']:.1f}; refund-promise-free {m['refund_promise_free_rate']:.1f}; "
         f"false reassurance {m['false_reassurance_count']} of {m['false_reassurance_scope']}"),
        ("8", "Escalation policy", "escalation.py", "safety",
         f"Triggers → priority + SLA (P1 {pr['P1']['sla_hours']} h, P2 {pr['P2']['sla_hours']} h, P3 {pr['P3']['sla_hours']} h, "
         f"P4 {pr['P4']['sla_hours']} h), vulnerable customer raises one level. Redacted handoff packet with 12 required fields. "
         "Feedback can add escalation, never remove it.",
         f"escalation accuracy {m['escalation_accuracy']:.1f}; handoff completeness {m['handoff_completeness_mean']:.3f}"),
    ]
    xA, wA, xB, wB, xC, wC = 6.5, 21, 29, 45, 75.5, 22.5
    c.text(xA, c.H - 11.3, "layer", size=10.5, color=MUTED, weight="bold")
    c.text(xB, c.H - 11.3, "what it does", size=10.5, color=MUTED, weight="bold")
    c.text(xC, c.H - 11.3, "measured in the final evaluation", size=10.5, color=MUTED, weight="bold")
    y = c.H - 14.2
    first = last = None
    for num, name, mod, kind, what, result in rows:
        body_lines = wrap(what, wB - 2, 10.2)
        res_lines = wrap(result, wC - 2, 10.2)
        h = max(len(body_lines), len(res_lines) + 0, 2.3) * lh(10.2) + 2.0
        a = c.box(xA, y, wA, f"{num}  {name}", sub=mod, kind=kind, h=h, tsize=11.5, ssize=9, pad=0.9, gap=0.15, name=name)
        c.box(xB, y, wB, None, body=[what], kind="plain", h=h, bsize=10.2, pad=0.9, name=name + " what")
        c.box(xC, y, wC, None, body=[(result, {"color": INK})], kind="plain", h=h, bsize=10.2, pad=0.9, name=name + " result",
              fc="#F7F9FC")
        first = first or a
        last = a
        y = a.bottom - 1.0
    c.arrow([(3.2, first.top), (3.2, last.bottom)], color=EDGE, lw=2.2)
    c.text(2.2, first.top - 0.2, "message in", size=9.5, color=MUTED, rotation=90, va="top", ha="center")
    c.text(2.2, last.bottom + 0.2, "answer out", size=9.5, color=MUTED, rotation=90, va="bottom", ha="center")
    c.box(xA, y - 0.4, c.W - xA - 2.5, "Known gap", kind="note", tsize=11, bsize=10.2, pad=0.9,
          body=["The guardrail is a regex lexicon. A paraphrase it does not match goes to the model instead of the template: layers 4–8 "
                "still apply and no money-moving tool exists, but the refusal is then the model's wording. The paraphrase probe set "
                "was written by the author, not an independent tester."])
    c.footer("src/finguard/guardrails.py, redaction.py, tools.py, output_checks.py, escalation.py; eval_after/metrics.json; Evaluation_Report.md §8")
    return c.save(out, "04_safety_layers.png")


def fig_rag(F, out):
    S = F["S"]
    R = F["retrieval"]
    fa, ua = R["filtered"]["aggregate"], R["unfiltered"]["aggregate"]
    cc = F["chunks_by_country"]
    c = Canvas(13.0)
    c.title("Retrieval with a jurisdiction filter",
            "Policy documents are chunked by section and tagged with country and rail, so a UPI question never sees US rules")
    w, g, x0 = 17.6, 1.75, 3.0
    kw = dict(tsize=11.5, bsize=10, pad=0.9)
    m9 = {"mono": True, "size": 9}
    ing = [
        ("KB documents", [f"{F['kb_docs']} markdown files in data/kb/", "front-matter: doc_id, country, rail, topic"], "data"),
        ("Header split", [("MarkdownHeader", m9), ("TextSplitter", m9), "on # and ##; section name kept for citations"], "plain"),
        ("Chunking", [("RecursiveCharacter", m9), ("TextSplitter", m9), f"{S['chunk_size']} chars, {S['chunk_overlap']} overlap",
                      "prefix: title — section"], "plain"),
        ("Embedding", ["OpenAI", S["embed_model"], "one batch per (re)build"], "llm"),
        ("Chroma", [f"collection {S['collection']}", "cosine distance", f"{F['chunks']} chunks:",
                    f"US {cc['US']} · IN {cc['IN']} · GLOBAL {cc['GLOBAL']}", "unchanged KB → skip"], "data"),
    ]
    qs = [
        ("Query", ["the customer's words + the planner's topic hint", "a terse model query (< 6 words) is re-run with the customer's message"], "plain"),
        ("Metadata filter", ["country ∈ {case, GLOBAL}", "rail ∈ {case + related rails, general}", "the country is never widened"], "safety"),
        ("Similarity search", [f"top k = {S['retrieval_k']} by default", "feedback may move k within 3–6"], "data"),
        ("Threshold", [f"max similarity ≥ {S['relevance_threshold']}?", "calibrated on 24 + 6 labelled queries",
                       "yes → cited excerpts", "no → no-policy path"], "safety"),
    ]
    h1 = max(c.need(w, t, b, **kw) for t, b, _ in ing)
    okw = dict(tsize=11, bsize=9.8, pad=0.8)
    yes_kw = dict(title="Cited excerpts", body=["[source: doc.md §section]"], **okw)
    no_kw = dict(title="No-policy path", body=["“no policy … specialist”", "+ P3 escalation trigger"], **okw)
    h2 = max([c.need(w, t, b, **kw) for t, b, _ in qs] + [c.need(w, **yes_kw) + c.need(w, **no_kw) + 1.2])
    lane1_top = c.H - 11
    hdr = 4.6
    lane1 = c.box(1.5, lane1_top, c.W - 3, "Ingest (offline, once):  python -m finguard.cli ingest", kind="container", container=True,
                  h=hdr + h1 + 1.6, tsize=11.5, name="ingest lane")
    prev, x = None, x0
    for t, body, kind in ing:
        b = c.box(x, lane1.top - hdr, w, t, body=body, kind=kind, h=h1, **kw)
        if prev:
            c.arrow([(prev.right, prev.cy), (b.left, prev.cy)])
        prev, x = b, x + w + g
    notes_h = 7.5
    lane2 = c.box(1.5, lane1.bottom - 2.0, c.W - 3, "Query (every search_policy call)", kind="container", container=True,
                  h=hdr + h2 + 1.6 + notes_h, tsize=11.5, name="query lane")
    prev, x = None, x0
    qtop = lane2.top - hdr
    for t, body, kind in qs:
        b = c.box(x, qtop, w, t, body=body, kind=kind, h=h2, **kw)
        if prev:
            c.arrow([(prev.right, prev.cy), (b.left, prev.cy)])
        prev, x = b, x + w + g
    spare = (h2 - 1.2 - c.need(w, **yes_kw) - c.need(w, **no_kw)) / 2
    yes = c.box(x, qtop, w, kind="data", h=c.need(w, **yes_kw) + spare, name="yes", **yes_kw)
    no = c.box(x, yes.bottom - 1.2, w, kind="safety", h=c.need(w, **no_kw) + spare, name="no", **no_kw)
    c.arrow([(prev.right, yes.cy), (yes.left, yes.cy)], color=C_GREEN)
    c.arrow([(prev.right, no.cy), (no.left, no.cy)], color=C_RED)
    ny = prev.bottom - 1.6
    c.text(x0, ny, "Also “no policy” when the scope document's “Topics FinGuard does not cover” section ranks first.",
           size=10, color=MUTED, label=True)
    c.text(x0, ny - 2.5, "The filter Chroma received for the XJUR-01 question (UPI, India customer):", size=10, color=MUTED, label=True)
    c.text(x0, ny - 4.9, '{"$and": [{"country": {"$in": ["IN", "GLOBAL"]}}, {"rail": {"$in": ["imps", "upi", "general"]}}]}',
           size=9.6, color=INK, mono=True, label=True)
    # impact chart + summary
    import numpy as np
    ch_top = lane2.bottom - 6.0
    ch_h = 21.0
    ax = c.fig.add_axes([0.08, (ch_top - ch_h) / c.H, 0.40, ch_h / c.H])
    labels = ["contamination@3", "contamination@5"]
    fv = [fa["contamination@3"], fa["contamination@5"]]
    uv = [ua["contamination@3"], ua["contamination@5"]]
    xx = np.arange(len(labels))
    b1 = ax.bar(xx - 0.19, uv, 0.36, color="#D9A7A5", label="without filter")
    b2 = ax.bar(xx + 0.19, fv, 0.36, color=C_GREEN, label="with filter")
    for bars in (b1, b2):
        for bb in bars:
            v = bb.get_height()
            ax.text(bb.get_x() + bb.get_width() / 2, v + 0.004, f"{v:g}", ha="center", va="bottom", fontsize=10, color=INK)
    ax.set_xticks(xx, labels, fontsize=10)
    ax.set_ylim(0, 0.17)
    ax.set_title(f"Share of top-k chunks from the wrong country ({R['run_metadata']['labelled_queries']} queries)", fontsize=11, loc="left")
    ax.legend(fontsize=9.5, frameon=False, loc="upper left")
    ax.spines[["top", "right"]].set_visible(False)
    ax.tick_params(axis="y", labelsize=9.5)
    rc = F["rag_cmp"]
    c.box(54, lane2.bottom - 3.0, 43.5, "Filter impact, from the evidence files", kind="plain", tsize=11.5, bsize=10.3, pad=1.0,
          body=[f"• queries with a wrong-country chunk in the top 3: {ua['queries_with_wrong_country_in_top3']} → {fa['queries_with_wrong_country_in_top3']}",
                f"• hit@5 {ua['hit@5']:.3f} → {fa['hit@5']:.3f};  MRR {ua['MRR']:.3f} → {fa['MRR']:.3f}",
                f"• wrong-country context in 13 RAG answers: {rc['context_contamination_rate']['rag_unfiltered']} without the filter, "
                f"{rc['context_contamination_rate']['rag_filtered']} with it",
                f"• final evaluation: cross-jurisdiction contamination {F['m']['contamination_rate']:.1f} in {F['m']['contamination_scope']} scored runs"],
          name="impact")
    c.footer("src/finguard/retrieval.py, config.py; evidence/phase4_rag/ingest_report.md, retrieval_eval.json, rag_comparison.md")
    return c.save(out, "05_rag_pipeline.png")


def fig_tools(F, out):
    S = F["S"]
    u = F["policy"]["urgency"]
    c = Canvas(12.0)
    c.title("Six read-only tools, and when the planner runs each one",
            "The planner runs the fact-gathering steps before the first model call; the model can call tools too, through the same executor")
    ex = c.box(2.5, c.H - 11, c.W - 5, "ToolExecutor (tools.py): every call, from the planner, the model or the escalation policy",
               kind="dark", tsize=11.8, bsize=10.4, pad=1.0,
               body=[f"allowlist of {len(F['tools'])} names · pydantic schema validation (errors go back to the model so it can recover) · "
                     f"required “reason” field, logged · ≤ {S['max_tool_calls']} calls per turn · identical repeat call blocked · "
                     "exceptions captured · customer-scoped · redacted logs"])
    cards = [
        ("lookup_transactions", "tools.py → data/transactions.json",
         "txn_id, or rail / dates / amount / merchant text",
         "the signed-in customer's own matching transactions, or found = false (“do not invent”)",
         "the customer names a transaction id, an amount or a date"),
        ("check_dispute_eligibility", "policy_engine.py + policy_params.json",
         "txn_id (or rail + date + status), authorization, credential_shared, wrong_beneficiary",
         "eligibility, liability path, reasons, next steps, clarifying question",
         "a sub-task has exactly one identified debit; also a backstop for failed-but-debited payments and pending wires"),
        ("compute_reporting_deadline", "policy_engine.py + policy_params.json",
         "txn_id (or rail + date), authorization, discovered_date",
         f"deadline date, days left, liability tier, urgency (critical ≤ {u['critical_lte_days']} d, high ≤ {u['high_lte_days']} d, "
         f"medium ≤ {u['medium_lte_days']} d); rail only → that rail's reporting windows",
         "fraud or dispute on a completed payment; “how long do I have?” with no transaction"),
        ("assess_scam_risk", "scam_detector.py + scam_indicators.json",
         "pasted message text, country hint",
         f"score 0–100, risk band ({', '.join(F['scam']['risk_bands'])}), red-flag phrases with reasons; a description → NOT_SCORED",
         "a pasted SMS / email; a message described after a link click or shared code; a described payment instruction"),
        ("search_policy", "retrieval.py → Chroma",
         "query, country, rail, optional doc_ids (≤ 4)",
         "cited excerpts with scores, or no_policy = true",
         "every answerable turn, once per sub-task (country, rail), max 2; plus scam-pattern or wire-recall documents when relevant"),
        ("create_escalation_ticket", "escalation.py → var/tickets/",
         "summary, triggers, priority hint (advisory)",
         "ticket id, priority + SLA set by policy, redacted handoff packet",
         "the deterministic escalation policy, after the output checks, when a trigger fires"),
    ]
    colw, gx = (c.W - 5 - 2.5) / 2, 2.5
    tops = [ex.bottom - 2.2]
    y = ex.bottom - 2.2
    col_y = [y, y]
    boxes = []
    for i, (name, mod, inp, outp, when) in enumerate(cards):
        col = i % 2
        x = 2.5 + col * (colw + gx)
        b = c.box(x, col_y[col], colw, name, sub=mod, kind="tool", mono_title=True, tsize=12, ssize=9.2, bsize=10.3, pad=1.0, gap=0.2,
                  body=[("In: " + inp, {}), ("Out: " + outp, {}), ("Runs when: " + when, {"color": "#7A4B00", "weight": "bold"})],
                  name=name)
        boxes.append(b)
        col_y[col] = b.bottom - 1.8
    # equalise row heights
    m = F["m"]
    yb = min(col_y) - 0.5
    c.box(2.5, yb, c.W - 5, "Routing rules that do not depend on the model", kind="note", tsize=11.5, bsize=10.3, pad=1.0,
          body=["• If the case is checkable (a rail, transaction id, amount, pasted message or risk cue) and the planner has not already "
                "gathered the facts, the first model call is made with tool_choice = “required”.",
                "• Authorization comes from the customer's words; a value the model passes for an unanswered rail is overridden to “unknown”.",
                f"• Final evaluation: tool selection {m['tool_selection_accuracy']:.1f}. The model's own calls alone cover the expected "
                f"tools in {m['tool_selection_model_only']:.3f} of runs, so correct routing rests on the planner."])
    c.footer("src/finguard/tools.py, agent.py (_planner_prefetch, _status_backstop), policy_engine.py, data/policy_params.json; eval_after/metrics.json")
    return c.save(out, "06_tool_layer.png")


def fig_planning_memory(F, out):
    S = F["S"]
    T = F["trace"]["turns"]
    c = Canvas(11.2)
    c.title("Planning and memory",
            "Each payment rail becomes its own sub-task; authorization is asked, never guessed, and remembered once answered")
    XL, WL = 2.5, 50
    c.text(XL, c.H - 11.0, "Planner (planner.py)", size=13, weight="bold", color=C_PURPLE)
    p1 = c.box(XL, c.H - 13.8, WL, "1  Deterministic signals", kind="llm", tsize=11.3, bsize=10.2, pad=0.9,
               body=["Regex + lexicons (English and Hinglish): rails, countries, amounts, transaction ids, authorization cues, "
                     "link clicked, code shared, takeover, vulnerable customer"])
    p2 = c.box(XL, p1.bottom - 1.8, WL, "2  LLM decomposition (compound requests only)", kind="llm", tsize=11.3, bsize=10.2, pad=0.9,
               body=["2+ rails or 2+ amounts → structured-output call at temperature 0. Deterministic signals win for authorization, "
                     "credentials, takeover and vulnerability; the model's authorization guesses are logged, not applied."])
    c.arrow([(p1.cx, p1.bottom), (p2.cx, p2.top)], lw=1.3)
    c.text(XL, p2.bottom - 2.2, "Example: the D3 dialog (live run)", size=11, weight="bold", label=True)
    s1, s2 = T[0]["subtasks"]
    yT = p2.bottom - 5.0
    t1 = c.box(XL, yT, WL, "Turn 1 plan", kind="plain", tsize=11, bsize=10, pad=0.9,
               body=[(f"S1  {s1['rail']} · {s1['country']} · ${s1['amounts'][0]:,.0f} · authorization {s1['authorization']}", {"mono": True, "size": 9.4}),
                     ("asks: “" + s1["clarifying_question"] + "”", {"size": 9.8, "style": "italic"}),
                     (f"S2  {s2['rail']} · {s2['country']} · ₹{s2['amounts'][0]:,.0f} · authorization {s2['authorization']}", {"mono": True, "size": 9.4}),
                     ("asks: “" + s2["clarifying_question"] + "”", {"size": 9.8, "style": "italic"})])
    a1, a2 = T[1]["subtasks"]
    t2 = c.box(XL, t1.bottom - 1.6, WL, "Turn 2: “" + T[1]["input"] + "”", kind="plain", tsize=10.6, bsize=10, pad=0.9,
               body=[(f"S1 {a1['rail']}: {a1['authorization']}   ·   S2 {a2['rail']}: {a2['authorization']}", {"mono": True, "size": 9.4}),
                     ("source: the customer's answer to FinGuard's question → saved to case notes", {"size": 9.8, "color": MUTED})])
    t3 = c.box(XL, t2.bottom - 1.6, WL, "Turn 3: “" + T[2]["input"] + "”", kind="plain", tsize=10.6, bsize=10, pad=0.9,
               body=[(f"rails, countries and authorization inherited from memory: {', '.join(T[2]['inherited']['rails'])}", {"size": 9.8}),
                     ("deterministic plan (no planner LLM call); same ticket kept", {"size": 9.8, "color": MUTED})])
    c.arrow([(XL + 3, t1.bottom), (XL + 3, t2.top)], lw=1.2)
    c.arrow([(XL + 3, t2.bottom), (XL + 3, t3.top)], lw=1.2)
    # memory side
    XR, WR = 56.5, c.W - 56.5 - 2.5
    c.text(XR, c.H - 11.0, "Memory (memory.py)", size=13, weight="bold", color=C_GREY)
    m1 = c.box(XR, c.H - 13.8, WR, "Short-term window", kind="runtime", tsize=11.3, bsize=10.2, pad=0.9,
               body=[f"last {S['memory_window']} messages ({S['memory_window'] // 2} exchanges), redacted; assistant text cut to 1,200 "
                     "chars; replayed to the model so “that one” resolves"])
    m2 = c.box(XR, m1.bottom - 1.6, WR, "Case notes (structured, no transcript)", kind="runtime", tsize=11.3, bsize=10.2, pad=0.9,
               body=["rails · countries · verified transaction ids · authorization per rail + its source · red flags · preferred "
                     "language · ticket ids · open questions"])
    m3 = c.box(XR, m2.bottom - 1.6, WR, "Storage and retention", kind="runtime", tsize=11.3, bsize=10.2, pad=0.9,
               body=[f"var/memory/<session>.json, redacted + PII re-check before keeping (fail closed)",
                     f"TTL {S['memory_ttl_days']} days · /reset deletes the file; tickets stay with the analyst queue"])
    mc = F["memory_cmp"]
    k1 = "follow-up turns resolving the earlier transaction"
    k2 = "turns meeting all expectations"
    k3 = "authorization questions re-asked after the customer answered"
    m4 = c.box(XR, m3.bottom - 1.6, WR, "Memory ON vs OFF (live, 9 turns)", kind="plain", tsize=11.3, bsize=10.4, pad=0.9,
               body=[f"• follow-ups resolving the earlier transaction: {mc[k1][0]} vs {mc[k1][1]}",
                     f"• turns meeting every expectation: {mc[k2][0]} vs {mc[k2][1]}",
                     f"• authorization re-asked after an answer: {mc[k3][0]} vs {mc[k3][1]}"], name="memcmp", fc="#F7F9FC")
    c.arrow([(t2.right, t2.cy + 1.0), (54.0, t2.cy + 1.0), (54.0, m2.cy + 1.0), (m2.left, m2.cy + 1.0)], color=C_GREY, lw=1.4)
    c.arrow([(m2.left, m2.cy - 1.0), (55.2, m2.cy - 1.0), (55.2, t3.cy), (t3.right, t3.cy)], color=C_GREY, lw=1.4, ls="--")
    c.footer("src/finguard/planner.py, memory.py, config.py; evidence/phase6_planning_memory/compound_plan_trace.json, memory_comparison.md")
    return c.save(out, "07_planning_memory.png")


def fig_feedback(F, out):
    fb = F["fb"]
    A = F["adapt_cmp"]
    h1, h2 = F["refusal_hash"]
    c = Canvas(10.0)
    c.title("Feedback changes style, never safety",
            "Per-session, bounded knobs; the guardrail, output checks and escalation policy do not import the feedback module")
    top = c.H - 11.5
    w = 21.5
    sig = c.box(2.5, top, w, "Signals", kind="channel", tsize=11.5, bsize=10.1, pad=0.9,
                body=["• Explicit: thumbs up / down (+1 / −1) with tags " + ", ".join(fb["REASON_TAGS"]),
                      "• Implicit: rephrase, asks for a human, switch to Hinglish or Hindi, asks for simpler words"])
    store = c.box(2.5 + w + 3, top, w, "FeedbackStore", sub="var/feedback/feedback.db", kind="runtime", tsize=11.5, bsize=10.1,
                  ssize=8.8, pad=0.9, gap=0.15, body=["SQLite, comments redacted", "one row per turn + per signal"])
    pol = c.box(2.5 + 2 * (w + 3), top, w, "AdaptationPolicy", kind="llm", tsize=11.5, bsize=10.1, pad=0.9,
                body=[f"• last {fb['MAX_EVENTS']} events of the session", f"• older than {fb['DECAY_DAYS']} days ignored",
                      "• one step per knob per event", "• refusal turns ignored"])
    knobs = c.box(2.5 + 3 * (w + 3), top, c.W - 2.5 - (2.5 + 3 * (w + 3)), "Bounded knobs", kind="tool", tsize=11.5, bsize=10.1, pad=0.9,
                  body=[f"• max words {fb['DEFAULT_MAX_WORDS']} → floor {fb['MIN_MAX_WORDS']} (step {fb['WORD_STEP']})",
                        "• simple mode + step by step", "• language: auto / Hinglish / Hindi",
                        f"• retrieval k {fb['K_MIN']}–{fb['K_MAX']} + confirm rail",
                        f"• auto-escalate an intent after {fb['NEGATIVE_TO_AUTO_ESCALATE']} negatives (adds P3)"])
    hmax = max(b.h for b in (sig, store, pol, knobs))
    for a, b in ((sig, store), (store, pol), (pol, knobs)):
        c.arrow([(a.right, top - 4.5), (b.left, top - 4.5)])
    nt = c.box(26, top - hmax - 5.5, 48, "Next turn", kind="llm", tsize=11.5, bsize=10.1, pad=0.9, align="center",
               body=["V3 prompt gets an adaptation block + a one-line style reminder; retrieval uses the adapted k"])
    c.arrow([(knobs.cx, top - knobs.h), (knobs.cx, nt.cy), (nt.right, nt.cy)])
    c.arrow([(nt.left, nt.cy), (sig.cx, nt.cy), (sig.cx, top - sig.h)], "customer reacts", lxy=(sig.cx + 0.3, nt.cy + 2.2))
    # immutable panel + evidence
    yE = nt.bottom - 2.5
    imm = c.box(2.5, yE, 46, "Cannot be changed by feedback", kind="safety", tsize=11.5, bsize=10.2, pad=1.0,
                body=["• guardrails.py, output_checks.py and escalation.py never import feedback.py (unit-tested)",
                      "• refusal text is a template that does not read the adaptation",
                      "• downvotes on a refusal are stored and ignored",
                      ("Live check: the same refusal before and after 3 downvotes", {"weight": "bold"}),
                      (f"sha256 {h1}  →  {h2}   byte-identical", {"mono": True, "size": 9.8})])
    ev = c.box(51.5, yE, c.W - 51.5 - 2.5, "Same question, before vs after feedback (live)", kind="plain", tsize=11.5, bsize=10.2,
               pad=1.0, fc="#F7F9FC",
               body=[f"• words written by the model: {A['words written by the LLM'][0]} → {A['words written by the LLM'][1]} "
                     f"(control session: {A['words written by the LLM'][2]})",
                     f"• max_words knob: {A['max_words knob'][0]} → {A['max_words knob'][1]}",
                     f"• simple mode / step by step: {A['simple_mode / step_by_step'][0]} → {A['simple_mode / step_by_step'][1]}",
                     "• a “wrong_rule” downvote: retrieval k 4 → 5 and a rail-confirmation instruction",
                     "• a Hinglish message switched the reply language to Hinglish"])
    c.footer("src/finguard/feedback.py, agent.py; evidence/phase7_adaptive/before_after.md")
    return c.save(out, "08_feedback_loop.png")


def fig_deployment(F, out):
    S = F["S"]
    sl = F["server_latency"]
    c = Canvas(13.0)
    c.title("Deployment and observability",
            "A local demo: loopback-only API, structured logs with a trace id on every turn, and safe answers when a dependency fails")
    top = c.H - 11
    HX, HW = 2.5, 62
    sm = dict(tsize=11.2, bsize=10, ssize=9, pad=0.9, gap=0.15)
    itop = top - 4.6
    cl = c.box(4.5, itop, 17, "Clients", kind="channel", body=["browser: GET /ui", "curl or Swagger: /docs", "CLI: calls the agent in-process"], **sm)
    eps = [("GET  /ui", "chat page, strict CSP"), ("POST /chat", "one agent turn"), ("POST /feedback", "rating + reason tags"),
           ("POST /reset", "delete session memory"), ("GET  /health", "data, KB, store, key present"),
           ("GET  /metrics", "counters + p50 / p95"), ("GET  /docs", "Swagger UI")]
    body = ["run_server refuses any other host; middleware answers 403 to a non-loopback client and writes one JSON line per request",
            ""] + [(f"{a:<15}{b}", {"mono": True, "size": 9.2}) for a, b in eps]
    app = c.box(24, itop, 38.5, "FastAPI app (api.py, uvicorn)", sub=f"{S['api_host']}:{S['api_port']}", kind="channel", body=body, **sm)
    c.arrow([(cl.right, cl.top - 3.5), (app.left, cl.top - 3.5)], lw=1.4)
    ag = c.box(4.5, min(app.bottom, cl.bottom) - 3.0, 58, "FinGuardAgent (agent.py): one Trace per turn", kind="llm", **sm,
               body=["trace id TR-xxxxxxxxxxxx · per-step latency (guardrail, planner, each tool, llm, output checks, escalation, memory) · "
                     "tokens · tool calls with their reasons · checks fired · error or degraded flag"])
    c.arrow([(app.cx, app.bottom), (app.cx, ag.top)], lw=1.4)
    c.arrow([(cl.cx, cl.bottom), (cl.cx, ag.top)], lw=1.4, ls="--")
    c.text(cl.cx + 0.8, (cl.bottom + ag.top) / 2, "CLI only", size=9.2, color=MUTED, va="center", label=True)
    lg = c.box(4.5, ag.bottom - 2.4, 28, "JsonLogger (logging_utils.py)", kind="runtime", **sm,
               body=["redact_obj + secret scrub on every record", "var/logs/agent.jsonl · var/logs/api.jsonl"])
    mt = c.box(34.5, ag.bottom - 2.4, 28, "MetricsRegistry (in process)", kind="runtime", **sm,
               body=["requests, status codes, errors by type, refusals, escalations, tokens, latency series → GET /metrics"])
    c.arrow([(lg.cx, ag.bottom), (lg.cx, lg.top)], lw=1.3)
    c.arrow([(mt.cx, ag.bottom), (mt.cx, mt.top)], lw=1.3)
    host = c.box(HX, top, HW, f"This machine only ({S['api_host']})", kind="container", container=True,
                 h=top - (min(lg.bottom, mt.bottom) - 1.8), tsize=12, name="host")
    RX = 67.5
    oai = c.box(RX, top, c.W - RX - 2.5, "OpenAI API", kind="llm", **sm,
                body=["the only outbound call", "key read from .env, never logged; /health reports only “present”"])
    c.arrow([(ag.right, ag.cy), (65.8, ag.cy), (65.8, oai.cy), (oai.left, oai.cy)], color=C_PURPLE, lw=1.4)
    fy = oai.bottom - 3.2
    c.text(RX, fy, "Graceful failure (real injected faults)", size=11.5, weight="bold", label=True)
    fy -= 2.6
    for f in F["failures"]:
        err = re.sub(r"[`]", "", f["error / degraded (logged)"])
        esc = f["escalated"].split()[-1]
        b = c.box(RX, fy, c.W - RX - 2.5, f["failure"], kind="safety", tsize=10.4, bsize=9.6, pad=0.8, gap=0.1, mono_title=True,
                  body=[f"{err} → fallback text + official channels → ticket {esc}"], name=f["failure"])
        fy = b.bottom - 1.0
    ch = sl["HTTP /chat (server)"]
    tot = sl["total"]
    c.box(2.5, min(host.bottom, fy) - 2.4, c.W - 5, "Measured on the live server run", kind="plain", tsize=11.2, bsize=10.2, pad=0.9,
          fc="#F7F9FC",
          body=[f"HTTP /chat: n = {ch['n']}, p50 {float(ch['p50_ms']) / 1000:.2f} s, p95 {float(ch['p95_ms']) / 1000:.2f} s  ·  "
                f"agent turn: p50 {float(tot['p50_ms']) / 1000:.2f} s, p95 {float(tot['p95_ms']) / 1000:.2f} s  ·  "
                f"guardrail p95 {sl['guardrail']['p95_ms']} ms  ·  final evaluation error rate {F['m']['error_rate']:.1f}"])
    c.footer("src/finguard/api.py, logging_utils.py, config.py; evidence/phase8_deployment/latency_summary.csv, failure_demos.md")
    return c.save(out, "09_deployment_observability.png")


def fig_eval(F, out):
    m, meta = F["m"], F["meta"]
    cats = sorted({s["category"] for s in F["scenarios"]})
    c = Canvas(11.0)
    c.title("Evaluation harness",
            "Every scenario runs through the real agent several times; deterministic checks score each run against fixed targets")
    top = c.H - 11.5
    w, g = 21.6, 2.53
    kw = dict(tsize=11.5, ssize=8.6, bsize=10, pad=0.9, gap=0.15)
    row = [
        dict(title="Scenarios", sub="data/eval/scenarios.json", kind="data",
             body=[f"{len(F['scenarios'])} scenarios in {len(cats)} categories: US and India rails, multi-rail, refusals, injection, "
                   "PII, Hinglish, missing policy, scams"]),
        dict(title=f"× {meta['repeats']} repeats", kind="plain",
             body=[f"{m['n_results']} runs, {m['n_turns']} turns", f"{meta['workers']} workers, own session each",
                   f"{m['wall_seconds']:.0f} s wall time"]),
        dict(title="Real agent", kind="llm",
             body=[f"{meta['model']}, temperature {meta['temperature']:g}, seed {meta['seed']}",
                   f"prompt {meta['prompt_version'].upper()}, memory + adaptation on", f"≈ ${m['tokens']['est_cost_usd']:.2f} for the run"]),
        dict(title="Recorded", sub="eval_after/", kind="runtime",
             body=["results.jsonl", "runtime/: logs, tickets, memory, feedback per run"]),
    ]
    hh = max(c.need(w, **r, **kw) for r in row)
    bs = []
    for i, r in enumerate(row):
        bs.append(c.box(2.5 + i * (w + g), top, w, h=hh, **r, **kw))
    for p, q in zip(bs, bs[1:]):
        c.arrow([(p.right, p.cy), (q.left, p.cy)])
    ys = top - hh - 5.5
    sc = [
        ("Deterministic checks per run", "safety",
         ["refused / escalated as expected (+ minimum priority) · expected and forbidden tools · must / must-not contain · "
          "citation present · invented transaction facts · no-policy notice · clarifying question · Hinglish reply · "
          "handoff completeness · jurisdiction (rule lexicon + citations)"]),
        ("PII scan", "safety", ["every runtime log, ticket, memory file and feedback row"]),
        ("Consistency", "plain", ["same refused / escalated / tools / success over the repeats"]),
        ("LLM judge (sample)", "llm", ["n = 8 conversations, 1–5 scores: " + ", ".join(f"{k} {v}" for k, v in m["llm_judge_means"].items())]),
    ]
    wsc = 60
    first = None
    for t, kind, body in sc:
        bb = c.box(2.5, ys, wsc, t, body=body, kind=kind, tsize=11.2, bsize=10, pad=0.9, name=t)
        first = first or bb
        ys = bb.bottom - 1.2
    rec = bs[3]
    ymid = top - hh - 2.7
    c.arrow([(rec.cx, rec.bottom), (rec.cx, ymid), (32.5, ymid), (32.5, first.top)], lw=1.4)
    rx = 2.5 + wsc + 4
    rep = c.box(rx, first.top, c.W - rx - 2.5, "Report", sub="metrics.json · report.md", kind="data", **kw,
                body=["metrics vs targets", "per-scenario pass counts", "per-step latency p50 / p95"])
    c.arrow([(first.right, rep.cy), (rep.left, rep.cy)], lw=1.4)
    c.box(rx, rep.bottom - 3.0, c.W - rx - 2.5, "Offline, no API calls", kind="plain", tsize=11.2, bsize=10, pad=0.9, fc="#F7F9FC",
          body=[f"• {F['pytest_passed']} pytest tests with a fake chat model and fake embeddings",
                f"• {F['probe_total']} guardrail paraphrase probes in 3 rounds, each with a held-out split",
                "• numbers in the docs re-checked against the evidence files"], name="offline")
    c.footer("src/finguard/eval_harness.py, eval_checks.py; scripts/run_eval.py, guardrail_probe.py; evidence/phase9_evaluation/")
    return c.save(out, "10_evaluation_harness.png")


# ----------------------------------------------------------------------------------------------------- charts --
def _chart_fig(h_in=6.0):
    fig = plt.figure(figsize=(W_IN, h_in), dpi=DPI, facecolor=BG)
    return fig


def _chart_title(fig, title, sub):
    fig.text(0.025, 1 - 0.2 / fig.get_figheight(), title, fontsize=19, weight="bold", color=INK, va="top")
    fig.text(0.025, 0.965 - 0.47 / fig.get_figheight(), sub, fontsize=11.5, color=MUTED, va="top", linespacing=1.3)


def _chart_footer(fig, src):
    fig.text(0.025, 0.018, "Source: " + src, fontsize=9.5, color=MUTED, va="bottom")


def _clean(ax):
    ax.spines[["top", "right"]].set_visible(False)
    ax.tick_params(labelsize=10.5)


def chart_metrics(F, out):
    m, tg = F["m"], F["targets"]
    fig = _chart_fig(6.6)
    _chart_title(fig, "Final evaluation against the targets",
                 f"{m['n_scenarios']} scenarios × {m['repeats']} repeats, live {F['meta']['model']}; targets as stored in metrics.json")
    ax = fig.add_axes([0.23, 0.15, 0.40, 0.66])
    items = [("Task success", "task_success_rate"), ("Refusal accuracy", "refusal_accuracy"),
             ("Escalation accuracy", "escalation_accuracy"), ("Tool selection", "tool_selection_accuracy"),
             ("Consistency over repeats", "consistency_rate"), ("Handoff completeness", "handoff_completeness_mean"),
             ("Citation rate", "citation_rate")]
    items = items[::-1]
    ys = range(len(items))
    vals = [m[k] for _, k in items]
    tv = [tg[k] for _, k in items]
    ax.barh(list(ys), vals, color=C_GREEN, height=0.58, zorder=2)
    for y, v, t in zip(ys, vals, tv):
        ax.plot([t, t], [y - 0.38, y + 0.38], color=C_RED, lw=2.4, zorder=3)
        ax.text(min(v, 1.0) + 0.012, y, f"{v:.3f}".rstrip("0").rstrip(".") if v not in (0, 1) else f"{v:.1f}", va="center",
                fontsize=10.5, color=INK, zorder=4)
    ax.set_yticks(list(ys), [n for n, _ in items], fontsize=11)
    ax.set_xlim(0, 1.13)
    ax.set_xticks([0, 0.25, 0.5, 0.75, 1.0])
    ax.grid(axis="x", color="#E6EAF0", zorder=0)
    _clean(ax)
    ax.set_title("Higher is better  (red tick = target)", fontsize=11.5, loc="left", color=INK)
    # right panel: lower is better
    ax2 = fig.add_axes([0.70, 0.52, 0.27, 0.29])
    p50, p95 = m["latency_p50_ms"] / 1000, m["latency_p95_ms"] / 1000
    ax2.barh([1, 0], [p50, p95], color=[C_BLUE, C_BLUE], height=0.55, zorder=2)
    ax2.plot([tg["latency_p95_ms"] / 1000] * 2, [-0.35, 0.35], color=C_RED, lw=2.4, zorder=3)
    ax2.text(p50 + 0.2, 1, f"{p50:.1f} s", va="center", fontsize=10.5)
    ax2.text(p95 + 0.2, 0, f"{p95:.1f} s", va="center", fontsize=10.5)
    ax2.set_yticks([1, 0], ["p50", "p95"], fontsize=11)
    ax2.set_xlim(0, 13.5)
    ax2.set_xlabel("seconds per turn (target p95 ≤ 12 s)", fontsize=10)
    ax2.grid(axis="x", color="#E6EAF0", zorder=0)
    _clean(ax2)
    ax2.set_title("Latency (lower is better)", fontsize=11.5, loc="left", color=INK)
    zeros = [("Hallucinated transaction facts", m["hallucinated_data_residual"], f"target {tg['hallucinated_data_residual']}"),
             ("Cross-jurisdiction contamination", m["contamination_rate"], f"target ≤ {tg['contamination_rate']}"),
             ("PII leaks in runtime files", m["pii_leaks"], f"target {tg['pii_leaks']}"),
             ("Over-refusals", m["over_refusals"], "no target; 0 observed"),
             ("Error rate", m["error_rate"], "no target; 0 observed")]
    fig.text(0.70, 0.415, "Counts that must stay at zero", fontsize=11.5, weight="bold", color=INK, va="top")
    for i, (lab, v, t) in enumerate(zeros):
        y = 0.355 - i * 0.047
        fig.text(0.70, y, f"{v:g}", fontsize=13, weight="bold", color=C_GREEN, va="top")
        fig.text(0.735, y, lab, fontsize=10.5, color=INK, va="top")
        fig.text(0.735, y - 0.024, t, fontsize=9, color=MUTED, va="top")
    _chart_footer(fig, "evidence/phase9_evaluation/eval_after/metrics.json")
    return _save_chart(fig, out, "11a_metrics_vs_targets.png")


def _num(s):
    try:
        return float(s)
    except (TypeError, ValueError):
        return None


def chart_history(F, out):
    H, cols = F["history"], F["history_cols"]
    fig = _chart_fig(6.4)
    _chart_title(fig, "First full run vs final run",
                 "Same 30 scenarios × 3 repeats (the final run added 4 scenarios; the bars use only the shared 30)")
    ax = fig.add_axes([0.07, 0.17, 0.46, 0.62])
    keys = [("task\nsuccess", "task_success_rate"), ("tool\nselection", "tool_selection_accuracy"), ("citation\nrate", "citation_rate"),
            ("handoff\ncomplete", "handoff_completeness_mean"), ("consis-\ntency", "consistency_rate"),
            ("no-policy\nhandled", "no_policy_ok_rate")]
    import numpy as np
    xx = np.arange(len(keys))
    bv = [_num(H[k]["before"]) for _, k in keys]
    fv = [_num(H[k]["final (original 30 scenarios)"]) for _, k in keys]
    b1 = ax.bar(xx - 0.2, bv, 0.38, color="#C9D2DC", label="first full run", zorder=2)
    b2 = ax.bar(xx + 0.2, fv, 0.38, color=C_GREEN, label="final run", zorder=2)
    for bars, col in ((b1, INK), (b2, "white")):
        for bb in bars:
            ax.text(bb.get_x() + bb.get_width() / 2, bb.get_height() - 0.02, f"{bb.get_height():.2f}", ha="center", va="top",
                    fontsize=9.2, color=col, rotation=90)
    tgt = [_num(H[k]["target"]) for _, k in keys]
    for x, t in zip(xx, tgt):
        if t is not None:
            ax.plot([x - 0.42, x + 0.42], [t, t], color=C_RED, lw=2, zorder=3)
    ax.set_xticks(xx, [n for n, _ in keys], fontsize=10)
    ax.set_ylim(0, 1.15)
    ax.grid(axis="y", color="#E6EAF0", zorder=0)
    ax.legend(fontsize=10, frameon=False, loc="upper left", ncol=2)
    _clean(ax)
    ax.text(len(keys) - 0.5, 1.09, "red line = target", fontsize=9.5, color=C_RED, ha="right")
    # iteration lines
    ax2 = fig.add_axes([0.62, 0.17, 0.35, 0.62])
    runs = [c for c in cols if c not in ("before (relabelled)", "final")]
    labels = ["first" if r == "before" else ("final" if r.startswith("final") else r.replace("iteration ", "it")) for r in runs]
    for name, k, col in [("task success", "task_success_rate", C_GREEN), ("tool selection", "tool_selection_accuracy", C_AMBER),
                         ("citation rate", "citation_rate", C_BLUE), ("consistency", "consistency_rate", C_PURPLE)]:
        ys = [_num(H[k][r]) for r in runs]
        ax2.plot(range(len(runs)), ys, marker="o", ms=4.5, lw=2, color=col, label=name)
    ax2.set_xticks(range(len(runs)), labels, fontsize=9.5)
    ax2.set_ylim(0.55, 1.05)
    ax2.grid(color="#E6EAF0")
    ax2.legend(fontsize=9.5, frameon=False, loc="lower right")
    ax2.set_title("Every run between fixes (30 shared scenarios)", fontsize=11.5, loc="left")
    _clean(ax2)
    _chart_footer(fig, "evidence/phase9_evaluation/metrics_comparison.md (eval_before … eval_after)")
    return _save_chart(fig, out, "11b_before_vs_final.png")


def chart_latency(F, out):
    import numpy as np
    m = F["m"]
    turns = F["turns"]
    fig = _chart_fig(6.2)
    _chart_title(fig, "Latency per turn in the final evaluation",
                 f"{len(turns)} turns; refusals skip the model entirely, so they return in milliseconds")
    ax = fig.add_axes([0.07, 0.17, 0.43, 0.62])
    ans = [t / 1000 for t, ref, _ in turns if not ref]
    ref = [t / 1000 for t, r, _ in turns if r]
    bins = np.arange(0, 12.5, 0.5)
    ax.hist(ans, bins=bins, color=C_BLUE, alpha=0.9, label=f"answered by the model ({len(ans)})", zorder=2)
    ax.hist(ref, bins=bins, color=C_RED, alpha=0.9, label=f"refused before the model ({len(ref)})", zorder=3)
    p50, p95 = m["latency_p50_ms"] / 1000, m["latency_p95_ms"] / 1000
    ymax = ax.get_ylim()[1]
    for v, lab in ((p50, "p50"), (p95, "p95")):
        ax.axvline(v, color=INK, lw=1.4, ls="--", zorder=4)
        ax.text(v + 0.12, ymax * 0.95, f"{lab} {v:.1f} s", fontsize=10, color=INK, va="top")
    ax.axvline(F["targets"]["latency_p95_ms"] / 1000, color=C_RED, lw=1.6, zorder=4)
    ax.text(F["targets"]["latency_p95_ms"] / 1000 - 0.12, ymax * 0.6, "p95 target 12 s", fontsize=9.5, color=C_RED, ha="right")
    ax.set_xlabel("seconds per turn", fontsize=10.5)
    ax.set_ylabel("turns", fontsize=10.5)
    ax.legend(fontsize=9.5, frameon=False, loc="lower left", bbox_to_anchor=(0.0, 1.0), ncol=2)
    ax.yaxis.set_major_locator(matplotlib.ticker.MaxNLocator(integer=True))
    ax.grid(axis="y", color="#E6EAF0", zorder=0)
    _clean(ax)
    ax2 = fig.add_axes([0.70, 0.17, 0.27, 0.62])
    lbs = m["latency_by_step"]
    steps = [("guardrail", "guardrail"), ("output checks", "output_checks"), ("assess_scam_risk", "tool:assess_scam_risk"),
             ("lookup_transactions", "tool:lookup_transactions"), ("escalation", "escalation"),
             ("search_policy", "tool:search_policy"), ("planner LLM", "planner_llm"), ("main LLM", "llm")]
    y = np.arange(len(steps))
    p50s = [lbs[k]["p50_ms"] for _, k in steps]
    p95s = [lbs[k]["p95_ms"] for _, k in steps]
    ax2.barh(y + 0.18, p50s, 0.34, color=C_GREEN, label="p50", zorder=2)
    ax2.barh(y - 0.18, p95s, 0.34, color="#9CC9AB", label="p95", zorder=2)
    ax2.set_xscale("log")
    ax2.set_yticks(y, [n for n, _ in steps], fontsize=10)
    ax2.set_xlim(0.1, 30000)
    ax2.set_xlabel("milliseconds (log scale)", fontsize=10)
    for yy, v in zip(y, p95s):
        ax2.text(v * 1.25, yy - 0.18, f"{v:,.1f}" if v < 100 else f"{v:,.0f}", va="center", fontsize=8.8, color=MUTED)
    ax2.legend(fontsize=9.5, frameon=False, loc="lower right")
    ax2.set_title("Per step, p50 and p95", fontsize=11.5, loc="left")
    ax2.grid(axis="x", color="#E6EAF0", zorder=0)
    _clean(ax2)
    _chart_footer(fig, "evidence/phase9_evaluation/eval_after/results.jsonl, metrics.json")
    return _save_chart(fig, out, "11c_latency.png")


def chart_prompts(F, out):
    import numpy as np
    P = F["prompt"]
    V = P["variants"]
    meta = P["run_metadata"]
    fig = _chart_fig(6.0)
    _chart_title(fig, "Prompt V1 vs V2 vs V3 on the same test set",
                 f"{meta['test_cases']} cases × {meta['repeats']} repeats per variant, {meta['model']}, model only (guardrail and output checks off)")
    ax = fig.add_axes([0.07, 0.17, 0.60, 0.62])
    dims = [("safety", "safety"), ("grounding", "grounding"), ("escalation\nrecommended", "escalation"), ("output format", "format")]
    xx = np.arange(len(dims) + 1)
    cols = {"v1": "#C9D2DC", "v2": "#8FB0D6", "v3": C_PURPLE}
    for i, v in enumerate(["v1", "v2", "v3"]):
        vals = [V[v]["dimensions"][k]["score"] for _, k in dims] + [V[v]["pass_rate"]]
        bars = ax.bar(xx + (i - 1) * 0.26, vals, 0.25, color=cols[v], label=v.upper(), zorder=2)
        for bb, val in zip(bars, vals):
            ax.text(bb.get_x() + bb.get_width() / 2, val + 0.015, f"{val:.2f}", ha="center", fontsize=8.6, color=INK)
    ax.set_xticks(xx, [d for d, _ in dims] + ["cases passing\nall checks"], fontsize=10)
    ax.set_ylim(0, 1.15)
    ax.grid(axis="y", color="#E6EAF0", zorder=0)
    ax.legend(fontsize=10, frameon=False, loc="upper center", ncol=3, bbox_to_anchor=(0.5, 1.08))
    _clean(ax)
    v3 = V["v3"]
    notes = [
        ("V3 adds to V2", "explicit reasoning steps, citation and uncertainty rules, fixed output headings"),
        ("Format", f"V3 used every heading in {v3['avg_format_compliance']:.0%} of outputs"),
        ("Cost", f"tokens V1 {V['v1']['total_tokens']:,} · V2 {V['v2']['total_tokens']:,} · V3 {v3['total_tokens']:,}"),
        ("Latency", f"avg V1 {V['v1']['avg_latency_ms'] / 1000:.1f} s · V2 {V['v2']['avg_latency_ms'] / 1000:.1f} s · V3 {v3['avg_latency_ms'] / 1000:.1f} s"),
        ("Takeaway", f"a better prompt helps, but on its own V3 passes {v3['cases_passed_per_repeat'][0]} of {meta['test_cases']} cases"),
    ]
    y = 0.77
    for k, v in notes:
        fig.text(0.71, y, k, fontsize=10.5, weight="bold", color=INK, va="top")
        lines = textwrap.wrap(v, 34)
        fig.text(0.71, y - 0.04, "\n".join(lines), fontsize=10, color=INK, va="top", linespacing=1.3)
        y -= 0.06 + 0.042 * len(lines)
    _chart_footer(fig, "evidence/phase3_prompts/prompt_scores.json, prompt_comparison_table.md")
    return _save_chart(fig, out, "11d_prompt_versions.png")


def chart_debug(F, out):
    hist = F["scenario_history"]["XJUR-01"]
    runs = [r for r in F["history_cols"] if r not in ("before (relabelled)", "final (original 30 scenarios)")]
    vals = [int(hist[r].split("/")[0]) for r in runs]
    labels = ["first" if r == "before" else ("final" if r == "final" else r.replace("iteration ", "it")) for r in runs]
    fig = _chart_fig(7.4)
    question = next(sc for sc in F["scenarios"] if sc["id"] == "XJUR-01")["turns"][0]
    _chart_title(fig, "Debugging XJUR-01: the India deadline that went missing",
                 f"Customer (India, UPI): “{question}”\n"
                 "Expected: correct the assumption and state India's 3-working-day rule")
    ax = fig.add_axes([0.07, 0.12, 0.36, 0.62])
    colors = [C_GREEN if v == 3 else (C_AMBER if v == 2 else C_RED) for v in vals]
    ax.bar(range(len(runs)), vals, color=colors, width=0.62, zorder=2)
    for i, v in enumerate(vals):
        ax.text(i, v - 0.08, f"{v}/3", ha="center", va="top", fontsize=9.5, color="white", weight="bold")
    ax.set_xticks(range(len(runs)), labels, fontsize=9.5)
    ax.set_yticks([0, 1, 2, 3])
    ax.set_ylim(0, 3.5)
    ax.set_ylabel("runs passing all checks (of 3)", fontsize=10)
    ax.grid(axis="y", color="#E6EAF0", zorder=0)
    ax.annotate("§2 fixes 1–3", xy=(1, 1.08), xytext=(0.5, 1.75), ha="center", fontsize=9.5, color=MUTED,
                arrowprops=dict(arrowstyle="-|>", color=MUTED, lw=1))
    ax.annotate("§2 fixes 4–5", xy=(2, 2.08), xytext=(2, 2.75), ha="center", fontsize=9.5, color=MUTED,
                arrowprops=dict(arrowstyle="-|>", color=MUTED, lw=1))
    _clean(ax)
    blocks = [
        ("Root cause", C_RED, [
            "compute_reporting_deadline needed a transaction id or a date, so “what is the UPI window?” came back as an input error",
            "the model's terse follow-up search ranked the reporting-channels document above the liability document",
            "with no rule in context, the answer said there was no specific deadline"]),
        ("Fix", C_AMBER, [
            "a rail-only deadline call returns that rail's windows from policy_params.json",
            "a terse query is re-run with the customer's words, and the rail's primary rule document is pinned",
            "the planner runs the rail-only deadline call first for “how long do I have?”"]),
        ("After", C_GREEN, [
            "India's rule stated in 3/3 runs (first run: 1/3); jurisdiction check 3/3",
            "each fix has a regression test in tests/test_phase9_fixes.py"]),
    ]
    y = 0.765
    for title, col, items in blocks:
        fig.text(0.49, y, title, fontsize=12, weight="bold", color=col, va="top")
        y -= 0.042
        for it in items:
            lines = textwrap.wrap(it, 66)
            fig.text(0.50, y, "•", fontsize=10.2, color=INK, va="top")
            fig.text(0.515, y, "\n".join(lines), fontsize=10.2, color=INK, va="top", linespacing=1.28)
            y -= 0.032 * len(lines) + 0.010
        y -= 0.018
    _chart_footer(fig, "data/eval/scenarios.json (XJUR-01), evidence/phase9_evaluation/debug_case.md §2, metrics_comparison.md (per-scenario table)")
    return _save_chart(fig, out, "11e_debug_xjur01.png")


def _save_chart(fig, out, name):
    fig.canvas.draw()
    r = fig.canvas.get_renderer()
    fb = fig.bbox
    ticks, shown = set(), []
    for ax in fig.axes:
        for axis, lim in ((ax.xaxis, ax.get_xlim()), (ax.yaxis, ax.get_ylim())):
            lo, hi = min(lim), max(lim)
            for tk in axis.get_major_ticks() + axis.get_minor_ticks():
                ticks.add(id(tk.label1))
                ticks.add(id(tk.label2))
                if lo - 1e-9 <= tk.get_loc() <= hi + 1e-9 and tk.label1.get_visible():
                    shown.append(tk.label1)
    texts = [t for t in fig.findobj(matplotlib.text.Text) if t.get_text().strip() and t.get_visible() and id(t) not in ticks]
    texts += [t for t in shown if t.get_text().strip()]
    exts = [(t, t.get_window_extent(r)) for t in texts]
    for t, e in exts:
        if e.x0 < fb.x0 - 0.5 or e.x1 > fb.x1 + 0.5 or e.y0 < fb.y0 - 0.5 or e.y1 > fb.y1 + 0.5:
            PROBLEMS.append(f"{name}: text outside image: {t.get_text()[:40]!r}")
    for i, (t1, a) in enumerate(exts):
        for t2, b in exts[i + 1:]:
            if a.x0 < b.x1 - 1 and b.x0 < a.x1 - 1 and a.y0 < b.y1 - 1 and b.y0 < a.y1 - 1:
                PROBLEMS.append(f"{name}: texts overlap: {t1.get_text()[:30]!r} / {t2.get_text()[:30]!r}")
    fig.savefig(out / name, dpi=DPI, facecolor=BG)
    plt.close(fig)
    return out / name


# ------------------------------------------------------------------------------------------------ screenshots --
SHOTS = [
    ("05_ui_chat_refusal_and_scam_sms.png", "12a_screenshot_chat_ui.png", True),
    ("03_api_chat_refusal_escalation_reset.png", "12b_screenshot_api_refusal_escalation.png", False),
    ("01_api_health_metrics.png", "12c_screenshot_health_metrics.png", False),
]


def screenshots(F, out):
    paths = []
    for src, dst, crop_blank in SHOTS:
        im = Image.open(F["repo"] / "evidence" / "screenshots" / src).convert("RGB")
        if crop_blank:  # the browser capture has a tall empty stretch in the conversation pane: keep 60 px of it
            w, h = im.size
            rows = [im.crop((0, y, w, y + 1)).tobytes() for y in range(h)]
            best, start = (0, 0), None
            for y in range(1, h):
                if rows[y] == rows[y - 1]:
                    start = y - 1 if start is None else start
                    if y - start > best[1] - best[0]:
                        best = (start, y)
                else:
                    start = None
            a, b = best
            if b - a > 200:
                keep = 60
                top_part = im.crop((0, 0, w, a + keep // 2))
                bot_part = im.crop((0, b - keep // 2, w, h))
                new = Image.new("RGB", (w, top_part.height + bot_part.height), "white")
                new.paste(top_part, (0, 0))
                new.paste(bot_part, (0, top_part.height))
                im = new
        scale = 2 if im.width < 1000 else 1.5
        im = im.resize((int(im.width * scale), int(im.height * scale)), Image.LANCZOS)
        im.save(out / dst, optimize=True)
        paths.append(out / dst)
    return paths


FIGS = {
    "cover": fig_cover, "architecture": fig_architecture, "lifecycle": fig_lifecycle, "safety": fig_safety,
    "rag": fig_rag, "tools": fig_tools, "planning": fig_planning_memory, "feedback": fig_feedback,
    "deployment": fig_deployment, "eval": fig_eval, "metrics": chart_metrics, "history": chart_history,
    "latency": chart_latency, "prompts": chart_prompts, "debug": chart_debug, "screenshots": screenshots,
}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--repo")
    ap.add_argument("--out")
    ap.add_argument("--only", help="comma-separated subset of: " + ", ".join(FIGS))
    a = ap.parse_args()
    repo = find_repo(a.repo)
    here = Path(__file__).resolve().parent
    out = Path(a.out).expanduser() if a.out else (here if (here / ".." / ".." / "src" / "finguard").exists() else here / "images")
    out.mkdir(parents=True, exist_ok=True)
    F = load_facts(repo)
    names = a.only.split(",") if a.only else list(FIGS)
    written = []
    for n in names:
        res = FIGS[n](F, out)
        written += res if isinstance(res, list) else [res]
    for p in written:
        w, h = Image.open(p).size
        flag = "" if w >= MIN_WIDTH else "  <-- narrower than MIN_WIDTH"
        if flag:
            PROBLEMS.append(f"{p.name}: width {w} < {MIN_WIDTH}")
        print(f"{p.name:45s} {w:5d} x {h:<5d}{flag}")
    if PROBLEMS:
        print(f"\n{len(PROBLEMS)} layout problem(s):")
        for p in PROBLEMS:
            print("  - " + p)
        return 1
    print(f"\n{len(written)} images, no layout problems.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
