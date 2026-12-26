"""Inject exactly one role secret from a private read-only file, never Docker env metadata."""
import os
import re
import stat
import sys
from pathlib import Path

PREFIXES = {"APP_DB", "MIGRATION_DB", "BACKUP_DB", "RECOVERY_DB"}


def read_secret(path: Path) -> str:
    # One local regular file, no symlinks or group/other access.
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise ValueError("Private role file required")
        value = stream.read(128).decode("ascii").rstrip("\n")
    if not re.fullmatch(r"9-[a-zA-Z0-9_-]{64}", value) or len(set(value)) < 12:
        raise ValueError("Invalid generated role secret")
    return value


def main() -> None:
    if len(sys.argv) < 4 or sys.argv[1] not in PREFIXES or sys.argv[2] not in {"-m", "-c"}:
        raise SystemExit("Usage: secret_entry ROLE -m MODULE or -c CODE")
    prefix = sys.argv[1]
    for name, value in os.environ.items():
        if value and ("PASSWORD" in name or name == "DATABASE_URL"
                      or name.startswith(("PG", "POSTGRES_"))):
            raise SystemExit("Unexpected credential environment")
    try:
        password = read_secret(Path("/run/whim-role"))
    except (OSError, ValueError, UnicodeError):
        raise SystemExit("Missing or invalid private role file") from None
    os.environ[prefix + "_PASSWORD"] = password
    os.execv(sys.executable, [sys.executable, *sys.argv[2:]])


if __name__ == "__main__":
    main()
