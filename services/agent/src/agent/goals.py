from typing import assert_never
from uuid import UUID

from temporalio.client import Client, Schedule, ScheduleActionStartWorkflow, ScheduleSpec

from agent.models import GoalStatus
from agent.schemas import goal_schedule_id
from agent.workflows import GoalWorkflow


async def schedule_goal(client: Client, goal_id: UUID, cron: str, task_queue: str) -> None:
    await client.create_schedule(
        goal_schedule_id(goal_id),
        Schedule(
            action=ScheduleActionStartWorkflow(
                GoalWorkflow.run, goal_id, id=goal_schedule_id(goal_id), task_queue=task_queue
            ),
            spec=ScheduleSpec(cron_expressions=[cron]),
        ),
    )


async def change_schedule(client: Client, goal_id: UUID, status: GoalStatus) -> None:
    handle = client.get_schedule_handle(goal_schedule_id(goal_id))
    match status:
        case GoalStatus.ACTIVE:
            await handle.unpause()
        case GoalStatus.PAUSED:
            await handle.pause()
        case GoalStatus.DONE:
            await handle.delete()
        case _:
            assert_never(status)
