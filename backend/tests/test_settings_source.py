"""Regression tests for where the configuration comes from.

ISSUE: `.env` was loaded in three places (api_call, the database session, the checkpointer),
and the database URLs were read with os.getenv instead of through core/settings.py. Now settings
is the one source: it loads `.env` once, holds the database URLs, and an integration's
credential is read through `credential()` by the variable name its config gives, so new
integrations need no new setting.
"""

import os
from pathlib import Path

import app.agent.nodes.api_call as api_call
from app.core.settings import credential

ROOT = Path(__file__).parents[1]


def test_env_is_loaded_in_one_place():
    loading = [
        str(path.relative_to(ROOT))
        for folder in ("app", "migrations")
        for path in (ROOT / folder).rglob("*.py")
        if "load_dotenv(" in path.read_text()
    ]
    assert loading == ["app/core/settings.py"]


def test_credentials_are_read_through_settings(monkeypatch):
    monkeypatch.setenv("EXAMPLE_INTEGRATION_KEY", "secret-value")
    assert credential("EXAMPLE_INTEGRATION_KEY") == "secret-value"
    assert "os.getenv" not in Path(api_call.__file__).read_text()
    assert os.getenv("EXAMPLE_INTEGRATION_KEY") == "secret-value"
