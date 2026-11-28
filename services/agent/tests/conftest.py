from collections.abc import Iterator

import pytest
from nacl.signing import SigningKey

from agent.config import get_settings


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
