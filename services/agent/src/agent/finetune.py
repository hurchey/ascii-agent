"""Export Eric's writing and decisions as training data, and train his model on Together AI.

    uv run python -m agent.finetune export DIRECTORY [--github]
    uv run python -m agent.finetune train DIRECTORY
    uv run python -m agent.finetune status JOB_ID

Export reads the database and writes sft.jsonl and dpo.jsonl to a directory outside the repo.
With --github it also adds Eric's commit messages, pull request descriptions, and review comments,
read with the token in GH_TOKEN.
Train uploads both files, runs supervised fine-tuning, then DPO from its output. It costs money."""

import argparse
import asyncio
import json
import os
import re
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from http import HTTPStatus
from pathlib import Path
from typing import Any, Literal, TypedDict, assert_never

import httpx
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from agent.config import get_settings
from agent.db import get_sessionmaker
from agent.models import (
    Approval,
    ApprovalReason,
    ApprovalStatus,
    Grade,
    Grader,
    Task,
    TaskKind,
    TaskSource,
)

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
GITHUB_API = "https://api.github.com"
GITHUB_OWNER = "hurchey"
# Eric started using coding agents around this date, so later text may not be his own.
AGENT_ERA_START = datetime(2026, 11, 15, tzinfo=UTC)
ITEMS_PER_REPO = 200
MAX_PATHS = 10
MIN_LENGTH = 15
AGENT_MARKERS = re.compile(
    r"^co-authored-by:.*(cursor|claude|anthropic|copilot|openai|codex|chatgpt|gemini|devin|aider)"
    r"|generated with|cursor_agent|cursor\.com/(background-agent|agents)",
    re.IGNORECASE | re.MULTILINE,
)
# GitHub writes these commit messages when a file is edited or uploaded in the browser.
GITHUB_DEFAULTS = re.compile(r"(Create|Update|Delete|Rename) \S+|Add files via upload")

type Skip = Literal["merge", "not mine", "agent", "agent era", "code", "trivial", "duplicate"]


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


class GitHubUser(BaseModel):
    login: str


class Repo(BaseModel):
    full_name: str
    created_at: datetime


class CommitMessage(BaseModel):
    message: str


class CommitParent(BaseModel):
    sha: str


class Commit(BaseModel):
    sha: str
    author: GitHubUser | None
    commit: CommitMessage
    parents: list[CommitParent]


# Patches and diff hunks are never parsed, so source code cannot reach the training data.
class ChangedFile(BaseModel):
    filename: str


class CommitFiles(BaseModel):
    files: list[ChangedFile]


class PullRequest(BaseModel):
    user: GitHubUser | None
    title: str
    body: str | None
    created_at: datetime


class ReviewComment(BaseModel):
    user: GitHubUser | None
    path: str
    body: str
    created_at: datetime


@dataclass
class GitHubWriting:
    commits: list[SftExample] = field(default_factory=list)
    pull_requests: list[SftExample] = field(default_factory=list)
    review_comments: list[SftExample] = field(default_factory=list)
    skipped: Counter[Skip] = field(default_factory=Counter)
    seen: set[str] = field(default_factory=set)

    def keep(self, text: str, mine: bool) -> bool:
        reason = skip_reason(text, mine, self.seen)
        if reason is not None:
            self.skipped[reason] += 1
            return False
        self.seen.add(text)
        return True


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


def question_request(question: Approval) -> str:
    return f"An agent working for you asks: {question.summary}"


def decision_sft(request: str, approval: Approval) -> list[SftExample]:
    chosen = decision(approval)
    if chosen is None or not approval.note:
        return []
    return [sft(request, f"{chosen[0]} {approval.note}")]


def decision_pairs(request: str, approval: Approval) -> list[PreferencePair]:
    chosen = decision(approval)
    return [] if chosen is None else [preference(request, *chosen)]


def sft_examples(tasks: Iterable[Task], questions: Iterable[Approval]) -> list[SftExample]:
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
            examples.extend(decision_sft(approval_request(task, approval), approval))
    for question in questions:
        examples.extend(decision_sft(question_request(question), question))
    return examples


def approval_pairs(tasks: Iterable[Task], questions: Iterable[Approval]) -> list[PreferencePair]:
    pairs = []
    for task in tasks:
        for approval in task.approvals:
            pairs.extend(decision_pairs(approval_request(task, approval), approval))
    for question in questions:
        pairs.extend(decision_pairs(question_request(question), question))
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


def preference_pairs(tasks: list[Task], questions: list[Approval]) -> list[PreferencePair]:
    return approval_pairs(tasks, questions) + grade_pairs(tasks)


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


def write_datasets(
    directory: Path,
    tasks: list[Task],
    github: Sequence[SftExample] = (),
    questions: Sequence[Approval] = (),
) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    write_jsonl(directory / SFT_FILE, [*sft_examples(tasks, questions), *github])
    write_jsonl(directory / DPO_FILE, preference_pairs(tasks, list(questions)))


async def load_tasks() -> list[Task]:
    async with get_sessionmaker()() as session:
        tasks = await session.scalars(
            select(Task)
            .options(selectinload(Task.approvals), selectinload(Task.grades))
            .order_by(Task.created_at)
        )
        return list(tasks)


async def load_questions() -> list[Approval]:
    async with get_sessionmaker()() as session:
        questions = await session.scalars(
            select(Approval)
            .where(Approval.reason == ApprovalReason.QUESTION)
            .order_by(Approval.created_at)
        )
        return list(questions)


def skip_reason(text: str, mine: bool, seen: set[str]) -> Skip | None:
    if not mine:
        return "not mine"
    if AGENT_MARKERS.search(text):
        return "agent"
    if "```" in text:
        return "code"
    if len(text) < MIN_LENGTH or GITHUB_DEFAULTS.fullmatch(text):
        return "trivial"
    if text in seen:
        return "duplicate"
    return None


def by_owner(user: GitHubUser | None) -> bool:
    return user is not None and user.login == GITHUB_OWNER


def commit_request(repo: str, paths: list[str]) -> str:
    return f"Write a commit message for {repo}. Changed files:\n" + "\n".join(paths)


def pull_request_request(repo: str, title: str) -> str:
    return f"Write the description of your pull request to {repo} titled: {title}"


def review_comment_request(repo: str, path: str) -> str:
    return f"Write a review comment on {path} in a pull request to {repo}."


def check(response: httpx.Response) -> None:
    headers = response.headers
    limited = headers.get("x-ratelimit-remaining") == "0" or "retry-after" in headers
    if response.status_code in (HTTPStatus.FORBIDDEN, HTTPStatus.TOO_MANY_REQUESTS) and limited:
        raise SystemExit("GitHub rate limit reached, so nothing was written. Try again later.")
    response.raise_for_status()


async def pages[M: BaseModel](
    client: httpx.AsyncClient, url: str, model: type[M], limit: int | None
) -> list[M]:
    items: list[M] = []
    next_url: str | None = url
    while next_url is not None and (limit is None or len(items) < limit):
        response = await client.get(next_url)
        # GitHub answers 409 when asked for the commits of an empty repo.
        if response.status_code == HTTPStatus.CONFLICT:
            return []
        check(response)
        items.extend(model.model_validate(item) for item in response.json())
        next_url = response.links.get("next", {}).get("url")
    return items[:limit]


async def changed_paths(client: httpx.AsyncClient, repo: str, sha: str) -> list[str]:
    response = await client.get(f"/repos/{repo}/commits/{sha}")
    check(response)
    files = CommitFiles.model_validate(response.json()).files
    return [file.filename for file in files[:MAX_PATHS]]


async def collect_commits(client: httpx.AsyncClient, repo: str, writing: GitHubWriting) -> None:
    until = AGENT_ERA_START.strftime("%Y-%m-%dT%H:%M:%SZ")
    url = f"/repos/{repo}/commits?author={GITHUB_OWNER}&until={until}&per_page=100"
    for commit in await pages(client, url, Commit, ITEMS_PER_REPO):
        if len(commit.parents) > 1:
            writing.skipped["merge"] += 1
            continue
        text = commit.commit.message.strip()
        if writing.keep(text, by_owner(commit.author)):
            paths = await changed_paths(client, repo, commit.sha)
            writing.commits.append(sft(commit_request(repo, paths), text))


async def collect_pull_requests(
    client: httpx.AsyncClient, repo: str, writing: GitHubWriting
) -> None:
    url = f"/repos/{repo}/pulls?state=all&per_page=100"
    for pull in await pages(client, url, PullRequest, ITEMS_PER_REPO):
        if pull.created_at >= AGENT_ERA_START:
            writing.skipped["agent era"] += 1
            continue
        text = (pull.body or "").strip()
        if writing.keep(text, by_owner(pull.user)):
            writing.pull_requests.append(sft(pull_request_request(repo, pull.title), text))


async def collect_review_comments(
    client: httpx.AsyncClient, repo: str, writing: GitHubWriting
) -> None:
    url = f"/repos/{repo}/pulls/comments?sort=created&direction=desc&per_page=100"
    for comment in await pages(client, url, ReviewComment, ITEMS_PER_REPO):
        if comment.created_at >= AGENT_ERA_START:
            writing.skipped["agent era"] += 1
            continue
        text = comment.body.strip()
        if writing.keep(text, by_owner(comment.user)):
            writing.review_comments.append(sft(review_comment_request(repo, comment.path), text))


def report(writing: GitHubWriting) -> None:
    print(
        f"added {len(writing.commits)} commit messages, "
        f"{len(writing.pull_requests)} pull request descriptions, "
        f"and {len(writing.review_comments)} review comments from GitHub"
    )
    skipped = ", ".join(f"{count} {reason}" for reason, count in sorted(writing.skipped.items()))
    print(f"skipped {skipped or 'nothing'}")


async def github_writing(client: httpx.AsyncClient) -> list[SftExample]:
    repos = await pages(client, "/user/repos?affiliation=owner&per_page=100", Repo, None)
    names = [repo.full_name for repo in repos if repo.created_at < AGENT_ERA_START]
    print(f"reading GitHub writing from {len(names)} repos")
    writing = GitHubWriting()
    for name in names:
        await collect_commits(client, name, writing)
        await collect_pull_requests(client, name, writing)
        await collect_review_comments(client, name, writing)
    report(writing)
    return [*writing.commits, *writing.pull_requests, *writing.review_comments]


def github_client() -> httpx.AsyncClient:
    token = os.environ.get("GH_TOKEN")
    if not token:
        raise SystemExit("Set GH_TOKEN to export GitHub writing: GH_TOKEN=$(gh auth token)")
    return httpx.AsyncClient(
        base_url=GITHUB_API,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        },
        timeout=60,
    )


async def export(directory: Path, github: bool) -> None:
    resolved = output_directory(directory)
    writing: list[SftExample] = []
    if github:
        async with github_client() as client:
            writing = await github_writing(client)
    write_datasets(resolved, await load_tasks(), writing, await load_questions())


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
    export_parser = commands.add_parser("export")
    export_parser.add_argument("directory", type=Path)
    export_parser.add_argument("--github", action="store_true", help="add your GitHub writing")
    commands.add_parser("train").add_argument("directory", type=Path)
    commands.add_parser("status").add_argument("job_id")
    return parser.parse_args()


async def main() -> None:
    args = parse_args()
    match args.command:
        case "export":
            await export(args.directory, args.github)
        case "train":
            async with together_client() as client:
                await train(client, args.directory, POLL_SECONDS)
        case "status":
            async with together_client() as client:
                await status(client, args.job_id)


if __name__ == "__main__":
    asyncio.run(main())
