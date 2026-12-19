from functools import cache

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: SecretStr
    ai_gateway_api_key: SecretStr
    github_token: SecretStr
    agent_api_secret: SecretStr
    mcp_secret: SecretStr
    discord_application_id: str
    discord_public_key: str
    discord_bot_token: SecretStr
    discord_owner_id: str
    console_url: str = "http://localhost:3001"
    temporal_address: str = "localhost:7233"
    temporal_namespace: str = "default"
    temporal_api_key: SecretStr | None = None
    task_queue: str = "ascii-agent"
    daily_spend_cap_usd: float = 20.0
    allowed_repos: list[str] = []
    planner_model: str = "anthropic/claude-sonnet-5.5"
    worker_model: str = "anthropic/claude-sonnet-5.5"
    reviewer_model: str = "openai/gpt-6.2-sol"
    search_model: str = "perplexity/sonar"
    cheap_model: str = "openai/gpt-6-luna"
    embedding_model: str = "openai/text-embedding-3-small"
    together_api_key: SecretStr | None = None


@cache
def get_settings() -> Settings:
    # pydantic-settings fills required fields from the environment, which pyright can't see.
    return Settings()  # pyright: ignore[reportCallIssue]
