"""Shared fixtures: every test runs without the developer's real .env values."""

import pytest

_ISOLATED_ENV_VARS = ("CHAMPRO_API_KEY", "CHAMPRO_BASE_URL")

FAKE_KEY = "11111111-2222-3333-4444-555555555555"


@pytest.fixture(autouse=True)
def _isolate_from_local_env(monkeypatch):
    for name in _ISOLATED_ENV_VARS:
        monkeypatch.delenv(name, raising=False)
