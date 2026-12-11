from typing import assert_never

from temporalio import activity

from agent.config import get_settings
from agent.models import TaskKind
from agent.schemas import Difficulty, RouteInput

LOW_BUDGET_SHARE = 0.25


def worker_model(route: RouteInput, cheap: str, strong: str) -> str:
    if route.cap_usd - route.spent_usd < route.cap_usd * LOW_BUDGET_SHARE:
        return cheap
    match route.kind:
        case TaskKind.CODE:
            # The coder drives a shell for many turns, where a cheap model loses its way.
            return strong
        case TaskKind.RESEARCH:
            return cheap if route.difficulty == Difficulty.EASY else strong
        case TaskKind.MESSAGE:
            return cheap
        case _:
            assert_never(route.kind)


@activity.defn
async def choose_worker_model(route: RouteInput) -> str:
    settings = get_settings()
    return worker_model(route, settings.cheap_model, settings.worker_model)
