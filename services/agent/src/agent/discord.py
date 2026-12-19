import asyncio
import time
from enum import IntEnum
from uuid import UUID

import httpx
from nacl.exceptions import BadSignatureError
from nacl.signing import VerifyKey
from pydantic import BaseModel

from agent.config import get_settings

DISCORD_API = "https://discord.com/api/v10"
MAX_REQUEST_AGE_SECONDS = 300
APPROVE = "approve"
REJECT = "reject"
ADMIT = "admit"
DENY = "deny"
SEND = "send"
CANCEL = "cancel"
EPHEMERAL = 64


class InteractionType(IntEnum):
    PING = 1
    APPLICATION_COMMAND = 2
    MESSAGE_COMPONENT = 3


class ResponseType(IntEnum):
    PONG = 1
    CHANNEL_MESSAGE = 4
    UPDATE_MESSAGE = 7


class DiscordUser(BaseModel):
    id: str


class DiscordMember(BaseModel):
    user: DiscordUser


class CommandOption(BaseModel):
    name: str
    value: str


class InteractionData(BaseModel):
    name: str | None = None
    custom_id: str | None = None
    options: list[CommandOption] = []


class InteractionMessage(BaseModel):
    content: str


class Interaction(BaseModel):
    type: InteractionType
    token: str
    data: InteractionData | None = None
    message: InteractionMessage | None = None
    user: DiscordUser | None = None
    member: DiscordMember | None = None

    @property
    def user_id(self) -> str | None:
        if self.member is not None:
            return self.member.user.id
        return self.user.id if self.user is not None else None


def verify_signature(body: bytes, signature: str, timestamp: str) -> bool:
    # A signed request stays valid forever, so old timestamps are rejected to stop replays.
    if not timestamp.isdigit() or abs(time.time() - int(timestamp)) > MAX_REQUEST_AGE_SECONDS:
        return False
    key = VerifyKey(bytes.fromhex(get_settings().discord_public_key))
    try:
        key.verify(timestamp.encode() + body, bytes.fromhex(signature))
    except (BadSignatureError, ValueError):
        return False
    return True


def bot_headers() -> dict[str, str]:
    return {"Authorization": f"Bot {get_settings().discord_bot_token.get_secret_value()}"}


def task_url(task_id: UUID) -> str:
    return f"{get_settings().console_url}/console/tasks/{task_id}"


def decision_buttons(approve_id: str, reject_id: str) -> list[dict[str, object]]:
    return [
        {"type": 2, "style": 3, "label": "approve", "custom_id": approve_id},
        {"type": 2, "style": 4, "label": "reject", "custom_id": reject_id},
    ]


async def send_owner_dm(content: str, buttons: list[dict[str, object]]) -> None:
    settings = get_settings()
    async with httpx.AsyncClient(base_url=DISCORD_API, headers=bot_headers()) as client:
        channel = await client.post(
            "/users/@me/channels", json={"recipient_id": settings.discord_owner_id}
        )
        channel.raise_for_status()
        message = await client.post(
            f"/channels/{channel.json()['id']}/messages",
            json={
                "content": content,
                "allowed_mentions": {"parse": []},
                # Discord rejects an action row with no buttons in it.
                "components": [{"type": 1, "components": buttons}] if buttons else [],
            },
        )
        message.raise_for_status()


def say_preview(text: str) -> dict[str, object]:
    return {
        "type": ResponseType.CHANNEL_MESSAGE,
        "data": {
            "content": text,
            "flags": EPHEMERAL,
            "allowed_mentions": {"parse": []},
            "components": [
                {
                    "type": 1,
                    "components": [
                        {"type": 2, "style": 3, "label": "send", "custom_id": SEND},
                        {"type": 2, "style": 2, "label": "cancel", "custom_id": CANCEL},
                    ],
                }
            ],
        },
    }


async def post_followup(token: str, content: str) -> None:
    application_id = get_settings().discord_application_id
    async with httpx.AsyncClient(base_url=DISCORD_API) as client:
        response = await client.post(
            f"/webhooks/{application_id}/{token}",
            json={"content": content, "allowed_mentions": {"parse": []}},
        )
        response.raise_for_status()


async def send_approval_dm(approval_id: UUID, task_id: UUID | None, summary: str) -> None:
    buttons = decision_buttons(f"{APPROVE}:{approval_id}", f"{REJECT}:{approval_id}")
    if task_id is None:
        await send_owner_dm(f"**an agent asks**\n{summary}", buttons)
        return
    buttons.append({"type": 2, "style": 5, "label": "open in console", "url": task_url(task_id)})
    await send_owner_dm(f"**needs you**\n{summary}", buttons)


async def send_waitlist_dm(entry_id: int, email: str, note: str) -> None:
    await send_owner_dm(
        f"**waitlist**\n{email}\n{note or '(no note)'}",
        decision_buttons(f"{ADMIT}:{entry_id}", f"{DENY}:{entry_id}"),
    )


COMMANDS = [
    {
        "name": "task",
        "description": "Give the agent a task",
        "options": [
            {"type": 3, "name": "prompt", "description": "What to do", "required": True},
        ],
        "integration_types": [0, 1],
        "contexts": [0, 1, 2],
    },
    {
        "name": "status",
        "description": "Show recent tasks",
        "integration_types": [0, 1],
        "contexts": [0, 1, 2],
    },
    {
        "name": "say",
        "description": "Post a message here as the bot, after a private preview",
        "options": [
            {
                "type": 3,
                "name": "message",
                "description": "What to post",
                "required": True,
                "max_length": 2000,
            },
        ],
        "integration_types": [0, 1],
        "contexts": [0, 1, 2],
    },
]


async def register_commands() -> None:
    settings = get_settings()
    async with httpx.AsyncClient(base_url=DISCORD_API, headers=bot_headers()) as client:
        response = await client.put(
            f"/applications/{settings.discord_application_id}/commands", json=COMMANDS
        )
        response.raise_for_status()
        print(f"registered {len(response.json())} commands")


if __name__ == "__main__":
    asyncio.run(register_commands())
