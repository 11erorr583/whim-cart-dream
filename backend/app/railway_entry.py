"""Private cloud staging startup with one scoped identity per service."""
import base64
import ipaddress
import socket
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.config import load_database_config
from app.database import get_engine, get_migration_engine


def provision_ca(prefix: str) -> None:
    """Materialize the public CA under the ephemeral process directory."""
    value = base64.b64decode(os.environ.pop("WHIM_CA_B64"), validate=True)
    if not value.startswith(b"-----BEGIN CERTIFICATE-----") or len(value) > 16384:
        raise ValueError("Invalid staging CA")
    with tempfile.NamedTemporaryFile(prefix="whim-ca-", suffix=".crt", delete=False) as file:
        file.write(value)
        os.environ[prefix + "_SSLROOTCERT"] = file.name
    load_database_config(prefix)


def wait_for_database(engine) -> None:
    for _ in range(50):
        try:
            with engine.connect() as connection:
                if connection.execute(text(
                    "SELECT ssl FROM pg_stat_ssl WHERE pid=pg_backend_pid()"
                )).scalar_one() is True:
                    return
        except SQLAlchemyError:
            time.sleep(2)
            continue
        time.sleep(2)
    raise RuntimeError("Private verified TLS database unavailable")


def grant_roles() -> None:
    # Run only as the migration/table-owner role, never as admin.
    engine = get_migration_engine()
    with engine.begin() as conn:
        for line in (Path(__file__).resolve().parents[1] / "sql/grant_runtime.sql").read_text().splitlines():
            if line.startswith(("GRANT ", "REVOKE ")):
                conn.exec_driver_sql(line)
        conn.exec_driver_sql("GRANT SELECT ON public.users,public.sessions,public.identity_tokens,"
                             "public.user_preferences,public.alembic_version TO whim_backup")
    engine.dispose()


def private_bind_address() -> str:
    """Only bind the resolved private service IPv4 address, not every interface."""
    name = os.environ["RAILWAY_PRIVATE_DOMAIN"]
    if not name.endswith(".railway.internal"):
        raise ValueError("Expected Railway private service DNS")
    ranges = [ipaddress.ip_network(net) for net in
              ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10")]
    for _ in range(15):
        try:
            addresses = socket.getaddrinfo(name, None, socket.AF_INET, socket.SOCK_STREAM)
        except socket.gaierror:
            time.sleep(2)
            continue
        for item in addresses:
            address = ipaddress.ip_address(item[4][0])
            if any(address in net for net in ranges):
                return str(address)
        time.sleep(2)
    raise ValueError("Expected private IPv4 service address")


def main() -> None:
    mode = sys.argv[1:]
    if mode not in (["runtime"], ["migration"]):
        raise SystemExit("Specify runtime or migration")
    try:
        prefix = "APP_DB" if mode == ["runtime"] else "MIGRATION_DB"
        # Prevent any unrelated provisioning secret from being injected.
        if any(name.startswith(("WHIM_DB_", "WHIM_TLS_")) for name in os.environ):
            raise ValueError("Unexpected provisioning credentials")
        provision_ca(prefix)
        if mode == ["migration"]:
            engine = get_migration_engine()
            wait_for_database(engine)
            engine.dispose()
            for args in (["upgrade", "head"], ["check"]):
                subprocess.run([sys.executable, "-m", "alembic", *args],
                               check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            grant_roles()
            print("PASS: private TLS migration and role grants", flush=True)
        else:
            wait_for_database(get_engine())
            port = os.environ.get("PORT", "8000")
            if not port.isdigit() or not 1 <= int(port) <= 65535:
                raise ValueError("Invalid service port")
            print("PASS: private verified TLS runtime connection", flush=True)
            os.execv(sys.executable, [sys.executable, "-m", "uvicorn", "app.main:app",
                                     "--host", private_bind_address(), "--port", port, "--lifespan", "on"])
    except Exception:
        raise SystemExit("Private staging startup failed") from None


if __name__ == "__main__":
    main()
