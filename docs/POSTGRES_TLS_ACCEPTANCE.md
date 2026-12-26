# PostgreSQL TLS acceptance for SR10

Run this opt-in suite from a trusted checkout on a private workstation or an
isolated runner. It starts its own temporary PostgreSQL server. It needs no
running database, Docker, hosting account, real credentials or customer data.
Keep the existing development database and its configuration untouched.

## Windows PowerShell

Use a standard, non-administrator account with a private local TEMP directory.
Install 64-bit Python 3.12 with the Python launcher, PostgreSQL 16 or 17 server
tools built with SSL, and OpenSSL 3.x. A running Windows service is unnecessary.
Open PowerShell at the repository root. Adjust the two bin directories for your
installation. The OpenSSL example uses Git for Windows. Check that the selected
OpenSSL is version 3 and all three PostgreSQL tools have the same major version.

~~~powershell
$ErrorActionPreference = "Stop"
$pgBin = "C:\Program Files\PostgreSQL\16\bin"
$sslBin = "C:\Program Files\Git\usr\bin"
$env:Path = "$pgBin;$sslBin;$env:Path"
Get-Command initdb, pg_ctl, postgres, openssl | Select-Object Name, Source
initdb --version
pg_ctl --version
postgres --version
openssl version
py -3.12 --version
~~~

Create an isolated Python environment and run the checks. This uses the
repository's hash-locked application dependencies. The temporary Python
environment is separate from the disposable server and can be reused.

~~~powershell
$ErrorActionPreference = "Stop"
$venv = Join-Path $env:TEMP ("whim-venv-" + [guid]::NewGuid().ToString("N"))
py -3.12 -m venv $venv
if ($LASTEXITCODE -ne 0) { throw "Could not create the Python environment" }
$python = Join-Path $venv "Scripts\python.exe"
& $python -m pip install --require-hashes --only-binary=:all: -r .\backend\requirements.txt
if ($LASTEXITCODE -ne 0) { throw "Locked installation failed" }
& $python -m pip check
if ($LASTEXITCODE -ne 0) { throw "Dependency check failed" }
Push-Location .\backend
try {
    & $python -m acceptance.run_tls
    if ($LASTEXITCODE -ne 0) { throw "TLS suite failed" }
} finally { Pop-Location }
~~~

The last line should say **10/10 PostgreSQL TLS acceptance checks passed.**
For another run in the same terminal, repeat the block starting at
`Push-Location`. To remove the Python environment afterwards, check the
value of `$venv` and remove only that newly created directory.

## Linux

Use a non-root user and a fresh Python 3.12 virtual environment. From the
repository root, set the PostgreSQL bin path to match the installed version.

~~~sh
set -e
export PATH="/usr/lib/postgresql/16/bin:$PATH"
python -m pip install --require-hashes --only-binary=:all: -r backend/requirements.txt
python -m pip check
cd backend
python -m acceptance.run_tls
~~~

## What passes

Each row runs for both restricted roles in fresh subprocesses. The runner
returns a nonzero exit code on the first failure, including missing tools,
an unrelated connection error, a wrong response or failed cleanup. It is
separate from ordinary pytest collection and requires an explicit invocation.

| Case | Runtime through FastAPI readiness | Migration through online Alembic |
|---|---|---|
| Trusted CA and matching DNS SAN | HTTP 200, ready, encrypted session | Encrypted upgrade, revision matches head |
| Unrelated valid CA | HTTP 503 and certificate verification failure | Blocked by certificate verification |
| Wrong DNS name, same server and CA | HTTP 503 and hostname mismatch | Blocked by hostname verification |
| Client attempts plaintext on TLS server | Direct control receives explicit HBA rejection | Same rejection under the migrator identity |
| Server only offers plaintext | HTTP 503 and SSL unavailable | Blocked because SSL is unavailable |

The direct controls use psycopg with SSL disabled only on the disposable
loopback fixture. The first checks the server's explicit hostnossl rejection.
After a restart with SSL off, the second proves both logins work without TLS
and observes ssl=false before each real client refuses that same server.
A timeout, missing CA file, bad password or DNS failure cannot pass as an
expected TLS rejection.

## Isolation and evidence

- A fresh cluster listens only on IPv4 loopback at an ephemeral port. Unix
  sockets are disabled. A random cluster marker protects against the wrong
  instance. The synthetic database uses the policy-required name
  whim_production. No existing data directory is opened.
- OpenSSL creates two independent short-lived test authorities and a leaf
  certificate for postgres.whim.invalid. Private CA keys are discarded after
  signing. The initdb password file is removed before startup. The setup
  process creates two non-superuser logins with separate random SCRAM
  credentials. Only the migrator receives schema creation rights.
- Each client gets WHIM_ENV=production and one role's variables. The runner
  discards inherited database settings. A test-only SQLAlchemy event supplies
  libpq hostaddr=127.0.0.1 while preserving the engine's requested hostname,
  verify-full, CA and disabled GSS encryption. No DNS or hosts-file change is
  needed. The application and Alembic source are unchanged.
- On a successful connection the probe checks its own backend PID in
  pg_stat_ssl, the current role, database, cluster marker, TLS version and
  cipher. It rolls back this inspection transaction before handing the same
  connection to the application. The API runs in-process without an HTTP
  listener. Negative checks require the specific driver diagnostic.
- Tools and probes have timeouts. Output excludes driver errors, passwords,
  private keys and connection strings. Keep only the PASS lines, versions,
  revision, cleanup message and result. Never upload the temporary directory.
- Normal completion or a failed check stops the server and removes the
  cluster. If the process is forcibly killed or shutdown fails, identify the
  exact `whim-tls-*` directory in the private temp folder by its cluster_name
  in data/postgresql.auto.conf. Use pg_ctl status -D with that data directory,
  then pg_ctl stop -D with that directory and -m fast -w if still running.
  Confirm shutdown before removing only that fixture. Never use a wildcard
  deletion or target a service installation.

If setup fails, check binary versions and PATH, private temporary-directory
permissions, a non-admin account, and availability of a free loopback port.
For an unexpected rejection, check the system clock, the installed libpq
version and English diagnostic wording. Keep certificate verification enabled.

Local success covers these client paths and this server configuration.
Before release, separately verify the approved staging endpoint, DNS, CA
chain, network restrictions, deployed roles and server policy. Secret
management, rotation, recovery and deployment approval remain separate gates.

See the [production policy](PRODUCTION_ENVIRONMENT.md) and PostgreSQL's
[certificate verification](https://www.postgresql.org/docs/17/libpq-ssl.html),
[host and hostaddr](https://www.postgresql.org/docs/17/libpq-connect.html),
[HBA rules](https://www.postgresql.org/docs/17/auth-pg-hba-conf.html) and
[session statistics](https://www.postgresql.org/docs/17/monitoring-stats.html#MONITORING-PG-STAT-SSL-VIEW).
