import asyncio
import hmac
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from temporalio.client import Client

from agent.config import get_settings
from agent.db import get_sessionmaker
from agent.models import (
    Approval,
    ApprovalReason,
    ApprovalStatus,
    EventKind,
    Grade,
    Task,
    TaskEvent,
    TaskKind,
    TaskSource,
    TaskStatus,
)
from agent.schemas import Decision, TeamModels, WorkflowInput
from agent.temporal import build_worker, connect
from agent.workflows import TaskWorkflow

FINISHED = {TaskStatus.DONE, TaskStatus.FAILED}
POLL_SECONDS = 1.0


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    client = await connect(settings)
    worker = build_worker(client, settings)
    app.state.temporal = client
    worker_task = asyncio.create_task(worker.run())
    yield
    await worker.shutdown()
    await worker_task


app = FastAPI(title="ascii-agent", lifespan=lifespan)


def require_secret(request: Request) -> None:
    expected = f"Bearer {get_settings().agent_api_secret.get_secret_value()}"
    given = request.headers.get("authorization", "")
    if not hmac.compare_digest(given.encode(), expected.encode()):
        raise HTTPException(status_code=401, detail="Invalid API secret")


def temporal(request: Request) -> Client:
    return request.app.state.temporal


Authorized = Depends(require_secret)
TemporalClient = Annotated[Client, Depends(temporal)]


class TaskCreate(BaseModel):
    prompt: Annotated[str, Field(min_length=1, max_length=10_000)]
    source: TaskSource = TaskSource.CONSOLE


class TaskSummary(BaseModel):
    id: uuid.UUID
    prompt: str
    status: TaskStatus
    kind: TaskKind | None
    pr_url: str | None
    created_at: datetime


class EventOut(BaseModel):
    id: int
    kind: EventKind
    message: str
    created_at: datetime


class ApprovalOut(BaseModel):
    id: uuid.UUID
    reason: ApprovalReason
    summary: str
    status: ApprovalStatus


class GradeOut(BaseModel):
    attempt: int
    score: int
    passed: bool
    feedback: str


class TaskDetail(TaskSummary):
    repo: str | None
    plan: str | None
    result: str | None
    attempts: int
    events: list[EventOut]
    approvals: list[ApprovalOut]
    grades: list[GradeOut]


class DecisionIn(BaseModel):
    approved: bool
    note: str | None = None


def summary(task: Task) -> TaskSummary:
    return TaskSummary.model_validate(task, from_attributes=True)


async def start_task(client: Client, prompt: str, source: TaskSource) -> Task:
    settings = get_settings()
    async with get_sessionmaker().begin() as session:
        task = Task(prompt=prompt, source=source)
        session.add(task)
    await client.start_workflow(
        TaskWorkflow.run,
        WorkflowInput(
            task_id=str(task.id),
            models=TeamModels(
                planner=settings.planner_model,
                worker=settings.worker_model,
                reviewer=settings.reviewer_model,
            ),
            daily_spend_cap_usd=settings.daily_spend_cap_usd,
        ),
        id=f"task-{task.id}",
        task_queue=settings.task_queue,
    )
    return task


async def decide(client: Client, approval_id: uuid.UUID, decision: DecisionIn) -> None:
    async with get_sessionmaker()() as session:
        approval = await session.get(Approval, approval_id)
    if approval is None:
        raise HTTPException(status_code=404, detail="Approval not found")
    if approval.status != ApprovalStatus.PENDING:
        raise HTTPException(status_code=409, detail=f"Approval already {approval.status}")
    handle = client.get_workflow_handle(f"task-{approval.task_id}")
    await handle.signal(
        TaskWorkflow.decide,
        Decision(approval_id=str(approval_id), approved=decision.approved, note=decision.note),
    )


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/tasks", dependencies=[Authorized], status_code=201)
async def create_task(body: TaskCreate, client: TemporalClient) -> TaskSummary:
    return summary(await start_task(client, body.prompt, body.source))


@app.get("/tasks", dependencies=[Authorized])
async def list_tasks() -> list[TaskSummary]:
    async with get_sessionmaker()() as session:
        tasks = await session.scalars(select(Task).order_by(Task.created_at.desc()).limit(50))
        return [summary(task) for task in tasks]


@app.get("/tasks/{task_id}", dependencies=[Authorized])
async def get_task(task_id: uuid.UUID) -> TaskDetail:
    async with get_sessionmaker()() as session:
        task = await session.get(Task, task_id)
        if task is None:
            raise HTTPException(status_code=404, detail="Task not found")
        events = await session.scalars(
            select(TaskEvent).where(TaskEvent.task_id == task_id).order_by(TaskEvent.id)
        )
        approvals = await session.scalars(
            select(Approval).where(Approval.task_id == task_id).order_by(Approval.created_at)
        )
        grades = await session.scalars(
            select(Grade).where(Grade.task_id == task_id).order_by(Grade.id)
        )
        return TaskDetail.model_validate(
            {
                **summary(task).model_dump(),
                "repo": task.repo,
                "plan": task.plan,
                "result": task.result,
                "attempts": task.attempts,
                "events": [EventOut.model_validate(e, from_attributes=True) for e in events],
                "approvals": [
                    ApprovalOut.model_validate(a, from_attributes=True) for a in approvals
                ],
                "grades": [GradeOut.model_validate(g, from_attributes=True) for g in grades],
            }
        )


@app.get("/tasks/{task_id}/events", dependencies=[Authorized])
async def stream_events(task_id: uuid.UUID, after: int = 0) -> StreamingResponse:
    async def events() -> AsyncIterator[str]:
        last_id = after
        while True:
            async with get_sessionmaker()() as session:
                status = await session.scalar(select(Task.status).where(Task.id == task_id))
                rows = await session.scalars(
                    select(TaskEvent)
                    .where(TaskEvent.task_id == task_id, TaskEvent.id > last_id)
                    .order_by(TaskEvent.id)
                )
            for row in rows:
                last_id = row.id
                event = EventOut.model_validate(row, from_attributes=True)
                yield f"id: {row.id}\ndata: {event.model_dump_json()}\n\n"
            if status is None or status in FINISHED:
                yield "event: end\ndata: {}\n\n"
                return
            await asyncio.sleep(POLL_SECONDS)

    return StreamingResponse(events(), media_type="text/event-stream")


@app.post("/approvals/{approval_id}", dependencies=[Authorized], status_code=202)
async def decide_approval(
    approval_id: uuid.UUID, body: DecisionIn, client: TemporalClient
) -> dict[str, str]:
    await decide(client, approval_id, body)
    return {"status": "sent"}
