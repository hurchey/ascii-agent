import os
from collections.abc import AsyncIterator, Iterator

import pytest
from nacl.signing import SigningKey

from agent.config import get_settings
from agent.db import get_engine, get_sessionmaker


@pytest.fixture
def signing_key() -> SigningKey:
    return SigningKey.generate()


@pytest.fixture(autouse=True)
def settings_env(monkeypatch: pytest.MonkeyPatch, signing_key: SigningKey) -> Iterator[None]:
    env = {
        "DATABASE_URL": "postgresql://test",
        "AI_GATEWAY_API_KEY": "test",
        "GITHUB_TOKEN": "test",
        "AGENT_API_SECRET": "test",
        "MCP_SECRET": "test-mcp",
        "DISCORD_APPLICATION_ID": "1",
        "DISCORD_PUBLIC_KEY": signing_key.verify_key.encode().hex(),
        "DISCORD_BOT_TOKEN": "test",
        "DISCORD_OWNER_ID": "2",
    }
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
async def test_database(monkeypatch: pytest.MonkeyPatch, settings_env: None) -> AsyncIterator[None]:
    database_url = os.environ.get("TEST_DATABASE_URL")
    if database_url is None:
        pytest.skip("TEST_DATABASE_URL is not set")
    monkeypatch.setenv("DATABASE_URL", database_url)
    get_settings.cache_clear()
    get_engine.cache_clear()
    get_sessionmaker.cache_clear()
    yield
    await get_engine().dispose()
    get_engine.cache_clear()
    get_sessionmaker.cache_clear()
