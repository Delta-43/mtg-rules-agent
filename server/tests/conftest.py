from pathlib import Path

import pytest

from core_config import Config


@pytest.fixture(autouse=True)
def isolated_settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Never the developer's own database, key or web search."""
    monkeypatch.setattr(Config, "DB_PATH", str(tmp_path / "test.db"))
    for name in ("API_KEY", "SEARXNG_URL", "BRAVE_SEARCH_API_KEY"):
        monkeypatch.setattr(Config, name, "")
