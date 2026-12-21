"""PostgreSQL connection and session management."""

from functools import lru_cache
from collections.abc import Iterator

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine, URL
from sqlalchemy.orm import Session

from app.config import load_database_config


def build_engine(prefix: str) -> Engine:
    config = load_database_config(prefix)
    database_url = URL.create(
        drivername="postgresql+psycopg",
        username=config.username,
        password=config.password,
        host=config.host,
        port=config.port,
        database=config.database,
    )

    connect_args: dict[str, int | str] = {"connect_timeout": 5}
    if config.sslrootcert is not None:
        connect_args.update(
            sslmode="verify-full", sslrootcert=config.sslrootcert, gssencmode="disable"
        )
    return create_engine(
        database_url,
        pool_pre_ping=True,
        hide_parameters=True,
        connect_args=connect_args,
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
