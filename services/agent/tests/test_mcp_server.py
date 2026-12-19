import json
from typing import Any
from uuid import UUID

import httpx
import pytest
from sqlalchemy import func, select

from agent import api, mcp_server
from agent.db import get_sessionmaker
from agent.models import Approval

MCP_HEADERS = {
    "Authorization": "Bearer test-mcp",
    "Accept": "application/json, text/event-stream",
    "MCP-Protocol-Version": "2025-06-18",
}


async def post_mcp(headers: dict[str, str], body: dict[str, Any]) -> httpx.Response:
    # The SDK's session manager runs only once, so each request gets a fresh app.
    transport = httpx.ASGITransport(mcp_server.mcp_app())
    async with mcp_server.server.session_manager.run():
        async with httpx.AsyncClient(transport=transport, base_url="http://agent") as client:
            return await client.post("/", headers=headers, json=body)


def rpc_result(response: httpx.Response) -> dict[str, Any]:
    data = next(line for line in response.text.splitlines() if line.startswith("data: "))
    return json.loads(data.removeprefix("data: "))["result"]


async def test_mcp_refuses_requests_without_its_secret() -> None:
    for secret in ("", "Bearer test"):
        response = await post_mcp({"Authorization": secret}, {})
        assert response.status_code == 401


async def test_mcp_lists_its_tools() -> None:
    response = await post_mcp(MCP_HEADERS, {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})

    assert [tool["name"] for tool in rpc_result(response)["tools"]] == [
        "get_preferences",
        "recall_past_run",
        "ask_eric",
        "get_answer",
    ]


async def count_approvals() -> int:
    async with get_sessionmaker()() as session:
        return await session.scalar(select(func.count()).select_from(Approval)) or 0


async def test_eric_answers_a_question_once(
    test_database: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    sent: list[tuple[UUID, UUID | None, str]] = []

    async def send_approval_dm(approval_id: UUID, task_id: UUID | None, summary: str) -> None:
        sent.append((approval_id, task_id, summary))

    monkeypatch.setattr(mcp_server, "send_approval_dm", send_approval_dm)
    reply = await mcp_server.ask_eric("Use Redis for the cache?")
    [(question_id, task_id, summary)] = sent
    assert (task_id, summary) == (None, "Use Redis for the cache?")
    assert str(question_id) in reply
    assert await mcp_server.get_answer(question_id) == "Eric has not answered yet."

    # Answering a question never signals Temporal.
    api.app.dependency_overrides[api.temporal] = lambda: None
    transport = httpx.ASGITransport(api.app)
    headers = {"Authorization": "Bearer test"}
    async with httpx.AsyncClient(
        transport=transport, base_url="http://agent", headers=headers
    ) as rest:
        answer = await rest.post(
            f"/approvals/{question_id}", json={"approved": False, "note": "Use Postgres."}
        )
        again = await rest.post(f"/approvals/{question_id}", json={"approved": True})
    api.app.dependency_overrides.clear()

    assert answer.status_code == 202
    assert await mcp_server.get_answer(question_id) == "Eric rejected and said: Use Postgres."
    assert again.status_code == 409


async def test_question_is_not_saved_when_the_dm_fails(
    test_database: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def send_approval_dm(approval_id: UUID, task_id: UUID | None, summary: str) -> None:
        raise httpx.ConnectError("Discord is down")

    monkeypatch.setattr(mcp_server, "send_approval_dm", send_approval_dm)
    before = await count_approvals()
    with pytest.raises(httpx.ConnectError):
        await mcp_server.ask_eric("Ship it?")
    assert await count_approvals() == before
