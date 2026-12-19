import asyncio
import ipaddress
import re
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from functools import cache
from uuid import UUID

import httpx
from bs4 import BeautifulSoup
from openai import AsyncOpenAI
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import Insert, insert
from sqlalchemy.orm import aliased
from temporalio import activity
from temporalio.common import RetryPolicy
from temporalio.exceptions import ApplicationError

from agent import discord
from agent.config import get_settings
from agent.db import get_sessionmaker
from agent.models import (
    Approval,
    ApprovalStatus,
    Goal,
    GoalStatus,
    Grade,
    Grader,
    ModelCall,
    ProfileEntry,
    Task,
    TaskEvent,
    TaskSource,
)
from agent.schemas import (
    PASS_SCORE,
    ApprovalInput,
    ApprovalNotice,
    Decision,
    EventInput,
    GoalTaskInput,
    GradeInput,
    HumanRating,
    ImprovementFeedback,
    ProfileEntriesInput,
    PullRequestInput,
    TaskSnapshot,
    TaskUpdate,
    TeamModels,
    UsageInput,
    WorkflowInput,
    workflow_task_id,
)

GATEWAY_URL = "https://ai-gateway.vercel.sh/v1"
GITHUB_API = "https://api.github.com"
PAGE_TEXT_LIMIT = 20_000
MAX_PAGE_BYTES = 2_000_000
MAX_REDIRECTS = 5
RETRY_POLICY = RetryPolicy(maximum_attempts=5)
GOAL_RUN_NOTE = (
    "(This is one scheduled run of a recurring goal. The schedule already repeats it, "
    "so do only what this run needs and set up no schedule.)"
)
RATING_EXAMPLES = 10
RATING_TEXT_LIMIT = 500
IMPROVE_REPO = "hurchey/ascii-agent"
IMPROVE_FILES = [
    "services/agent/src/agent/team.py",
    "services/agent/src/agent/router.py",
    "services/agent/src/agent/config.py",
]
IMPROVE_WINDOW = timedelta(days=7)
IMPROVE_EXAMPLES = 20


@cache
def gateway_client() -> AsyncOpenAI:
    # Temporal retries failed activities, so the client must not retry on its own.
    return AsyncOpenAI(
        base_url=GATEWAY_URL,
        api_key=get_settings().ai_gateway_api_key.get_secret_value(),
        max_retries=0,
    )


def github_headers() -> dict[str, str]:
    return {
        "Authorization": f"Bearer {get_settings().github_token.get_secret_value()}",
        "Accept": "application/vnd.github+json",
    }


def raise_for_github(response: httpx.Response) -> None:
    if response.is_client_error and response.status_code != 429:
        raise ApplicationError(
            f"GitHub returned {response.status_code}: {response.text[:500]}", non_retryable=True
        )
    response.raise_for_status()


_prices: dict[str, tuple[Decimal, Decimal]] = {}


async def model_prices(model: str) -> tuple[Decimal, Decimal]:
    if model not in _prices:
        async with httpx.AsyncClient() as client:
            response = await client.get(f"{GATEWAY_URL}/models")
            response.raise_for_status()
        for entry in response.json()["data"]:
            pricing = entry.get("pricing") or {}
            if "input" in pricing and "output" in pricing:
                _prices[entry["id"]] = (Decimal(pricing["input"]), Decimal(pricing["output"]))
            elif "input" in pricing and entry.get("type") == "embedding":
                _prices[entry["id"]] = (Decimal(pricing["input"]), Decimal(0))
    if model not in _prices:
        raise ApplicationError(f"AI Gateway lists no price for {model}", non_retryable=True)
    return _prices[model]


def activity_key(*parts: int) -> str:
    info = activity.info()
    if info.workflow_run_id is None:
        raise ApplicationError(
            f"{info.activity_type} runs only inside a workflow", non_retryable=True
        )
    return ":".join([info.workflow_run_id, info.activity_id, *map(str, parts)])


async def insert_once(statement: Insert) -> None:
    # A retry after the commit landed would insert the same rows again.
    async with get_sessionmaker().begin() as session:
        await session.execute(statement.on_conflict_do_nothing(index_elements=["activity_key"]))


def task_input(task_id: UUID) -> WorkflowInput:
    settings = get_settings()
    return WorkflowInput(
        task_id=task_id,
        models=TeamModels(
            planner=settings.planner_model,
            worker=settings.worker_model,
            reviewer=settings.reviewer_model,
            learner=settings.cheap_model,
        ),
        daily_spend_cap_usd=settings.daily_spend_cap_usd,
        allowed_repos=settings.allowed_repos,
    )


@activity.defn
async def create_goal_task(request: GoalTaskInput) -> WorkflowInput | None:
    async with get_sessionmaker().begin() as session:
        goal = await session.get_one(Goal, request.goal_id)
        # Temporal runs a manually triggered schedule even while it is paused.
        if goal.status != GoalStatus.ACTIVE:
            return None
        await session.execute(
            insert(Task)
            .values(
                id=request.task_id,
                prompt=goal_run_prompt(goal.prompt),
                source=TaskSource.GOAL,
                goal_id=goal.id,
            )
            .on_conflict_do_nothing(index_elements=[Task.id])
        )
    return task_input(request.task_id)


def goal_run_prompt(goal_prompt: str) -> str:
    return f"{goal_prompt}\n\n{GOAL_RUN_NOTE}"


def files_outside_scope(diff: str) -> list[str]:
    changed = re.findall(r"^diff --git a/(\S+) b/(\S+)$", diff, flags=re.MULTILINE)
    paths = dict.fromkeys(path for pair in changed for path in pair)
    return [path for path in paths if path not in IMPROVE_FILES]


def improvement_prompt(feedback: list[ImprovementFeedback]) -> str:
    examples = "\n\n".join(
        f"Request: {item.prompt[:RATING_TEXT_LIMIT]}\n"
        f"Plan: {(item.plan or '(none)')[:RATING_TEXT_LIMIT]}\n"
        f"Rating: {item.score}/5. Eric said: {item.feedback[:RATING_TEXT_LIMIT]}"
        for item in feedback
    )
    return (
        f"In the GitHub repo {IMPROVE_REPO}, change the agents so they would have earned better "
        "ratings on the requests below.\n"
        f"Only edit these files: {', '.join(IMPROVE_FILES)}. "
        "Pull requests that touch any other file fail CI.\n"
        "Look for patterns across the feedback and make the smallest change that addresses them, "
        "usually in the agent instructions in team.py. In the pull request body, say which "
        "feedback each change answers.\n\n"
        f"Eric's ratings below {PASS_SCORE} from the last {IMPROVE_WINDOW.days} days:\n\n{examples}"
    )


@activity.defn
async def create_improvement_task(task_id: UUID) -> WorkflowInput | None:
    # Results are left out because research results can quote web pages.
    statement = (
        select(Task.prompt, Task.plan, Grade.score, Grade.feedback)
        .join(Grade)
        .where(
            Grade.grader == Grader.HUMAN,
            Grade.score < PASS_SCORE,
            Grade.created_at > func.now() - IMPROVE_WINDOW,
            Task.source != TaskSource.IMPROVE,
        )
        .order_by(Grade.id.desc())
        .limit(IMPROVE_EXAMPLES)
    )
    async with get_sessionmaker().begin() as session:
        rows = (await session.execute(statement)).all()
        if not rows:
            return None
        feedback = [
            ImprovementFeedback(prompt=prompt, plan=plan, score=score, feedback=text)
            for prompt, plan, score, text in rows
        ]
        await session.execute(
            insert(Task)
            .values(id=task_id, prompt=improvement_prompt(feedback), source=TaskSource.IMPROVE)
            .on_conflict_do_nothing(index_elements=[Task.id])
        )
    return task_input(task_id)


@activity.defn
async def get_task(task_id: UUID) -> TaskSnapshot:
    async with get_sessionmaker()() as session:
        task = await session.get_one(Task, task_id)
        return TaskSnapshot(prompt=task.prompt, source=task.source)


@activity.defn
async def update_task(update: TaskUpdate) -> None:
    async with get_sessionmaker().begin() as session:
        task = await session.get_one(Task, update.task_id)
        for field, value in update.model_dump(exclude={"task_id"}, exclude_none=True).items():
            setattr(task, field, value)


@activity.defn
async def add_event(event: EventInput) -> None:
    await insert_once(
        insert(TaskEvent).values(
            task_id=event.task_id,
            kind=event.kind,
            message=event.message,
            activity_key=activity_key(),
        )
    )


@activity.defn
async def load_profile() -> list[str]:
    async with get_sessionmaker()() as session:
        rows = await session.scalars(
            select(ProfileEntry.content).where(ProfileEntry.active).order_by(ProfileEntry.id)
        )
        return list(rows)


@activity.defn
async def save_profile_entries(request: ProfileEntriesInput) -> None:
    await insert_once(
        insert(ProfileEntry).values(
            [
                {
                    "content": entry,
                    "source": request.source,
                    "task_id": request.task_id,
                    "activity_key": activity_key(index),
                }
                for index, entry in enumerate(request.entries)
            ]
        )
    )


@activity.defn
async def load_human_ratings() -> list[HumanRating]:
    reviewer = aliased(Grade)
    human = aliased(Grade)
    statement = (
        select(Task.prompt, reviewer.score, human.score, human.feedback)
        .join(human, human.task_id == Task.id)
        .join(reviewer, (reviewer.task_id == human.task_id) & (reviewer.attempt == human.attempt))
        .where(human.grader == Grader.HUMAN, reviewer.grader == Grader.REVIEWER)
        .order_by(human.id.desc())
        .limit(RATING_EXAMPLES)
    )
    async with get_sessionmaker()() as session:
        rows = (await session.execute(statement)).all()
    return [
        HumanRating(
            prompt=prompt[:RATING_TEXT_LIMIT],
            reviewer_score=reviewer_score,
            human_score=human_score,
            feedback=feedback[:RATING_TEXT_LIMIT],
        )
        for prompt, reviewer_score, human_score, feedback in rows
    ]


@activity.defn
async def spend_today() -> float:
    start = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    async with get_sessionmaker()() as session:
        total = await session.scalar(
            select(func.coalesce(func.sum(ModelCall.cost_usd), 0)).where(
                ModelCall.created_at >= start
            )
        )
        return float(total or 0)


async def save_model_call(usage: UsageInput, key: str | None) -> None:
    input_price, output_price = await model_prices(usage.model)
    await insert_once(
        insert(ModelCall).values(
            task_id=usage.task_id,
            model=usage.model,
            input_tokens=usage.input_tokens,
            output_tokens=usage.output_tokens,
            cost_usd=input_price * usage.input_tokens + output_price * usage.output_tokens,
            activity_key=key,
        )
    )


@activity.defn
async def record_usage(usage: UsageInput) -> None:
    await save_model_call(usage, activity_key())


@activity.defn
async def save_grade(grade: GradeInput) -> None:
    await insert_once(
        insert(Grade).values(
            task_id=grade.task_id,
            attempt=grade.attempt,
            grader=grade.grader,
            score=grade.review.score,
            passed=grade.review.passed,
            feedback=grade.review.feedback,
            activity_key=activity_key(),
        )
    )


@activity.defn
async def create_approval(request: ApprovalInput) -> UUID:
    statement = (
        insert(Approval)
        .values(
            id=request.approval_id,
            task_id=request.task_id,
            reason=request.reason,
            summary=request.summary,
        )
        .on_conflict_do_nothing(index_elements=[Approval.id])
    )
    async with get_sessionmaker().begin() as session:
        await session.execute(statement)
    return request.approval_id


@activity.defn
async def notify_approval(notice: ApprovalNotice) -> None:
    await discord.send_approval_dm(notice.approval_id, notice.task_id, notice.summary)


@activity.defn
async def send_message(content: str) -> None:
    await discord.send_owner_dm(content, [])


@activity.defn
async def resolve_approval(decision: Decision) -> None:
    async with get_sessionmaker().begin() as session:
        approval = await session.get_one(Approval, decision.approval_id)
        approval.status = ApprovalStatus.APPROVED if decision.approved else ApprovalStatus.REJECTED
        approval.note = decision.note
        approval.decided_at = datetime.now(UTC)


@activity.defn
async def web_search(query: str) -> str:
    """Search the web and return a cited summary of what the results say."""
    workflow_id = activity.info().workflow_id
    if workflow_id is None:
        raise ApplicationError("web_search runs only inside a task workflow", non_retryable=True)
    model = get_settings().search_model
    response = await gateway_client().chat.completions.create(
        model=model, messages=[{"role": "user", "content": query}]
    )
    if response.usage is None:
        raise ApplicationError(f"{model} returned no token usage", non_retryable=True)
    # Every attempt pays for its own search, so each one records its usage.
    await save_model_call(
        UsageInput(
            task_id=workflow_task_id(workflow_id),
            model=model,
            input_tokens=response.usage.prompt_tokens,
            output_tokens=response.usage.completion_tokens,
        ),
        activity_key(activity.info().attempt),
    )
    return response.choices[0].message.content or ""


async def is_public_url(url: str) -> bool:
    parsed = httpx.URL(url)
    if parsed.scheme not in ("http", "https") or not parsed.host:
        return False
    try:
        addresses = await asyncio.get_running_loop().getaddrinfo(parsed.host, parsed.port)
    except OSError:
        return False
    return all(ipaddress.ip_address(address[4][0]).is_global for address in addresses)


@activity.defn
async def fetch_page(url: str) -> str:
    """Open a web page and return its readable text, for confirming facts at the source."""
    async with httpx.AsyncClient(timeout=20, headers={"User-Agent": "ascii-agent/0.1"}) as client:
        # Redirects are followed by hand so every hop is checked against private networks.
        for _ in range(MAX_REDIRECTS + 1):
            if not await is_public_url(url):
                return f"Refused: {url} is not a public http or https address."
            try:
                async with client.stream("GET", url) as response:
                    if response.is_redirect:
                        url = str(response.url.join(response.headers["location"]))
                        continue
                    if response.status_code >= 400:
                        return f"{url} returned HTTP {response.status_code}."
                    body = bytearray()
                    async for chunk in response.aiter_bytes():
                        body += chunk
                        if len(body) > MAX_PAGE_BYTES:
                            break
                    encoding = response.encoding or "utf-8"
            except httpx.HTTPError as error:
                return f"Could not fetch {url}: {error!r}"
            soup = BeautifulSoup(body.decode(encoding, errors="replace"), "html.parser")
            for tag in soup(["script", "style", "noscript", "svg"]):
                tag.decompose()
            return " ".join(soup.get_text(" ").split())[:PAGE_TEXT_LIMIT]
    return f"Refused: {url} redirected more than {MAX_REDIRECTS} times."


@activity.defn
async def open_pull_request(request: PullRequestInput) -> str:
    pulls_url = f"{GITHUB_API}/repos/{request.repo}/pulls"
    async with httpx.AsyncClient(headers=github_headers()) as client:
        repo = await client.get(f"{GITHUB_API}/repos/{request.repo}")
        raise_for_github(repo)
        response = await client.post(
            pulls_url,
            json={
                "title": request.title,
                "body": request.body,
                "head": request.branch,
                "base": repo.json()["default_branch"],
            },
        )
        # A retry after GitHub created the pull request gets 422, so return the open one.
        if response.status_code == 422:
            owner = request.repo.split("/")[0]
            existing = await client.get(pulls_url, params={"head": f"{owner}:{request.branch}"})
            raise_for_github(existing)
            if pulls := existing.json():
                return pulls[0]["html_url"]
        raise_for_github(response)
        return response.json()["html_url"]


def pull_request_api_url(pr_url: str) -> str:
    owner, name, _, number = pr_url.removeprefix("https://github.com/").split("/")
    return f"{GITHUB_API}/repos/{owner}/{name}/pulls/{number}"


@activity.defn
async def pull_request_diff(pr_url: str) -> str:
    headers = github_headers() | {"Accept": "application/vnd.github.diff"}
    async with httpx.AsyncClient(headers=headers) as client:
        response = await client.get(pull_request_api_url(pr_url))
        raise_for_github(response)
        return response.text


@activity.defn
async def merge_pull_request(pr_url: str) -> None:
    async with httpx.AsyncClient(headers=github_headers()) as client:
        response = await client.put(f"{pull_request_api_url(pr_url)}/merge")
        raise_for_github(response)


ACTIVITIES = [
    create_goal_task,
    create_improvement_task,
    get_task,
    update_task,
    add_event,
    load_profile,
    save_profile_entries,
    load_human_ratings,
    spend_today,
    record_usage,
    save_grade,
    create_approval,
    notify_approval,
    send_message,
    resolve_approval,
    web_search,
    fetch_page,
    open_pull_request,
    pull_request_diff,
    merge_pull_request,
]
