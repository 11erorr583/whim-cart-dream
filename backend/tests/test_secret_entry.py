"""Linux secret-file wrapper safety checks, no credentials or network."""
import pathlib
import secrets
import os

import pytest

from app.secret_entry import read_secret

pytestmark = pytest.mark.skipif(not hasattr(os, "O_NOFOLLOW"), reason="Linux file mount support")


def test_private_role_file(tmp_path):
    path = tmp_path / "role"
    value = "9-" + secrets.token_urlsafe(48)
    path.write_text(value)
    path.chmod(0o600)
    assert read_secret(pathlib.Path(path)) == value


@pytest.mark.parametrize("contents,mode", [("bad", 0o600), ("9-" + "X" * 64, 0o644), ("x" * 500, 0o600)])
def test_invalid_role_file(tmp_path, contents, mode):
    path = tmp_path / "role"
    path.write_text(contents)
    path.chmod(mode)
    with pytest.raises(ValueError):
        read_secret(path)


def test_symlink_refused(tmp_path):
    path = tmp_path / "role"
    path.write_text("9-" + secrets.token_urlsafe(48))
    path.chmod(0o600)
    alias = tmp_path / "alias"
    alias.symlink_to(path)
    with pytest.raises(OSError):
        read_secret(alias)
