import asyncio
import json
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import Any
from uuid import UUID, uuid4

import pytest
from temporalio import activity
from temporalio.client import WorkflowFailureError, WorkflowHandle
from temporalio.openai_agents.testing import AgentEnvironment, ResponseBuilders, TestModel
from temporalio.testing import WorkflowEnvironment
from temporalio.worker import Worker

from agent.models import EventKind, TaskKind, TaskStatus
from agent.schemas import (
    ApprovalInput,
    ApprovalNotice,
    Decision,
    EventInput,
    GradeInput,
    Plan,
    Review,
    TaskSnapshot,
    TaskUpdate,
    TeamModels,
    UsageInput,
    WorkflowInput,
    task_workflow_id,
)
from agent.workflows import LearnWorkflow, TaskWorkflow

TASK_QUEUE = "test"
MODELS = TeamModels(
    planner="planner-model",
    worker="worker-model",
    reviewer="reviewer-model",
    learner="learner-model",
)


class FakeActivities:
    def __init__(self, spent: float) -> None:
        self.spent = spent
        self.usage: list[UsageInput] = []
        self.events: list[EventInput] = []
        self.updates: list[TaskUpdate] = []
        self.approvals: list[ApprovalInput] = []

    @activity.defn(name="get_task")
    async def get_task(self, task_id: UUID) -> TaskSnapshot:
        return TaskSnapshot(prompt="What is Temporal?")

    @activity.defn(name="load_profile")
    async def load_profile(self) -> list[str]:
        return []

    @activity.defn(name="update_task")
    async def update_task(self, update: TaskUpdate) -> None:
        self.updates.append(update)

    @activity.defn(name="add_event")
    async def add_event(self, event: EventInput) -> None:
        self.events.append(event)

    @activity.defn(name="spend_today")
    async def spend_today(self) -> float:
        return self.spent

    @activity.defn(name="record_usage")
    async def record_usage(self, usage: UsageInput) -> None:
        self.usage.append(usage)

    @activity.defn(name="save_grade")
    async def save_grade(self, grade: GradeInput) -> None:
        pass

    @activity.defn(name="create_approval")
    async def create_approval(self, request: ApprovalInput) -> UUID:
        self.approvals.append(request)
        return request.approval_id

    @activity.defn(name="notify_approval")
    async def notify_approval(self, notice: ApprovalNotice) -> None:
        pass

    @activity.defn(name="resolve_approval")
    async def resolve_approval(self, decision: Decision) -> None:
        pass

    @activity.defn(name="web_search")
    async def web_search(self, query: str) -> str:
        return "Temporal is a durable execution platform."

    def all(self) -> list[Callable[..., Any]]:
        return [
            self.get_task,
            self.load_profile,
            self.update_task,
            self.add_event,
            self.spend_today,
            self.record_usage,
            self.save_grade,
            self.create_approval,
            self.notify_approval,
            self.resolve_approval,
            self.web_search,
        ]


def planner_only(plan: Plan) -> TestModel:
    return TestModel.returning_responses([ResponseBuilders.output_message(plan.model_dump_json())])


def research_model() -> TestModel:
    plan = Plan(kind=TaskKind.RESEARCH, repo=None, summary="Look it up", steps=["search"])
    return TestModel.returning_responses(
        [
            ResponseBuilders.output_message(plan.model_dump_json()),
            ResponseBuilders.tool_call(json.dumps({"query": "temporal"}), "web_search"),
            ResponseBuilders.output_message("Temporal runs durable workflows."),
            ResponseBuilders.output_message(Review(score=5, feedback="Good").model_dump_json()),
        ]
    )


@pytest.fixture
async def temporal() -> AsyncIterator[WorkflowEnvironment]:
    async with await WorkflowEnvironment.start_local() as env:
        yield env


@asynccontextmanager
async def start(
    temporal: WorkflowEnvironment, fakes: FakeActivities, model: TestModel
) -> AsyncIterator[WorkflowHandle[TaskWorkflow, None]]:
    async with AgentEnvironment(model=model) as agents:
        client = agents.applied_on_client(temporal.client)
        async with Worker(
            client,
            task_queue=TASK_QUEUE,
            workflows=[TaskWorkflow, LearnWorkflow],
            activities=fakes.all(),
        ):
            task_id = uuid4()
            yield await client.start_workflow(
                TaskWorkflow.run,
                WorkflowInput(
                    task_id=task_id,
                    models=MODELS,
                    daily_spend_cap_usd=5.0,
                    allowed_repos=["eric/site"],
                ),
                id=task_workflow_id(task_id),
                task_queue=TASK_QUEUE,
            )


async def test_research_task_prices_every_model_call_and_logs_tools(
    temporal: WorkflowEnvironment,
) -> None:
    fakes = FakeActivities(spent=0)
    async with start(temporal, fakes, research_model()) as handle:
        await handle.result()

    assert [usage.model for usage in fakes.usage] == [
        "planner-model",
        "worker-model",
        "worker-model",
        "reviewer-model",
    ]
    logs = [event.message for event in fakes.events if event.kind == EventKind.LOG]
    assert logs == ['researcher web_search {"query": "temporal"}']
    assert fakes.updates[-1].status == TaskStatus.DONE


async def test_rejecting_the_spend_cap_fails_before_any_model_call(
    temporal: WorkflowEnvironment,
) -> None:
    fakes = FakeActivities(spent=6)
    async with start(temporal, fakes, research_model()) as handle:
        while not fakes.approvals:
            await asyncio.sleep(0.05)
        await handle.signal(
            TaskWorkflow.decide,
            Decision(approval_id=fakes.approvals[0].approval_id, approved=False),
        )
        with pytest.raises(WorkflowFailureError):
            await handle.result()

    assert fakes.usage == []
    errors = [event.message for event in fakes.events if event.kind == EventKind.ERROR]
    assert errors == ["Stopped at the daily spend cap"]
    assert fakes.updates[-1].status == TaskStatus.FAILED


async def test_code_task_on_a_repo_outside_the_allowed_list_fails(
    temporal: WorkflowEnvironment,
) -> None:
    fakes = FakeActivities(spent=0)
    plan = Plan(kind=TaskKind.CODE, repo="eric/other", summary="Edit", steps=["edit"])
    async with start(temporal, fakes, planner_only(plan)) as handle:
        with pytest.raises(WorkflowFailureError):
            await handle.result()

    errors = [event.message for event in fakes.events if event.kind == EventKind.ERROR]
    assert errors == ["eric/other is not in ALLOWED_REPOS"]
    assert fakes.updates[-1].status == TaskStatus.FAILED
