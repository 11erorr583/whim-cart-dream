"""Run from backend with python -m acceptance.run_tls. No external targets."""
import os
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

import psycopg
from psycopg import sql

BACKEND = Path(__file__).resolve().parents[1]
HOST = "postgres.whim.invalid"
DB = "whim_production"
ROLES = {"MIGRATION_DB": "whim_migrator", "APP_DB": "whim_runtime"}


class FixtureError(Exception):
    """A controlled diagnostic containing no credentials."""


def clean_environment(root):
    keep = ("PATH", "SystemRoot", "WINDIR", "COMSPEC", "PATHEXT", "SystemDrive")
    env = {k: os.environ[k] for k in keep if k in os.environ}
    env.update(HOME=str(root), APPDATA=str(root), USERPROFILE=str(root),
               TEMP=str(root), TMP=str(root), TMPDIR=str(root), LC_ALL="C",
               PYTHONNOUSERSITE="1", PYTHONDONTWRITEBYTECODE="1",
               OPENSSL_CONF=str(root / "openssl.cnf"))
    return env


def tool(root, *args):
    # Never echo raw tool output, connection strings or the environment.
    binary = shutil.which(args[0])
    if not binary:
        raise FixtureError(f"Missing {args[0]} on PATH")
    result = subprocess.run([binary, *args[1:]], cwd=root, env=clean_environment(root),
                            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, timeout=60)
    if result.returncode:
        raise FixtureError(f"{args[0]} {args[1]} failed (exit {result.returncode})")
    return result.stdout.decode("utf-8", errors="replace").strip()


def certificates(root):
    (root / "openssl.cnf").write_text(
        "[req]\ndistinguished_name=dn\n[dn]\n"
        "[ca_ext]\nbasicConstraints=critical,CA:TRUE\n"
        "keyUsage=critical,keyCertSign,cRLSign\nsubjectKeyIdentifier=hash\n"
        "[server_ext]\nbasicConstraints=critical,CA:FALSE\n"
        "keyUsage=critical,digitalSignature,keyEncipherment\n"
        f"extendedKeyUsage=serverAuth\nsubjectAltName=DNS:{HOST}\n", encoding="ascii")
    for ca in ("trusted", "unrelated"):
        tool(root, "openssl", "req", "-new", "-x509", "-newkey", "rsa:2048",
             "-noenc", "-sha256", "-days", "2", "-subj", f"/CN=Whim-{ca}",
             "-extensions", "ca_ext", "-keyout", f"{ca}.key", "-out", f"{ca}.crt")
    tool(root, "openssl", "req", "-new", "-newkey", "rsa:2048", "-noenc",
         "-subj", f"/CN={HOST}", "-keyout", "server.key", "-out", "server.csr")
    tool(root, "openssl", "x509", "-req", "-in", "server.csr", "-CA", "trusted.crt",
         "-CAkey", "trusted.key", "-CAcreateserial", "-days", "2", "-sha256",
         "-extfile", "openssl.cnf", "-extensions", "server_ext", "-out", "server.crt")
    for key in root.glob("*.key"):
        if key.name == "server.key":
            key.chmod(0o600)
        else:
            key.unlink()


@contextmanager
def server(root, port, marker, *, tls):
    data = root / "data"
    if tls:
        rules = ("hostnossl all all 127.0.0.1/32 reject\n"
                 "hostssl all all 127.0.0.1/32 scram-sha-256\n")
    else:
        rules = (f"hostnossl {DB} whim_runtime,whim_migrator 127.0.0.1/32 scram-sha-256\n")
    (data / "pg_hba.conf").write_text(rules, encoding="ascii")
    (data / "postgresql.auto.conf").write_text(
        f"cluster_name='{marker}'\nlisten_addresses='127.0.0.1'\nport={port}\n"
        "unix_socket_directories=''\nlog_statement='none'\nlog_min_error_statement=panic\n"
        "ssl_min_protocol_version='TLSv1.2'\nssl_cert_file='../server.crt'\n"
        f"ssl_key_file='../server.key'\nssl={'on' if tls else 'off'}\n", encoding="ascii")
    try:
        tool(root, "pg_ctl", "start", "-D", "data", "-l", "server.log", "-w", "-t", "30")
        yield
    finally:
        if (data / "postmaster.pid").exists():
            tool(root, "pg_ctl", "stop", "-D", "data", "-m", "fast", "-w", "-t", "30")


def bootstrap(root, port, marker, admin, passwords):
    options = dict(host=HOST, hostaddr="127.0.0.1", port=port, user="fixture_admin",
                   password=admin, sslmode="verify-full", gssencmode="disable",
                   sslrootcert=str(root / "trusted.crt"), connect_timeout=5, autocommit=True)
    with psycopg.connect(dbname="postgres", **options) as conn:
        if conn.execute("SHOW cluster_name").fetchone() != (marker,):
            raise FixtureError("Unexpected cluster")
        print("Server", conn.execute("SHOW server_version").fetchone()[0], flush=True)
        for role, password in passwords.items():
            verifier = conn.pgconn.encrypt_password(password.encode(), role.encode(),
                                                    b"scram-sha-256").decode()
            conn.execute(sql.SQL("CREATE ROLE {} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE "
                                 "NOINHERIT NOREPLICATION NOBYPASSRLS PASSWORD {}")
                         .format(sql.Identifier(role), sql.Literal(verifier)))
        conn.execute("CREATE DATABASE whim_production")
        conn.execute("REVOKE ALL ON DATABASE whim_production FROM PUBLIC")
        conn.execute("GRANT CONNECT ON DATABASE whim_production TO whim_runtime, whim_migrator")
    with psycopg.connect(dbname=DB, **options) as conn:
        conn.execute("REVOKE ALL ON SCHEMA public FROM PUBLIC")
        conn.execute("GRANT USAGE, CREATE ON SCHEMA public TO whim_migrator")
        conn.execute("GRANT USAGE ON SCHEMA public TO whim_runtime")


def probe(root, port, marker, prefix, password, case):
    role = ROLES[prefix]
    env = clean_environment(root)
    env["WHIM_ENV"] = "production"
    fields = dict(NAME=DB, USER=role, PASSWORD=password, PORT=str(port),
                  HOST="wrong.whim.invalid" if case == "wrong-host" else HOST,
                  SSLMODE="verify-full",
                  SSLROOTCERT=str(root / ("unrelated.crt" if case == "wrong-ca" else "trusted.crt")))
    env.update({f"{prefix}_{key}": value for key, value in fields.items()})
    result = subprocess.run([sys.executable, "-m", "acceptance.probe", prefix, case, marker],
                            cwd=BACKEND, env=env, capture_output=True, timeout=40)
    message = result.stdout.decode("ascii", errors="replace").strip()
    if password.encode() in result.stdout + result.stderr:
        raise FixtureError("Credential in suppressed probe output")
    if result.returncode or not message.startswith("OK "):
        reason = message if message.startswith("FAIL ") else "probe did not complete"
        raise FixtureError(f"{role} {case} {reason}")
    print(f"PASS {role} {case} {message[3:]}", flush=True)


def run(root):
    # No existing DB, .env, external name resolution or user-supplied port.
    marker = "whim_tls_" + secrets.token_hex(12)
    admin = secrets.token_urlsafe(36)
    passwords = {role: "9-" + secrets.token_urlsafe(36) for role in ROLES.values()}
    certificates(root)
    pwfile = root / "init.pw"
    pwfile.write_text(admin + "\n", encoding="ascii")
    pwfile.chmod(0o600)
    tool(root, "initdb", "-D", "data", "-U", "fixture_admin", "--pwfile=init.pw",
         "--auth=scram-sha-256", "--no-locale", "--encoding=UTF8")
    pwfile.unlink()
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    with server(root, port, marker, tls=True):
        bootstrap(root, port, marker, admin, passwords)
        for case in ("valid", "wrong-ca", "wrong-host", "server-rejects-plain"):
            for prefix, role in ROLES.items():
                probe(root, port, marker, prefix, passwords[role], case)
    with server(root, port, marker, tls=False):
        for prefix, role in ROLES.items():
            probe(root, port, marker, prefix, passwords[role], "client-rejects-plain")


def main():
    if len(sys.argv) != 1:
        raise SystemExit("This suite accepts no arguments or database targets.")
    root = Path(tempfile.mkdtemp(prefix="whim-tls-")).resolve()
    try:
        # Isolate the setup client's libpq defaults, too. This is a dedicated process.
        env = clean_environment(root)
        os.environ.clear()
        os.environ.update(env)
        run(root)
    except subprocess.TimeoutExpired:
        raise SystemExit("FAIL fixture or probe timeout") from None
    except FixtureError as error:
        raise SystemExit(f"FAIL {error}") from None
    except Exception as error:
        raise SystemExit(f"FAIL setup or execution ({type(error).__name__})") from None
    finally:
        if (root / "data/postmaster.pid").exists():
            raise SystemExit(f"Stop the fixture before deleting its private directory: {root}")
        shutil.rmtree(root)
        print("Cleanup complete. Temporary cluster and key material removed.")
    print("10/10 PostgreSQL TLS acceptance checks passed.")


if __name__ == "__main__":
    main()
