# Backend dependency maintenance (SR11)

CPython 3.12 is the supported and verified foundation target; the same
universal hash locks cover Linux and Windows runner dependency markers.
Do not assume other interpreter versions or platforms have been tested.

| Editable input | Generated lock | Purpose |
|---|---|---|
| `backend/requirements.in` | `backend/requirements.txt` | API, migrations and test dependencies |
| `backend/requirements-runtime.in` | `backend/requirements-runtime.txt` | API and migrations only (no test/scanner dependencies) |
| `backend/requirements-installer.in` | `backend/requirements-installer.txt` | Locked build-stage pip only; absent from runtime image |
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
uv pip compile backend/requirements-runtime.in --constraint backend/requirements.txt --universal --python-version 3.12 --generate-hashes --output-file backend/requirements-runtime.txt
uv pip compile backend/requirements-installer.in --constraint backend/requirements.txt --universal --python-version 3.12 --generate-hashes --output-file backend/requirements-installer.txt
uv pip compile backend/requirements-tools.in --universal --python-version 3.12 --generate-hashes --output-file backend/requirements-tools.txt
```

Use `--upgrade` only for an intentional reviewed refresh. Never edit the hashes
by hand, disable hash verification, install unreviewed packages, or embed
private index URLs or credentials. Inspect the diff and confirm package
origin, supported Python version, dependency advisories and licenses.
Install the development, runtime and tool locks in clean, separate environments with `--require-hashes
--only-binary=:all:` and run `python -m pip check` for each.

The CI audit installs the same backend lock used by tests and audits the
installed package versions; it separately checks the runtime-only and scanner environments.
CI also tests the development and scanner locks on Windows, runs Bandit's harmless synthetic
positive-control probe, and scans secrets with Gitleaks. Pytest treats
Python and Starlette deprecation warnings as errors; the TestClient now
uses the documented HTTPX2 path ([Starlette TestClient](https://www.starlette.io/testclient/)).
Do not silence a warning merely to make CI pass.

## Frontend and runtime image

Use Node 24 for CI. From frontend, run `npm ci --ignore-scripts`,
`npm audit --audit-level=moderate` and `npm run build`. The committed
lock records the resolved packages and integrity hashes. Update it deliberately
with `npm install --package-lock-only --ignore-scripts`, review the diff, then
repeat the locked install, audit and build. Do not run `npm audit fix --force`
or suppress advisories to make a gate pass.

The runtime Dockerfile uses the runtime-only lock and requires a base reference.
CI resolves both the official Python 3.12 Bookworm builder and Canonical
Ubuntu 24.04 LTS base to registry digests before building; the latter installs
its maintained CPython 3.12 packages and retains the full OS package database. The
installer and its vendored dependencies remain outside the runtime, then CI smoke-tests the image without a network as a non-root user, rehearses production-mode TLS on a private network, generates
a CycloneDX SBOM with OS and application package coverage and blocks high/critical vulnerabilities without ignoring
unfixed findings. No candidate is published or deployed. Review the recorded
base digest, scan results and SBOM before approving a release; retain the approved
base and final registry digest for the exact released image.

## Remaining production gates

Full-inventory candidate CI passed on 9762a2f; each new HEAD still requires fresh successful remote execution. Windows runtime-lock
installation is not yet separately verified. Remaining gates include the
approved immutable release digest, reviewed vulnerability-update workflow,
required main checks, and exact-tested-commit staging/release gates.
Vulnerability checks identify known advisories, not every possible security issue.
