import uuid
from datetime import UTC, datetime
from decimal import Decimal
from functools import cache

import httpx
from bs4 import BeautifulSoup
from openai import AsyncOpenAI
from sqlalchemy import func, select
from temporalio import activity

from agent import discord
from agent.config import get_settings
from agent.db import get_sessionmaker
from agent.models import (
    Approval,
    ApprovalStatus,
    Grade,
    ModelCall,
    ProfileEntry,
    Task,
    TaskEvent,
)
from agent.schemas import (
    ApprovalInput,
    ApprovalNotice,
    Decision,
    EventInput,
    GradeInput,
    ProfileEntriesInput,
    PullRequestInput,
    TaskSnapshot,
    TaskUpdate,
    UsageInput,
)

GATEWAY_URL = "https://ai-gateway.vercel.sh/v1"
GITHUB_API = "https://api.github.com"
PAGE_TEXT_LIMIT = 20_000


@cache
def gateway_client() -> AsyncOpenAI:
    return AsyncOpenAI(
        base_url=GATEWAY_URL, api_key=get_settings().ai_gateway_api_key.get_secret_value()
    )


def github_headers() -> dict[str, str]:
    return {
        "Authorization": f"Bearer {get_settings().github_token.get_secret_value()}",
        "Accept": "application/vnd.github+json",
    }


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
    return _prices[model]


@activity.defn
async def get_task(task_id: str) -> TaskSnapshot:
    async with get_sessionmaker()() as session:
        task = await session.get_one(Task, uuid.UUID(task_id))
        return TaskSnapshot(prompt=task.prompt, source=task.source)


@activity.defn
async def update_task(update: TaskUpdate) -> None:
    async with get_sessionmaker().begin() as session:
        task = await session.get_one(Task, uuid.UUID(update.task_id))
        for field, value in update.model_dump(exclude={"task_id"}, exclude_none=True).items():
            setattr(task, field, value)


@activity.defn
async def add_event(event: EventInput) -> None:
    async with get_sessionmaker().begin() as session:
        session.add(
            TaskEvent(task_id=uuid.UUID(event.task_id), kind=event.kind, message=event.message)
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
    async with get_sessionmaker().begin() as session:
        session.add_all(
            ProfileEntry(content=entry, source=request.source, task_id=uuid.UUID(request.task_id))
            for entry in request.entries
        )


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


@activity.defn
async def record_usage(usage: UsageInput) -> None:
    input_price, output_price = await model_prices(usage.model)
    cost = input_price * usage.input_tokens + output_price * usage.output_tokens
    async with get_sessionmaker().begin() as session:
        session.add(
            ModelCall(
                task_id=uuid.UUID(usage.task_id),
                model=usage.model,
                input_tokens=usage.input_tokens,
                output_tokens=usage.output_tokens,
                cost_usd=cost,
            )
        )


@activity.defn
async def save_grade(grade: GradeInput) -> None:
    async with get_sessionmaker().begin() as session:
        session.add(
            Grade(
                task_id=uuid.UUID(grade.task_id),
                attempt=grade.attempt,
                grader=grade.grader,
                score=grade.review.score,
                passed=grade.review.passed,
                feedback=grade.review.feedback,
            )
        )


@activity.defn
async def create_approval(request: ApprovalInput) -> str:
    async with get_sessionmaker().begin() as session:
        approval = Approval(
            task_id=uuid.UUID(request.task_id), reason=request.reason, summary=request.summary
        )
        session.add(approval)
        await session.flush()
        return str(approval.id)


@activity.defn
async def notify_approval(notice: ApprovalNotice) -> None:
    await discord.send_approval_dm(notice.approval_id, notice.task_id, notice.summary)


@activity.defn
async def resolve_approval(decision: Decision) -> None:
    async with get_sessionmaker().begin() as session:
        approval = await session.get_one(Approval, uuid.UUID(decision.approval_id))
        approval.status = ApprovalStatus.APPROVED if decision.approved else ApprovalStatus.REJECTED
        approval.note = decision.note
        approval.decided_at = datetime.now(UTC)


@activity.defn
async def web_search(query: str) -> str:
    """Search the web and return a cited summary of what the results say."""
    response = await gateway_client().chat.completions.create(
        model=get_settings().search_model,
        messages=[{"role": "user", "content": query}],
    )
    return response.choices[0].message.content or ""


@activity.defn
async def fetch_page(url: str) -> str:
    """Open a web page and return its readable text, for confirming facts at the source."""
    if not url.startswith(("https://", "http://")):
        return f"Refused: {url} is not an http or https URL."
    try:
        async with httpx.AsyncClient(
            follow_redirects=True, timeout=20, headers={"User-Agent": "ascii-agent/0.1"}
        ) as client:
            response = await client.get(url)
    except httpx.HTTPError as error:
        return f"Could not fetch {url}: {error!r}"
    if response.status_code >= 400:
        return f"{url} returned HTTP {response.status_code}."
    soup = BeautifulSoup(response.text, "html.parser")
    for tag in soup(["script", "style", "noscript", "svg"]):
        tag.decompose()
    text = " ".join(soup.get_text(" ").split())
    return text[:PAGE_TEXT_LIMIT]


@activity.defn
async def open_pull_request(request: PullRequestInput) -> str:
    async with httpx.AsyncClient(headers=github_headers()) as client:
        repo = await client.get(f"{GITHUB_API}/repos/{request.repo}")
        repo.raise_for_status()
        response = await client.post(
            f"{GITHUB_API}/repos/{request.repo}/pulls",
            json={
                "title": request.title,
                "body": request.body,
                "head": request.branch,
                "base": repo.json()["default_branch"],
            },
        )
        response.raise_for_status()
        return response.json()["html_url"]


@activity.defn
async def pull_request_diff(pr_url: str) -> str:
    owner, name, _, number = pr_url.removeprefix("https://github.com/").split("/")
    headers = github_headers() | {"Accept": "application/vnd.github.diff"}
    async with httpx.AsyncClient(headers=headers) as client:
        response = await client.get(f"{GITHUB_API}/repos/{owner}/{name}/pulls/{number}")
        response.raise_for_status()
        return response.text


@activity.defn
async def merge_pull_request(pr_url: str) -> None:
    owner, name, _, number = pr_url.removeprefix("https://github.com/").split("/")
    async with httpx.AsyncClient(headers=github_headers()) as client:
        response = await client.put(f"{GITHUB_API}/repos/{owner}/{name}/pulls/{number}/merge")
        response.raise_for_status()


ACTIVITIES = [
    get_task,
    update_task,
    add_event,
    load_profile,
    save_profile_entries,
    spend_today,
    record_usage,
    save_grade,
    create_approval,
    notify_approval,
    resolve_approval,
    web_search,
    fetch_page,
    open_pull_request,
    pull_request_diff,
    merge_pull_request,
]
