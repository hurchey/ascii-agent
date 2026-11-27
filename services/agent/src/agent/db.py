from functools import cache

from sqlalchemy import URL, make_url
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine

from agent.config import get_settings


def asyncpg_url(database_url: str) -> URL:
    # asyncpg takes ssl as a connect argument and rejects libpq query options like sslmode.
    url = make_url(database_url)
    return url.set(drivername="postgresql+asyncpg", query={})


@cache
def get_engine() -> AsyncEngine:
    url = asyncpg_url(get_settings().database_url.get_secret_value())
    return create_async_engine(url, connect_args={"ssl": "require"}, pool_pre_ping=True)


@cache
def get_sessionmaker() -> async_sessionmaker:
    return async_sessionmaker(get_engine(), expire_on_commit=False)
