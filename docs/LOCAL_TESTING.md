# Local monitoring and testing

From the repository root, ensure the private .env exists and run docker compose ps. Use docker compose up -d db if stopped. Never delete volumes to troubleshoot.

From backend with the virtual environment active, set `WHIM_ENV=development` (PowerShell: `$env:WHIM_ENV = "development"`; bash: `export WHIM_ENV=development`). Set the runtime environment variables by following [database security setup](DATABASE_SECURITY.md). The root .env is for local Compose; it is not automatically loaded by Python. Then:
- python -m pip install --require-hashes --only-binary=:all: -r requirements.txt
- python -m pytest -q
- python -m uvicorn app.main:app --reload

Open http://127.0.0.1:8000/docs and execute GET /api/v1/health (liveness) and GET /api/v1/ready (database readiness). Expected HTTP 200 for both when healthy. Readiness returns 503 when the database is unavailable, without connection details. Unit tests mock the database; the live readiness endpoint exercises the real connection.

In a second terminal from the root, docker compose logs --tail 50 db shows database logs. In DBeaver, refresh the database navigator to inspect tables after migrations are implemented. Do not share credentials or unredacted logs.

The current compose volume is postgres_data; the earlier whim_db volume may still exist separately. Do not remove either without checking its contents and backing up needed data. Rotate the previously exposed development password using psql's interactive password command and update the private .env and DBeaver. The bootstrap role is not suitable for production application access.
