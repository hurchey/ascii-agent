from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, Field

from agent.models import (
    ApprovalReason,
    EventKind,
    Grader,
    ProfileSource,
    TaskKind,
    TaskStatus,
)


class Plan(BaseModel):
    kind: TaskKind
    repo: str | None = Field(description="owner/name of the GitHub repo for code tasks, else null")
    summary: str
    steps: list[str]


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


class TaskSnapshot(BaseModel):
    prompt: str


class TaskUpdate(BaseModel):
    task_id: UUID
    status: TaskStatus | None = None
    kind: TaskKind | None = None
    repo: str | None = None
    plan: str | None = None
    result: str | None = None
    pr_url: str | None = None
    attempts: int | None = None


class EventInput(BaseModel):
    task_id: UUID
    kind: EventKind
    message: str


class UsageInput(BaseModel):
    task_id: UUID
    model: str
    input_tokens: int
    output_tokens: int


class GradeInput(BaseModel):
    task_id: UUID
    attempt: int
    grader: Grader
    review: Review


class ApprovalInput(BaseModel):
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
