from uuid import UUID

from temporalio import activity

from agent.db import get_sessionmaker
from agent.models import Comparison, ComparisonStatus
from agent.schemas import AlternativeInput


@activity.defn
async def save_alternative(request: AlternativeInput) -> None:
    async with get_sessionmaker().begin() as session:
        comparison = await session.get_one(Comparison, request.comparison_id)
        comparison.alternative = request.alternative
        comparison.status = ComparisonStatus.READY


@activity.defn
async def fail_comparison(comparison_id: UUID) -> None:
    async with get_sessionmaker().begin() as session:
        comparison = await session.get_one(Comparison, comparison_id)
        comparison.status = ComparisonStatus.FAILED


COMPARISON_ACTIVITIES = [save_alternative, fail_comparison]
