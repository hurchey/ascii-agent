"""Run against a local copy of the database:
    uv run --env-file <env file with a localhost DATABASE_URL> python -m agent.benchmark

Runs each prompt with recall and without it, and compares attempts, tool calls, tokens, and cost.
Every run calls AI Gateway, so a full run costs a few dollars. The benchmark answers approvals
itself and sends no Discord messages. Its answers are not Eric's and would become training data,
so it refuses any database that is not on localhost."""

import asyncio
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from decimal import Decimal
from statistics import mean
from uuid import UUID

from sqlalchemy import func, make_url, select
from temporalio import activity
from temporalio.client import Client, WorkflowExecutionStatus
from temporalio.testing import WorkflowEnvironment
from temporalio.worker import Worker

from agent.activities import ACTIVITIES, notify_approval, task_input
from agent.config import get_settings
from agent.db import get_sessionmaker
from agent.models import (
    Approval,
    ApprovalReason,
    ApprovalStatus,
    EventKind,
    ModelCall,
    Task,
    TaskEvent,
    TaskSource,
    TaskStatus,
)
from agent.recall import recall_run
from agent.router import choose_worker_model
from agent.schemas import ApprovalNotice, Decision, RecalledRun, task_workflow_id
from agent.specialists import SPECIALIST_ACTIVITIES
from agent.temporal import agents_plugin
from agent.workflows import LearnWorkflow, TaskWorkflow

PROMPTS = [
    "search hotels in Shanghai from December 26 to December 30",
    "Search when are the next Knicks NBA games",
    "Research: what does it cost per month to host a small always-on Python FastAPI service on "
    "Railway Hobby, plus Temporal Cloud pay-as-you-go for a hobby workload? Give current prices "
    "with sources.",
    "can you do me a favor and check to see what are some hot stocks to trade on right now?",
]
RUNS = 2
POLL_SECONDS = 5
WITH_RECALL = "with-recall"
WITHOUT_RECALL = "without-recall"
LOCAL_HOSTS = {"localhost", "127.0.0.1"}
TOOL_CALL = re.compile(r"^\S+ (web_search|fetch_page|exec_command|write_stdin) ")


@dataclass(frozen=True)
class Run:
    prompt: str
    recall: bool
    recalled: bool
    done: bool
    attempts: int
    tool_calls: int
    tokens: int
    cost: Decimal


@activity.defn(name="notify_approval")
async def skip_notice(notice: ApprovalNotice) -> None:
    pass


@activity.defn(name="recall_run")
async def recall_nothing(prompt: str) -> RecalledRun | None:
    return None


def worker(
    client: Client, queue: str, recall: Callable[[str], Awaitable[RecalledRun | None]]
) -> Worker:
    shared = [fn for fn in ACTIVITIES if fn is not notify_approval]
    return Worker(
        client,
        task_queue=queue,
        workflows=[TaskWorkflow, LearnWorkflow],
        activities=[*shared, *SPECIALIST_ACTIVITIES, choose_worker_model, skip_notice, recall],
    )


async def start(client: Client, prompt: str, queue: str) -> UUID:
    task = Task(prompt=prompt, source=TaskSource.CONSOLE)
    async with get_sessionmaker().begin() as session:
        session.add(task)
    await client.start_workflow(
        TaskWorkflow.run, task_input(task.id), id=task_workflow_id(task.id), task_queue=queue
    )
    return task.id


async def pending_approvals(task_id: UUID) -> list[Approval]:
    async with get_sessionmaker()() as session:
        approvals = await session.scalars(
            select(Approval).where(
                Approval.task_id == task_id, Approval.status == ApprovalStatus.PENDING
            )
        )
        return list(approvals)


async def settle(client: Client, task_id: UUID) -> None:
    handle = client.get_workflow_handle(task_workflow_id(task_id))
    while (await handle.describe()).status == WorkflowExecutionStatus.RUNNING:
        for approval in await pending_approvals(task_id):
            # Giving up ends a run that keeps failing review. Every other approval is declined.
            approved = approval.reason == ApprovalReason.GIVE_UP
            await handle.signal(
                TaskWorkflow.decide, Decision(approval_id=approval.id, approved=approved)
            )
        await asyncio.sleep(POLL_SECONDS)


async def measure(task_id: UUID, recall: bool) -> Run:
    usage = select(
        func.coalesce(func.sum(ModelCall.input_tokens + ModelCall.output_tokens), 0),
        func.coalesce(func.sum(ModelCall.cost_usd), 0),
    ).where(ModelCall.task_id == task_id)
    async with get_sessionmaker()() as session:
        task = await session.get_one(Task, task_id)
        logs = list(
            await session.scalars(
                select(TaskEvent.message).where(
                    TaskEvent.task_id == task_id, TaskEvent.kind == EventKind.LOG
                )
            )
        )
        tokens, cost = (await session.execute(usage)).one()
    return Run(
        prompt=task.prompt,
        recall=recall,
        recalled=any(log.startswith("recalled past run") for log in logs),
        done=task.status == TaskStatus.DONE,
        attempts=task.attempts,
        tool_calls=sum(bool(TOOL_CALL.match(log)) for log in logs),
        tokens=tokens,
        cost=Decimal(cost),
    )


def row(label: str, runs: list[Run]) -> str:
    first_try = sum(run.done and run.attempts == 1 for run in runs)
    return (
        f"{label:<16}{len(runs):>5}{sum(run.done for run in runs):>6}{first_try:>11}"
        f"{mean(run.attempts for run in runs):>10.2f}{mean(run.tool_calls for run in runs):>12.1f}"
        f"{mean(run.tokens for run in runs):>11.0f}{mean(float(run.cost) for run in runs):>9.3f}"
    )


def change(cold: list[Run], warm: list[Run]) -> str:
    def percent(values_cold: list[float], values_warm: list[float]) -> str:
        return f"{(mean(values_warm) / mean(values_cold) - 1) * 100:+.0f}%"

    columns = [
        percent([r.attempts for r in cold], [r.attempts for r in warm]),
        percent([r.tool_calls for r in cold], [r.tool_calls for r in warm]),
        percent([r.tokens for r in cold], [r.tokens for r in warm]),
        percent([float(r.cost) for r in cold], [float(r.cost) for r in warm]),
    ]
    return f"{'change':<16}{'':>22}{columns[0]:>10}{columns[1]:>12}{columns[2]:>11}{columns[3]:>9}"


def report(runs: list[Run]) -> None:
    header = f"{'':<16}{'runs':>5}{'done':>6}{'first try':>11}{'attempts':>10}"
    header += f"{'tool calls':>12}{'tokens':>11}{'cost':>9}"
    for prompt in [None, *PROMPTS]:
        chosen = [run for run in runs if prompt is None or run.prompt == prompt]
        cold = [run for run in chosen if not run.recall]
        warm = [run for run in chosen if run.recall]
        print(f"\n{'all prompts' if prompt is None else prompt[:80]}")
        print(header)
        print(row("without recall", cold))
        print(row("with recall", warm))
        print(change(cold, warm))
    warm = [run for run in runs if run.recall]
    print(f"\nrecalled a past run in {sum(run.recalled for run in warm)} of {len(warm)} runs")


async def main() -> None:
    if make_url(get_settings().database_url.get_secret_value()).host not in LOCAL_HOSTS:
        raise SystemExit("Point DATABASE_URL at a local copy. The benchmark answers approvals.")
    async with await WorkflowEnvironment.start_local(plugins=[agents_plugin()]) as env:
        client = env.client
        async with (
            worker(client, WITH_RECALL, recall_run),
            worker(client, WITHOUT_RECALL, recall_nothing),
        ):
            # Every run starts before any finishes, so runs with recall all find the same past
            # run instead of another benchmark run.
            started = [
                (await start(client, prompt, queue), queue == WITH_RECALL)
                for prompt in PROMPTS
                for queue in (WITH_RECALL, WITHOUT_RECALL)
                for _ in range(RUNS)
            ]
            await asyncio.gather(*(settle(client, task_id) for task_id, _ in started))
    report([await measure(task_id, recall) for task_id, recall in started])


if __name__ == "__main__":
    asyncio.run(main())
