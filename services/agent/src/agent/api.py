import asyncio
import hmac
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal, Self, assert_never

from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, EmailStr, Field, model_validator
from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload
from temporalio.client import Client
from temporalio.service import RPCError, RPCStatusCode

from agent.activities import task_input
from agent.comparisons import fail_comparison
from agent.config import get_settings
from agent.db import get_sessionmaker
from agent.discord import (
    ADMIT,
    APPROVE,
    CANCEL,
    DENY,
    SEND,
    Interaction,
    InteractionData,
    InteractionType,
    ResponseType,
    post_followup,
    say_preview,
    send_waitlist_dm,
    task_url,
    verify_signature,
)
from agent.evals import rated_attempts
from agent.goals import change_schedule, schedule_goal
from agent.improve import schedule_improvement
from agent.mcp_server import mcp_app
from agent.mcp_server import server as mcp_server
from agent.models import (
    AgentDefinition,
    AgentStatus,
    Approval,
    ApprovalReason,
    ApprovalStatus,
    Comparison,
    ComparisonChoice,
    ComparisonStatus,
    EventKind,
    Goal,
    GoalStatus,
    Grade,
    Grader,
    ProfileEntry,
    ProfileSource,
    Task,
    TaskEvent,
    TaskKind,
    TaskSource,
    TaskStatus,
    WaitlistEntry,
    WaitlistStatus,
)
from agent.schemas import (
    PASS_SCORE,
    ComparisonInput,
    ComparisonTask,
    Decision,
    Learning,
    RatedAttempt,
    comparison_workflow_id,
    task_workflow_id,
)
from agent.temporal import build_worker, connect
from agent.workflows import ComparisonWorkflow, LearnWorkflow, TaskWorkflow

FINISHED = {TaskStatus.DONE, TaskStatus.FAILED}
POLL_SECONDS = 1.0
DUPLICATE_WINDOW = timedelta(seconds=10)
REVIEW_LIMIT = 50
QUESTION_LIMIT = 50


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    client = await connect(settings)
    await schedule_improvement(client, settings.task_queue)
    worker = build_worker(client, settings)
    app.state.temporal = client
    worker_task = asyncio.create_task(worker.run())
    async with mcp_server.session_manager.run():
        yield
    await worker.shutdown()
    await worker_task


app = FastAPI(
    title="ascii-agent", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None
)
app.mount("/mcp", mcp_app())


@app.middleware("http")
async def no_store(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    return response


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


class OrmModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class TaskSummary(OrmModel):
    id: uuid.UUID
    prompt: str
    status: TaskStatus
    kind: TaskKind | None
    pr_url: str | None
    created_at: datetime


class EventOut(OrmModel):
    id: int
    kind: EventKind
    message: str
    created_at: datetime


class ApprovalOut(OrmModel):
    id: uuid.UUID
    reason: ApprovalReason
    summary: str
    status: ApprovalStatus


class QuestionOut(OrmModel):
    id: uuid.UUID
    question: str = Field(validation_alias="summary")
    status: ApprovalStatus
    note: str | None
    created_at: datetime
    decided_at: datetime | None


class GradeOut(OrmModel):
    id: int
    grader: Grader
    attempt: int
    score: int
    passed: bool
    feedback: str


class ReviewOut(BaseModel):
    task_id: uuid.UUID
    task_prompt: str
    grade: GradeOut


class ComparisonOut(OrmModel):
    id: uuid.UUID
    created_at: datetime


class EmptyComparisonOut(ComparisonOut):
    status: Literal[ComparisonStatus.GENERATING, ComparisonStatus.FAILED]


class VersionsOut(ComparisonOut):
    alternative: str
    alternative_first: bool


class ReadyComparisonOut(VersionsOut):
    status: Literal[ComparisonStatus.READY]


class DecidedComparisonOut(VersionsOut):
    status: Literal[ComparisonStatus.DECIDED]
    choice: ComparisonChoice
    decided_at: datetime


AnyComparisonOut = Annotated[
    EmptyComparisonOut | ReadyComparisonOut | DecidedComparisonOut, Field(discriminator="status")
]


class TaskDetail(TaskSummary):
    repo: str | None
    plan: str | None
    result: str | None
    attempts: int
    worker_model: str | None
    events: list[EventOut]
    approvals: list[ApprovalOut]
    grades: list[GradeOut]
    comparisons: list[AnyComparisonOut]


class ChoiceIn(BaseModel):
    choice: ComparisonChoice


class DecisionIn(BaseModel):
    approved: bool
    note: str | None = None


class FeedbackIn(BaseModel):
    score: Annotated[int, Field(ge=1, le=5)]
    feedback: Annotated[str, Field(max_length=4_000)] = ""

    @model_validator(mode="after")
    def explain_low_scores(self) -> Self:
        if self.score < PASS_SCORE and not self.feedback.strip():
            raise ValueError(f"Scores below {PASS_SCORE} need feedback")
        return self


class WaitlistIn(BaseModel):
    email: EmailStr
    note: Annotated[str, Field(max_length=1_000)] = ""


class WaitlistStatusOut(BaseModel):
    status: WaitlistStatus | None


class ProfileEntryOut(OrmModel):
    id: int
    content: str
    source: ProfileSource
    created_at: datetime


class AgentDefinitionOut(OrmModel):
    id: uuid.UUID
    name: str
    purpose: str
    instructions: str
    kind: TaskKind
    model: str
    status: AgentStatus
    task_id: uuid.UUID | None
    created_at: datetime


class GoalCreate(BaseModel):
    prompt: Annotated[str, Field(min_length=1, max_length=10_000)]
    schedule: Annotated[str, Field(min_length=1, max_length=200)]


class GoalUpdate(BaseModel):
    status: GoalStatus


class GoalOut(OrmModel):
    id: uuid.UUID
    prompt: str
    schedule: str
    status: GoalStatus
    created_at: datetime


class GoalDetail(GoalOut):
    tasks: list[TaskSummary]


async def recent_tasks(limit: int) -> list[Task]:
    async with get_sessionmaker()() as session:
        tasks = await session.scalars(select(Task).order_by(Task.created_at.desc()).limit(limit))
        return list(tasks)


async def start_task(client: Client, prompt: str, source: TaskSource) -> Task:
    settings = get_settings()
    async with get_sessionmaker().begin() as session:
        # Serialize identical submissions so a double click starts one task, not two.
        await session.execute(select(func.pg_advisory_xact_lock(func.hashtext(prompt))))
        duplicate = await session.scalar(
            select(Task)
            .where(
                Task.prompt == prompt,
                Task.source == source,
                Task.status != TaskStatus.FAILED,
                Task.created_at > func.now() - DUPLICATE_WINDOW,
            )
            .order_by(Task.created_at.desc())
            .limit(1)
        )
        if duplicate is not None:
            return duplicate
        task = Task(prompt=prompt, source=source)
        session.add(task)
    try:
        await client.start_workflow(
            TaskWorkflow.run,
            task_input(task.id),
            id=task_workflow_id(task.id),
            task_queue=settings.task_queue,
        )
    except RPCError as error:
        await fail_unstarted_task(task.id, error)
        raise
    return task


async def fail_unstarted_task(task_id: uuid.UUID, error: RPCError) -> None:
    async with get_sessionmaker().begin() as session:
        task = await session.get_one(Task, task_id)
        task.status = TaskStatus.FAILED
        session.add(
            TaskEvent(
                task_id=task_id,
                kind=EventKind.ERROR,
                message=f"Temporal did not start the task: {error.message}",
            )
        )


async def answer_question(approval_id: uuid.UUID, decision: DecisionIn) -> None:
    status = ApprovalStatus.APPROVED if decision.approved else ApprovalStatus.REJECTED
    async with get_sessionmaker().begin() as session:
        answered = await session.scalar(
            update(Approval)
            .where(Approval.id == approval_id, Approval.status == ApprovalStatus.PENDING)
            .values(status=status, note=decision.note, decided_at=func.now())
            .returning(Approval.id)
        )
    if answered is None:
        raise HTTPException(status_code=409, detail="Question already answered")


async def decide(client: Client, approval_id: uuid.UUID, decision: DecisionIn) -> None:
    async with get_sessionmaker()() as session:
        approval = await session.get(Approval, approval_id)
    if approval is None:
        raise HTTPException(status_code=404, detail="Approval not found")
    if approval.status != ApprovalStatus.PENDING:
        raise HTTPException(status_code=409, detail=f"Approval already {approval.status}")
    if approval.task_id is None:
        await answer_question(approval_id, decision)
        return
    handle = client.get_workflow_handle(task_workflow_id(approval.task_id))
    await handle.signal(
        TaskWorkflow.decide,
        Decision(approval_id=approval_id, approved=decision.approved, note=decision.note),
    )


def feedback_material(task: Task, body: FeedbackIn) -> str:
    parts = [
        f"Eric rated this result {body.score}/5 and said: {body.feedback or '(nothing)'}",
        f"Request:\n{task.prompt}",
    ]
    if task.plan is not None:
        parts.append(f"Plan:\n{task.plan}")
    # Research reports can quote fetched web pages, so they never reach the learner.
    if task.kind == TaskKind.CODE and task.result is not None:
        parts.append(f"Coder's summary of the change:\n{task.result}")
    return "\n\n".join(parts)


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/tasks", dependencies=[Authorized], status_code=201)
async def create_task(body: TaskCreate, client: TemporalClient) -> TaskSummary:
    return TaskSummary.model_validate(await start_task(client, body.prompt, body.source))


@app.get("/tasks", dependencies=[Authorized])
async def list_tasks() -> list[TaskSummary]:
    return [TaskSummary.model_validate(task) for task in await recent_tasks(50)]


@app.get("/tasks/{task_id}", dependencies=[Authorized])
async def get_task(task_id: uuid.UUID) -> TaskDetail:
    async with get_sessionmaker()() as session:
        task = await session.get(
            Task,
            task_id,
            options=[
                selectinload(Task.events),
                selectinload(Task.approvals),
                selectinload(Task.grades),
                selectinload(Task.comparisons),
            ],
        )
        if task is None:
            raise HTTPException(status_code=404, detail="Task not found")
        return TaskDetail.model_validate(task)


@app.post("/tasks/{task_id}/feedback", dependencies=[Authorized], status_code=202)
async def give_feedback(
    task_id: uuid.UUID, body: FeedbackIn, client: TemporalClient
) -> dict[str, str]:
    try:
        async with get_sessionmaker().begin() as session:
            task = await session.get(Task, task_id)
            if task is None:
                raise HTTPException(status_code=404, detail="Task not found")
            if task.status not in FINISHED:
                raise HTTPException(status_code=409, detail="Task is still running")
            session.add(
                Grade(
                    task_id=task_id,
                    attempt=task.attempts,
                    grader=Grader.HUMAN,
                    score=body.score,
                    passed=body.score >= PASS_SCORE,
                    feedback=body.feedback,
                )
            )
    except IntegrityError as error:
        raise HTTPException(status_code=409, detail="Task is already rated") from error
    settings = get_settings()
    await client.start_workflow(
        LearnWorkflow.run,
        Learning(
            task_id=task.id,
            source=ProfileSource.CONSOLE,
            material=feedback_material(task, body),
            model=settings.cheap_model,
        ),
        id=f"learn-{uuid.uuid4()}",
        task_queue=settings.task_queue,
    )
    return {"status": "learning"}


@app.post("/tasks/{task_id}/comparisons", dependencies=[Authorized], status_code=201)
async def create_comparison(task_id: uuid.UUID, client: TemporalClient) -> EmptyComparisonOut:
    try:
        async with get_sessionmaker().begin() as session:
            task = await session.get(Task, task_id)
            if task is None:
                raise HTTPException(status_code=404, detail="Task not found")
            if task.status != TaskStatus.DONE:
                raise HTTPException(status_code=409, detail="Task is not done")
            # A message task returns Eric's exact words, so a second version adds nothing.
            if task.kind != TaskKind.RESEARCH:
                raise HTTPException(status_code=409, detail="Only research tasks have comparisons")
            comparison = Comparison(task_id=task_id)
            session.add(comparison)
    except IntegrityError as error:
        raise HTTPException(status_code=409, detail="A comparison is already open") from error
    run = task_input(task_id)
    try:
        await client.start_workflow(
            ComparisonWorkflow.run,
            ComparisonInput(
                comparison_id=comparison.id,
                task=ComparisonTask.model_validate(task),
                models=run.models,
                daily_spend_cap_usd=run.daily_spend_cap_usd,
            ),
            id=comparison_workflow_id(task_id, comparison.id),
            task_queue=get_settings().task_queue,
        )
    except RPCError:
        await fail_comparison(comparison.id)
        raise
    return EmptyComparisonOut.model_validate(comparison)


@app.post("/comparisons/{comparison_id}/choice", dependencies=[Authorized])
async def choose(comparison_id: uuid.UUID, body: ChoiceIn) -> DecidedComparisonOut:
    async with get_sessionmaker().begin() as session:
        comparison = await session.get(Comparison, comparison_id, with_for_update=True)
        if comparison is None:
            raise HTTPException(status_code=404, detail="Comparison not found")
        if comparison.status != ComparisonStatus.READY:
            raise HTTPException(status_code=409, detail=f"Comparison is {comparison.status}")
        comparison.status = ComparisonStatus.DECIDED
        comparison.choice = body.choice
        comparison.decided_at = datetime.now(UTC)
    return DecidedComparisonOut.model_validate(comparison)


@app.post("/waitlist", dependencies=[Authorized], status_code=202)
async def join_waitlist(body: WaitlistIn) -> dict[str, str]:
    email = body.email.lower()
    statement = (
        insert(WaitlistEntry)
        .values(email=email, note=body.note)
        .on_conflict_do_nothing(index_elements=[WaitlistEntry.email])
        .returning(WaitlistEntry.id)
    )
    async with get_sessionmaker().begin() as session:
        entry_id = await session.scalar(statement)
        # The entry commits only after the DM is sent, so resubmitting retries a failed DM.
        if entry_id is not None:
            await send_waitlist_dm(entry_id, email, body.note)
    return {"status": "joined"}


@app.get("/waitlist/status", dependencies=[Authorized])
async def waitlist_status(email: EmailStr) -> WaitlistStatusOut:
    async with get_sessionmaker()() as session:
        status = await session.scalar(
            select(WaitlistEntry.status).where(WaitlistEntry.email == email.lower())
        )
    return WaitlistStatusOut(status=status)


@app.get("/reviews", dependencies=[Authorized])
async def list_reviews() -> list[ReviewOut]:
    async with get_sessionmaker()() as session:
        rows = await session.execute(
            select(Grade, Task.prompt).join(Task).order_by(Grade.id.desc()).limit(REVIEW_LIMIT)
        )
        return [
            ReviewOut(
                task_id=grade.task_id, task_prompt=prompt, grade=GradeOut.model_validate(grade)
            )
            for grade, prompt in rows.tuples()
        ]


@app.get("/questions", dependencies=[Authorized])
async def list_questions() -> list[QuestionOut]:
    async with get_sessionmaker()() as session:
        questions = await session.scalars(
            select(Approval)
            .where(Approval.reason == ApprovalReason.QUESTION)
            # Pending questions come first so the limit never hides one that still needs Eric.
            .order_by(Approval.status != ApprovalStatus.PENDING, Approval.created_at.desc())
            .limit(QUESTION_LIMIT)
        )
        return [QuestionOut.model_validate(question) for question in questions]


@app.get("/agreement", dependencies=[Authorized])
async def list_agreement() -> list[RatedAttempt]:
    return await rated_attempts()


@app.get("/profile", dependencies=[Authorized])
async def get_profile() -> list[ProfileEntryOut]:
    async with get_sessionmaker()() as session:
        entries = await session.scalars(
            select(ProfileEntry).where(ProfileEntry.active).order_by(ProfileEntry.id.desc())
        )
        return [ProfileEntryOut.model_validate(entry) for entry in entries]


@app.get("/agents", dependencies=[Authorized])
async def list_agents() -> list[AgentDefinitionOut]:
    async with get_sessionmaker()() as session:
        definitions = await session.scalars(
            select(AgentDefinition).order_by(AgentDefinition.created_at.desc())
        )
        return [AgentDefinitionOut.model_validate(definition) for definition in definitions]


@app.post("/goals", dependencies=[Authorized], status_code=201)
async def create_goal(body: GoalCreate, client: TemporalClient) -> GoalOut:
    async with get_sessionmaker().begin() as session:
        goal = Goal(prompt=body.prompt, schedule=body.schedule)
        session.add(goal)
        await session.flush()
        # The goal commits only after Temporal accepts its schedule.
        try:
            await schedule_goal(client, goal.id, goal.schedule, get_settings().task_queue)
        except RPCError as error:
            if error.status != RPCStatusCode.INVALID_ARGUMENT:
                raise
            raise HTTPException(status_code=422, detail=error.message) from error
    return GoalOut.model_validate(goal)


@app.get("/goals", dependencies=[Authorized])
async def list_goals() -> list[GoalOut]:
    async with get_sessionmaker()() as session:
        goals = await session.scalars(select(Goal).order_by(Goal.created_at.desc()))
        return [GoalOut.model_validate(goal) for goal in goals]


@app.get("/goals/{goal_id}", dependencies=[Authorized])
async def get_goal(goal_id: uuid.UUID) -> GoalDetail:
    async with get_sessionmaker()() as session:
        goal = await session.get(Goal, goal_id, options=[selectinload(Goal.tasks)])
        if goal is None:
            raise HTTPException(status_code=404, detail="Goal not found")
        return GoalDetail.model_validate(goal)


@app.patch("/goals/{goal_id}", dependencies=[Authorized])
async def update_goal(goal_id: uuid.UUID, body: GoalUpdate, client: TemporalClient) -> GoalOut:
    async with get_sessionmaker().begin() as session:
        goal = await session.get(Goal, goal_id, with_for_update=True)
        if goal is None:
            raise HTTPException(status_code=404, detail="Goal not found")
        if goal.status in (GoalStatus.DONE, body.status):
            raise HTTPException(status_code=409, detail=f"Goal is already {goal.status}")
        goal.status = body.status
        await change_schedule(client, goal.id, body.status)
    return GoalOut.model_validate(goal)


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
                event = EventOut.model_validate(row)
                yield f"id: {row.id}\ndata: {event.model_dump_json()}\n\n"
            if status is None or status in FINISHED:
                yield "event: end\ndata: {}\n\n"
                return
            await asyncio.sleep(POLL_SECONDS)

    return StreamingResponse(events(), media_type="text/event-stream")


def discord_message(response_type: ResponseType, content: str) -> dict[str, object]:
    data: dict[str, object] = {"content": content}
    if response_type == ResponseType.UPDATE_MESSAGE:
        data["components"] = []
    return {"type": response_type, "data": data}


async def discord_command(client: Client, data: InteractionData) -> dict[str, object]:
    match data.name:
        case "task":
            prompt = next(o.value for o in data.options if o.name == "prompt")
            task = await start_task(client, prompt, TaskSource.DISCORD)
            content = f"queued: {prompt}\n{task_url(task.id)}"
        case "status":
            lines = [f"`{task.status}` {task.prompt[:80]}" for task in await recent_tasks(5)]
            content = "\n".join(lines) or "no tasks yet"
        case "say":
            return say_preview(next(o.value for o in data.options if o.name == "message"))
        case _:
            content = f"unknown command: {data.name}"
    return discord_message(ResponseType.CHANNEL_MESSAGE, content)


async def decide_waitlist(entry_id: int, approved: bool) -> dict[str, object]:
    status = WaitlistStatus.APPROVED if approved else WaitlistStatus.REJECTED
    async with get_sessionmaker().begin() as session:
        email = await session.scalar(
            update(WaitlistEntry)
            .where(WaitlistEntry.id == entry_id, WaitlistEntry.status == WaitlistStatus.PENDING)
            .values(status=status)
            .returning(WaitlistEntry.email)
        )
    if email is None:
        return discord_message(ResponseType.UPDATE_MESSAGE, "not changed: already decided")
    return discord_message(ResponseType.UPDATE_MESSAGE, f"{status}: {email}")


async def discord_button(client: Client, data: InteractionData) -> dict[str, object]:
    action, _, target_id = (data.custom_id or "").partition(":")
    if action in (ADMIT, DENY):
        return await decide_waitlist(int(target_id), action == ADMIT)
    approved = action == APPROVE
    try:
        await decide(client, uuid.UUID(target_id), DecisionIn(approved=approved))
    except HTTPException as error:
        return discord_message(ResponseType.UPDATE_MESSAGE, f"not sent: {error.detail}")
    return discord_message(ResponseType.UPDATE_MESSAGE, "approved" if approved else "rejected")


def say_button(
    action: str, interaction: Interaction, background: BackgroundTasks
) -> dict[str, object]:
    if action == CANCEL:
        return discord_message(ResponseType.UPDATE_MESSAGE, "cancelled")
    if interaction.message is None:
        raise HTTPException(status_code=400, detail="Send pressed without its preview")
    # The public post goes out after Discord gets this reply, which clears the preview's buttons.
    background.add_task(post_followup, interaction.token, interaction.message.content)
    return discord_message(ResponseType.UPDATE_MESSAGE, "sent")


@app.post("/discord/interactions")
async def discord_interactions(
    request: Request, client: TemporalClient, background: BackgroundTasks
) -> dict[str, object]:
    body = await request.body()
    signature = request.headers.get("x-signature-ed25519", "")
    timestamp = request.headers.get("x-signature-timestamp", "")
    if not verify_signature(body, signature, timestamp):
        raise HTTPException(status_code=401, detail="Invalid request signature")

    interaction = Interaction.model_validate_json(body)
    if interaction.type == InteractionType.PING:
        return {"type": ResponseType.PONG}
    if interaction.user_id != get_settings().discord_owner_id or interaction.data is None:
        return discord_message(ResponseType.CHANNEL_MESSAGE, "This agent only answers its owner.")

    match interaction.type:
        case InteractionType.APPLICATION_COMMAND:
            return await discord_command(client, interaction.data)
        case InteractionType.MESSAGE_COMPONENT:
            action = interaction.data.custom_id or ""
            if action in (SEND, CANCEL):
                return say_button(action, interaction, background)
            return await discord_button(client, interaction.data)
        case _:
            assert_never(interaction.type)


@app.post("/approvals/{approval_id}", dependencies=[Authorized], status_code=202)
async def decide_approval(
    approval_id: uuid.UUID, body: DecisionIn, client: TemporalClient
) -> dict[str, str]:
    await decide(client, approval_id, body)
    return {"status": "sent"}
