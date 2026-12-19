import uuid
from datetime import datetime
from decimal import Decimal
from enum import StrEnum

from sqlalchemy import CheckConstraint, DateTime, Enum, ForeignKey, Index, Numeric, func, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class TaskSource(StrEnum):
    CONSOLE = "console"
    DISCORD = "discord"
    GOAL = "goal"
    IMPROVE = "improve"


class TaskKind(StrEnum):
    CODE = "code"
    RESEARCH = "research"
    MESSAGE = "message"


class TaskStatus(StrEnum):
    QUEUED = "queued"
    PLANNING = "planning"
    RUNNING = "running"
    REVIEWING = "reviewing"
    AWAITING_APPROVAL = "awaiting_approval"
    DONE = "done"
    FAILED = "failed"


class EventKind(StrEnum):
    STATUS = "status"
    PLAN = "plan"
    LOG = "log"
    REVIEW = "review"
    APPROVAL = "approval"
    RESULT = "result"
    ERROR = "error"


class ApprovalReason(StrEnum):
    MERGE_PR = "merge_pr"
    DEPLOY = "deploy"
    SPEND = "spend"
    CREATE_AGENT = "create_agent"
    SECRETS = "secrets"
    GIVE_UP = "give_up"
    QUESTION = "question"


class ApprovalStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class Grader(StrEnum):
    REVIEWER = "reviewer"
    HUMAN = "human"


class AgentStatus(StrEnum):
    PROPOSED = "proposed"
    ACTIVE = "active"
    RETIRED = "retired"


class ComparisonStatus(StrEnum):
    GENERATING = "generating"
    READY = "ready"
    DECIDED = "decided"
    FAILED = "failed"


class ComparisonChoice(StrEnum):
    ORIGINAL = "original"
    ALTERNATIVE = "alternative"
    SAME = "same"


class ProfileSource(StrEnum):
    CONSOLE = "console"
    DISCORD = "discord"
    APPROVAL = "approval"
    GITHUB = "github"
    REVIEW = "review"


def _text_enum(enum: type[StrEnum]) -> Enum:
    return Enum(
        enum,
        native_enum=False,
        create_constraint=True,
        length=32,
        values_callable=lambda e: [m.value for m in e],
    )


class Base(DeclarativeBase):
    type_annotation_map = {datetime: DateTime(timezone=True)}


class Task(Base):
    __tablename__ = "tasks"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    prompt: Mapped[str]
    source: Mapped[TaskSource] = mapped_column(_text_enum(TaskSource))
    kind: Mapped[TaskKind | None] = mapped_column(_text_enum(TaskKind))
    repo: Mapped[str | None]
    status: Mapped[TaskStatus] = mapped_column(_text_enum(TaskStatus), default=TaskStatus.QUEUED)
    plan: Mapped[str | None]
    result: Mapped[str | None]
    pr_url: Mapped[str | None]
    attempts: Mapped[int] = mapped_column(default=0)
    worker_model: Mapped[str | None]
    goal_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("goals.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())
    events: Mapped[list["TaskEvent"]] = relationship(order_by="TaskEvent.id", lazy="raise")
    approvals: Mapped[list["Approval"]] = relationship(order_by="Approval.created_at", lazy="raise")
    grades: Mapped[list["Grade"]] = relationship(order_by="Grade.id", lazy="raise")
    comparisons: Mapped[list["Comparison"]] = relationship(
        order_by="Comparison.created_at", lazy="raise"
    )


class TaskEvent(Base):
    __tablename__ = "task_events"
    __table_args__ = (Index("ix_task_events_task_id_id", "task_id", "id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    task_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tasks.id", ondelete="CASCADE"))
    kind: Mapped[EventKind] = mapped_column(_text_enum(EventKind))
    message: Mapped[str]
    activity_key: Mapped[str | None] = mapped_column(unique=True)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class Approval(Base):
    __tablename__ = "approvals"
    __table_args__ = (
        CheckConstraint("(reason = 'question') = (task_id IS NULL)", name="question_has_no_task"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    task_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("tasks.id", ondelete="CASCADE"))
    reason: Mapped[ApprovalReason] = mapped_column(_text_enum(ApprovalReason))
    summary: Mapped[str]
    status: Mapped[ApprovalStatus] = mapped_column(
        _text_enum(ApprovalStatus), default=ApprovalStatus.PENDING
    )
    note: Mapped[str | None]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    decided_at: Mapped[datetime | None]


class Grade(Base):
    __tablename__ = "grades"
    __table_args__ = (
        CheckConstraint("score BETWEEN 1 AND 5", name="score_range"),
        Index(
            "one_human_grade_per_task",
            "task_id",
            unique=True,
            postgresql_where=text("grader = 'human'"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    task_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tasks.id", ondelete="CASCADE"))
    attempt: Mapped[int]
    grader: Mapped[Grader] = mapped_column(_text_enum(Grader))
    score: Mapped[int]
    passed: Mapped[bool]
    feedback: Mapped[str]
    activity_key: Mapped[str | None] = mapped_column(unique=True)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class Comparison(Base):
    __tablename__ = "comparisons"
    __table_args__ = (
        CheckConstraint(
            "status IN ('generating', 'failed') OR alternative IS NOT NULL",
            name="alternative_when_ready",
        ),
        CheckConstraint("(status = 'decided') = (choice IS NOT NULL)", name="choice_when_decided"),
        Index(
            "one_open_comparison_per_task",
            "task_id",
            unique=True,
            postgresql_where=text("status IN ('generating', 'ready')"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    task_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tasks.id", ondelete="CASCADE"))
    alternative: Mapped[str | None]
    status: Mapped[ComparisonStatus] = mapped_column(
        _text_enum(ComparisonStatus), default=ComparisonStatus.GENERATING
    )
    choice: Mapped[ComparisonChoice | None] = mapped_column(_text_enum(ComparisonChoice))
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    decided_at: Mapped[datetime | None]

    @property
    def alternative_first(self) -> bool:
        # The last bit of a uuid4 is random, so the order is random but fixed per comparison.
        return self.id.int % 2 == 1


class ModelCall(Base):
    __tablename__ = "model_calls"

    id: Mapped[int] = mapped_column(primary_key=True)
    task_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("tasks.id", ondelete="SET NULL"))
    model: Mapped[str]
    input_tokens: Mapped[int]
    output_tokens: Mapped[int]
    cost_usd: Mapped[Decimal] = mapped_column(Numeric(12, 6))
    activity_key: Mapped[str | None] = mapped_column(unique=True)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now(), index=True)


class WaitlistStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class WaitlistEntry(Base):
    __tablename__ = "waitlist_entries"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(unique=True)
    note: Mapped[str]
    status: Mapped[WaitlistStatus] = mapped_column(
        _text_enum(WaitlistStatus), default=WaitlistStatus.PENDING
    )
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class ProfileEntry(Base):
    __tablename__ = "profile_entries"

    id: Mapped[int] = mapped_column(primary_key=True)
    content: Mapped[str]
    source: Mapped[ProfileSource] = mapped_column(_text_enum(ProfileSource))
    task_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("tasks.id", ondelete="SET NULL"))
    active: Mapped[bool] = mapped_column(default=True)
    activity_key: Mapped[str | None] = mapped_column(unique=True)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class AgentDefinition(Base):
    __tablename__ = "agent_definitions"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    name: Mapped[str]
    purpose: Mapped[str]
    instructions: Mapped[str]
    kind: Mapped[TaskKind] = mapped_column(_text_enum(TaskKind))
    model: Mapped[str]
    status: Mapped[AgentStatus] = mapped_column(
        _text_enum(AgentStatus), default=AgentStatus.PROPOSED
    )
    task_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("tasks.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class GoalStatus(StrEnum):
    ACTIVE = "active"
    PAUSED = "paused"
    DONE = "done"


class Goal(Base):
    __tablename__ = "goals"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    prompt: Mapped[str]
    schedule: Mapped[str]
    status: Mapped[GoalStatus] = mapped_column(_text_enum(GoalStatus), default=GoalStatus.ACTIVE)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    tasks: Mapped[list[Task]] = relationship(order_by=Task.created_at.desc(), lazy="raise")
