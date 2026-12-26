"""Disposable real-server drills. No caller-selected database, key or credential."""
import hashlib
import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
from pathlib import Path
from uuid import uuid4

import psycopg
from psycopg import sql

from acceptance import run_tls as tls
from dbops import access

# The CLI itself has no loopback bypass. Pin transport only in the test process.
WORKER = """
from dbops import access
from dbops.__main__ import main
original = access.options
access.options = lambda db: dict(original(db), hostaddr='127.0.0.1')
raise SystemExit(main())
"""


def check(ok, label):
    if not ok:
        raise tls.FixtureError(label)
    print("PASS", label, flush=True)


def run(root):
    tls.certificates(root)
    marker = "whim_dr_" + secrets.token_hex(8)
    admin = secrets.token_urlsafe(40)
    passwords = {r: "9-" + secrets.token_urlsafe(40) for r in tls.ROLES.values()}
    all_secrets = [admin, *passwords.values()]
    target = "whim_recovery_" + secrets.token_hex(8)
    (root / "init.pw").write_text(admin + "\n", encoding="ascii")
    tls.tool(root, "initdb", "-D", "data", "-U", "fixture_admin", "--pwfile=init.pw",
             "--auth=scram-sha-256", "--no-locale", "--encoding=UTF8")
    (root / "init.pw").unlink()
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]

    def connect(database=tls.DB, user="fixture_admin"):
        return psycopg.connect(host=tls.HOST, hostaddr="127.0.0.1", port=port, user=user,
                               password=admin if user == "fixture_admin" else passwords[user],
                               sslmode="verify-full", sslrootcert=str(root / "trusted.crt"),
                               gssencmode="disable", dbname=database, autocommit=True,
                               connect_timeout=5)

    def job(kind, *args, refusal=None, name=None):
        env = tls.clean_environment(root)
        if kind != "prepare":
            prefix, role = access.ROLES[kind]
            env["WHIM_ENV"] = "production"
            fields = dict(USER=role, NAME=name or (target if kind == "restore" else tls.DB),
                          HOST=tls.HOST, PORT=str(port), PASSWORD=passwords[role],
                          SSLMODE="verify-full", SSLROOTCERT=str(root / "trusted.crt"))
            env.update({f"{prefix}_{k}": v for k, v in fields.items()})
        result = subprocess.run([sys.executable, "-c", WORKER, *args], cwd=tls.BACKEND,
                                env=env, capture_output=True, timeout=75)
        out = (result.stdout + result.stderr).decode("utf-8", errors="replace")
        if any(value in out for value in all_secrets):
            raise tls.FixtureError("secret in suppressed child output")
        if refusal:
            check(result.returncode == 1 and refusal in out, "safety check: " + refusal)
        elif result.returncode:
            raise tls.FixtureError("unexpected " + kind + " failure")
        return out.strip()

    with tls.server(root, port, marker, tls=True):
        tls.bootstrap(root, port, marker, admin, passwords)
        tls.probe(root, port, marker, "MIGRATION_DB", passwords["whim_migrator"], "valid")
        backup_secret = "9-" + secrets.token_urlsafe(40)
        passwords["whim_backup"] = backup_secret
        all_secrets.append(backup_secret)
        kept, deleted, later = uuid4(), uuid4(), uuid4()
        with connect() as conn:
            verifier = conn.pgconn.encrypt_password(backup_secret.encode(), b"whim_backup",
                                                    b"scram-sha-256").decode()
            conn.execute(sql.SQL("CREATE ROLE whim_backup LOGIN NOINHERIT PASSWORD {}")
                         .format(sql.Literal(verifier)))
            conn.execute("GRANT CONNECT ON DATABASE whim_production TO whim_backup")
            conn.execute("GRANT USAGE ON SCHEMA public TO whim_backup")
            conn.execute("GRANT SELECT ON ALL TABLES IN SCHEMA public TO whim_backup")
            conn.execute(sql.SQL("CREATE DATABASE {} TEMPLATE template0").format(sql.Identifier(target)))
            for uid in (kept, deleted):
                conn.execute("INSERT INTO users(id,email,password_hash,display_name) "
                             "VALUES(%s,%s,'synthetic','fixture-only')", (uid, f"{uid}@example.invalid"))
                conn.execute("INSERT INTO user_preferences(id,user_id,locale) VALUES(%s,%s,'ur-PK')",
                             (uuid4(), uid))
            conn.execute("INSERT INTO sessions(id,user_id,token_hash,expires_at,idle_expires_at) "
                         "VALUES(%s,%s,%s,now()+interval '2 days',now()+interval '1 day')",
                         (uuid4(), kept, secrets.token_hex(32)))
            conn.execute("INSERT INTO identity_tokens(id,user_id,token_hash,purpose,expires_at) "
                         "VALUES(%s,%s,%s,'reset_password',now()+interval '1 day')",
                         (uuid4(), kept, secrets.token_hex(32)))

        for kind in ("runtime", "migration", "backup"):
            prefix, role = access.ROLES[kind]
            pending = root / (kind + ".pending")
            job("prepare", "prepare", pending)
            new = pending.read_text(encoding="ascii")
            all_secrets.append(new)
            if kind == "runtime":
                with connect(user=role):
                    job(kind, "rotate", kind, pending, refusal="drain all sessions")
            answer = job(kind, "rotate", kind, pending)
            check("retired password rejected" in answer, role + " changed, new login OK, old denied")
            passwords[role] = new
            job(kind, "rotate", kind, pending, refusal="invalid or unchanged candidate")
            pending.unlink()
            if kind != "backup":
                tls.probe(root, port, marker, prefix, new, "valid")

        key, wrong = root / "recovery.key", root / "wrong.key"
        for path in (key, wrong):
            tls.tool(root, "age-keygen", "-o", str(path))
        recipient = tls.tool(root, "age-keygen", "-y", str(key))
        output = root / "snapshot.dump.age"
        with connect() as conn:
            conn.execute("GRANT UPDATE ON users TO whim_backup")
        job("backup", "backup", output, "--recipient", recipient, refusal="write privileges")
        with connect() as conn:
            conn.execute("REVOKE UPDATE ON users FROM whim_backup")
            conn.execute("REVOKE SELECT ON user_preferences FROM whim_backup")
        job("backup", "backup", output, "--recipient", recipient, refusal="backup or encryption failed")
        check(not output.exists(), "failed dump never published")
        with connect() as conn:
            conn.execute("GRANT SELECT ON user_preferences TO whim_backup")
        digest = job("backup", "backup", output, "--recipient", recipient).split()[-1]
        data = output.read_bytes()
        check(hashlib.sha256(data).hexdigest() == digest and data.startswith(b"age-encryption.org/")
              and b"fixture-only" not in data, "encrypted pg_dump and independent digest")
        job("backup", "backup", output, "--recipient", recipient, refusal="choose a new .dump.age file")
        with connect() as conn:
            conn.execute("DELETE FROM users WHERE id=%s", (deleted,))
            conn.execute("INSERT INTO users(id,email,password_hash,display_name) "
                         "VALUES(%s,%s,'synthetic','later')", (later, f"{later}@example.invalid"))
        journal = root / "deletions.json"
        journal.write_text('{"complete":false}', encoding="utf-8")
        journal.chmod(0o600)

        def restore(file=output, identity=key, refusal=None, name=None, sha=digest):
            return job("restore", "restore", file, "--identity", identity, "--sha256", sha,
                       "--journal", journal, refusal=refusal, name=name)

        restore(name=tls.DB, refusal="unexpected database name")
        restore(refusal="complete independent deletion journal required")
        journal.write_text(json.dumps(dict(complete=True, source=tls.DB, deleted=[str(deleted)])),
                           encoding="utf-8")
        restore(identity=wrong, refusal="archive authentication failed")
        bad = root / "corrupted.dump.age"
        bad.write_bytes(data[:-1] + bytes([data[-1] ^ 1]))
        restore(file=bad, refusal="does not match trusted digest")
        restore(file=bad, sha=hashlib.sha256(bad.read_bytes()).hexdigest(),
                refusal="archive authentication failed")
        restore(refusal="target must be empty")
        with connect(target) as conn:
            for statement in ("REVOKE ALL ON DATABASE {} FROM PUBLIC",
                              "GRANT CONNECT ON DATABASE {} TO whim_migrator"):
                conn.execute(sql.SQL(statement).format(sql.Identifier(target)))
            conn.execute("REVOKE ALL ON SCHEMA public FROM PUBLIC")
            conn.execute("GRANT USAGE, CREATE ON SCHEMA public TO whim_migrator")
            conn.execute("GRANT USAGE ON SCHEMA public TO whim_runtime")
        check("restored in quarantine" in restore(), "restore succeeded in quarantine")
        restore(refusal="target must be empty")
        with connect(target) as conn:
            check(conn.execute("SELECT id FROM users").fetchall() == [(kept,)]
                  and conn.execute("SELECT user_id,locale FROM user_preferences").fetchall()
                  == [(kept, "ur-PK")], "snapshot data recovered and deletion cascaded")
            check(conn.execute("SELECT (SELECT count(*) FROM sessions), "
                               "(SELECT count(*) FROM identity_tokens)").fetchone() == (0, 0),
                  "no sessions or recovery tokens revived")
            check(conn.execute("SELECT NOT has_database_privilege('whim_runtime',current_database(),"
                               "'CONNECT') AND NOT has_schema_privilege('whim_runtime','public','CREATE') "
                               "AND has_column_privilege('whim_runtime','users','display_name','UPDATE') "
                               "AND NOT has_column_privilege('whim_runtime','users','role','UPDATE')")
                  .fetchone()[0], "restricted grants and runtime quarantine")
        with connect() as conn:
            check({u for u, in conn.execute("SELECT id FROM users")} == {kept, later},
                  "source unchanged by recovery")
    logs = (root / "server.log").read_text(errors="replace")
    check(not any(secret in logs for secret in all_secrets), "no generated passwords in server log")


if __name__ == "__main__":
    root = Path(tempfile.mkdtemp(prefix="whim-dr-")).resolve()
    try:
        if len(sys.argv) != 1:
            raise tls.FixtureError("no external targets accepted")
        env = tls.clean_environment(root)
        os.environ.clear()
        os.environ.update(env)
        run(root)
    except tls.FixtureError as error:
        raise SystemExit(f"FAIL {error}") from None
    except Exception as error:
        raise SystemExit(f"FAIL {type(error).__name__}") from None
    finally:
        if (root / "data/postmaster.pid").exists():
            raise SystemExit(f"Stop this fixture before removing its directory: {root}")
        shutil.rmtree(root)
        print("Disposable cluster, keys and archives removed.")
    print("Recovery drill passed.")
