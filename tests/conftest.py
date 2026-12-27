import pytest

from finguard.config import Settings


@pytest.fixture
def tmp_settings(tmp_path):
    """Isolated settings: runtime files and vector store go to a temp dir; no network.

    The model-loop tests script the model's exact tool calls, so the planner's fact-gathering prefetch is off here;
    tests of the prefetch itself enable it explicitly (planner_prefetch=True) with an offline retriever."""
    return Settings(var_dir=tmp_path / "var", chroma_dir=tmp_path / "chroma", planner_prefetch=False)
