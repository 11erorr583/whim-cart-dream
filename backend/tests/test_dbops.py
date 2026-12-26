"""Safety checks that need no database or external tools."""
import os
import secrets
import sys
from pathlib import Path

import pytest

from app import config
from dbops import access, archive
from dbops.__main__ import main


@pytest.fixture
def reader(tmp_path, monkeypatch):
    for name in list(os.environ):
        if name.startswith(("PG", "POSTGRES_", "APP_DB_", "MIGRATION_DB_", "BACKUP_DB_",
                            "RECOVERY_DB_")) or name == "DATABASE_URL":
            monkeypatch.delenv(name)
    ca = tmp_path / "root.crt"
    ca.write_text("fixture")
    monkeypatch.setenv("WHIM_ENV", "production")
    fields = dict(USER="whim_backup", PASSWORD="9-" + secrets.token_urlsafe(48),
                  NAME="whim_production", HOST="fixture.invalid", PORT="5432",
                  SSLMODE="verify-full", SSLROOTCERT=str(ca))
    for name, value in fields.items():
        monkeypatch.setenv("BACKUP_DB_" + name, value)
    return access.settings("backup")


@pytest.mark.parametrize("name,value", [
    ("WHIM_ENV", "test"), ("BACKUP_DB_USER", "whim_runtime"),
    ("BACKUP_DB_HOST", "localhost"), ("BACKUP_DB_SSLMODE", "require"),
    ("PGHOSTADDR", "127.0.0.1"), ("DATABASE_URL", "unused"),
    ("RECOVERY_DB_PASSWORD", "unused"), ("APP_DB_PASSWORD", "unused"),
    ("MIGRATION_DB_PASSWORD", "unused"), ("POSTGRES_PASSWORD", "unused"),
])
def test_reader_fails_closed(reader, monkeypatch, name, value):
    monkeypatch.setenv(name, value)
    with pytest.raises((config.ConfigurationError, access.Refused)) as error:
        access.settings("backup")
    assert reader.password not in str(error.value)


@pytest.mark.parametrize("prefix", ["APP_DB", "MIGRATION_DB"])
@pytest.mark.parametrize("foreign", ["BACKUP_DB_PASSWORD", "RECOVERY_DB_PASSWORD",
                                     "BACKUP_DB_PASSWORD_FILE", "RECOVERY_DB_PASSWORD_FILE"])
def test_clients_reject_maintenance_credentials(reader, monkeypatch, prefix, foreign):
    monkeypatch.delenv("BACKUP_DB_PASSWORD")
    monkeypatch.setenv(prefix + "_USER", "whim_runtime" if prefix == "APP_DB" else "whim_migrator")
    monkeypatch.setenv(prefix + "_NAME", "whim_production")
    monkeypatch.setenv(foreign, reader.password)
    with pytest.raises(config.ConfigurationError, match=foreign) as error:
        config.load_database_config(prefix)
    assert reader.password not in str(error.value)


def test_child_password_file_removed_even_on_failure(reader):
    with pytest.raises(RuntimeError):
        with archive.pg_env(reader) as env:
            path = Path(env["PGPASSFILE"])
            assert path.exists() and reader.password not in str(env)
            assert env["PGSSLMODE"] == "verify-full" and env["PGGSSENCMODE"] == "disable"
            assert "PGPASSWORD" not in env and "BACKUP_DB_PASSWORD" not in env
            raise RuntimeError("synthetic failure")
    assert not path.exists()


def test_prepare_exclusive_and_private(tmp_path):
    tmp_path.chmod(0o700)
    first, second = tmp_path / "first", tmp_path / "second"
    access.prepare(first)
    access.prepare(second)
    access.private_file(first)
    value = first.read_bytes()
    assert value != second.read_bytes()
    with pytest.raises(FileExistsError):
        access.prepare(first)
    assert first.read_bytes() == value
    if os.name != "nt":
        first.chmod(0o644)
        with pytest.raises(access.Refused):
            access.private_file(first)


def test_cli_suppresses_driver_errors(reader, monkeypatch, capsys, tmp_path):
    def fail(*args):
        raise RuntimeError(reader.password)
    monkeypatch.setattr(archive, "backup", fail)
    monkeypatch.setattr(sys, "argv", ["dbops", "backup", str(tmp_path), "--recipient", "fixture"])
    assert main() == 1
    result = capsys.readouterr()
    assert reader.password not in result.err + result.out
    assert "RuntimeError" in result.err


@pytest.mark.parametrize("layout", ["checkout", "image"])
def test_safe_output_distinguishes_source_tree_from_private_mount(tmp_path, monkeypatch, layout):
    root = tmp_path / ("repo" if layout == "checkout" else "app")
    backend = root / "backend" if layout == "checkout" else root
    source = backend / "dbops" / "access.py"
    source.parent.mkdir(parents=True)
    source.touch()
    monkeypatch.setattr(access, "__file__", str(source))
    mount = tmp_path / "archives"
    mount.mkdir(mode=0o700)
    mount.chmod(0o700)
    access.safe_output(mount / "snapshot.dump.age")
    with pytest.raises(access.Refused, match="outside the checkout"):
        access.safe_output(backend / "snapshot.dump.age")
    with pytest.raises(access.Refused, match="outside the checkout"):
        access.safe_output(root / "snapshot.dump.age")
    if os.name != "nt":
        mount.chmod(0o755)
        with pytest.raises(access.Refused, match="private directory"):
            access.safe_output(mount / "snapshot.dump.age")
