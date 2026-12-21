# Backend dependency maintenance (SR11)

CPython 3.12 is the supported and verified foundation target; the same
universal hash locks cover Linux and Windows runner dependency markers.
Do not assume other interpreter versions or platforms have been tested.

| Editable input | Generated lock | Purpose |
|---|---|---|
| `backend/requirements.in` | `backend/requirements.txt` | API, migrations and test dependencies |
| `backend/requirements-tools.in` | `backend/requirements-tools.txt` | Bandit and pip-audit, isolated from application |

## Install and verify

From the repository root, activate a fresh Python 3.12 virtual environment
and run:

```sh
python -m pip install --require-hashes --only-binary=:all: -r backend/requirements.txt
python -m pip check
cd backend
python -m pytest -v
```

The full database tests require a dedicated disposable foundation database
and the restricted runtime role. Follow [database security setup](DATABASE_SECURITY.md).
Without the database environment, the 18 PostgreSQL tests are skipped.

## Update dependencies intentionally

Use uv 0.13.15 (the resolver used for these locks) in a separate tooling
environment. From the root, edit the `.in` file first, then regenerate the
corresponding lock using the trusted package index:

```sh
uv pip compile backend/requirements.in --universal --python-version 3.12 --generate-hashes --output-file backend/requirements.txt
uv pip compile backend/requirements-tools.in --universal --python-version 3.12 --generate-hashes --output-file backend/requirements-tools.txt
```

Use `--upgrade` only for an intentional reviewed refresh. Never edit the hashes
by hand, disable hash verification, install unreviewed packages, or embed
private index URLs or credentials. Inspect the diff and confirm package
origin, supported Python version, dependency advisories and licenses.
Install both locks in clean, separate environments with `--require-hashes
--only-binary=:all:` and run `python -m pip check` for each.

The CI audit installs the same backend lock used by tests and audits the
installed package versions; it separately checks the scanner environment.
CI also tests both locks on Windows, runs Bandit's harmless synthetic
positive-control probe, and scans secrets with Gitleaks. Pytest treats
Python and Starlette deprecation warnings as errors; the TestClient now
uses the documented HTTPX2 path ([Starlette TestClient](https://www.starlette.io/testclient/)).
Do not silence a warning merely to make CI pass.

## Remaining production gates

Lock coverage here is backend development/test and Python security tooling,
not a runtime-only container. The development lock also pins pip itself because the initial CI run exposed advisories in the runner-seeded installer. Still pending: a runtime-only dependency
lock, frontend npm lock and CI build/audit, immutable container digests,
container/SBOM scanning, reviewed vulnerability-update workflow, required
main checks, and exact-tested-commit staging/release gates. Vulnerability
checks detect known advisories, not every possible security issue.
