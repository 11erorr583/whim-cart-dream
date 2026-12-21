# Database security — SR10

Status: implementation and constraint tests committed. Backend CI success was reported for commit 970c516; local execution and full acceptance verification remain pending.

## Local Windows setup

From the repository root, run `docker compose up -d db`. Use a fresh development database named whim_foundation; existing databases are not migrated or deleted by this procedure.

Copy and run the role bootstrap script interactively (once only; if roles already exist, inspect them before continuing):

```powershell
docker compose cp backend/sql/bootstrap_roles.sql db:/tmp/bootstrap_roles.sql
docker compose exec db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -f /tmp/bootstrap_roles.sql'
```

Enter distinct strong passwords at the prompts. In a dedicated PowerShell terminal:

```powershell
cd backend
.\.venv\Scripts\Activate.ps1
python -m pip install --require-hashes --only-binary=:all: -r requirements.txt
$env:WHIM_ENV = "development"
$env:MIGRATION_DB_NAME = "whim_foundation"
$env:MIGRATION_DB_USER = "whim_migrator"
$env:MIGRATION_DB_PASSWORD = [System.Net.NetworkCredential]::new("", (Read-Host "Migration password" -AsSecureString)).Password
python -m alembic upgrade head
python -m alembic current
python -m alembic check
Remove-Item Env:MIGRATION_DB_PASSWORD
```

Close the migration terminal. From the root, apply the runtime grants as administrator:

```powershell
docker compose cp backend/sql/grant_runtime.sql db:/tmp/grant_runtime.sql
docker compose exec db sh -c 'psql -U "$POSTGRES_USER" -d whim_foundation -f /tmp/grant_runtime.sql'
```

In a new terminal, from backend with the virtual environment active:

```powershell
$env:WHIM_ENV = "development"
$env:APP_DB_NAME = "whim_foundation"
$env:APP_DB_USER = "whim_runtime"
$env:APP_DB_PASSWORD = [System.Net.NetworkCredential]::new("", (Read-Host "Runtime password" -AsSecureString)).Password
python -m pytest -v
python -m uvicorn app.main:app --reload
```

Host and port default to 127.0.0.1 and 5432. DBeaver: create a PostgreSQL connection with that host/port, database whim_foundation, and the runtime username/password. Check SELECT current_user, current_database(). Verify /api/v1/ready returns success. Remove the runtime password environment variable when finished.

## Acceptance evidence

- [ ] Migration reaches head and metadata check passes.
- [ ] Eight permission tests pass (not skipped); baseline tests pass.
- [ ] Runtime cannot create/alter tables, change user roles, delete users, assume migrator or read migration history.
- [ ] Runtime can read the required tables; test synthetic inserts and constraint failures before authentication.
- [ ] No secrets in Git, logs, screenshots or API errors.
- [ ] Use synthetic data only; no real payment or phone data.
- [ ] Verify local-only port binding and readiness failure on database outage.

Record redacted outputs, date and commit SHA. Never resolve permission errors by granting superuser. If connection fails, check Docker status, credentials and environment variables in the same terminal. If migration fails, stop before applying grants.

## Production configuration

The API and Alembic now validate an explicit environment and separate process credentials. Follow [production environment policy](PRODUCTION_ENVIRONMENT.md) for the fail-closed rules. These local bootstrap scripts are not production provisioning scripts. Actual production TLS connectivity and server-side roles still require staging verification.

## Limitations

Column grants must be reconciled with future ORM writes. Runtime can access multiple users' records; application authorization and privacy lifecycle are still pending. Hash-only storage requires service enforcement. Cluster-wide database isolation, production TLS, secret rotation, backup recovery, production security gates remain pending. No business logic should be introduced until foundation checks pass.
