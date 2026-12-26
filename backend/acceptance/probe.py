"""One isolated role and scenario per interpreter. Called only by run_tls."""
import sys

import psycopg
from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from fastapi.testclient import TestClient
from sqlalchemy import Engine, event
from sqlalchemy.exc import OperationalError

from app import database
from app.main import app

FAILURES = {
    "wrong-ca": "certificate verify failed",
    "wrong-host": "does not match host name",
    "client-rejects-plain": "server does not support ssl",
}


class CheckFailed(Exception):
    """Only constant test descriptions are safe to print."""


def check(condition, reason):
    if not condition:
        raise CheckFailed(reason)


def plaintext_control(settings, marker, reject):
    # This independent control deliberately bypasses the application TLS policy.
    # The only destination is the temporary loopback fixture.
    try:
        with psycopg.connect(hostaddr="127.0.0.1", host=settings.host, port=settings.port,
                             user=settings.username, password=settings.password,
                             dbname=settings.database, sslmode="disable",
                             gssencmode="disable", connect_timeout=5) as conn:
            check(not reject, "server accepted an unencrypted connection")
            row = conn.execute(
                "SELECT current_setting('cluster_name'), current_user, ssl "
                "FROM pg_stat_ssl WHERE pid=pg_backend_pid()").fetchone()
            check(row == (marker, settings.username, False), "plaintext control mismatch")
    except psycopg.OperationalError as exc:
        detail = str(exc).lower()
        check(reject and "pg_hba.conf rejects connection" in detail
              and "no encryption" in detail, "unexpected plaintext control failure")
    return "hostnossl reject confirmed" if reject else "ssl=false control confirmed"


def verify(prefix, case, marker):
    settings = database.load_database_config(prefix)
    if case == "server-rejects-plain":
        return plaintext_control(settings, marker, reject=True)
    expected = FAILURES.get(case)
    check(expected or case == "valid", "unknown case")
    evidence = []
    if case == "client-rejects-plain":
        evidence.append(plaintext_control(settings, marker, reject=False))

    @event.listens_for(Engine, "do_connect")
    def connect(dialect, record, args, params):
        # Pin only the socket address. Preserve the real engine's host, port,
        # credentials and TLS options. No DNS, hosts-file edit or PG* overrides.
        check(not args and params.get("host") == settings.host
              and str(params.get("port")) == str(settings.port)
              and params.get("user") == settings.username
              and params.get("dbname") == settings.database
              and params.get("sslrootcert") == settings.sslrootcert
              and params.get("sslmode") == "verify-full"
              and params.get("gssencmode") == "disable", "unexpected engine options")
        params["hostaddr"] = "127.0.0.1"
        try:
            conn = dialect.connect(*args, **params)
        except psycopg.OperationalError as exc:
            check(expected and expected in str(exc).lower(), "unexpected connection error")
            evidence.append(expected)
            raise
        try:
            check(not expected, "unsafe connection succeeded")
            row = conn.execute(
                "SELECT current_setting('cluster_name'), current_user, current_database(), "
                "ssl, version, cipher FROM pg_stat_ssl WHERE pid=pg_backend_pid()").fetchone()
            check(row and row[:4] == (marker, settings.username, settings.database, True)
                  and row[4] in ("TLSv1.2", "TLSv1.3") and row[5], "session TLS proof failed")
            evidence.append(f"ssl=true {row[4]} {row[5]}")
            conn.rollback()
            return conn
        except BaseException:
            conn.close()
            raise

    if prefix == "APP_DB":
        with TestClient(app) as client:
            response = client.get("/api/v1/ready")
            check(response.status_code == (503 if expected else 200)
                  and response.json() == {"status": "unavailable" if expected else "ready"},
                  "unexpected readiness response")
        database.get_engine().dispose()
        action = f"ready HTTP {response.status_code}"
    else:
        config = Config("alembic.ini")
        try:
            command.upgrade(config, "head")
        except OperationalError:
            check(expected, "migration failed unexpectedly")
            action = "Alembic blocked"
        else:
            check(not expected, "migration unexpectedly succeeded")
            engine = database.get_migration_engine()
            with engine.connect() as conn:
                current = MigrationContext.configure(conn).get_current_revision()
                check(current and current == ScriptDirectory.from_config(config).get_current_head(),
                      "migration did not reach head")
            engine.dispose()
            action = f"Alembic head {current}"
    if expected:
        check(expected in evidence, "missing specific TLS rejection")
    else:
        check(evidence, "missing encrypted session")
    return " | ".join([action, *dict.fromkeys(evidence)])


if __name__ == "__main__":
    try:
        print("OK", verify(*sys.argv[1:]))
    except CheckFailed as error:
        print("FAIL", error)
        sys.exit(1)
    except Exception as error:
        # Only report controlled test labels. No exception text from libraries.
        print("FAIL", type(error).__name__)
        sys.exit(1)
