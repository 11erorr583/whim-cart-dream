"""Encrypted logical backups and quarantined recovery for the identity schema."""
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
from contextlib import contextmanager
from pathlib import Path
from uuid import UUID

from dbops import access
from dbops.access import private_file, require, safe_output, session

TABLES = {"users", "user_preferences", "sessions", "identity_tokens", "alembic_version"}
MAX_BYTES = 64 * 1024 * 1024
GRANTS = Path(__file__).resolve().parents[1] / "sql" / "grant_runtime.sql"


def verify_schema(conn):
    tables = conn.execute("SELECT tablename FROM pg_tables WHERE schemaname='public'").fetchall()
    require({name for name, in tables} == TABLES and
            conn.execute("SELECT version_num FROM public.alembic_version").fetchall()
            == [("0001_identity",)], "unsupported schema, review recovery policy")


def child_env():
    return {k: os.environ[k] for k in ("PATH", "SystemRoot", "WINDIR", "TEMP", "TMP", "TMPDIR")
            if k in os.environ}


@contextmanager
def pg_env(db):
    opts = access.options(db)
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "pgpass"
        fields = (db.host, str(db.port), db.database, db.username, db.password)
        line = ":".join(x.replace("\\", "\\\\").replace(":", "\\:") for x in fields)
        with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w",
                       encoding="utf-8", newline="\n") as out:
            out.write(line + "\n")
        env = child_env()
        env.update({"PG" + key.upper(): str(v) for key, v in opts.items() if key != "dbname"})
        env.update(PGDATABASE=db.database, PGPASSFILE=str(path))
        yield env


def executable(name):
    binary = shutil.which(name)
    require(binary, "missing required program " + name)
    return binary


def backup(db, output, recipient):
    safe_output(output)
    require(not output.exists() and output.name.endswith(".dump.age"), "choose a new .dump.age file")
    require(re.fullmatch(r"age1[a-z0-9]{58}", recipient), "expected one public age recipient")
    with session(db) as conn:
        require(db.username == "whim_backup" and db.database == "whim_production",
                "backup requires the dedicated reader")
        verify_schema(conn)
        require(not conn.execute("""
            SELECT has_schema_privilege('public','CREATE') OR EXISTS (
              SELECT FROM pg_class WHERE relnamespace='public'::regnamespace AND relkind='r' AND
              has_table_privilege(oid,
                'INSERT, UPDATE, DELETE, TRUNCATE, TRIGGER, REFERENCES'))
        """).fetchone()[0], "backup account has write privileges")
    dump = [executable("pg_dump"), "--no-password", "--format=custom", "--schema=public",
            "--no-privileges", "--no-owner", "--lock-wait-timeout=10s",
            "--exclude-table-data=public.sessions", "--exclude-table-data=public.identity_tokens"]
    encrypt = [executable("age"), "-r", recipient]
    # Stream directly into encryption. Link only after both commands succeed.
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp, pg_env(db) as env:
        temp = Path(tmp) / "encrypted"
        with temp.open("xb") as out, subprocess.Popen(
                dump, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL) as process:
            try:
                result = subprocess.run(encrypt, env=child_env(), stdin=process.stdout,
                                        stdout=out, stderr=subprocess.DEVNULL, timeout=180)
                process.stdout.close()
                require(process.wait(timeout=15) == 0 and result.returncode == 0,
                        "backup or encryption failed")
                out.flush()
                os.fsync(out.fileno())
            finally:
                if process.poll() is None:
                    process.kill()
        require(0 < temp.stat().st_size <= MAX_BYTES, "archive exceeds drill capacity")
        temp.chmod(0o600)
        digest = hashlib.sha256(temp.read_bytes()).hexdigest()
        os.link(temp, output)
    return digest


def deletion_ids(path):
    private_file(path)
    data = json.loads(path.read_text(encoding="utf-8"))
    require(isinstance(data, dict) and data.get("complete") is True and
            data.get("source") == "whim_production" and isinstance(data.get("deleted"), list),
            "complete independent deletion journal required")
    return [UUID(x) for x in data["deleted"]]


def recover(db, archive, digest, identity, journal):
    require(db.username == "whim_migrator" and re.fullmatch(access.RECOVERY, db.database),
            "restore requires a separate recovery database")
    private_file(identity)
    removed = deletion_ids(journal)
    with archive.open("rb") as source:
        encrypted = source.read(MAX_BYTES + 1)
    require(0 < len(encrypted) <= MAX_BYTES and hashlib.sha256(encrypted).hexdigest() == digest,
            "backup does not match trusted digest")
    result = subprocess.run([executable("age"), "-d", "-i", str(identity)], input=encrypted,
                            env=child_env(), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                            timeout=120)
    require(result.returncode == 0 and result.stdout.startswith(b"PGDMP"),
            "archive authentication failed")
    with session(db) as conn:
        allowed = conn.execute("""
            SELECT pg_try_advisory_xact_lock(810034, 1)
            AND NOT has_database_privilege('whim_runtime', current_database(), 'CONNECT')
            AND NOT EXISTS (SELECT FROM pg_stat_activity WHERE datname=current_database()
                            AND pid<>pg_backend_pid())
            AND NOT EXISTS (SELECT FROM pg_class WHERE relnamespace='public'::regnamespace)
        """).fetchone()[0]
        require(allowed, "target must be empty, isolated and closed to runtime")
        command = [executable("pg_restore"), "--no-password", "--no-owner", "--no-privileges",
                   "--single-transaction", "--exit-on-error", "--schema=public", "-d", db.database]
        with pg_env(db) as env:
            load = subprocess.run(command, env=env, input=result.stdout, timeout=180,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        require(load.returncode == 0, "restore failed, keep target isolated")
        verify_schema(conn)
        conn.execute("DELETE FROM public.users WHERE id = ANY(%s::uuid[])", (removed,))
        conn.execute("DELETE FROM public.sessions")
        conn.execute("DELETE FROM public.identity_tokens")
        require(not conn.execute("SELECT EXISTS (SELECT FROM public.users WHERE id = ANY(%s::uuid[]))",
                                 (removed,)).fetchone()[0], "deletion replay failed")
        # Reuse only the repository's grant statements, never its psql database switch.
        for line in GRANTS.read_text(encoding="utf-8").splitlines():
            if line.startswith(("GRANT ", "REVOKE ")):
                conn.execute(line)
        check = conn.execute("""
            SELECT has_table_privilege('whim_runtime','public.users','SELECT')
            AND NOT has_column_privilege('whim_runtime','public.users','role','UPDATE')
            AND NOT has_table_privilege('whim_runtime','public.alembic_version','SELECT')
            AND NOT has_database_privilege('whim_runtime',current_database(),'CONNECT')
        """)
        require(check.fetchone()[0], "restored privilege check failed")
    return "restored in quarantine, deletion journal applied, sessions and tokens cleared"
