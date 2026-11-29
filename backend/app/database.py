"""PostgreSQL connection and session management."""

import os
from pathlib import Path
from functools import lru_cache
from collections.abc import Iterator

from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine, URL
from sqlalchemy.orm import Session


ROOT_DIR = Path(__file__).resolve().parents[2]

load_dotenv(ROOT_DIR / ".env")


@lru_cache(maxsize=1)
def get_engine() -> Engine:
    database_url = URL.create(
        drivername="postgresql+psycopg",
        username=os.environ["POSTGRES_USER"],
        password=os.environ["POSTGRES_PASSWORD"],
        host=os.getenv("POSTGRES_HOST", "127.0.0.1"),
        port=int(os.getenv("POSTGRES_PORT", "5432")),
        database=os.environ["POSTGRES_DB"],
    )

    return create_engine(
        database_url,
        pool_pre_ping=True,
        hide_parameters=True,
        connect_args={"connect_timeout": 5},
    )


def get_db() -> Iterator[Session]:
    with Session(get_engine()) as session:
        yield session


def check_database() -> bool:
    with get_engine().connect() as connection:
        return connection.execute(
            text("SELECT 1")
        ).scalar_one() == 1