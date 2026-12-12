import os
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

import httpx
import pytest

from agent import api
from agent.comparisons import save_alternative
from agent.config import get_settings
from agent.db import get_engine, get_sessionmaker
from agent.models import Comparison, ComparisonStatus, Task, TaskKind, TaskSource, TaskStatus
from agent.schemas import (
    AlternativeInput,
    ComparisonInput,
    comparison_workflow_id,
    task_workflow_id,
    workflow_task_id,
)


def shown(comparison_id: UUID) -> api.ReadyComparisonOut:
    comparison = Comparison(
        id=comparison_id,
        status=ComparisonStatus.READY,
        alternative="second",
        created_at=datetime.now(UTC),
    )
    return api.ReadyComparisonOut.model_validate(comparison)


def test_version_order_is_fixed_per_comparison() -> None:
    comparison_id = uuid4()
    assert shown(comparison_id).alternative_first == shown(comparison_id).alternative_first
    assert shown(UUID(int=0)).alternative_first != shown(UUID(int=1)).alternative_first


def test_comparison_searches_bill_the_task() -> None:
    task_id = uuid4()
    assert workflow_task_id(comparison_workflow_id(task_id, uuid4())) == task_id
    assert workflow_task_id(task_workflow_id(task_id)) == task_id


class FakeTemporal:
    def __init__(self) -> None:
        self.started: list[tuple[ComparisonInput, str]] = []

    async def start_workflow(self, workflow: Any, input: ComparisonInput, **options: Any) -> None:
        self.started.append((input, options["id"]))


@pytest.fixture
async def agent_api(
    monkeypatch: pytest.MonkeyPatch, settings_env: None
) -> AsyncIterator[tuple[httpx.AsyncClient, FakeTemporal]]:
    database_url = os.environ.get("TEST_DATABASE_URL")
    if database_url is None:
        pytest.skip("TEST_DATABASE_URL is not set")
    monkeypatch.setenv("DATABASE_URL", database_url)
    get_settings.cache_clear()
    get_engine.cache_clear()
    get_sessionmaker.cache_clear()
    temporal = FakeTemporal()
    api.app.dependency_overrides[api.temporal] = lambda: temporal
    transport = httpx.ASGITransport(api.app)
    headers = {"Authorization": "Bearer test"}
    async with httpx.AsyncClient(
        transport=transport, base_url="http://agent", headers=headers
    ) as client:
        yield client, temporal
    api.app.dependency_overrides.clear()
    await get_engine().dispose()
    get_engine.cache_clear()
    get_sessionmaker.cache_clear()


async def add_task(kind: TaskKind, status: TaskStatus) -> UUID:
    task = Task(
        prompt="What is Temporal?",
        source=TaskSource.CONSOLE,
        kind=kind,
        status=status,
        plan="Look it up\n1. search",
        result="Temporal runs durable workflows.",
    )
    async with get_sessionmaker().begin() as session:
        session.add(task)
    return task.id


async def test_comparison_reruns_the_tasks_plan(
    agent_api: tuple[httpx.AsyncClient, FakeTemporal],
) -> None:
    client, temporal = agent_api
    task_id = await add_task(TaskKind.RESEARCH, TaskStatus.DONE)

    response = await client.post(f"/tasks/{task_id}/comparisons")

    assert response.status_code == 201
    assert response.json()["status"] == "generating"
    [(input, workflow_id)] = temporal.started
    assert input.task.plan == "Look it up\n1. search"
    assert workflow_task_id(workflow_id) == task_id


@pytest.mark.parametrize(
    ("kind", "status", "detail"),
    [
        (TaskKind.RESEARCH, TaskStatus.RUNNING, "Task is not done"),
        (TaskKind.CODE, TaskStatus.DONE, "Only research tasks have comparisons"),
        (TaskKind.MESSAGE, TaskStatus.DONE, "Only research tasks have comparisons"),
    ],
)
async def test_comparison_needs_a_done_research_task(
    agent_api: tuple[httpx.AsyncClient, FakeTemporal],
    kind: TaskKind,
    status: TaskStatus,
    detail: str,
) -> None:
    client, temporal = agent_api
    task_id = await add_task(kind, status)

    response = await client.post(f"/tasks/{task_id}/comparisons")

    assert (response.status_code, response.json()["detail"]) == (409, detail)
    assert temporal.started == []


async def test_only_one_comparison_is_open_per_task(
    agent_api: tuple[httpx.AsyncClient, FakeTemporal],
) -> None:
    client, temporal = agent_api
    task_id = await add_task(TaskKind.RESEARCH, TaskStatus.DONE)

    first = await client.post(f"/tasks/{task_id}/comparisons")
    second = await client.post(f"/tasks/{task_id}/comparisons")

    assert first.status_code == 201
    assert (second.status_code, second.json()["detail"]) == (409, "A comparison is already open")
    assert len(temporal.started) == 1


async def test_choice_is_saved_once(agent_api: tuple[httpx.AsyncClient, FakeTemporal]) -> None:
    client, _ = agent_api
    task_id = await add_task(TaskKind.RESEARCH, TaskStatus.DONE)
    comparison_id = UUID((await client.post(f"/tasks/{task_id}/comparisons")).json()["id"])

    early = await client.post(f"/comparisons/{comparison_id}/choice", json={"choice": "same"})
    await save_alternative(AlternativeInput(comparison_id=comparison_id, alternative="second"))
    chosen = await client.post(f"/comparisons/{comparison_id}/choice", json={"choice": "original"})
    again = await client.post(f"/comparisons/{comparison_id}/choice", json={"choice": "same"})
    task = (await client.get(f"/tasks/{task_id}")).json()

    assert (early.status_code, early.json()["detail"]) == (409, "Comparison is generating")
    assert chosen.status_code == 200
    assert (again.status_code, again.json()["detail"]) == (409, "Comparison is decided")
    [comparison] = task["comparisons"]
    assert (comparison["status"], comparison["choice"]) == ("decided", "original")
    assert comparison["alternative"] == "second"
    assert (await client.post(f"/tasks/{task_id}/comparisons")).status_code == 201
