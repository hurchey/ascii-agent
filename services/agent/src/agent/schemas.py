from datetime import datetime
from enum import StrEnum
from typing import Annotated, Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from agent.models import (
    AgentStatus,
    ApprovalReason,
    EventKind,
    Grader,
    ProfileSource,
    TaskKind,
    TaskSource,
    TaskStatus,
)

TASK_WORKFLOW_PREFIX = "task-"


def task_workflow_id(task_id: UUID) -> str:
    return f"{TASK_WORKFLOW_PREFIX}{task_id}"


# web_search bills the task named in its workflow id, so comparisons keep the task's id first.
def comparison_workflow_id(task_id: UUID, comparison_id: UUID) -> str:
    return f"{task_workflow_id(task_id)}/comparison-{comparison_id}"


def workflow_task_id(workflow_id: str) -> UUID:
    return UUID(workflow_id.removeprefix(TASK_WORKFLOW_PREFIX).partition("/")[0])


class Difficulty(StrEnum):
    EASY = "easy"
    HARD = "hard"


class AgentProposal(BaseModel):
    name: str = Field(description="Short lowercase name with dashes, such as sec-filings")
    purpose: str = Field(description="One sentence on which tasks it handles")
    instructions: str = Field(description="What it does on top of the built-in worker")
    eval_cases: list[str] = Field(description="Three sample requests it should handle well")


def goal_schedule_id(goal_id: UUID) -> str:
    return f"goal-{goal_id}"


class Plan(BaseModel):
    kind: TaskKind
    repo: str | None = Field(description="owner/name of the GitHub repo for code tasks, else null")
    summary: str
    steps: list[str]
    difficulty: Difficulty
    agent: str | None = Field(default=None, description="Name of the specialist to use, or null")
    proposal: AgentProposal | None = Field(
        default=None, description="A new specialist to create, or null"
    )

    @model_validator(mode="before")
    @classmethod
    def default_difficulty(cls, data: dict[str, Any]) -> dict[str, Any]:
        # Plans recorded before the model router have no difficulty, and replays must parse them.
        # A schema default would not work: strict structured outputs reject defaults.
        return {"difficulty": Difficulty.HARD, **data}


class CodeResult(BaseModel):
    branch: str = Field(description="Branch pushed to origin with the changes")
    pr_title: str
    pr_body: str
    summary: str


PASS_SCORE = 4


class Review(BaseModel):
    score: Annotated[int, Field(ge=1, le=5)]
    feedback: str

    @property
    def passed(self) -> bool:
        return self.score >= PASS_SCORE


class HumanRating(BaseModel):
    prompt: str
    reviewer_score: int
    human_score: int
    feedback: str


class ProfileUpdate(BaseModel):
    entries: list[str] = Field(description="New lasting preferences, empty if none")


class TeamModels(BaseModel):
    planner: str
    worker: str
    reviewer: str
    learner: str


class Learning(BaseModel):
    task_id: UUID
    source: ProfileSource
    material: str
    model: str


class ProfileEntriesInput(BaseModel):
    task_id: UUID
    source: ProfileSource
    entries: list[str]


class WorkflowInput(BaseModel):
    task_id: UUID
    models: TeamModels
    daily_spend_cap_usd: float
    # Inputs recorded before this field existed decode as empty.
    allowed_repos: list[str] = []


class GoalTaskInput(BaseModel):
    goal_id: UUID
    task_id: UUID


class ImprovementFeedback(BaseModel):
    prompt: str
    plan: str | None
    score: int
    feedback: str


class TaskSnapshot(BaseModel):
    prompt: str
    # Snapshots recorded before this field existed decode as None.
    source: TaskSource | None = None


class TaskUpdate(BaseModel):
    task_id: UUID
    status: TaskStatus | None = None
    kind: TaskKind | None = None
    repo: str | None = None
    plan: str | None = None
    result: str | None = None
    pr_url: str | None = None
    attempts: int | None = None
    worker_model: str | None = None


class EventInput(BaseModel):
    task_id: UUID
    kind: EventKind
    message: str


class UsageInput(BaseModel):
    # Recall from an MCP client embeds prompts outside any task.
    task_id: UUID | None
    model: str
    input_tokens: int
    output_tokens: int


class GradeInput(BaseModel):
    task_id: UUID
    attempt: int
    grader: Grader
    review: Review


class ApprovalInput(BaseModel):
    approval_id: UUID
    task_id: UUID
    reason: ApprovalReason
    summary: str


class ApprovalNotice(BaseModel):
    approval_id: UUID
    task_id: UUID
    summary: str


class Decision(BaseModel):
    approval_id: UUID
    approved: bool
    note: str | None = None


class PullRequestInput(BaseModel):
    repo: str
    branch: str
    title: str
    body: str


class AgentSpec(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    purpose: str
    instructions: str
    kind: TaskKind
    model: str


class AgentDefinitionInput(BaseModel):
    task_id: UUID
    agent: AgentSpec


class AgentStatusInput(BaseModel):
    agent_id: UUID
    status: AgentStatus


class RouteInput(BaseModel):
    kind: TaskKind
    difficulty: Difficulty
    spent_usd: float
    cap_usd: float


class ComparisonTask(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    prompt: str
    plan: str
    worker_model: str | None


class ComparisonInput(BaseModel):
    comparison_id: UUID
    task: ComparisonTask
    models: TeamModels
    daily_spend_cap_usd: float


class AlternativeInput(BaseModel):
    comparison_id: UUID
    alternative: str


class RecalledRun(BaseModel):
    task_id: UUID
    note: str


class RatedAttempt(BaseModel):
    task_id: UUID
    task_prompt: str
    rated_at: datetime
    reviewer_score: int
    eric_score: int
    agreed: bool
