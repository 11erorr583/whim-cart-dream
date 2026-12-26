# Whim Cart Dream

Clean rebuild of an immersive simulated retail platform. No real purchases,
money or deliveries. This is a foundation, not a completed mall.

**Track development:** [Project status, PRD alignment and pending tasks](README-PROJECT-STATUS.md).

## Local development

Use CPython 3.12 (the locked and CI-tested version), Node 22+ and Docker
for the local PostgreSQL database.

1. Create a private `.env` from `.env.example`, choose distinct strong database passwords, and run `docker compose up -d db`.
2. In `backend`, run `python -m venv .venv`, activate it, then `python -m pip install --require-hashes --only-binary=:all: -r requirements.txt` and `python -m pip check`.
3. Follow [database security setup](docs/DATABASE_SECURITY.md) to create the separate migration/runtime roles, apply migrations and grants, and set the runtime environment variables. Do not use the administrator account for the API.
4. In the backend terminal set `WHIM_ENV=development` (PowerShell: `$env:WHIM_ENV = "development"`; bash: `export WHIM_ENV=development`), then run `python -m uvicorn app.main:app --reload`.
5. In `frontend`, run `npm ci --ignore-scripts` and `npm run dev`. Vite proxies /api to port 8000.
6. From `backend`, run `python -m pytest -v`; frontend build: `npm run build` from `frontend`.

The health endpoint checks liveness; readiness checks PostgreSQL.
Identity tables exist, but registration, authentication, vault, commerce,
3D assets, sound and calls are not implemented.

See [production environment policy](docs/PRODUCTION_ENVIRONMENT.md), [dependency maintenance](docs/DEPENDENCIES.md), [roadmap](docs/ROADMAP.md),
[requirements](docs/SRS.md) and [rebuild decisions](docs/REBUILD.md).
See [P0 acceptance and remaining production gates](docs/P0_ACCEPTANCE.md),
[PostgreSQL TLS checks](docs/POSTGRES_TLS_ACCEPTANCE.md), and
[database operations](docs/DATABASE_OPERATIONS.md).
No public production deployment or registration until release gates pass.
