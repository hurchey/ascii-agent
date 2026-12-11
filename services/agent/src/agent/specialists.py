from typing import Any

from agents import Agent
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from temporalio import activity

from agent import team
from agent.db import get_sessionmaker
from agent.models import AgentDefinition, AgentStatus
from agent.schemas import AgentDefinitionInput, AgentSpec, AgentStatusInput

EVAL = """This is an eval run and you have no tools. Answer the request as fully as you can from
what you know. For a code change, show the diff you would make."""


def role(spec: AgentSpec) -> str:
    return f"You are {spec.name}, a specialist agent. {spec.purpose}\n{spec.instructions}"


def specialize(worker: Agent[Any], spec: AgentSpec) -> Agent[Any]:
    return worker.clone(name=spec.name, instructions=f"{role(spec)}\n\n{worker.instructions}")


def eval_agent(spec: AgentSpec, fallback: str, profile: list[str]) -> Agent:
    return Agent(
        name=spec.name,
        model=spec.model,
        model_settings=team.gateway_fallback(fallback),
        instructions=team.with_profile(f"{role(spec)}\n\n{EVAL}", profile),
    )


@activity.defn
async def list_active_agents() -> list[AgentSpec]:
    async with get_sessionmaker()() as session:
        rows = await session.scalars(
            select(AgentDefinition)
            .where(AgentDefinition.status == AgentStatus.ACTIVE)
            .order_by(AgentDefinition.created_at)
        )
        return [AgentSpec.model_validate(row) for row in rows]


@activity.defn
async def propose_agent(request: AgentDefinitionInput) -> None:
    statement = (
        insert(AgentDefinition)
        .values(task_id=request.task_id, **request.agent.model_dump())
        .on_conflict_do_nothing(index_elements=[AgentDefinition.id])
    )
    async with get_sessionmaker().begin() as session:
        await session.execute(statement)


@activity.defn
async def set_agent_status(request: AgentStatusInput) -> None:
    async with get_sessionmaker().begin() as session:
        definition = await session.get_one(AgentDefinition, request.agent_id)
        definition.status = request.status


SPECIALIST_ACTIVITIES = [list_active_agents, propose_agent, set_agent_status]
