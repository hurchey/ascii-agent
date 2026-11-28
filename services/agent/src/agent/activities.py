import asyncio
import ipaddress
from datetime import UTC, datetime
from decimal import Decimal
from functools import cache
from uuid import UUID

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
MAX_PAGE_BYTES = 2_000_000
MAX_REDIRECTS = 5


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
async def get_task(task_id: UUID) -> TaskSnapshot:
    async with get_sessionmaker()() as session:
        task = await session.get_one(Task, task_id)
        return TaskSnapshot(prompt=task.prompt)


@activity.defn
async def update_task(update: TaskUpdate) -> None:
    async with get_sessionmaker().begin() as session:
        task = await session.get_one(Task, update.task_id)
        for field, value in update.model_dump(exclude={"task_id"}, exclude_none=True).items():
            setattr(task, field, value)


@activity.defn
async def add_event(event: EventInput) -> None:
    async with get_sessionmaker().begin() as session:
        session.add(TaskEvent(task_id=event.task_id, kind=event.kind, message=event.message))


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
            ProfileEntry(content=entry, source=request.source, task_id=request.task_id)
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
                task_id=usage.task_id,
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
                task_id=grade.task_id,
                attempt=grade.attempt,
                grader=grade.grader,
                score=grade.review.score,
                passed=grade.review.passed,
                feedback=grade.review.feedback,
            )
        )


@activity.defn
async def create_approval(request: ApprovalInput) -> UUID:
    async with get_sessionmaker().begin() as session:
        approval = Approval(task_id=request.task_id, reason=request.reason, summary=request.summary)
        session.add(approval)
        await session.flush()
        return approval.id


@activity.defn
async def notify_approval(notice: ApprovalNotice) -> None:
    await discord.send_approval_dm(notice.approval_id, notice.task_id, notice.summary)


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
    response = await gateway_client().chat.completions.create(
        model=get_settings().search_model,
        messages=[{"role": "user", "content": query}],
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


def pull_request_api_url(pr_url: str) -> str:
    owner, name, _, number = pr_url.removeprefix("https://github.com/").split("/")
    return f"{GITHUB_API}/repos/{owner}/{name}/pulls/{number}"


@activity.defn
async def pull_request_diff(pr_url: str) -> str:
    headers = github_headers() | {"Accept": "application/vnd.github.diff"}
    async with httpx.AsyncClient(headers=headers) as client:
        response = await client.get(pull_request_api_url(pr_url))
        response.raise_for_status()
        return response.text


@activity.defn
async def merge_pull_request(pr_url: str) -> None:
    async with httpx.AsyncClient(headers=github_headers()) as client:
        response = await client.put(f"{pull_request_api_url(pr_url)}/merge")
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
