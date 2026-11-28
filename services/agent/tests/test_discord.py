from nacl.signing import SigningKey

from agent import discord

BODY = b'{"type":1}'
TIMESTAMP = "1764273600"


def sign(key: SigningKey, body: bytes) -> str:
    return key.sign(TIMESTAMP.encode() + body).signature.hex()


def test_accepts_signed_request(signing_key: SigningKey) -> None:
    assert discord.verify_signature(BODY, sign(signing_key, BODY), TIMESTAMP)


def test_rejects_tampered_body(signing_key: SigningKey) -> None:
    assert not discord.verify_signature(b'{"type":2}', sign(signing_key, BODY), TIMESTAMP)


def test_rejects_other_key() -> None:
    assert not discord.verify_signature(BODY, sign(SigningKey.generate(), BODY), TIMESTAMP)


def test_rejects_malformed_signature() -> None:
    assert not discord.verify_signature(BODY, "not-hex", TIMESTAMP)
