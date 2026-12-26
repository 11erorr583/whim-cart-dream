"""Owner-operated, private, persistent synthetic staging on a trusted Linux Docker host."""
import argparse
import fcntl
import hashlib
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
HOST = "postgres.whim.invalid"
DB = "whim_production"
PREFIX = {"runtime": "APP_DB", "migrator": "MIGRATION_DB", "backup": "BACKUP_DB"}
UID = os.getuid()
GID = os.getgid()
HEX_ID = r"sha256:[a-f0-9]{64}"
RECIPIENT = r"age1[a-z0-9]{58}"


class StageError(RuntimeError):
    pass


def require(condition, message):
    if not condition:
        raise StageError(message)


def run(*args, data=None, timeout=180, maintenance=False):
    # No shell, no raw diagnostics from tools that may handle secret material.
    result = subprocess.run(args, input=data, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE if maintenance else subprocess.DEVNULL, timeout=timeout, check=False)
    if result.returncode:
        label = Path(args[0]).name + (" " + args[1] if args[0] == "docker" else "")
        # Only emit exact preapproved diagnostics; never relay child logs.
        if maintenance:
            known = {
                b"REFUSED drain all sessions for this role first": "existing role session",
                b"REFUSED retired credential rejection inconclusive": "retired credential rejection inconclusive",
                b"REFUSED session policy failed": "session policy failed",
                b"REFUSED invalid or unchanged candidate": "invalid or unchanged rotation candidate",
                b"REFUSED use a private file": "private file policy",
                b"REFUSED use an absolute output path outside the checkout": "backup output location policy",
                b"REFUSED output needs a private directory": "backup directory privacy policy",
                b"REFUSED backup or encryption failed": "backup or encryption failure",
                b"REFUSED backup account has write privileges": "backup permissions",
                b"REFUSED unsupported schema, review recovery policy": "unexpected schema",
                b"REFUSED restore failed, keep target isolated": "restore failure",
                b"REFUSED target must be empty, isolated and closed to runtime": "recovery isolation",
                b"FAILED rotate OperationalError": "rotation connection failed",
                b"FAILED rotate AttributeError": "rotation library capability",
                b"FAILED rotate TypeError": "rotation library argument",
                b"FAILED rotate InsufficientPrivilege": "rotation privilege",
                b"FAILED rotate UndefinedFunction": "rotation SQL function",
                b"FAILED backup PermissionError": "backup filesystem permission",
                b"FAILED backup OperationalError": "backup connection failure",
                b"FAILED backup FileNotFoundError": "backup file missing",
                b"FAILED restore OperationalError": "restore connection failure",
                b"Missing or invalid private role file": "role file policy",
                b"Unexpected credential environment": "credential environment policy",
            }
            for line in result.stderr.splitlines():
                if line in known:
                    raise StageError(known[line])
        raise StageError(f"{label} operation failed (status {result.returncode})")
    return result.stdout


def docker(*args, **kwargs):
    return run("docker", *args, **kwargs)


def outside(path, *, directory=False):
    path = Path(path)
    require(path.is_absolute() and not path.is_symlink()
            and not path.resolve().is_relative_to(BACKEND.parent), "Use an absolute path outside checkout")
    if directory:
        require(path.is_dir() and path.stat().st_uid == UID
                and not path.stat().st_mode & 0o077, "Directory must be private and owned by operator")
    return path.resolve()


def private(path):
    path = outside(path)
    require(path.is_file() and path.stat().st_uid == UID
            and not path.stat().st_mode & 0o077, "Use an operator-owned private file")
    return path


def make_secret():
    return ("9-" + secrets.token_urlsafe(48)).encode("ascii")


def encrypt(value, recipient, path):
    require(re.fullmatch(RECIPIENT, recipient), "Invalid age public recipient")
    encrypted = run("age", "-r", recipient, data=value)
    with path.open("xb") as stream:
        stream.write(encrypted)
        stream.flush()
        os.fsync(stream.fileno())


def decrypt(path, key):
    return run("age", "-d", "-i", str(key), data=path.read_bytes())


def certs(root):
    run("openssl", "req", "-new", "-x509", "-newkey", "rsa:2048", "-nodes",
        "-sha256", "-days", "90", "-subj", "/CN=Whim-Local-Stage-CA",
        "-addext", "basicConstraints=critical,CA:TRUE",
        "-keyout", str(root / "ca.key"), "-out", str(root / "ca.crt"))
    run("openssl", "req", "-new", "-newkey", "rsa:2048", "-nodes",
        "-subj", f"/CN={HOST}", "-keyout", str(root / "server.key"),
        "-out", str(root / "server.csr"))
    (root / "ext").write_text(f"subjectAltName=DNS:{HOST}\nextendedKeyUsage=serverAuth\n")
    run("openssl", "x509", "-req", "-in", str(root / "server.csr"),
        "-CA", str(root / "ca.crt"), "-CAkey", str(root / "ca.key"), "-CAcreateserial",
        "-days", "30", "-sha256", "-extfile", str(root / "ext"), "-out", str(root / "server.crt"))
    (root / "ca.key").unlink()


def memory_root():
    # Require an explicit operator-selected local RAM-backed filesystem.
    value = os.environ.get("WHIM_STAGE_MEMORY_ROOT")
    require(value and Path(value).is_absolute(), "Set WHIM_STAGE_MEMORY_ROOT to a Linux tmpfs")
    root = Path(value).resolve()
    require(root.is_dir() and run("stat", "-f", "-c", "%T", str(root)).strip() == b"tmpfs",
            "The selected memory directory must be tmpfs")
    return root


def memdir():
    return tempfile.TemporaryDirectory(prefix="whim-stage-", dir=memory_root())


def inspect(kind, name):
    try:
        return json.loads(docker(kind, "inspect", name))[0]
    except StageError:
        return None


def label_ok(resource, stage, kind):
    labels = resource.get("Config", {}).get("Labels") if kind == "container" else resource.get("Labels")
    require(labels and labels.get("whim.stage") == stage, "Unexpected Docker resource identity")


def vol_or_net(kind, name, stage):
    resource = inspect(kind, name)
    if not resource:
        args = ["--internal"] if kind == "network" else []
        docker(kind, "create", *args, "--label", f"whim.stage={stage}", name)
        resource = inspect(kind, name)
    require(resource, "Docker resource unavailable")
    label_ok(resource, stage, kind)
    if kind == "network":
        require(resource.get("Internal") is True, "Network must be internal")
    return resource


def init(args):
    root = outside(args.state)
    require(not root.exists() and root.parent.is_dir(), "Choose a new state directory")
    require(re.fullmatch(RECIPIENT, args.vault_recipient)
            and re.fullmatch(RECIPIENT, args.backup_recipient)
            and re.fullmatch(RECIPIENT, args.backup_role_recipient)
            and len({args.vault_recipient, args.backup_recipient, args.backup_role_recipient}) == 3,
            "Separate vault, backup-job and recovery recipients required")
    for image in (args.app_image, args.ops_image, args.db_image):
        require(re.fullmatch(HEX_ID, image), "Use an exact locally scanned image ID")
        require(docker("image", "inspect", image, "--format", "{{.Id}}").decode().strip() == image,
                "Local candidate image missing")
    root.mkdir(mode=0o700)
    meta = dict(stage="whim-stage-" + secrets.token_hex(8), app=args.app_image, ops=args.ops_image,
                db=args.db_image, vault=args.vault_recipient, backup=args.backup_recipient,
                backup_role=args.backup_role_recipient)
    # All secret plaintext generation is in memory; only age ciphertext persists.
    with memdir() as tmp:
        work = Path(tmp)
        certs(work)
        for name in ("ca.crt", "server.crt"):
            shutil.copyfile(work / name, root / name)
        encrypt((work / "server.key").read_bytes(), meta["vault"], root / "server.key.age")
        for role in ("admin", *PREFIX):
            encrypt(make_secret(), meta["backup_role"] if role == "backup" else meta["vault"],
                    root / (role + ".age"))
    (root / "meta.json").write_text(json.dumps(meta) + "\n")
    print("Initialized private encrypted staging state; no container or database created.")


def stage_meta(root):
    root = outside(root, directory=True)
    meta = json.loads(private(root / "meta.json").read_text())
    require(re.fullmatch(r"whim-stage-[a-f0-9]{16}", meta["stage"]), "Invalid staging identity")
    require(all(re.fullmatch(HEX_ID, meta[k]) for k in ("app", "ops", "db")),
            "Invalid candidate IDs")
    return root, meta


def bind(src, dst, *, writable=False):
    require("," not in str(src) and "\n" not in str(src), "Unsupported mount path")
    return ["--mount", f"type=bind,src={src},dst={dst}" + ("" if writable else ",readonly")]


def pg(root, stage, *args, data=None):
    return docker("exec", "-i", "--user", "postgres", stage + "-db", "psql",
                  "-X", "-q", "-v", "ON_ERROR_STOP=1", "-h", "/run/whim-tls", "-U", "whim_stage_admin", *args, data=data)


def ready(stage):
    for _ in range(40):
        try:
            result = docker("exec", stage + "-api", "/usr/bin/python3.12", "-c",
                            'import json,urllib.request; assert json.load(urllib.request.urlopen("http://127.0.0.1:8000/api/v1/ready",timeout=3))=={"status":"ready"}',
                            timeout=10)
            return
        except StageError:
            time.sleep(1)
    raise StageError("API readiness failed")


def common(stage, root, secret_path, role, *, recovery_db=DB):
    prefix = PREFIX[role] if role in PREFIX else "RECOVERY_DB"
    user = "whim_" + (role if role in PREFIX else "migrator")
    options = ["--network", stage + "-net", "--user", f"{UID}:{GID}", "--read-only",
               "--tmpfs=/tmp:rw,noexec,nosuid,nodev", "--cap-drop", "ALL",
               "--security-opt", "no-new-privileges", *bind(secret_path, "/run/whim-role"),
               *bind(root / "ca.crt", "/stage-ca.crt"), "-e", "WHIM_ENV=production"]
    for k, v in dict(USER=user, NAME=recovery_db, HOST=HOST, PORT="5432",
                     SSLMODE="verify-full", SSLROOTCERT="/stage-ca.crt").items():
        options += ["-e", f"{prefix}_{k}={v}"]
    return options, prefix


def start_db(stage, meta, root, tmp):
    vol_or_net("network", stage + "-net", stage)
    vol_or_net("volume", stage + "-data", stage)
    hba = tmp / "hba"
    hba.write_text("local all whim_stage_admin trust\nlocal all all reject\n"
                   "hostnossl all all all reject\nhostssl all all all scram-sha-256\n")
    docker("run", "-d", "--name", stage + "-db", "--label", f"whim.stage={stage}",
           "--network", stage + "-net", "--network-alias", HOST,
           "--mount", f"type=volume,src={stage}-data,dst=/var/lib/postgresql/data",
           "--tmpfs", "/run/whim-tls:rw,noexec,nosuid,nodev",
           *bind(tmp / "admin", "/run/admin"), *bind(tmp / "server.key", "/run/server.key"),
           *bind(root / "server.crt", "/run/server.crt"), *bind(hba, "/run/stage.hba"),
           "--read-only", "--tmpfs=/tmp:rw,noexec,nosuid,nodev", meta["db"])
    for _ in range(60):
        try:
            docker("exec", "--user", "postgres", stage + "-db", "pg_isready",
                   "-h", HOST, "-U", "whim_stage_admin", "-d", "postgres", timeout=10)
            return
        except StageError:
            time.sleep(1)
    raise StageError("PostgreSQL startup failed")


def bootstrap(root, stage, tmp):
    exists = pg(root, stage, "-d", "postgres", "-Atc",
                "SELECT count(*) FROM pg_database WHERE datname='whim_production'").strip()
    if exists == b"1":
        return
    require(exists == b"0", "Unexpected database state")
    template = (BACKEND / "sql/bootstrap_roles.sql").read_text().replace("whim_foundation", DB)
    for role in ("migrator", "runtime"):
        value = (tmp / role).read_text()
        require(re.fullmatch(r"9-[a-zA-Z0-9_-]{64}", value), "Invalid role value")
        template = template.replace(r"\password whim_" + role, f"ALTER ROLE whim_{role} PASSWORD '{value}';")
    backup = (tmp / "backup").read_text()
    require(re.fullmatch(r"9-[a-zA-Z0-9_-]{64}", backup), "Invalid backup value")
    template += ("\nCREATE ROLE whim_backup LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE "
                 "NOINHERIT NOREPLICATION NOBYPASSRLS PASSWORD '" + backup + "';\n"
                 "GRANT CONNECT ON DATABASE whim_production TO whim_backup;\n"
                 "GRANT USAGE ON SCHEMA public TO whim_backup;\n")
    pg(root, stage, "-d", "postgres", data=template.encode())


def run_job(meta, stage, root, secret, role, *args, ops=False, extra=(), recovery_db=DB):
    options, prefix = common(stage, root, secret, role, recovery_db=recovery_db)
    return docker("run", "--rm", *options, *extra, meta["ops" if ops else "app"],
                  "-m", "app.secret_entry", prefix, *args, maintenance=ops)


def start_api(meta, stage, root, work):
    options, prefix = common(stage, root, work / "runtime", "runtime")
    docker("run", "-d", "--name", stage + "-api", "--label", f"whim.stage={stage}",
           *options, meta["app"], "-m", "app.secret_entry", prefix, "-m", "uvicorn",
           "app.main:app", "--host", "127.0.0.1", "--port", "8000", "--lifespan", "on")
    ready(stage)


def runtime_dir(root, *, missing_ok=False):
    path = private(root / "memory-path").read_text().strip()
    candidate = Path(path)
    require(candidate.parent == memory_root() and candidate.name.startswith("whim-stage-")
            and not candidate.is_symlink()
            and ((missing_ok and not candidate.exists()) or (candidate.is_dir()
            and candidate.stat().st_uid == UID and not candidate.stat().st_mode & 0o077)),
            "Missing or invalid staging memory directory")
    return candidate


def remove_container(stage, suffix):
    name = stage + suffix
    found = inspect("container", name)
    if found:
        label_ok(found, stage, "container")
        if found["State"]["Running"]:
            docker("stop", "-t", "30", name)
        docker("rm", name)


def up(root, meta, key, backup_key):
    stage = meta["stage"]
    require(not (root / "memory-path").exists() and not inspect("container", stage + "-db")
            and not inspect("container", stage + "-api"), "Already started or incomplete; run stop first")
    require(not (root / "runtime.pending.age").exists(), "Unresolved rotation; operator recovery required")
    # Verifiably tmpfs-backed. Intentionally persist the mount source until stop.
    work = Path(tempfile.mkdtemp(prefix="whim-stage-", dir=memory_root()))
    (root / "memory-path").write_text(str(work) + "\n")
    try:
        for role in ("admin", *PREFIX, "server.key"):
            (work / role).write_bytes(decrypt(root / (role + ".age"), backup_key if role == "backup" else key))
        print("Starting private PostgreSQL", flush=True)
        start_db(stage, meta, root, work)
        print("Provisioning restricted roles", flush=True)
        bootstrap(root, stage, work)
        print("Applying migration and grant checks", flush=True)
        run_job(meta, stage, root, work / "migrator", "migrator", "-m", "alembic", "upgrade", "head")
        run_job(meta, stage, root, work / "migrator", "migrator", "-m", "alembic", "check")
        pg(root, stage, "-d", DB,
           data=(BACKEND / "sql/grant_runtime.sql").read_text().replace("whim_foundation", DB).encode())
        pg(root, stage, "-d", DB, data=b"GRANT SELECT ON public.users,public.sessions,public.identity_tokens,public.user_preferences, public.alembic_version TO whim_backup;")
        # Admin and server key mounts are needed by DB container; other unmounted
        # privileged plaintext is removed before starting web runtime.
        for role in ("migrator", "backup"):
            (work / role).unlink()
        print("Starting loopback-only API", flush=True)
        start_api(meta, stage, root, work)
        check(root, meta)
    except BaseException:
        print("Staging start incomplete; run stop (data volume is preserved).", file=sys.stderr)
        raise


def check(root, meta):
    stage = meta["stage"]
    net = inspect("network", stage + "-net")
    require(net and net["Internal"], "Network is not private")
    label_ok(net, stage, "network")
    for suffix in ("-db", "-api"):
        item = inspect("container", stage + suffix)
        require(item and item["State"]["Running"], "Staging service is not running")
        label_ok(item, stage, "container")
        require(not any((item["NetworkSettings"]["Ports"] or {}).values()), "Unexpected published port")
        require(not any("PASSWORD=" in e for e in item["Config"]["Env"]), "Password in Docker configuration")
        require(item["Image"] == (meta["app"] if suffix == "-api" else
                docker("image", "inspect", meta["db"], "--format", "{{.Id}}").decode().strip()),
                "Unexpected running image")
    ready(stage)
    run_job(meta, stage, root, runtime_dir(root) / "runtime", "runtime", "-c",
            'from app.database import get_engine; from sqlalchemy import text; c=get_engine().connect(); assert c.execute(text("SELECT ssl FROM pg_stat_ssl WHERE pid=pg_backend_pid()")).scalar() is True; assert c.execute(text("SELECT NOT has_schema_privilege(current_user,\'public\',\'CREATE\')")).scalar() is True; c.close()')
    print("PASS: private persistent stage, TLS, runtime privileges, exact image, readiness")


def stop(root, meta):
    stage = meta["stage"]
    remove_container(stage, "-api")
    remove_container(stage, "-db")
    if (root / "memory-path").exists():
        work = runtime_dir(root, missing_ok=True)
        if work.exists():
            shutil.rmtree(work)
        (root / "memory-path").unlink()
    print("Stopped: persistent volume and encrypted vault retained")


def backup(root, meta, key, directory):
    directory = outside(directory, directory=True)
    require(directory != root and not directory.is_relative_to(root), "Use independent backup directory")
    stage = meta["stage"]
    db, net = inspect("container", stage + "-db"), inspect("network", stage + "-net")
    require(db and db["State"]["Running"] and net and net["Internal"], "Private database not running")
    label_ok(db, stage, "container")
    label_ok(net, stage, "network")
    with memdir() as tmp:
        secret = Path(tmp) / "backup"
        secret.write_bytes(decrypt(root / "backup.age", key))
        name = "snapshot-" + secrets.token_hex(8) + ".dump.age"
        result = run_job(meta, stage, root, secret, "backup", "-m", "dbops", "backup",
                         "/archives/" + name, "--recipient", meta["backup"], ops=True,
                         extra=bind(directory, "/archives", writable=True))
        digest = result.decode().strip().split()[-1]
        require(re.fullmatch(r"[a-f0-9]{64}", digest)
                and hashlib.sha256((directory / name).read_bytes()).hexdigest() == digest,
                "Backup digest verification failed")
    print(f"Encrypted archive: {name}\nSHA256 {digest}\nRecord in separate trusted inventory.")


def rotate(root, meta, key):
    stage = meta["stage"]
    check(root, meta)
    pending = root / "runtime.pending.age"
    require(not pending.exists(), "Unresolved pending credential; follow recovery procedure")
    require(decrypt(root / "runtime.age", key) == (runtime_dir(root) / "runtime").read_bytes(),
            "Vault credential differs from active role; stop and investigate")
    with memdir() as tmp:
        new = Path(tmp) / "pending"
        new.write_bytes(make_secret())
        encrypt(new.read_bytes(), meta["vault"], pending)
        remove_container(stage, "-api")
        work = runtime_dir(root)
        # Wait for server-side teardown of the stopped worker and probe sessions.
        # Never retry a password-changing job because commit status could be unknown.
        for _ in range(20):
            if pg(root, stage, "-d", DB, "-Atc",
                  "SELECT count(*) FROM pg_stat_activity WHERE usename='whim_runtime'").strip() == b"0":
                break
            time.sleep(1)
        else:
            raise StageError("runtime sessions did not drain")
        run_job(meta, stage, root, work / "runtime", "runtime", "-m", "dbops", "rotate", "runtime",
                "/pending", extra=bind(new, "/pending"), ops=True)
        # Keep encrypted pending on any earlier failure; never automatically roll back.
        pending.replace(root / "runtime.age")
        (work / "runtime").write_bytes(new.read_bytes())
        start_api(meta, stage, root, work)
        check(root, meta)
    print("PASS: staged runtime credential rotated; old login rejected")


def restore_drill(meta, archive, digest, identity, journal):
    # Always a new segregated database container and internal network. No source
    # credential or connection is mounted here, and no application joins it.
    archive, identity, journal = (private(x) for x in (archive, identity, journal))
    require(0 < archive.stat().st_size <= 64 * 1024 * 1024 and re.fullmatch(r"[a-f0-9]{64}", digest)
            and hashlib.sha256(archive.read_bytes()).hexdigest() == digest,
            "Trusted backup digest does not match")
    stage = "whim-stage-" + secrets.token_hex(8)
    target = "whim_recovery_" + secrets.token_hex(8)
    with memdir() as temp:
        work = Path(temp)
        certs(work)
        (work / "admin").write_bytes(make_secret())
        (work / "migrator").write_bytes(make_secret())
        try:
            start_db(stage, meta, work, work)
            pw = (work / "migrator").read_text()
            require(re.fullmatch(r"9-[a-zA-Z0-9_-]{64}", pw), "Invalid recovery secret")
            sql = (
                "CREATE ROLE whim_migrator LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT "
                "NOREPLICATION NOBYPASSRLS PASSWORD '" + pw + "';\n"
                "CREATE ROLE whim_runtime NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT "
                "NOREPLICATION NOBYPASSRLS;\n"
                f"CREATE DATABASE {target} TEMPLATE template0;\n"
                f"REVOKE ALL ON DATABASE {target} FROM PUBLIC;\n"
                f"GRANT CONNECT ON DATABASE {target} TO whim_migrator;\n"
                f"\\connect {target}\n"
                "REVOKE ALL ON SCHEMA public FROM PUBLIC;\n"
                "GRANT USAGE, CREATE ON SCHEMA public TO whim_migrator;\n"
                "GRANT USAGE ON SCHEMA public TO whim_runtime;\n"
            )
            pg(work, stage, "-d", "postgres", data=sql.encode())
            result = run_job(meta, stage, work, work / "migrator", "recovery", "-m", "dbops",
                             "restore", "/snapshot", "--sha256", digest, "--identity", "/recovery-key",
                             "--journal", "/journal", ops=True, recovery_db=target,
                             extra=[*bind(archive, "/snapshot"), *bind(identity, "/recovery-key"),
                                    *bind(journal, "/journal")])
            require(b"restored in quarantine" in result, "Recovery was not confirmed")
            require(pg(work, stage, "-d", target, "-Atc",
                       "SELECT NOT has_database_privilege('whim_runtime',current_database(),'CONNECT') "
                       "AND (SELECT count(*) FROM sessions)=0 AND (SELECT count(*) FROM identity_tokens)=0"
                       ).strip() == b"t", "Quarantine verification failed")
            print("PASS: staged encrypted archive restored on separate isolated server; no runtime access")
        finally:
            remove_container(stage, "-db")
            for kind, suffix in (("volume", "-data"), ("network", "-net")):
                resource = inspect(kind, stage + suffix)
                if resource:
                    label_ok(resource, stage, kind)
                    docker(kind, "rm", stage + suffix)
            print("Recovery test-only server removed; source database and archive retained")


def main():
    os.umask(0o077)
    require(UID != 0, "Use a non-root operator on a trusted Linux Docker host")
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    actions = parser.add_subparsers(dest="command", required=True)
    p = actions.add_parser("init")
    p.add_argument("state")
    for opt in ("vault-recipient", "backup-recipient", "backup-role-recipient", "app-image", "ops-image", "db-image"):
        p.add_argument("--" + opt, required=True)
    for cmd in ("up", "stop", "check", "backup", "rotate-runtime", "restore-drill"):
        p = actions.add_parser(cmd)
        p.add_argument("state")
        if cmd in ("up", "rotate-runtime"):
            p.add_argument("--vault-key", required=True)
        if cmd in ("up", "backup"):
            p.add_argument("--backup-role-key", required=True)
        if cmd == "backup":
            p.add_argument("--backup-dir", required=True)
        if cmd == "restore-drill":
            for opt in ("archive", "sha256", "identity", "journal"):
                p.add_argument("--" + opt, required=True)
    args = parser.parse_args()
    if args.command == "init":
        init(args)
        return
    root, meta = stage_meta(args.state)
    with (root / "operator.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if args.command == "check":
            check(root, meta)
        elif args.command == "stop":
            stop(root, meta)
        elif args.command == "up":
            up(root, meta, private(args.vault_key), private(args.backup_role_key))
        elif args.command == "backup":
            backup(root, meta, private(args.backup_role_key), args.backup_dir)
        elif args.command == "rotate-runtime":
            rotate(root, meta, private(args.vault_key))
        else:
            restore_drill(meta, args.archive, args.sha256, args.identity, args.journal)


if __name__ == "__main__":
    try:
        main()
    except (StageError, OSError, ValueError, KeyError, subprocess.TimeoutExpired) as error:
        print("FAILED:", str(error) if isinstance(error, StageError) else type(error).__name__, file=sys.stderr)
        sys.exit(1)
