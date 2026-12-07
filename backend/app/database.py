"""PostgreSQL connection and session management."""

import os
from functools import lru_cache
from collections.abc import Iterator

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine, URL
from sqlalchemy.orm import Session


def build_engine(prefix: str) -> Engine:
    database_url = URL.create(
        drivername="postgresql+psycopg",
        username=os.environ[f"{prefix}_USER"],
        password=os.environ[f"{prefix}_PASSWORD"],
        host=os.getenv(f"{prefix}_HOST", "127.0.0.1"),
        port=int(os.getenv(f"{prefix}_PORT", "5432")),
        database=os.environ[f"{prefix}_NAME"],
    )

    return create_engine(
        database_url,
        pool_pre_ping=True,
        hide_parameters=True,
        connect_args={"connect_timeout": 5},
    )


@lru_cache(maxsize=1)
def get_engine() -> Engine:
    return build_engine("APP_DB")


def get_migration_engine() -> Engine:
    return build_engine("MIGRATION_DB")


def get_db() -> Iterator[Session]:
    with Session(get_engine()) as session:
        yield session


def check_database() -> bool:
    with get_engine().connect() as connection:
        return connection.execute(
            text("SELECT 1")
        ).scalar_one() == 1