"""Render docs/architecture.dot -> docs/architecture.png and docs/workflow.dot -> docs/workflow.png with Graphviz `dot`
(Mermaid sources: docs/architecture.mmd and the workflow block in docs/Problem_Framing.md).

Usage: .venv/bin/python scripts/render_architecture.py
Falls back to a simple matplotlib box diagram if `dot` is not installed.
"""
import _bootstrap  # noqa: F401
import shutil
import subprocess
import sys

from finguard.config import ROOT

DOCS = ROOT / "docs"
DOT_CANDIDATES = [shutil.which("dot"), "/opt/homebrew/bin/dot", "/usr/local/bin/dot", "/usr/bin/dot"]


def render_with_dot(dot_bin: str) -> None:
    for name in ("architecture", "workflow"):
        subprocess.run([dot_bin, "-Tpng", "-Gdpi=150", str(DOCS / f"{name}.dot"), "-o", str(DOCS / f"{name}.png")],
                       check=True, timeout=60)


def render_fallback() -> None:  # pragma: no cover - only used when Graphviz is missing
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    steps = ["Customer message", "1 Redactor", "2 Pre-LLM guardrail", "3 Planner + memory", "4 LLM agent loop + 6 read-only tools",
             "5 Post-LLM output checks", "6 Escalation policy + handoff packet", "Answer + JSON logs"]
    fig, ax = plt.subplots(figsize=(6, 8))
    for i, s in enumerate(steps):
        y = len(steps) - i
        ax.text(0.5, y, s, ha="center", va="center", bbox=dict(boxstyle="round", fc="#eef3fb", ec="#3b5b92"))
        if i:
            ax.annotate("", xy=(0.5, y + 0.25), xytext=(0.5, y + 0.75), arrowprops=dict(arrowstyle="<-"))
    ax.set_xlim(0, 1)
    ax.set_ylim(0, len(steps) + 1)
    ax.axis("off")
    fig.savefig(DOCS / "architecture.png", dpi=150, bbox_inches="tight")


def main() -> int:
    dot_bin = next((p for p in DOT_CANDIDATES if p and shutil.which(p)), None)
    if dot_bin:
        render_with_dot(dot_bin)
        how = f"graphviz ({dot_bin})"
    else:
        render_fallback()
        how = "matplotlib fallback"
    sizes = {n: (DOCS / f"{n}.png").stat().st_size if (DOCS / f"{n}.png").exists() else 0 for n in ("architecture", "workflow")}
    print(f"written via {how}: " + ", ".join(f"{n}.png {s} bytes" for n, s in sizes.items()))
    return 0 if sizes["architecture"] > 0 else 1


if __name__ == "__main__":
    sys.exit(main())
