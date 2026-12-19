from datetime import timedelta

from agents import set_tracing_disabled
from agents.extensions.sandbox.vercel import VercelSandboxClient
from agents.models.openai_provider import OpenAIProvider
from temporalio.client import Client
from temporalio.openai_agents import (
    ModelActivityParameters,
    OpenAIAgentsPlugin,
    SandboxClientProvider,
)
from temporalio.worker import Worker

from agent.activities import ACTIVITIES, RETRY_POLICY, gateway_client
from agent.comparisons import COMPARISON_ACTIVITIES
from agent.config import Settings
from agent.recall import RECALL_ACTIVITIES
from agent.router import choose_worker_model
from agent.specialists import SPECIALIST_ACTIVITIES
from agent.workflows import (
    ComparisonWorkflow,
    GoalWorkflow,
    ImproveWorkflow,
    LearnWorkflow,
    TaskWorkflow,
)


def agents_plugin() -> OpenAIAgentsPlugin:
    set_tracing_disabled(True)
    return OpenAIAgentsPlugin(
        model_params=ModelActivityParameters(
            start_to_close_timeout=timedelta(minutes=5), retry_policy=RETRY_POLICY
        ),
        model_provider=OpenAIProvider(openai_client=gateway_client(), use_responses=False),
        sandbox_clients=[SandboxClientProvider("vercel", VercelSandboxClient())],
        resolvable_worker_env_vars=["GITHUB_TOKEN"],
    )


async def connect(settings: Settings) -> Client:
    api_key = settings.temporal_api_key
    return await Client.connect(
        settings.temporal_address,
        namespace=settings.temporal_namespace,
        api_key=api_key.get_secret_value() if api_key else None,
        tls=api_key is not None,
        plugins=[agents_plugin()],
    )


def build_worker(client: Client, settings: Settings) -> Worker:
    return Worker(
        client,
        task_queue=settings.task_queue,
        workflows=[TaskWorkflow, LearnWorkflow, GoalWorkflow, ImproveWorkflow, ComparisonWorkflow],
        activities=[
            *ACTIVITIES,
            *SPECIALIST_ACTIVITIES,
            *COMPARISON_ACTIVITIES,
            *RECALL_ACTIVITIES,
            choose_worker_model,
        ],
    )
