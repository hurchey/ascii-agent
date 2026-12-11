import pytest

from agent.models import TaskKind
from agent.router import worker_model
from agent.schemas import Difficulty, RouteInput


@pytest.mark.parametrize(
    ("kind", "difficulty", "spent", "model"),
    [
        (TaskKind.RESEARCH, Difficulty.EASY, 0.0, "cheap"),
        (TaskKind.RESEARCH, Difficulty.HARD, 0.0, "strong"),
        (TaskKind.CODE, Difficulty.EASY, 0.0, "strong"),
        (TaskKind.CODE, Difficulty.HARD, 3.5, "strong"),
        (TaskKind.CODE, Difficulty.HARD, 4.0, "cheap"),
        (TaskKind.RESEARCH, Difficulty.HARD, 6.0, "cheap"),
        (TaskKind.MESSAGE, Difficulty.HARD, 0.0, "cheap"),
    ],
)
def test_router_picks_the_cheap_model_for_easy_work_or_a_low_budget(
    kind: TaskKind, difficulty: Difficulty, spent: float, model: str
) -> None:
    route = RouteInput(kind=kind, difficulty=difficulty, spent_usd=spent, cap_usd=5.0)
    assert worker_model(route, "cheap", "strong") == model
