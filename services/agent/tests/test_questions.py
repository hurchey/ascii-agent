from collections.abc import AsyncIterator
from uuid import UUID

import httpx
import pytest

from agent import api
from agent.db import get_sessionmaker
from agent.models import Approval, ApprovalReason, ApprovalStatus, Task, TaskSource


@pytest.fixture
async def agent_api(test_database: None) -> AsyncIterator[httpx.AsyncClient]:
    # Answering a question never signals Temporal.
    api.app.dependency_overrides[api.temporal] = lambda: None
    transport = httpx.ASGITransport(api.app)
    headers = {"Authorization": "Bearer test"}
    async with httpx.AsyncClient(
        transport=transport, base_url="http://agent", headers=headers
    ) as client:
        yield client
    api.app.dependency_overrides.clear()


async def add_question(question: str) -> UUID:
    approval = Approval(reason=ApprovalReason.QUESTION, summary=question)
    async with get_sessionmaker().begin() as session:
        session.add(approval)
    return approval.id


async def add_task_approval() -> UUID:
    async with get_sessionmaker().begin() as session:
        task = Task(prompt="Ship the cache", source=TaskSource.CONSOLE)
        session.add(task)
        await session.flush()
        approval = Approval(task_id=task.id, reason=ApprovalReason.MERGE_PR, summary="Merge it?")
        session.add(approval)
    return approval.id


async def test_questions_are_listed_newest_first(agent_api: httpx.AsyncClient) -> None:
    older = await add_question("Use Redis for the cache?")
    task_approval = await add_task_approval()
    newer = await add_question("Cache for one hour?")

    response = await agent_api.get("/questions")

    assert response.status_code == 200
    questions = response.json()
    assert [question["id"] for question in questions[:2]] == [str(newer), str(older)]
    assert questions[0]["question"] == "Cache for one hour?"
    assert str(task_approval) not in [question["id"] for question in questions]


async def test_pending_questions_come_before_answered_ones(agent_api: httpx.AsyncClient) -> None:
    pending = await add_question("Delete the old branch?")
    answered = await add_question("Rename the table?")
    async with get_sessionmaker().begin() as session:
        (await session.get_one(Approval, answered)).status = ApprovalStatus.APPROVED

    ids = [question["id"] for question in (await agent_api.get("/questions")).json()]

    assert ids.index(str(pending)) < ids.index(str(answered))


async def test_an_answer_and_its_note_are_saved_once(agent_api: httpx.AsyncClient) -> None:
    question_id = await add_question("Use Redis for the cache?")

    answer = await agent_api.post(
        f"/approvals/{question_id}", json={"approved": True, "note": "Only for sessions."}
    )
    again = await agent_api.post(f"/approvals/{question_id}", json={"approved": False})
    questions = (await agent_api.get("/questions")).json()

    assert answer.status_code == 202
    assert (again.status_code, again.json()["detail"]) == (409, "Approval already approved")
    [question] = [question for question in questions if question["id"] == str(question_id)]
    assert (question["status"], question["note"]) == ("approved", "Only for sessions.")
    assert question["decided_at"] is not None
