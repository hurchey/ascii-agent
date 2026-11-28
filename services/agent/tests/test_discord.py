import time

from nacl.signing import SigningKey

from agent import discord

BODY = b'{"type":1}'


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
