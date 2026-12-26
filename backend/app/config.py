"""Fail-closed process configuration for the PostgreSQL foundation."""

import ipaddress
import os
import re
from dataclasses import dataclass
from pathlib import Path


class ConfigurationError(RuntimeError):
    """A safe diagnostic: variable name and rule, never its value."""


@dataclass(frozen=True, repr=False)
class DatabaseConfig:
    username: str
    password: str
    host: str
    port: int
    database: str
    sslrootcert: str | None = None


def deployment_environment() -> str:
    mode = os.getenv("WHIM_ENV")
    if mode not in {"development", "test", "production"}:
        raise ConfigurationError(
            "WHIM_ENV must explicitly be development, test, or production."
        )
    return mode


def _required(name: str) -> str:
    value = os.getenv(name)
    if not value or not value.strip():
        raise ConfigurationError(f"{name} is required.")
    if value != value.strip() or not value.isprintable():
        raise ConfigurationError(f"{name} contains invalid whitespace or control characters.")
    return value


def _port(name: str, *, production: bool) -> int:
    value = _required(name) if production else os.getenv(name, "5432")
    if not re.fullmatch(r"[0-9]{1,5}", value) or not 1 <= int(value) <= 65535:
        raise ConfigurationError(f"{name} must be a port from 1 to 65535.")
    return int(value)


def _production_host(name: str) -> str:
    host = _required(name)
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        # Allow ordinary DNS names, not URLs, socket paths, or multi-host lists.
        dns_name = host.removesuffix(".").lower()
        labels = dns_name.split(".")
        invalid = (
            len(host) > 253
            or not all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", x) for x in labels)
            or not any(c.isalpha() for c in labels[-1])
            or labels[-1] in {"localhost", "localdomain"}
            or labels[0] in {"localhost", "ip6-localhost"}
            or dns_name in {"db", "postgres"}
            or all(re.fullmatch(r"(?:[0-9]+|0x[0-9a-f]+)", x) for x in labels)
        )
    else:
        # IPv4-mapped IPv6 must receive the same checks as IPv4.
        address = getattr(address, "ipv4_mapped", None) or address
        invalid = (
            address.is_loopback or address.is_unspecified
            or address.is_multicast or address.is_link_local
        )
    if invalid:
        raise ConfigurationError(f"{name} must be a non-local database hostname or address.")
    return host


def _production_password(name: str) -> str:
    value = _required(name)
    prefixes = (
        "ci_", "change", "replace", "example", "password", "secret",
        "test", "dev", "default", "dummy", "placeholder", "whim",
    )
    if (
        len(value) < 32
        or len(set(value)) < 12
        or value.casefold().startswith(prefixes)
    ):
        raise ConfigurationError(f"{name} must be a unique generated production credential.")
    return value


def _reject_foreign_credentials(prefix: str) -> None:
    other = "MIGRATION_DB" if prefix == "APP_DB" else "APP_DB"
    prohibited = (
        f"{other}_PASSWORD", f"{other}_PASSWORD_FILE",
        "POSTGRES_PASSWORD", "POSTGRES_PASSWORD_FILE", "DATABASE_URL",
        "BACKUP_DB_PASSWORD", "BACKUP_DB_PASSWORD_FILE",
        "RECOVERY_DB_PASSWORD", "RECOVERY_DB_PASSWORD_FILE",
    )
    for name in prohibited:
        if os.getenv(name):
            raise ConfigurationError(f"{name} must not be supplied to this production process.")
    # libpq environment defaults can otherwise override or redirect connection settings.
    # Names and values of unexpected variables are deliberately not echoed.
    if any(name.upper().startswith("PG") and value for name, value in os.environ.items()):
        raise ConfigurationError("Production must not use libpq PG* environment overrides.")


def _production_ca(prefix: str) -> str:
    if _required(f"{prefix}_SSLMODE") != "verify-full":
        raise ConfigurationError(f"{prefix}_SSLMODE must be verify-full.")
    name = f"{prefix}_SSLROOTCERT"
    location = _required(name)
    try:
        path = Path(location)
        if not path.is_absolute() or not path.is_file():
            raise ConfigurationError(f"{name} must be an absolute path to a readable CA file.")
        with path.open("rb") as certificate:
            if not certificate.read(1):
                raise ConfigurationError(f"{name} must not be empty.")
    except (OSError, ValueError):
        raise ConfigurationError(f"{name} must be a readable CA file.") from None
    return location


def load_database_config(prefix: str) -> DatabaseConfig:
    """Read credentials for exactly one process role; never fall back in production."""
    if prefix not in {"APP_DB", "MIGRATION_DB"}:
        raise ConfigurationError("Invalid database process role.")
    production = deployment_environment() == "production"
    username = _required(f"{prefix}_USER")
    database = _required(f"{prefix}_NAME")
    if production:
        _reject_foreign_credentials(prefix)
        expected_user = "whim_runtime" if prefix == "APP_DB" else "whim_migrator"
        if username != expected_user:
            raise ConfigurationError(f"{prefix}_USER must be the designated restricted role.")
        if database != "whim_production":
            raise ConfigurationError(f"{prefix}_NAME must identify the dedicated production database.")
        password = _production_password(f"{prefix}_PASSWORD")
        host = _production_host(f"{prefix}_HOST")
        sslrootcert = _production_ca(prefix)
    else:
        password = _required(f"{prefix}_PASSWORD")
        host = os.getenv(f"{prefix}_HOST", "127.0.0.1")
        sslrootcert = None
    return DatabaseConfig(
        username, password, host, _port(f"{prefix}_PORT", production=production),
        database, sslrootcert,
    )


def validate_startup() -> None:
    """Validate the API process before it accepts requests (no network I/O)."""
    if deployment_environment() == "production":
        load_database_config("APP_DB")
