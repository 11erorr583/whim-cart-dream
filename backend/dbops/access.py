"""Role-scoped operations. No administrator, dotenv or connection URL."""
import os
import re
import secrets
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path

import psycopg
from psycopg import sql

from app import config

ROLES = {"runtime": ("APP_DB", "whim_runtime"), "migration": ("MIGRATION_DB", "whim_migrator"),
         "backup": ("BACKUP_DB", "whim_backup"), "restore": ("RECOVERY_DB", "whim_migrator")}
RECOVERY = r"whim_recovery_[a-f0-9]{16}"


class Refused(Exception):
    """Only fixed messages intended for operators."""


def require(ok, message):
    if not ok:
        raise Refused(message)


def settings(job):
    prefix, role = ROLES[job]
    require(config.deployment_environment() == "production", "production policy required")
    for key, value in os.environ.items():
        name = key.upper()
        if not value:
            continue
        foreign = any(name.startswith(p + "_") for p, _ in ROLES.values() if p != prefix)
        require(not foreign and not name.startswith(("PG", "POSTGRES_"))
                and name not in ("DATABASE_URL", prefix + "_PASSWORD_FILE"),
                "unexpected credentials or overrides")
    if job in ("runtime", "migration"):
        return config.load_database_config(prefix)
    name = config._required(prefix + "_NAME")
    require(config._required(prefix + "_USER") == role, "wrong maintenance role")
    require(re.fullmatch(RECOVERY, name) if job == "restore" else name == "whim_production",
            "unexpected database name")
    return config.DatabaseConfig(
        role, config._production_password(prefix + "_PASSWORD"),
        config._production_host(prefix + "_HOST"), config._port(prefix + "_PORT", production=True),
        name, config._production_ca(prefix))


def options(db):
    return dict(host=db.host, port=db.port, user=db.username, dbname=db.database,
                sslmode="verify-full", sslrootcert=db.sslrootcert, gssencmode="disable",
                connect_timeout=5)


@contextmanager
def session(db):
    with psycopg.connect(**options(db), password=db.password) as conn:
        row = conn.execute("""
            SELECT current_user, current_database(), ssl, version,
                   rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls
            FROM pg_stat_ssl CROSS JOIN pg_roles
            WHERE pid=pg_backend_pid() AND rolname=current_user
        """).fetchone()
        require(row and row[:3] == (db.username, db.database, True)
                and row[3] in ("TLSv1.2", "TLSv1.3") and not row[4], "session policy failed")
        yield conn


def safe_output(path):
    # Source checkouts have a backend directory under the repository; the
    # maintenance image copies only backend contents into /app. In the
    # latter case parents[2] is /, which would incorrectly ban every mount.
    backend = Path(__file__).resolve().parents[1]
    checkout = backend.parent if backend.name == "backend" else backend
    require(path.is_absolute() and not path.resolve().is_relative_to(checkout),
            "use an absolute output path outside the checkout")
    require(os.name == "nt" or not path.parent.stat().st_mode & 0o077,
            "output needs a private directory")


def prepare(path):
    safe_output(path)
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as out:
        out.write(("9-" + secrets.token_urlsafe(48)).encode("ascii"))
        out.flush()
        os.fsync(out.fileno())


def private_file(path):
    require(path.is_absolute() and not path.is_symlink() and path.is_file()
            and (os.name == "nt" or not path.stat().st_mode & 0o077), "use a private file")


def rotate(db, path):
    private_file(path)
    pending = path.read_text(encoding="ascii").rstrip("\r\n")
    require(re.fullmatch(r"9-[a-zA-Z0-9_-]{64}", pending) and len(set(pending)) >= 12
            and pending != db.password, "invalid or unchanged candidate")
    # Each account changes only its own password. Drain pools before this step.
    with session(db) as conn:
        locked = conn.execute("SELECT pg_try_advisory_xact_lock(810033, hashtext(current_user))")
        require(locked.fetchone()[0], "another rotation is running")
        busy = conn.execute("SELECT EXISTS (SELECT FROM pg_stat_activity "
                            "WHERE usename=current_user AND pid<>pg_backend_pid())")
        require(not busy.fetchone()[0], "drain all sessions for this role first")
        verifier = conn.pgconn.encrypt_password(
            pending.encode(), db.username.encode(), b"scram-sha-256").decode()
        conn.execute(sql.SQL("ALTER ROLE {} PASSWORD {}").format(
            sql.Identifier(db.username), sql.Literal(verifier)))
    # Commit has happened. Never revert to a potentially exposed value.
    with session(replace(db, password=pending)):
        pass
    try:
        with session(db):
            raise Refused("retired password still accepted")
    except psycopg.OperationalError as error:
        require("password authentication failed" in str(error).lower(),
                "retired credential rejection inconclusive")
    return "fresh login verified and retired password rejected"
