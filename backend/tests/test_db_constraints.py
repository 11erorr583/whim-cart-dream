"""Real PostgreSQL tests; synthetic data is rolled back after each test."""
import os
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.database import get_engine

pytestmark = pytest.mark.skipif(
    os.getenv("APP_DB_NAME") != "whim_foundation",
    reason="Requires dedicated foundation database",
)


@pytest.fixture
def conn():
    with get_engine().connect() as connection:
        assert connection.execute(text("SELECT current_user")).scalar_one() == "whim_runtime"
        assert connection.execute(text("SELECT current_database()")).scalar_one() == "whim_foundation"
        try:
            yield connection
        finally:
            connection.rollback()


def add_user(conn, email=None):
    user_id = uuid4()
    conn.execute(text(
        "INSERT INTO public.users (id,email,password_hash,display_name) "
        "VALUES (:id,:email,'synthetic-test-placeholder','Test User')"
    ), {"id": user_id, "email": email or f"{user_id}@example.invalid"})
    return user_id


def rejected(conn, sql, params, code, constraint=None):
    with pytest.raises(IntegrityError) as error:
        with conn.begin_nested():
            conn.execute(text(sql), params)
    assert error.value.orig.sqlstate == code
    if constraint:
        assert error.value.orig.diag.constraint_name == constraint


def test_user_defaults(conn):
    uid = add_user(conn)
    row = conn.execute(text(
        "SELECT role,status FROM public.users WHERE id=:id"
    ), {"id": uid}).one()
    assert tuple(row) == ("shopper", "pending")


def test_duplicate_email(conn):
    email = f"{uuid4()}@example.invalid"
    add_user(conn, email)
    rejected(conn, "INSERT INTO public.users (id,email,password_hash,display_name) "
             "VALUES (:id,:email,'test','Test')",
             {"id": uuid4(), "email": email}, "23505")


def test_email_normalization(conn):
    rejected(conn, "INSERT INTO public.users (id,email,password_hash,display_name) "
             "VALUES (:id,:email,'test','Test')",
             {"id": uuid4(), "email": f" {uuid4()}@EXAMPLE.INVALID "},
             "23514", "ck_users_email_normalized")


def test_invalid_status(conn):
    uid = add_user(conn)
    rejected(conn, "UPDATE public.users SET status='invalid' WHERE id=:id",
             {"id": uid}, "23514", "ck_users_status")


def test_preferences_defaults_and_uniqueness(conn):
    uid = add_user(conn)
    sql = "INSERT INTO public.user_preferences (id,user_id) VALUES (:id,:uid)"
    conn.execute(text(sql), {"id": uuid4(), "uid": uid})
    row = conn.execute(text(
        "SELECT timezone,locale,reduced_motion,audio_enabled "
        "FROM public.user_preferences WHERE user_id=:uid"
    ), {"uid": uid}).one()
    assert tuple(row) == ("UTC", "en", True, False)
    rejected(conn, sql, {"id": uuid4(), "uid": uid}, "23505")


def test_preferences_foreign_key(conn):
    rejected(conn, "INSERT INTO public.user_preferences (id,user_id) VALUES (:id,:uid)",
             {"id": uuid4(), "uid": uuid4()}, "23503")


def test_session_expiry(conn):
    uid = add_user(conn)
    rejected(conn, "INSERT INTO public.sessions (id,user_id,token_hash,expires_at,idle_expires_at) "
             "VALUES (:id,:uid,:hash,now()+interval '1 hour',now()+interval '2 hours')",
             {"id": uuid4(), "uid": uid, "hash": uuid4().hex * 2},
             "23514", "ck_sessions_expiry")


@pytest.mark.parametrize("purpose,expiry,expected", [
    ("invalid", "now()+interval '1 hour'", "ck_identity_tokens_purpose"),
    ("verify_email", "now()-interval '1 hour'", "ck_identity_tokens_expiry"),
])
def test_identity_token_constraints(conn, purpose, expiry, expected):
    uid = add_user(conn)
    rejected(conn, "INSERT INTO public.identity_tokens (id,user_id,token_hash,purpose,expires_at) "
             f"VALUES (:id,:uid,:hash,:purpose,{expiry})",
             {"id": uuid4(), "uid": uid, "hash": uuid4().hex * 2, "purpose": purpose},
             "23514", expected)


def test_valid_session_and_token(conn):
    uid = add_user(conn)
    sid, tid = uuid4(), uuid4()
    conn.execute(text(
        "INSERT INTO public.sessions (id,user_id,token_hash,expires_at,idle_expires_at) "
        "VALUES (:id,:uid,:hash,now()+interval '2 hours',now()+interval '1 hour')"
    ), {"id": sid, "uid": uid, "hash": uuid4().hex * 2})
    conn.execute(text(
        "INSERT INTO public.identity_tokens (id,user_id,token_hash,purpose,expires_at) "
        "VALUES (:id,:uid,:hash,'verify_email',now()+interval '1 hour')"
    ), {"id": tid, "uid": uid, "hash": uuid4().hex * 2})
    assert conn.execute(text("SELECT user_id FROM public.sessions WHERE id=:id"),
                        {"id": sid}).scalar_one() == uid
    assert conn.execute(text("SELECT user_id FROM public.identity_tokens WHERE id=:id"),
                        {"id": tid}).scalar_one() == uid
