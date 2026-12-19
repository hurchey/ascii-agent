import asyncio
import json
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import Any
from uuid import UUID, uuid4

import pytest
from agents import ModelResponse
from temporalio import activity
from temporalio.client import (
    ScheduleActionExecutionStartWorkflow,
    WorkflowFailureError,
    WorkflowHandle,
)
from temporalio.openai_agents.testing import AgentEnvironment, ResponseBuilders, TestModel
from temporalio.testing import WorkflowEnvironment
from temporalio.worker import Worker

from agent import router
from agent.goals import change_schedule, schedule_goal
from agent.improve import IMPROVE_SCHEDULE_ID, schedule_improvement
from agent.models import (
    AgentStatus,
    ApprovalReason,
    EventKind,
    GoalStatus,
    TaskKind,
    TaskStatus,
)
from agent.schemas import (
    AgentDefinitionInput,
    AgentProposal,
    AgentSpec,
    AgentStatusInput,
    AlternativeInput,
    ApprovalInput,
    ApprovalNotice,
    ComparisonInput,
    ComparisonTask,
    Decision,
    Difficulty,
    EventInput,
    GoalTaskInput,
    GradeInput,
    HumanRating,
    Plan,
    ProfileUpdate,
    RecalledRun,
    Review,
    RouteInput,
    TaskSnapshot,
    TaskUpdate,
    TeamModels,
    UsageInput,
    WorkflowInput,
    comparison_workflow_id,
    goal_schedule_id,
    task_workflow_id,
)
from agent.workflows import (
    ComparisonWorkflow,
    GoalWorkflow,
    ImproveWorkflow,
    LearnWorkflow,
    TaskWorkflow,
)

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
        self.goal_active = True
        self.goal_tasks: list[GoalTaskInput] = []
        self.low_ratings = False
        self.improvement_tasks: list[UUID] = []
        self.usage: list[UsageInput] = []
        self.events: list[EventInput] = []
        self.updates: list[TaskUpdate] = []
        self.approvals: list[ApprovalInput] = []
        self.active: list[AgentSpec] = []
        self.proposed: list[AgentDefinitionInput] = []
        self.statuses: list[AgentStatusInput] = []
        self.sent: list[str] = []
        self.alternatives: list[AlternativeInput] = []
        self.failed_comparisons: list[UUID] = []
        self.recalled: RecalledRun | None = None

    @activity.defn(name="create_goal_task")
    async def create_goal_task(self, request: GoalTaskInput) -> WorkflowInput | None:
        if not self.goal_active:
            return None
        self.goal_tasks.append(request)
        return WorkflowInput(task_id=request.task_id, models=MODELS, daily_spend_cap_usd=5.0)

    @activity.defn(name="create_improvement_task")
    async def create_improvement_task(self, task_id: UUID) -> WorkflowInput | None:
        if not self.low_ratings:
            return None
        self.improvement_tasks.append(task_id)
        return WorkflowInput(task_id=task_id, models=MODELS, daily_spend_cap_usd=5.0)

    @activity.defn(name="get_task")
    async def get_task(self, task_id: UUID) -> TaskSnapshot:
        return TaskSnapshot(prompt="What is Temporal?")

    @activity.defn(name="load_profile")
    async def load_profile(self) -> list[str]:
        return []

    @activity.defn(name="load_human_ratings")
    async def load_human_ratings(self) -> list[HumanRating]:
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

    @activity.defn(name="send_message")
    async def send_message(self, content: str) -> None:
        self.sent.append(content)

    @activity.defn(name="resolve_approval")
    async def resolve_approval(self, decision: Decision) -> None:
        pass

    @activity.defn(name="web_search")
    async def web_search(self, query: str) -> str:
        return "Temporal is a durable execution platform."

    @activity.defn(name="list_active_agents")
    async def list_active_agents(self) -> list[AgentSpec]:
        return self.active

    @activity.defn(name="choose_worker_model")
    async def choose_worker_model(self, route: RouteInput) -> str:
        return router.worker_model(route, "cheap-model", "worker-model")

    @activity.defn(name="propose_agent")
    async def propose_agent(self, request: AgentDefinitionInput) -> None:
        self.proposed.append(request)

    @activity.defn(name="set_agent_status")
    async def set_agent_status(self, request: AgentStatusInput) -> None:
        self.statuses.append(request)

    @activity.defn(name="save_alternative")
    async def save_alternative(self, request: AlternativeInput) -> None:
        self.alternatives.append(request)

    @activity.defn(name="fail_comparison")
    async def fail_comparison(self, comparison_id: UUID) -> None:
        self.failed_comparisons.append(comparison_id)

    @activity.defn(name="recall_run")
    async def recall_run(self, prompt: str) -> RecalledRun | None:
        return self.recalled

    def all(self) -> list[Callable[..., Any]]:
        return [
            self.create_goal_task,
            self.create_improvement_task,
            self.get_task,
            self.load_profile,
            self.load_human_ratings,
            self.update_task,
            self.add_event,
            self.spend_today,
            self.record_usage,
            self.save_grade,
            self.create_approval,
            self.notify_approval,
            self.send_message,
            self.resolve_approval,
            self.web_search,
            self.list_active_agents,
            self.choose_worker_model,
            self.propose_agent,
            self.set_agent_status,
            self.save_alternative,
            self.fail_comparison,
            self.recall_run,
        ]


class RecordingModel(TestModel):
    def __init__(self, responses: list[ModelResponse]) -> None:
        remaining = iter(responses)
        super().__init__(lambda: next(remaining))
        self.inputs: list[str] = []

    async def get_response(self, *args: Any, **kwargs: Any) -> ModelResponse:
        self.inputs.append(str(kwargs["input"]))
        return await super().get_response(*args, **kwargs)


def planner_only(plan: Plan) -> TestModel:
    return TestModel.returning_responses([plan_response(plan)])


def research_model() -> TestModel:
    return TestModel.returning_responses([plan_response(research_plan()), *research_work()])


def research_plan(agent: str | None = None, proposal: AgentProposal | None = None) -> Plan:
    return Plan(
        kind=TaskKind.RESEARCH,
        repo=None,
        summary="Look it up",
        steps=["search"],
        difficulty=Difficulty.HARD,
        agent=agent,
        proposal=proposal,
    )


def plan_response(plan: Plan) -> ModelResponse:
    return ResponseBuilders.output_message(plan.model_dump_json())


def review_response(score: int) -> ModelResponse:
    return ResponseBuilders.output_message(Review(score=score, feedback="ok").model_dump_json())


def research_work() -> list[ModelResponse]:
    return [
        ResponseBuilders.tool_call(json.dumps({"query": "temporal"}), "web_search"),
        ResponseBuilders.output_message("Temporal runs durable workflows."),
        review_response(5),
    ]


def nothing_learned() -> ModelResponse:
    return ResponseBuilders.output_message(ProfileUpdate(entries=[]).model_dump_json())


def logs(fakes: FakeActivities) -> list[str]:
    return [event.message for event in fakes.events if event.kind == EventKind.LOG]


PROPOSAL = AgentProposal(
    name="sec-filings",
    purpose="Answers questions from SEC filings.",
    instructions="Read the filing on sec.gov first.",
    eval_cases=["What was Apple's 2025 revenue?", "Who audits Nvidia?"],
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
    assert logs(fakes) == [
        "worker built-in research worker on worker-model",
        'researcher web_search {"query": "temporal"}',
    ]
    assert fakes.updates[-1].status == TaskStatus.DONE


async def test_recalled_run_reaches_the_planner_and_worker_but_not_the_reviewer(
    temporal: WorkflowEnvironment,
) -> None:
    fakes = FakeActivities(spent=0)
    past_task = uuid4()
    fakes.recalled = RecalledRun(task_id=past_task, note="Last time one web_search was enough.")
    model = RecordingModel([plan_response(research_plan()), *research_work()])
    async with start(temporal, fakes, model) as handle:
        await handle.result()

    planner_input, worker_input, _, reviewer_input = model.inputs
    assert "Last time one web_search was enough." in planner_input
    assert "Last time one web_search was enough." in worker_input
    assert "Last time one web_search was enough." not in reviewer_input
    assert logs(fakes)[0] == f"recalled past run {past_task}"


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
    plan = Plan(
        kind=TaskKind.CODE,
        repo="eric/other",
        summary="Edit",
        steps=["edit"],
        difficulty=Difficulty.EASY,
    )
    async with start(temporal, fakes, planner_only(plan)) as handle:
        with pytest.raises(WorkflowFailureError):
            await handle.result()

    errors = [event.message for event in fakes.events if event.kind == EventKind.ERROR]
    assert errors == ["eric/other is not in ALLOWED_REPOS"]
    assert fakes.updates[-1].status == TaskStatus.FAILED


async def test_message_task_sends_only_the_draft_that_passes_review(
    temporal: WorkflowEnvironment,
) -> None:
    fakes = FakeActivities(spent=0)
    plan = Plan(
        kind=TaskKind.MESSAGE,
        repo=None,
        summary="Send it",
        steps=["send"],
        difficulty=Difficulty.EASY,
    )
    model = TestModel.returning_responses(
        [
            plan_response(plan),
            ResponseBuilders.output_message("Morning."),
            review_response(2),
            ResponseBuilders.output_message("Good Morning! Stay Locked in!"),
            review_response(5),
        ]
    )
    async with start(temporal, fakes, model) as handle:
        await handle.result()

    assert fakes.sent == ["Good Morning! Stay Locked in!"]
    assert fakes.updates[-1].status == TaskStatus.DONE


async def decide_first_approval(
    handle: WorkflowHandle[TaskWorkflow, None], fakes: FakeActivities, approved: bool
) -> None:
    while not fakes.approvals:
        await asyncio.sleep(0.05)
    await handle.signal(
        TaskWorkflow.decide,
        Decision(approval_id=fakes.approvals[0].approval_id, approved=approved),
    )


async def test_low_budget_routes_the_worker_to_the_cheap_model(
    temporal: WorkflowEnvironment,
) -> None:
    fakes = FakeActivities(spent=4.5)
    async with start(temporal, fakes, research_model()) as handle:
        await handle.result()

    assert [usage.model for usage in fakes.usage] == [
        "planner-model",
        "cheap-model",
        "cheap-model",
        "reviewer-model",
    ]
    assert "cheap-model" in [update.worker_model for update in fakes.updates]


async def test_task_routes_to_an_active_specialist_on_its_own_model(
    temporal: WorkflowEnvironment,
) -> None:
    fakes = FakeActivities(spent=0)
    fakes.active = [
        AgentSpec(
            id=uuid4(),
            name="sec-filings",
            purpose=PROPOSAL.purpose,
            instructions=PROPOSAL.instructions,
            kind=TaskKind.RESEARCH,
            model="specialist-model",
        )
    ]
    model = TestModel.returning_responses(
        [plan_response(research_plan(agent="sec-filings")), *research_work()]
    )
    async with start(temporal, fakes, model) as handle:
        await handle.result()

    assert [usage.model for usage in fakes.usage][1:3] == ["specialist-model", "specialist-model"]
    assert logs(fakes) == [
        "worker sec-filings on specialist-model",
        'sec-filings web_search {"query": "temporal"}',
    ]


async def test_rejected_proposal_is_retired_and_the_built_in_worker_runs(
    temporal: WorkflowEnvironment,
) -> None:
    fakes = FakeActivities(spent=0)
    model = TestModel.returning_responses(
        [plan_response(research_plan(proposal=PROPOSAL)), *research_work(), nothing_learned()]
    )
    async with start(temporal, fakes, model) as handle:
        await decide_first_approval(handle, fakes, approved=False)
        await handle.result()

    assert [approval.reason for approval in fakes.approvals] == [ApprovalReason.CREATE_AGENT]
    assert [request.agent.name for request in fakes.proposed] == ["sec-filings"]
    assert [request.status for request in fakes.statuses] == [AgentStatus.RETIRED]
    assert "worker built-in research worker on worker-model" in logs(fakes)
    assert fakes.updates[-1].status == TaskStatus.DONE


@pytest.mark.parametrize(
    ("scores", "status", "worker"),
    [
        ((5, 4), AgentStatus.ACTIVE, "sec-filings"),
        ((5, 2), AgentStatus.RETIRED, "built-in research worker"),
    ],
)
async def test_approved_proposal_activates_only_when_its_eval_passes(
    temporal: WorkflowEnvironment, scores: tuple[int, int], status: AgentStatus, worker: str
) -> None:
    fakes = FakeActivities(spent=0)
    evaluation = [
        response
        for score in scores
        for response in (ResponseBuilders.output_message("an answer"), review_response(score))
    ]
    model = TestModel.returning_responses(
        [
            plan_response(research_plan(proposal=PROPOSAL)),
            *evaluation,
            *research_work(),
            nothing_learned(),
        ]
    )
    async with start(temporal, fakes, model) as handle:
        await decide_first_approval(handle, fakes, approved=True)
        await handle.result()

    assert [request.status for request in fakes.statuses] == [status]
    assert fakes.proposed[0].agent.model == "worker-model"
    assert f"worker {worker} on worker-model" in logs(fakes)


async def tick_goal(temporal: WorkflowEnvironment, fakes: FakeActivities, paused: bool) -> UUID:
    goal_id = uuid4()
    fakes.goal_active = not paused
    async with AgentEnvironment(model=research_model()) as agents:
        client = agents.applied_on_client(temporal.client)
        async with Worker(
            client,
            task_queue=TASK_QUEUE,
            workflows=[TaskWorkflow, LearnWorkflow, GoalWorkflow],
            activities=fakes.all(),
        ):
            await schedule_goal(client, goal_id, "0 9 * * 1", TASK_QUEUE)
            if paused:
                await change_schedule(client, goal_id, GoalStatus.PAUSED)
            schedule = client.get_schedule_handle(goal_schedule_id(goal_id))
            await schedule.trigger()
            while not (actions := (await schedule.describe()).info.recent_actions):
                await asyncio.sleep(0.05)
            tick = actions[0].action
            assert isinstance(tick, ScheduleActionExecutionStartWorkflow)
            await client.get_workflow_handle(tick.workflow_id).result()
    return goal_id


async def test_goal_tick_runs_a_task_for_the_goal(temporal: WorkflowEnvironment) -> None:
    fakes = FakeActivities(spent=0)
    goal_id = await tick_goal(temporal, fakes, paused=False)

    [goal_task] = fakes.goal_tasks
    assert goal_task.goal_id == goal_id
    assert {update.task_id for update in fakes.updates} == {goal_task.task_id}
    assert fakes.updates[-1].status == TaskStatus.DONE


async def test_paused_goal_tick_starts_no_task(temporal: WorkflowEnvironment) -> None:
    fakes = FakeActivities(spent=0)
    await tick_goal(temporal, fakes, paused=True)

    assert fakes.goal_tasks == []
    assert fakes.updates == []


async def run_improvement(temporal: WorkflowEnvironment, fakes: FakeActivities) -> None:
    async with AgentEnvironment(model=research_model()) as agents:
        client = agents.applied_on_client(temporal.client)
        async with Worker(
            client,
            task_queue=TASK_QUEUE,
            workflows=[TaskWorkflow, LearnWorkflow, ImproveWorkflow],
            activities=fakes.all(),
        ):
            await schedule_improvement(client, TASK_QUEUE)
            await schedule_improvement(client, TASK_QUEUE)
            schedule = client.get_schedule_handle(IMPROVE_SCHEDULE_ID)
            await schedule.trigger()
            while not (actions := (await schedule.describe()).info.recent_actions):
                await asyncio.sleep(0.05)
            tick = actions[0].action
            assert isinstance(tick, ScheduleActionExecutionStartWorkflow)
            await client.get_workflow_handle(tick.workflow_id).result()


async def test_weekly_improvement_runs_a_task_when_there_are_low_ratings(
    temporal: WorkflowEnvironment,
) -> None:
    fakes = FakeActivities(spent=0)
    fakes.low_ratings = True
    await run_improvement(temporal, fakes)

    [task_id] = fakes.improvement_tasks
    assert {update.task_id for update in fakes.updates} == {task_id}
    assert fakes.updates[-1].status == TaskStatus.DONE


async def test_weekly_improvement_starts_nothing_without_low_ratings(
    temporal: WorkflowEnvironment,
) -> None:
    fakes = FakeActivities(spent=0)
    await run_improvement(temporal, fakes)

    assert fakes.improvement_tasks == []
    assert fakes.updates == []


def comparison_input() -> ComparisonInput:
    return ComparisonInput(
        comparison_id=uuid4(),
        task=ComparisonTask(
            id=uuid4(),
            prompt="What is Temporal?",
            plan="Look it up\n1. search",
            worker_model="cheap-model",
        ),
        models=MODELS,
        daily_spend_cap_usd=5.0,
    )


async def run_comparison(
    temporal: WorkflowEnvironment, fakes: FakeActivities, model: TestModel, input: ComparisonInput
) -> None:
    async with AgentEnvironment(model=model) as agents:
        client = agents.applied_on_client(temporal.client)
        async with Worker(
            client,
            task_queue=TASK_QUEUE,
            workflows=[ComparisonWorkflow],
            activities=fakes.all(),
        ):
            await client.execute_workflow(
                ComparisonWorkflow.run,
                input,
                id=comparison_workflow_id(input.task.id, input.comparison_id),
                task_queue=TASK_QUEUE,
            )


async def test_comparison_saves_the_alternative_and_bills_the_task(
    temporal: WorkflowEnvironment,
) -> None:
    fakes = FakeActivities(spent=0)
    input = comparison_input()
    model = TestModel.returning_responses(research_work()[:2])
    await run_comparison(temporal, fakes, model, input)

    assert fakes.alternatives == [
        AlternativeInput(
            comparison_id=input.comparison_id, alternative="Temporal runs durable workflows."
        )
    ]
    assert [(usage.task_id, usage.model) for usage in fakes.usage] == [
        (input.task.id, "cheap-model"),
        (input.task.id, "cheap-model"),
    ]
    assert fakes.updates == []
    assert fakes.events == []


async def test_comparison_over_the_spend_cap_fails_without_asking(
    temporal: WorkflowEnvironment,
) -> None:
    fakes = FakeActivities(spent=6)
    input = comparison_input()
    with pytest.raises(WorkflowFailureError):
        await run_comparison(temporal, fakes, research_model(), input)

    assert fakes.usage == []
    assert fakes.approvals == []
    assert fakes.alternatives == []
    assert fakes.failed_comparisons == [input.comparison_id]
