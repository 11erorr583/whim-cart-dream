"""PostgreSQL connection and session management."""

import os
from functools import lru_cache
from collections.abc import Iterator

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session


@lru_cache(maxsize=1)
def get_engine() -> Engine:
    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        raise RuntimeError("DATABASE_URL environment variable is required")
    return create_engine(database_url, pool_pre_ping=True, hide_parameters=True)


def get_db() -> Iterator[Session]:
    with Session(get_engine()) as session:
        yield session


def check_database() -> bool:
    with get_engine().connect() as connection:
        return connection.execute(text("SELECT 1")).scalar_one() == 1
