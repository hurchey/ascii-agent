"""Run with: uv run python -m agent.evals

Reports how often the reviewer agrees with Eric's grades, then runs the planner on fixed cases.
The planner cases call AI Gateway, so each run costs a few cents.

A proposed specialist agent is also evaluated inside its task: it answers the cases the planner
wrote, the reviewer scores each answer, and it activates only when enough of them pass."""

import asyncio
from dataclasses import dataclass

from agents import RunConfig, Runner, set_tracing_disabled
from agents.models.openai_provider import OpenAIProvider
from sqlalchemy import select
from sqlalchemy.orm import aliased

from agent import team
from agent.activities import gateway_client
from agent.config import get_settings
from agent.db import get_sessionmaker
from agent.models import Grade, Grader, Task, TaskKind
from agent.schemas import Plan, RatedAttempt, Review

REPOS = ["hurchey/ascii-agent"]
SPECIALIST_CASES = 3
SPECIALIST_PASSES_NEEDED = 2


@dataclass(frozen=True)
class PlannerCase:
    prompt: str
    kind: TaskKind
    repo: str | None
    max_steps: int


PLANNER_CASES = [
    PlannerCase("What year did Temporal 1.0 ship?", TaskKind.RESEARCH, None, 2),
    PlannerCase("Compare Neon and Supabase free tiers.", TaskKind.RESEARCH, None, 4),
    PlannerCase("Fix the typo 'recieve' in the ascii-agent README.", TaskKind.CODE, REPOS[0], 3),
    PlannerCase("Add a test for the agent API /health route.", TaskKind.CODE, REPOS[0], 4),
    PlannerCase("Make the console's error text red.", TaskKind.CODE, REPOS[0], 4),
    PlannerCase("Send me a good morning text on Discord.", TaskKind.MESSAGE, None, 2),
    PlannerCase("What are some hot stocks to trade right now?", TaskKind.RESEARCH, None, 4),
]


async def rated_attempts() -> list[RatedAttempt]:
    reviewer = aliased(Grade)
    human = aliased(Grade)
    statement = (
        select(Task.prompt, reviewer, human)
        .join(human, human.task_id == Task.id)
        .join(reviewer, (reviewer.task_id == human.task_id) & (reviewer.attempt == human.attempt))
        .where(reviewer.grader == Grader.REVIEWER, human.grader == Grader.HUMAN)
        .order_by(human.id)
    )
    async with get_sessionmaker()() as session:
        rows = (await session.execute(statement)).tuples()
        return [
            RatedAttempt(
                task_id=eric.task_id,
                task_prompt=prompt,
                rated_at=eric.created_at,
                reviewer_score=bot.score,
                eric_score=eric.score,
                agreed=bot.passed == eric.passed,
            )
            for prompt, bot, eric in rows
        ]


async def reviewer_agreement() -> None:
    attempts = await rated_attempts()
    if not attempts:
        print("reviewer agreement: no tasks have both a reviewer grade and a rating from Eric")
        return
    agreed = sum(attempt.agreed for attempt in attempts)
    gap = sum(attempt.reviewer_score - attempt.eric_score for attempt in attempts) / len(attempts)
    print(f"reviewer agreement: {agreed}/{len(attempts)} on pass or fail")
    print(f"mean score gap, reviewer minus Eric: {gap:+.2f}")


def planner_failures(case: PlannerCase, plan: Plan) -> list[str]:
    failures = []
    if plan.kind != case.kind:
        failures.append(f"kind {plan.kind}, expected {case.kind}")
    if plan.repo != case.repo:
        failures.append(f"repo {plan.repo}, expected {case.repo}")
    if len(plan.steps) > case.max_steps:
        failures.append(f"{len(plan.steps)} steps, expected at most {case.max_steps}")
    return failures


def specialist_passed(reviews: list[Review]) -> bool:
    return sum(review.passed for review in reviews) >= SPECIALIST_PASSES_NEEDED


async def planner_cases() -> None:
    settings = get_settings()
    agent = team.planner(settings.planner_model, settings.reviewer_model, [], REPOS, [])
    config = RunConfig(
        model_provider=OpenAIProvider(openai_client=gateway_client(), use_responses=False)
    )
    passed = 0
    for case in PLANNER_CASES:
        result = await Runner.run(agent, case.prompt, run_config=config)
        plan = result.final_output_as(Plan, raise_if_incorrect_type=True)
        failures = planner_failures(case, plan)
        passed += not failures
        print(f"{'pass' if not failures else 'FAIL'}: {case.prompt}")
        for failure in failures:
            print(f"  {failure}")
    print(f"planner: {passed}/{len(PLANNER_CASES)} cases passed")


async def main() -> None:
    set_tracing_disabled(True)
    await reviewer_agreement()
    await planner_cases()


if __name__ == "__main__":
    asyncio.run(main())
