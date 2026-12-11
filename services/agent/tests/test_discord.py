import json
import time
from typing import Any

import httpx
import pytest
from nacl.signing import SigningKey

from agent import api, discord

BODY = b'{"type":1}'
RealAsyncClient = httpx.AsyncClient


def now() -> str:
    return str(int(time.time()))


def sign(key: SigningKey, body: bytes, timestamp: str) -> str:
    return key.sign(timestamp.encode() + body).signature.hex()


def test_accepts_signed_request(signing_key: SigningKey) -> None:
    timestamp = now()
    assert discord.verify_signature(BODY, sign(signing_key, BODY, timestamp), timestamp)


def test_rejects_tampered_body(signing_key: SigningKey) -> None:
    timestamp = now()
    signature = sign(signing_key, BODY, timestamp)
    assert not discord.verify_signature(b'{"type":2}', signature, timestamp)


def test_rejects_other_key() -> None:
    timestamp = now()
    signature = sign(SigningKey.generate(), BODY, timestamp)
    assert not discord.verify_signature(BODY, signature, timestamp)


def test_rejects_malformed_signature() -> None:
    assert not discord.verify_signature(BODY, "not-hex", now())


def test_rejects_replayed_old_request(signing_key: SigningKey) -> None:
    stale = str(int(time.time()) - discord.MAX_REQUEST_AGE_SECONDS - 60)
    assert not discord.verify_signature(BODY, sign(signing_key, BODY, stale), stale)


async def interact(signing_key: SigningKey, payload: dict[str, object]) -> dict[str, Any]:
    body = json.dumps(payload).encode()
    timestamp = now()
    api.app.dependency_overrides[api.temporal] = lambda: None
    transport = httpx.ASGITransport(api.app)
    async with RealAsyncClient(transport=transport, base_url="http://agent") as client:
        response = await client.post(
            "/discord/interactions",
            content=body,
            headers={
                "x-signature-ed25519": sign(signing_key, body, timestamp),
                "x-signature-timestamp": timestamp,
            },
        )
    api.app.dependency_overrides.clear()
    return response.json()


def say_command(user_id: str) -> dict[str, object]:
    return {
        "type": 2,
        "token": "command-token",
        "user": {"id": user_id},
        "data": {"name": "say", "options": [{"name": "message", "value": "gm @everyone"}]},
    }


def say_button(custom_id: str) -> dict[str, object]:
    return {
        "type": 3,
        "token": "button-token",
        "user": {"id": "2"},
        "data": {"custom_id": custom_id},
        "message": {"content": "gm @everyone"},
    }


@pytest.fixture
def discord_posts(monkeypatch: pytest.MonkeyPatch) -> list[httpx.Request]:
    posts: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        posts.append(request)
        return httpx.Response(200, json={})

    def fake_client(**kwargs: Any) -> httpx.AsyncClient:
        return RealAsyncClient(transport=httpx.MockTransport(handle), **kwargs)

    monkeypatch.setattr(discord.httpx, "AsyncClient", fake_client)
    return posts


async def test_say_shows_a_private_preview_with_send_and_cancel(signing_key: SigningKey) -> None:
    response = await interact(signing_key, say_command("2"))

    data = response["data"]
    assert data["content"] == "gm @everyone"
    assert data["flags"] == discord.EPHEMERAL
    assert data["allowed_mentions"] == {"parse": []}
    buttons = data["components"][0]["components"]
    assert [button["custom_id"] for button in buttons] == [discord.SEND, discord.CANCEL]


async def test_say_refuses_anyone_but_the_owner(signing_key: SigningKey) -> None:
    response = await interact(signing_key, say_command("99"))

    assert response["data"]["content"] == "This agent only answers its owner."


async def test_send_clears_the_preview_and_posts_the_text_without_mentions(
    signing_key: SigningKey, discord_posts: list[httpx.Request]
) -> None:
    response = await interact(signing_key, say_button(discord.SEND))

    assert response == {"type": 7, "data": {"content": "sent", "components": []}}
    [post] = discord_posts
    assert post.url.path == "/api/v10/webhooks/1/button-token"
    assert json.loads(post.content) == {
        "content": "gm @everyone",
        "allowed_mentions": {"parse": []},
    }


async def test_cancel_clears_the_preview_and_posts_nothing(
    signing_key: SigningKey, discord_posts: list[httpx.Request]
) -> None:
    response = await interact(signing_key, say_button(discord.CANCEL))

    assert response == {"type": 7, "data": {"content": "cancelled", "components": []}}
    assert discord_posts == []
