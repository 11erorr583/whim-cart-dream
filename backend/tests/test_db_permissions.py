import os

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.database import get_engine

pytestmark = pytest.mark.skipif(
    os.getenv("APP_DB_NAME") != "whim_foundation",
    reason="Requires dedicated foundation database",
)


def test_runtime_identity():
    with get_engine().connect() as conn:
        assert conn.execute(text("SELECT current_user")).scalar_one() == "whim_runtime"
        assert conn.execute(text("SELECT current_database()")).scalar_one() == "whim_foundation"
        assert conn.execute(text(
            "SELECT NOT (rolsuper OR rolcreatedb OR rolcreaterole OR rolbypassrls OR rolreplication) "
            "FROM pg_roles WHERE rolname = current_user"
        )).scalar_one()


def test_runtime_can_read_users():
    with get_engine().connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM public.users")).scalar_one() >= 0


@pytest.mark.parametrize("statement", [
    "CREATE TABLE public.permission_probe (id int)",
    "UPDATE public.users SET role = 'admin' WHERE false",
    "SELECT * FROM public.alembic_version",
    "SET ROLE whim_migrator",
    "DELETE FROM public.users WHERE false",
    "ALTER TABLE public.users ADD COLUMN permission_probe int",
])
def test_runtime_denies_privileged_operations(statement):
    with get_engine().connect() as conn:
        transaction = conn.begin()
        try:
            with pytest.raises(DBAPIError) as error:
                conn.execute(text(statement))
            assert error.value.orig.sqlstate == "42501"
        finally:
            transaction.rollback()
