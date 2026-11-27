from collections.abc import Iterator

import pytest
from nacl.signing import SigningKey

from agent import discord
from agent.config import get_settings

BODY = b'{"type":1}'
TIMESTAMP = "1764273600"


@pytest.fixture
def signing_key(monkeypatch: pytest.MonkeyPatch) -> Iterator[SigningKey]:
    key = SigningKey.generate()
    env = {
        "DATABASE_URL": "postgresql://test",
        "AI_GATEWAY_API_KEY": "test",
        "GITHUB_TOKEN": "test",
        "AGENT_API_SECRET": "test",
        "DISCORD_APPLICATION_ID": "1",
        "DISCORD_PUBLIC_KEY": key.verify_key.encode().hex(),
        "DISCORD_BOT_TOKEN": "test",
        "DISCORD_OWNER_ID": "2",
    }
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    get_settings.cache_clear()
    yield key
    get_settings.cache_clear()


def sign(key: SigningKey, body: bytes) -> str:
    return key.sign(TIMESTAMP.encode() + body).signature.hex()


def test_accepts_signed_request(signing_key: SigningKey) -> None:
    assert discord.verify_signature(BODY, sign(signing_key, BODY), TIMESTAMP)


def test_rejects_tampered_body(signing_key: SigningKey) -> None:
    assert not discord.verify_signature(b'{"type":2}', sign(signing_key, BODY), TIMESTAMP)


def test_rejects_other_key(signing_key: SigningKey) -> None:
    assert not discord.verify_signature(BODY, sign(SigningKey.generate(), BODY), TIMESTAMP)


def test_rejects_malformed_signature(signing_key: SigningKey) -> None:
    assert not discord.verify_signature(BODY, "not-hex", TIMESTAMP)
