# PostgreSQL rotation, backup and recovery

Scope covers SR10, SR14 and the identity data covered by ST07 and ST08.
The operations are explicit one-shot commands for a trusted maintenance job.
They do not run during FastAPI startup or from any web endpoint. Never
point the acceptance drill at an existing server.

## Safe Windows PowerShell drill

Use a standard non-admin account, a private local NTFS temp folder and a
trusted checkout. Install Python 3.12, SSL-enabled PostgreSQL 16 or 17
server and matching client tools, OpenSSL 3 and age with age-keygen. Use
the same PostgreSQL major for every utility. Adjust the example bin folders.
The age folder holds the two executables. Avoid shared or synced directories.

~~~powershell
$ErrorActionPreference = "Stop"
$env:Path = "C:\Program Files\PostgreSQL\16\bin;C:\Program Files\Git\usr\bin;C:\Tools\age;$env:Path"
Get-Command postgres, pg_ctl, initdb, pg_dump, pg_restore, openssl, age, age-keygen |
    Select-Object Name, Source
$venv = Join-Path $env:TEMP ("whim-ops-" + [guid]::NewGuid().ToString("N"))
py -3.12 -m venv $venv
if ($LASTEXITCODE) { throw "Python setup failed" }
$python = Join-Path $venv "Scripts\python.exe"
Push-Location .\backend
try {
    & $python -m pip install --require-hashes --only-binary=:all: -r requirements.txt
    if ($LASTEXITCODE) { throw "Locked install failed" }
    & $python -m pip check
    if ($LASTEXITCODE) { throw "Dependencies failed" }
    & $python -m pytest -q tests/test_dbops.py
    if ($LASTEXITCODE) { throw "Unit checks failed" }
    & $python -m acceptance.run_tls
    if ($LASTEXITCODE) { throw "TLS failed" }
    & $python -m acceptance.run_recovery
    if ($LASTEXITCODE) { throw "Recovery drill failed" }
} finally { Pop-Location }
~~~

On Linux, use an unprivileged account, the same binaries in PATH and the
locked Python 3.12 environment. In backend run the last three Python modules
above with python -m. The last line should read **Recovery drill passed.**
Neither drill accepts connection arguments. A test-only transport override
pins the certificate hostname to loopback. The tools create disposable
credentials, a separate target database and sample users. They remove the
cluster, encryption keys and backups at exit. If interrupted, inspect the
exact whim-dr- directory and its data/postgresql.auto.conf marker before
using pg_ctl status and pg_ctl stop on that fixture only. Confirm shutdown
before removing its private directory. Do not copy any key or database file
into evidence. The Python environment remains available for a rerun.

## Operator reference for provisioned infrastructure

Use only in an authorized maintenance window. Run from backend on a
managed host with a trusted PATH, English driver diagnostics, a private
temporary directory and encrypted local storage. Use isolated processes
and a secret manager. Jobs return nonzero on error. Alert on every failure,
including a missed backup. Maintain a separate audit trail of job name,
timestamp, outcome, source identity and artifact ID without credentials,
personal records, terminal dumps or PostgreSQL statements containing verifiers.

| Job | Only allowed DB prefix | User | Database |
|---|---|---|---|
| rotate runtime | APP_DB | whim_runtime | whim_production |
| rotate migration | MIGRATION_DB | whim_migrator | whim_production |
| backup or rotate backup | BACKUP_DB | whim_backup | whim_production |
| restore | RECOVERY_DB | whim_migrator | whim_recovery_ followed by 16 lowercase hex digits |

Set WHIM_ENV=production for database jobs. Inject the selected prefix plus
_NAME, _USER, _PASSWORD, _HOST, _PORT, _SSLMODE and _SSLROOTCERT as in the
[production policy](PRODUCTION_ENVIRONMENT.md). Require verify-full and an
absolute path to the trusted CA. No PG overrides, connection URLs or admin
credentials. The recovery host needs its own credentials. Provision restricted
logins without superuser, database creation, role creation, replication,
BYPASSRLS or privileged memberships. Supply TLS and SCRAM host rules. Disable
statement and parameter logging of secret material at the server and proxy.

### Rotate one role at a time

1. In a private, encrypted, non-repository mount run
   `python -m dbops prepare ABSOLUTE_PENDING_PATH`. This creates a new random
   value exclusively. Use a fresh path for every rotation. Unix directories
   need mode 0700 and key files 0600. On Windows restrict ACLs to the operator.
   Import that file through the vault's secure input facility as a pending
   version. Verify that version is recoverable independently before continuing.
2. Pause reconnects, drain all clients for that role, close pools and stop new
   jobs. A short maintenance window is expected. The command refuses existing
   sessions but cannot prevent an uncoordinated client from reconnecting.
3. In a process holding only that role's current settings run
   `python -m dbops rotate runtime ABSOLUTE_PENDING_PATH`. Substitute
   `migration` or `backup` in a separate job. PostgreSQL receives a SCRAM
   verifier. A transaction lock serializes cooperating rotations. A fresh
   verified TLS connection must accept the new password and reject the old.
4. Promote the pending version, restart the relevant clients with fresh
   settings, verify readiness, Alembic current or a backup, then retire old
   versions and remove the staged file. Never print either value.
5. On a timeout or error, leave clients drained. The change may have committed.
   Retain both versions under vault controls. Check the pending version via an
   isolated fresh connection before deciding which version to promote. If the
   state is ambiguous, use the authorized DBA recovery procedure to set a fresh
   third credential. Do not automatically reactivate a potentially leaked value.
   During an incident, terminate residual sessions under DBA control.

### Back up the current identity database

Provision the backup login separately and grant only CONNECT to the database,
USAGE on public and SELECT on users, user_preferences, sessions, identity_tokens
and alembic_version. Restrict PUBLIC grants. Do not grant write access or
membership in either application role. Quiesce schema changes for the job.
Use a separately controlled age X25519 public recipient. The private identity
stays in the recovery vault. Verify access to it in a drill before relying on it.

~~~sh
python -m dbops backup /private/new-snapshot.dump.age --recipient PUBLIC_RECIPIENT
~~~

The job streams pg_dump custom format into age, omits session and token rows
and publishes a new file only on success. The destination must support hard
links. The password file for PostgreSQL tools is temporary and private. Record
the returned SHA-256 in a separate trusted, write-protected inventory with the
snapshot time, source, schema version, encryption key ID and storage reference.
Anyone with the public recipient can encrypt a file. Only restore artifacts
of trusted origin with independently recorded digests. Keep versioned encrypted
copies off-host, with access separation, durability checks and recovery keys
for every retained version.

### Recover into quarantine

1. Provision a fresh template0 database matching the recovery name rule on a
   segregated recovery server. Revoke PUBLIC database and schema rights.
   Grant only the recovery migrator CONNECT and public schema USAGE and CREATE.
   Precreate the restricted runtime role with schema USAGE and **no CONNECT**.
   Keep the network closed to applications and other writers. Never restore
   over the source. Do not permit untrusted dumps to execute database code.
2. Obtain the authoritative, complete deletion journal from a trusted source
   outside the backup. Freeze concurrent changes or establish a verified
   cutoff and replay subsequent deletions before any release. Its private
   UTF-8 JSON file uses this format with actual deleted UUIDs where applicable.

~~~json
{"source":"whim_production","complete":true,"deleted":["00000000-0000-4000-8000-000000000001"]}
~~~

3. In a recovery-only process use the independent digest and the correct
   protected identity. Paths below are placeholders.

~~~sh
python -m dbops restore /private/snapshot.dump.age --sha256 TRUSTED_DIGEST --identity /vault/identity --journal /vault/deletions.json
~~~

4. Recover only to a clean target. The job verifies the digest and decrypts
   in memory before pg_restore. Restore uses one transaction. A second
   transaction verifies the schema, applies deletion cascades, clears sessions
   and tokens and replays the repository's runtime grants. **CONNECT stays
   disabled even on success.** If either stage fails, keep the target isolated,
   discard it through the approved DBA process and retry with a fresh target.
5. Before any separately authorized cutover reconcile row counts, restored
   identities, deletion coverage, password changes and security events since
   the backup. Lock affected accounts or require fresh password resets where
   necessary. Verify constraints, ownership, grants, schema, TLS and application
   behavior in isolation. Prepare a rollback target and obtain approval.
   This command never promotes a database or reopens traffic.

## Boundaries and scheduling

The current job supports the public identity schema at 0001_identity and
encrypted archives up to 64 MiB. It excludes global roles, configuration,
other schemas, WAL and point-in-time recovery. Change the scope and repeat
drills before adding business tables. The journal completeness flag is an
operator assertion. An authoritative deletion service still needs integration.

Connect a scheduler and vault only after environment approval. Define acceptable
data loss and recovery time, schedule backups accordingly and measure restore
times on representative data. The proposed rolling 30-day retention in
[DATA_PROTECTION.md](DATA_PROTECTION.md) needs owner approval. Keep deletion
records until all relevant backups expire. No automatic pruning, external
transfer, vault promotion, scheduled rotation or production cutover is enabled.

References include [pg_dump](https://www.postgresql.org/docs/17/app-pgdump.html),
[pg_restore](https://www.postgresql.org/docs/17/app-pgrestore.html),
[role changes](https://www.postgresql.org/docs/17/sql-alterrole.html),
[password files](https://www.postgresql.org/docs/17/libpq-pgpass.html) and
[age](https://github.com/FiloSottile/age).
