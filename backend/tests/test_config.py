"""Production configuration tests; all values are synthetic, no database needed."""

import os
import secrets
import subprocess
import sys

import pytest
from fastapi.testclient import TestClient

from app import database
from app.config import ConfigurationError, deployment_environment, load_database_config
from app.main import app


@pytest.fixture
def production_env(monkeypatch, tmp_path):
    for name in list(os.environ):
        if name.upper().startswith(("APP_DB_", "MIGRATION_DB_", "POSTGRES_", "PG")) or name == "DATABASE_URL":
            monkeypatch.delenv(name)
    monkeypatch.setenv("WHIM_ENV", "production")
    # A synthetic file exercises path checks; only a real TLS handshake
    # establishes trust in the certificate and server.
    ca_file = tmp_path / "synthetic-ca.pem"
    ca_file.write_text("synthetic test fixture", encoding="utf-8")
    values = {
        "APP_DB_USER": "whim_runtime",
        "APP_DB_NAME": "whim_production",
        "APP_DB_HOST": "db.internal.example.invalid",
        "APP_DB_PORT": "5432",
        "APP_DB_PASSWORD": "Z9-" + secrets.token_urlsafe(32),
        "APP_DB_SSLMODE": "verify-full",
        "APP_DB_SSLROOTCERT": str(ca_file),
    }
    for name, value in values.items():
        monkeypatch.setenv(name, value)
    return values


@pytest.mark.parametrize("mode", [None, "", "prod", "PRODUCTION", "production ", "staging"])
def test_missing_or_invalid_mode_blocks_startup(monkeypatch, mode):
    if mode is None:
        monkeypatch.delenv("WHIM_ENV", raising=False)
    else:
        monkeypatch.setenv("WHIM_ENV", mode)
    with pytest.raises(ConfigurationError, match="WHIM_ENV"):
        with TestClient(app):
            pytest.fail("Invalid environment reached startup")


@pytest.mark.parametrize("name", [
    "APP_DB_USER", "APP_DB_PASSWORD", "APP_DB_NAME", "APP_DB_HOST",
    "APP_DB_PORT", "APP_DB_SSLMODE", "APP_DB_SSLROOTCERT",
])
def test_missing_production_setting_blocks_startup(production_env, monkeypatch, name):
    monkeypatch.delenv(name)
    with pytest.raises(ConfigurationError, match=name):
        with TestClient(app):
            pytest.fail("Incomplete configuration reached startup")


@pytest.mark.parametrize(("name", "value"), [
    ("APP_DB_USER", "postgres"),
    ("APP_DB_USER", "whim_migrator"),
    ("APP_DB_USER", "ci_admin"),
    ("APP_DB_NAME", "whim_foundation"),
    ("APP_DB_NAME", "postgres"),
    ("APP_DB_NAME", "whim"),
    ("APP_DB_PASSWORD", ""),
    ("APP_DB_PASSWORD", "   "),
    ("APP_DB_PASSWORD", "ci_disposable_runtime"),
    ("APP_DB_PASSWORD", "change-me-not-a-real-production-password"),
    ("APP_DB_PASSWORD", "x" * 40),
    ("APP_DB_HOST", "127.0.0.1"),
    ("APP_DB_HOST", "127.1"),
    ("APP_DB_HOST", "0x7f000001"),
    ("APP_DB_HOST", "0x7f.0.0.0x1"),
    ("APP_DB_HOST", "::1"),
    ("APP_DB_HOST", "::ffff:127.0.0.1"),
    ("APP_DB_HOST", "0.0.0.0"),
    ("APP_DB_HOST", "localhost"),
    ("APP_DB_HOST", "LOCALHOST."),
    ("APP_DB_HOST", "db"),
    ("APP_DB_HOST", "db."),
    ("APP_DB_HOST", "/tmp/socket"),
    ("APP_DB_HOST", "postgresql://db.invalid"),
    ("APP_DB_HOST", "db.invalid,other.invalid"),
    ("APP_DB_PORT", "0"),
    ("APP_DB_PORT", "65536"),
    ("APP_DB_PORT", "not-a-port"),
    ("APP_DB_PORT", "5432\n"),
    ("APP_DB_SSLMODE", "disable"),
    ("APP_DB_SSLMODE", "prefer"),
    ("APP_DB_SSLMODE", "require"),
    ("APP_DB_SSLMODE", "verify-ca"),
    ("APP_DB_SSLROOTCERT", "relative-ca.pem"),
])
def test_insecure_production_setting_blocks_startup(production_env, monkeypatch, name, value):
    monkeypatch.setenv(name, value)
    with pytest.raises(ConfigurationError, match=name) as error:
        with TestClient(app):
            pytest.fail("Insecure configuration reached startup")
    assert production_env["APP_DB_PASSWORD"] not in str(error.value)


@pytest.mark.parametrize("name", [
    "MIGRATION_DB_PASSWORD", "MIGRATION_DB_PASSWORD_FILE",
    "POSTGRES_PASSWORD", "POSTGRES_PASSWORD_FILE", "DATABASE_URL",
    "PGPASSWORD", "PGHOSTADDR", "PGSERVICE", "PGSSLMODE",
])
def test_api_rejects_foreign_credentials_or_libpq_overrides(production_env, monkeypatch, name):
    marker = "Z9-" + secrets.token_urlsafe(32)
    monkeypatch.setenv(name, marker)
    with pytest.raises(ConfigurationError) as error:
        with TestClient(app):
            pytest.fail("Foreign credentials reached startup")
    assert marker not in str(error.value)


def test_missing_or_empty_ca_file_is_rejected(production_env, monkeypatch, tmp_path):
    missing = tmp_path / "unavailable-ca.pem"
    monkeypatch.setenv("APP_DB_SSLROOTCERT", str(missing))
    with pytest.raises(ConfigurationError, match="APP_DB_SSLROOTCERT"):
        load_database_config("APP_DB")
    missing.touch()
    with pytest.raises(ConfigurationError, match="APP_DB_SSLROOTCERT"):
        load_database_config("APP_DB")


def test_valid_runtime_config_starts_without_connecting(production_env, monkeypatch):
    def unexpected_connect(*_args, **_kwargs):
        pytest.fail("Configuration validation must not connect to the database")
    monkeypatch.setattr(database, "create_engine", unexpected_connect)
    with TestClient(app) as client:
        assert client.get("/api/v1/health").status_code == 200
    assert app.debug is False
    config = load_database_config("APP_DB")
    assert config.username == "whim_runtime"
    assert config.database == "whim_production"
    assert production_env["APP_DB_PASSWORD"] not in repr(config)


@pytest.mark.parametrize("prefix", ["APP_DB", "MIGRATION_DB"])
def test_database_engines_enforce_production_connection_policy(production_env, monkeypatch, prefix):
    if prefix == "MIGRATION_DB":
        for name, value in production_env.items():
            monkeypatch.delenv(name)
            monkeypatch.setenv(name.replace("APP_DB", prefix), value)
        monkeypatch.setenv("MIGRATION_DB_USER", "whim_migrator")
    calls = []
    def capture(url, **kwargs):
        calls.append((url, kwargs))
        return object()
    monkeypatch.setattr(database, "create_engine", capture)
    database.build_engine(prefix)
    url, kwargs = calls[0]
    assert url.username == ("whim_runtime" if prefix == "APP_DB" else "whim_migrator")
    assert url.database == "whim_production"
    assert url.password == production_env["APP_DB_PASSWORD"]
    assert production_env["APP_DB_PASSWORD"] not in str(url)
    assert kwargs["hide_parameters"] is True
    assert kwargs["connect_args"] == {
        "connect_timeout": 5, "sslmode": "verify-full",
        "sslrootcert": production_env["APP_DB_SSLROOTCERT"],
        "gssencmode": "disable",
    }


def test_migration_refuses_missing_or_runtime_credentials(production_env, monkeypatch):
    with pytest.raises(ConfigurationError, match="MIGRATION_DB_USER"):
        database.get_migration_engine()
    for name, value in production_env.items():
        monkeypatch.setenv(name.replace("APP_DB", "MIGRATION_DB"), value)
    monkeypatch.setenv("MIGRATION_DB_USER", "whim_migrator")
    with pytest.raises(ConfigurationError, match="APP_DB_PASSWORD"):
        database.get_migration_engine()



@pytest.mark.parametrize(("name", "value"), [
    ("MIGRATION_DB_USER", "whim_runtime"),
    ("MIGRATION_DB_NAME", "whim_foundation"),
    ("MIGRATION_DB_SSLMODE", "disable"),
    ("MIGRATION_DB_PASSWORD", "ci_disposable_migrator"),
])
def test_migration_rejects_insecure_settings_before_engine_creation(
    production_env, monkeypatch, name, value
):
    for key, configured in production_env.items():
        monkeypatch.delenv(key)
        monkeypatch.setenv(key.replace("APP_DB", "MIGRATION_DB"), configured)
    monkeypatch.setenv("MIGRATION_DB_USER", "whim_migrator")
    monkeypatch.setenv(name, value)
    def unexpected_engine(*_args, **_kwargs):
        pytest.fail("Invalid migration configuration reached engine creation")
    monkeypatch.setattr(database, "create_engine", unexpected_engine)
    with pytest.raises(ConfigurationError, match=name):
        database.get_migration_engine()


def test_unknown_mode_also_blocks_migration(monkeypatch):
    monkeypatch.delenv("WHIM_ENV", raising=False)
    with pytest.raises(ConfigurationError, match="WHIM_ENV"):
        database.get_migration_engine()


@pytest.mark.parametrize("mode", ["development", "test"])
def test_nonproduction_explicit_mode_allows_local_database(production_env, monkeypatch, mode):
    monkeypatch.setenv("WHIM_ENV", mode)
    monkeypatch.setenv("APP_DB_NAME", "whim_foundation")
    monkeypatch.setenv("APP_DB_PASSWORD", "ci_disposable_runtime")
    monkeypatch.delenv("APP_DB_HOST")
    monkeypatch.delenv("APP_DB_PORT")
    monkeypatch.delenv("APP_DB_SSLMODE")
    monkeypatch.delenv("APP_DB_SSLROOTCERT")
    config = load_database_config("APP_DB")
    assert deployment_environment() == mode
    assert config.host == "127.0.0.1"
    assert config.port == 5432
    assert config.sslrootcert is None


def test_uvicorn_exits_on_insecure_production_config_without_leaking_secret(production_env, monkeypatch):
    monkeypatch.setenv("APP_DB_USER", "postgres")
    result = subprocess.run(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--lifespan", "on",
         "--host", "127.0.0.1", "--port", "0"],
        capture_output=True, text=True, timeout=15, check=False, env=dict(os.environ),
    )
    assert result.returncode != 0
    assert "APP_DB_USER" in result.stderr
    assert "Application startup failed" in result.stderr
    assert production_env["APP_DB_PASSWORD"] not in result.stdout + result.stderr
