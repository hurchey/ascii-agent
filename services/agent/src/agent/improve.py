from temporalio.client import (
    Client,
    Schedule,
    ScheduleActionStartWorkflow,
    ScheduleAlreadyRunningError,
    ScheduleSpec,
)

from agent.workflows import ImproveWorkflow

IMPROVE_SCHEDULE_ID = "self-improve"
IMPROVE_CRON = "CRON_TZ=America/Los_Angeles 0 9 * * 1"


async def schedule_improvement(client: Client, task_queue: str) -> None:
    try:
        await client.create_schedule(
            IMPROVE_SCHEDULE_ID,
            Schedule(
                action=ScheduleActionStartWorkflow(
                    ImproveWorkflow.run, id=IMPROVE_SCHEDULE_ID, task_queue=task_queue
                ),
                spec=ScheduleSpec(cron_expressions=[IMPROVE_CRON]),
            ),
        )
    except ScheduleAlreadyRunningError:
        return
