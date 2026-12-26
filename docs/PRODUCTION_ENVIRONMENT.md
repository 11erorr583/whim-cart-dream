# Production environment policy (SR10)

Production configuration fails closed before the FastAPI application serves
requests. The FastAPI lifespan handler validates runtime settings; Alembic
uses the same validator before constructing its online migration engine.
Invalid settings raise a safe error naming the rule/variable only, without
echoing credential values. A configuration check does not connect to a real
database; database availability remains a readiness check.

## Choose the environment explicitly

| `WHIM_ENV` | Behaviour |
|---|---|
| `development` | Local Compose, defaults for host/port, and development credentials permitted; readiness checks DB when requested. Not for deployment. |
| `test` | Disposable CI or local test-only configuration. |
| `production` | No host/port defaults or development database/role credentials; validates all required fields. |
| Missing, blank or other value | Startup and online migration fail. |

Do not use the root `.env` or `.env.example` in production. The template
contains settings for multiple local processes. Python reads its own
process environment; the Compose file does not automatically export it to
the backend. Production deployment must explicitly set `WHIM_ENV=production`
in each process, not rely on operator detection or a default. Use a hosting
secrets manager with scoped injection; never commit real credentials,
pass secrets on the command line, print environment dumps, or copy secret
values into screenshots, CI logs or browser configuration.

## Required production variables

Set these independently for the API and the migration job.

| API process | Online migration process | Requirement |
|---|---|---|
| `WHIM_ENV` | `WHIM_ENV` | `production` |
| `APP_DB_NAME` | `MIGRATION_DB_NAME` | `whim_production` (dedicated production database; NOT `whim_foundation`) |
| `APP_DB_USER` | `MIGRATION_DB_USER` | `whim_runtime` / `whim_migrator` respectively |
| `APP_DB_PASSWORD` | `MIGRATION_DB_PASSWORD` | Distinct machine-generated secrets from secret manager, at least 32 characters, reject known placeholders, obvious repetitions and CI/development values |
| `APP_DB_HOST` | `MIGRATION_DB_HOST` | Explicit DB DNS name or IP; no localhost/loopback, unspecified address, local socket, URL or multi-host list |
| `APP_DB_PORT` | `MIGRATION_DB_PORT` | Explicit valid port 1–65535 (often 5432) |
| `APP_DB_SSLMODE` | `MIGRATION_DB_SSLMODE` | `verify-full` |
| `APP_DB_SSLROOTCERT` | `MIGRATION_DB_SSLROOTCERT` | Absolute path to the readable, nonempty trusted CA bundle mounted into the process |

The chosen database name and role names enforce separation from the
existing local schema. Production infrastructure must provision these
names and actual least-privilege PostgreSQL roles, not just rename a
development database. A valid role name does not prove server-side
privileges; a valid-looking host does not prove private networking.
The password checks reject obvious substitutions but cannot prove entropy
or uniqueness. Generate each credential independently using the hosting
secret manager/CSPRNG, protect it and rotate on exposure. If a platform has
a different required DB name, review and adapt the explicit production
policy rather than relaxing the check to accept development names.

The API must **not** receive migration or administrator credentials. The
migration job must **not** receive runtime or administrator credentials.
Both reject a nonempty `POSTGRES_PASSWORD`, `POSTGRES_PASSWORD_FILE`,
the other role's password or password-file variable, `DATABASE_URL`,
and `PG*` overrides. Only one role-specific set is injected. Do not
provide the development Compose administrator environment to the app.
The API never needs a database superuser password. Authentication/session
secrets will be introduced and validated when those features exist;
no unused secrets have been invented here.

SQLAlchemy uses separate URL components and hides SQL parameter values;
the production psycopg connection requires TLS certificate and hostname
verification, with `gssencmode=disable` to ensure the TLS policy is used.
The CA path check does not validate the certificate chain until a real
connection. Configure the trusted CA, certificate hostname, private
network and server-side encryption policy in staging, then test successful
TLS and rejection of the wrong CA, hostname and plaintext-only server.
Run the [disposable PostgreSQL TLS checks](POSTGRES_TLS_ACCEPTANCE.md)
to exercise both client paths locally. Keep independent staging verification
as a release gate.

## Launch procedure — after production provisioning and approval

From the backend environment, using the installed locked dependencies,
inject **only** the runtime variables above and start with lifespan enabled:

```sh
python -m uvicorn app.main:app --lifespan on
```

Do not disable lifespan or enable reload/debug in production. The code
sets FastAPI debug off. The deployment must place the API behind the
approved TLS reverse proxy; this command alone is not a public deployment.
Run `python -m alembic upgrade head` only in the isolated approved
migration process with its own production variables, not in the API
process. Local role bootstrap SQL is not a production deployment script.
For planned secret rotation, rotate server credentials and secret-manager
references then restart the affected process/connection pool under an
approved rollout and verify readiness. Never weaken the validation to
troubleshoot.

## Verification

From backend:

```sh
python -m pytest -v tests/test_config.py tests/test_health.py tests/test_readiness.py
```

These tests verify missing/unknown mode, missing variables, wrong roles,
development database names, insecure passwords and hosts, invalid ports,
foreign credentials, libpq overrides, TLS policy and CA path requirements,
startup rejection in an actual Uvicorn subprocess, secret-free diagnostics,
and valid synthetic API/migration configuration with no live database.
CI executes the new tests on Linux and Windows alongside existing checks.
No real production values are necessary.

**Status:** code-level startup/configuration policy implemented. Actual
production database and CA, staging and production TLS verification, server-side
network and privileges, secret-manager integration, automated rotation,
backup/restore, and deployment approval remain pending.

References: [FastAPI lifespan](https://fastapi.tiangolo.com/advanced/lifespan/),
[PostgreSQL libpq SSL](https://www.postgresql.org/docs/current/libpq-ssl.html),
[OWASP secrets management](https://cheatsheetseries.owasp.org/cheatsheets/Secrets_Management_Cheat_Sheet.html).
