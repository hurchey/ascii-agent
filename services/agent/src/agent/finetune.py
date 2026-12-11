"""Export Eric's writing and decisions as training data, and train his model on Together AI.

    uv run python -m agent.finetune export DIRECTORY
    uv run python -m agent.finetune train DIRECTORY
    uv run python -m agent.finetune status JOB_ID

Export reads the database and writes sft.jsonl and dpo.jsonl to a directory outside the repo.
Train uploads both files, runs supervised fine-tuning, then DPO from its output. It costs money."""

import argparse
import asyncio
import json
from collections.abc import Iterable
from pathlib import Path
from typing import Any, Literal, TypedDict, assert_never

import httpx
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from agent.config import get_settings
from agent.db import get_sessionmaker
from agent.models import Approval, ApprovalStatus, Grade, Grader, Task, TaskKind, TaskSource

TOGETHER_API = "https://api.together.ai/v1"
BASE_MODEL = "meta-llama/Meta-Llama-3.1-8B-Instruct-Reference"
SFT_FILE = "sft.jsonl"
DPO_FILE = "dpo.jsonl"
POLL_SECONDS = 60.0
FILE_FAILED = {"FAILED", "INVALID_FORMAT"}
JOB_FAILED = {"cancel_requested", "cancelled", "error"}
SYSTEM = "You are Eric, the owner of ascii-agent. Write and decide as he does."
APPROVE = "Approve."
REJECT = "Reject."


class Message(TypedDict):
    role: Literal["system", "user", "assistant"]
    content: str


class SftExample(TypedDict):
    messages: list[Message]


class PreferenceInput(TypedDict):
    messages: list[Message]


class PreferencePair(TypedDict):
    input: PreferenceInput
    preferred_output: list[Message]
    non_preferred_output: list[Message]


def prompt(user: str) -> list[Message]:
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}]


def reply(content: str) -> Message:
    return {"role": "assistant", "content": content}


def sft(user: str, answer: str) -> SftExample:
    return {"messages": [*prompt(user), reply(answer)]}


def preference(user: str, preferred: str, non_preferred: str) -> PreferencePair:
    return {
        "input": {"messages": prompt(user)},
        "preferred_output": [reply(preferred)],
        "non_preferred_output": [reply(non_preferred)],
    }


def owner_grade(task: Task) -> Grade | None:
    # Reviewer feedback quotes the work, and research work quotes web pages.
    return next((grade for grade in task.grades if grade.grader == Grader.HUMAN), None)


def written_for_task(task: Task) -> bool:
    # A goal reuses its prompt on every run, and the agent writes improvement prompts itself.
    return task.source not in (TaskSource.GOAL, TaskSource.IMPROVE)


def decision(approval: Approval) -> tuple[str, str] | None:
    status = approval.status
    match status:
        case ApprovalStatus.APPROVED:
            return APPROVE, REJECT
        case ApprovalStatus.REJECTED:
            return REJECT, APPROVE
        case ApprovalStatus.PENDING:
            return None
        case _:
            assert_never(status)


def task_request(kind: TaskKind | None) -> str:
    return f"Write a {kind} task for your agent." if kind else "Write a task for your agent."


def grade_request(task: Task) -> str:
    return f"Your agent finished this request:\n{task.prompt}\n\nRate the result from 1 to 5."


def approval_request(task: Task, approval: Approval) -> str:
    return f"Your agent asks: {approval.summary}\n\nThe request was:\n{task.prompt}"


def sft_examples(tasks: Iterable[Task]) -> list[SftExample]:
    # Results and plans are never read: results can quote web pages, the same reason the
    # learner never sees them.
    examples = []
    for task in tasks:
        if written_for_task(task):
            examples.append(sft(task_request(task.kind), task.prompt))
        grade = owner_grade(task)
        if grade is not None and grade.feedback:
            examples.append(sft(grade_request(task), f"{grade.score}/5. {grade.feedback}"))
        for approval in task.approvals:
            chosen = decision(approval)
            if chosen is not None and approval.note:
                examples.append(
                    sft(approval_request(task, approval), f"{chosen[0]} {approval.note}")
                )
    return examples


def approval_pairs(tasks: Iterable[Task]) -> list[PreferencePair]:
    pairs = []
    for task in tasks:
        for approval in task.approvals:
            chosen = decision(approval)
            if chosen is not None:
                pairs.append(preference(approval_request(task, approval), *chosen))
    return pairs


def grade_pairs(tasks: Iterable[Task]) -> list[PreferencePair]:
    graded = [
        (task, grade)
        for task in tasks
        if written_for_task(task) and (grade := owner_grade(task)) is not None
    ]
    pairs = []
    for kind in TaskKind:
        liked = [task.prompt for task, grade in graded if task.kind == kind and grade.passed]
        disliked = [task.prompt for task, grade in graded if task.kind == kind and not grade.passed]
        for good, bad in zip(liked, disliked, strict=False):
            pairs.append(preference(task_request(kind), good, bad))
    return pairs


def preference_pairs(tasks: list[Task]) -> list[PreferencePair]:
    return approval_pairs(tasks) + grade_pairs(tasks)


def repo_root() -> Path:
    for parent in Path(__file__).resolve().parents:
        if (parent / ".git").exists():
            return parent
    raise SystemExit("Run this from a checkout of the ascii-agent repo.")


def output_directory(directory: Path) -> Path:
    resolved = directory.resolve()
    if resolved.is_relative_to(repo_root()):
        raise SystemExit(f"{resolved} is inside the repo. Training data never goes in the repo.")
    return resolved


def write_jsonl(path: Path, rows: Iterable[SftExample] | Iterable[PreferencePair]) -> None:
    lines = [json.dumps(row) + "\n" for row in rows]
    path.write_text("".join(lines))
    print(f"wrote {len(lines)} examples to {path}")


def write_datasets(directory: Path, tasks: list[Task]) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    write_jsonl(directory / SFT_FILE, sft_examples(tasks))
    write_jsonl(directory / DPO_FILE, preference_pairs(tasks))


async def load_tasks() -> list[Task]:
    async with get_sessionmaker()() as session:
        tasks = await session.scalars(
            select(Task)
            .options(selectinload(Task.approvals), selectinload(Task.grades))
            .order_by(Task.created_at)
        )
        return list(tasks)


async def export(directory: Path) -> None:
    resolved = output_directory(directory)
    write_datasets(resolved, await load_tasks())


async def get_json(client: httpx.AsyncClient, path: str) -> dict[str, Any]:
    response = await client.get(path)
    response.raise_for_status()
    return response.json()


async def upload(client: httpx.AsyncClient, path: Path) -> str:
    content = path.read_bytes()
    if not content.strip():
        raise SystemExit(f"{path} has no examples.")
    response = await client.post(
        "/files/upload",
        data={"purpose": "fine-tune", "file_name": path.name},
        files={"file": (path.name, content)},
    )
    response.raise_for_status()
    return response.json()["id"]


async def wait_for_file(client: httpx.AsyncClient, file_id: str, poll_seconds: float) -> None:
    while True:
        file = await get_json(client, f"/files/{file_id}")
        status = file["processing_status"]
        if status == "COMPLETED":
            return
        if status in FILE_FAILED:
            raise RuntimeError(f"Together rejected {file_id}: {file.get('validation_report')}")
        await asyncio.sleep(poll_seconds)


async def wait_for_job(client: httpx.AsyncClient, job_id: str, poll_seconds: float) -> None:
    while True:
        status = (await get_json(client, f"/fine-tunes/{job_id}"))["status"]
        print(f"{job_id}: {status}")
        if status == "completed":
            return
        if status in JOB_FAILED:
            raise RuntimeError(f"Fine-tuning job {job_id} ended as {status}")
        await asyncio.sleep(poll_seconds)


async def start_job(client: httpx.AsyncClient, body: dict[str, Any]) -> str:
    response = await client.post("/fine-tunes", json=body)
    response.raise_for_status()
    job_id = response.json()["id"]
    print(f"started {body['training_method']['method']} job {job_id}")
    return job_id


async def train(client: httpx.AsyncClient, directory: Path, poll_seconds: float) -> None:
    sft_file = await upload(client, directory / SFT_FILE)
    dpo_file = await upload(client, directory / DPO_FILE)
    await wait_for_file(client, sft_file, poll_seconds)
    await wait_for_file(client, dpo_file, poll_seconds)
    sft_job = await start_job(
        client,
        {
            "training_file": sft_file,
            "model": BASE_MODEL,
            "training_method": {"method": "sft"},
            "suffix": "eric-sft",
        },
    )
    await wait_for_job(client, sft_job, poll_seconds)
    dpo_job = await start_job(
        client,
        {
            "training_file": dpo_file,
            "from_checkpoint": sft_job,
            "training_method": {"method": "dpo"},
            "suffix": "eric-dpo",
        },
    )
    print(f"check it with: uv run python -m agent.finetune status {dpo_job}")


async def status(client: httpx.AsyncClient, job_id: str) -> None:
    job = await get_json(client, f"/fine-tunes/{job_id}")
    print(f"{job_id}: {job['status']} {job.get('model_output_name') or ''}".rstrip())


def together_client() -> httpx.AsyncClient:
    api_key = get_settings().together_api_key
    if api_key is None:
        raise SystemExit("Set TOGETHER_API_KEY to train.")
    return httpx.AsyncClient(
        base_url=TOGETHER_API,
        headers={"Authorization": f"Bearer {api_key.get_secret_value()}"},
        timeout=60,
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m agent.finetune")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("export").add_argument("directory", type=Path)
    commands.add_parser("train").add_argument("directory", type=Path)
    commands.add_parser("status").add_argument("job_id")
    return parser.parse_args()


async def main() -> None:
    args = parse_args()
    match args.command:
        case "export":
            await export(args.directory)
        case "train":
            async with together_client() as client:
                await train(client, args.directory, POLL_SECONDS)
        case "status":
            async with together_client() as client:
                await status(client, args.job_id)


if __name__ == "__main__":
    asyncio.run(main())
