# P0 foundation acceptance and production gates

Reviewed 26 December 2026. Base: `2687fd800ac0d4124c8aa46ff8e42ac151438630`.
This is an integration of synthetic-data foundation work only. P1 identity,
virtual vault and commerce are intentionally not introduced. Public registration,
real credentials and deployment remain out of scope.

## Implementation and evidence

| Requirement | Implementation | Evidence and remaining acceptance |
|---|---|---|
| SR10: PostgreSQL TLS | `backend/acceptance/run_tls.py` checks both API and migration roles, trusted CA, wrong CA, hostname mismatch and both plaintext-rejection directions. | Previous fixture: 10/10 passed on PostgreSQL 16 and 17. New GitHub job must pass; actual staging DNS/CA/server policy is not verified. |
| SR10/SR14: Rotation | `backend/dbops` creates private candidates, restricts role credentials, refuses busy sessions, verifies new login and rejects retired password. | Previous disposable drill passed. Secret-manager pending-version, pool drain, promotion, restart and failure alert orchestration must be integrated with approved provider. |
| SR10/SR12: Backup and recovery | Read-only backup role; encrypted logical dump; pinned digest; quarantined restore with deletion journal, revoked sessions/tokens and checked grants. | Previous disposable drill passed. Actual retention, independently maintained deletion journal, encrypted storage, restoration, recovery objectives and key management need staging approval. |
| SR11: Runtime lock | Runtime-only dependency input and hash lock, constrained to development lock. | Fresh clean Python 3.12 install, pip check and runtime application import passed. No pytest, HTTPX2 or scanner packages in runtime environment; live local Uvicorn health request passed. |
| SR11: Frontend | Committed npm lock; locked install, audit and TypeScript/Vite build in CI. | Fresh Node 24 clean installation and build passed; npm audit reported zero known vulnerabilities. |
| SR11: Image/SBOM | Non-root, separate build stage; allowlisted context; CI resolves candidate base digest, builds, checks isolated read-only container, generates CycloneDX SBOM and scans image. | CI built and smoke-tested a candidate; the private production-mode rehearsal passed. Full-inventory candidate run 51931177311 passed the high/critical scan. Fresh HEAD checks, protected merge, approved release digest and registry publish remain gated. |
| SR11: Required checks | Eight CI jobs with read-only contents permissions; new runtime/DB/frontend gates. | PR #3 exercises all eight jobs. Owner approved temporary branches and required checks; all eight jobs passed on candidate 9762a2f. Repository protection and fresh exact-HEAD checks are still required. |

### Test provenance

The TLS and recovery packages retrieved from the owner's saved files were
previously reviewed on the same baseline. Both patch digests matched their
manifest; both applied with `git apply --check --whitespace=error`.
All 54 baseline file hashes matched GitHub, and the reconstructed tree matched
`bf8f4fee8ba07c7d5f5d32d3bdbda82f1c93a500`.

Historical recovery-package results: 115 backend tests passed with PostgreSQL
16; Alembic reported no schema drift; TLS recheck 10/10; rotation/recovery
drills succeeded on PostgreSQL 16 and 17, including wrong-key, tamper,
privilege, nonempty target and deletion-replay controls.

Fresh workspace results: 97 backend tests passed, 18 PostgreSQL tests skipped;
development/runtime/scanner `pip check` and `pip-audit` passed; Bandit
reported 0 medium/high and 5 low findings (no suppressed findings). The low
findings are B404/B603 warnings for maintenance subprocess calls; reviewed
argument arrays use fixed tool names resolved from a trusted operator PATH,
no shell expansion, validated recipient/role/target and private credential
files. Treat trusted PATH and approved maintenance execution as prerequisites.
Node 24 locked install, production build and npm audit succeeded. There
was no local Docker or PostgreSQL server available in this workspace.
Historical evidence does not replace the new CI run.

## First integrated CI run

[Run 51925363403](https://github.com/11erorr583/whim-cart-dream/actions/runs/51925363403)
on commit `1ae6b84a54aa9f4a4c982af3ceff464ab6c006d2`: **7/8 jobs passed**.
Linux full suite 115 passed; Windows 97 passed; TLS 10/10; encrypted
recovery drill passed. Frontend, dependency, static-security and secret
scanning jobs passed. The image built, non-root isolated health and package
checks passed, and SBOM was generated. However the Trivy gate failed, as designed.

The exact candidate Python base digest was
`python@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76`.
The [image evidence artifact](https://github.com/11erorr583/whim-cart-dream/actions/runs/51925363403/artifacts/17902509562)
records **54 high / 0 critical findings** (53 Debian OS findings without
a listed fixed version and CVE-2025-47273 in inherited setuptools 70.3.0,
fixed upstream in 78.1.1). These are scanner findings, not verified
exploitable application vulnerabilities.

The follow-up candidate removes setuptools from the shared base before
wheel-only install and smoke-tests its absence, and updates the scanner
to the verified Trivy v0.77.0 release. A cross-platform locked wheel download
check for the Alpine alternative failed for pydantic-core 2.50.5; do not
silently change the ABI or loosen locks. No finding is suppressed.
[Follow-up run 51925690315](https://github.com/11erorr583/whim-cart-dream/actions/runs/51925690315)
also passed 7/8 jobs. The gate still reported 54 high / 0 critical findings:
removing installed setuptools did not remove the copy inventoried in pip's
vendored library SBOM. The new candidate uses a separate locked installer in
the build stage and a supported Ubuntu 24.04 Python runtime. No vulnerabilities are ignored;
CI verifies the OS and application inventory. The first Ubuntu candidate
([run 51930971252](https://github.com/11erorr583/whim-cart-dream/actions/runs/51930971252))
passed the private production-mode container rehearsal and seven jobs, but
the SBOM lacked Ubuntu package inventory despite recognizing the OS.
The coverage gate correctly failed before vulnerability scanning. Trivy
does not currently reliably inventory native Chisel manifests; rather
than claiming a false clean scan, the replacement uses Ubuntu 24.04 with
its complete dpkg metadata and security updates.
**Verified full-inventory candidate:** [run 51931177311](https://github.com/11erorr583/whim-cart-dream/actions/runs/51931177311)
on `9762a2fc959a0e243f25fbb0b4280a16b00eb6d6` passed **all eight jobs**.
The Linux suite passed 115 tests, Windows passed 97, PostgreSQL TLS passed
10/10, rotation and recovery succeeded, and the production-mode internal
Docker staging rehearsal passed. The SBOM contains 105 Ubuntu OS packages
and 22 Python library packages. Trivy reported zero high and zero critical
findings with unfixed findings included; no advisory was suppressed.
[Download scan and SBOM evidence](https://github.com/11erorr583/whim-cart-dream/actions/runs/51931177311/artifacts/17905084868).

Recorded builder digest:
`python@sha256:632b142d1919e68b62ff253ce73cec78dc0ea7ae7809f096f50e36311ac3d0b2`.
Recorded runtime base:
`ubuntu@sha256:541f4bc68ba6724c7bbf055e3f8e9fd1be134f690a5521a22e7904249ed82f09`.
Candidate image ID:
`sha256:6c664e0e283d0ad35a174412f0acf48bb7e2b939fa41e99c65b88e62ba3f345b`.
This is an inspected local CI image ID, not a published registry digest.
APT updates resolve at build time; a future build may differ. The image to
be released must have its own scan and immutable digest. A zero-finding
gate is not a guarantee of no vulnerabilities.

The documentation update must pass all eight checks at its new PR HEAD
before the owner merges it.
See [private staging and release controls](STAGING_RELEASE.md) for the
free-only disposable rehearsal and remaining persistent staging gates.

## Reproduce the checks

On a trusted Linux or Windows computer, use Python 3.12, Node 24 and the
instructions in [DEPENDENCIES.md](DEPENDENCIES.md). In backend after activating
the locked development environment:

```sh
python -m pytest -q
python -m acceptance.run_tls
python -m acceptance.run_recovery
```

The last two commands require local PostgreSQL 16/17 binaries, OpenSSL and age
on PATH. They create and remove disposable loopback fixtures; they accept no
external database targets. See [TLS acceptance](POSTGRES_TLS_ACCEPTANCE.md)
and [operations guide](DATABASE_OPERATIONS.md) for prerequisites and safety.
Use synthetic data only.

The candidate container workflow is intentionally non-deploying. If Docker
is available, select independently reviewed builder and runtime digests,
build `docker build --build-arg PYTHON_BUILDER=python@sha256:<approved-builder> --build-arg PYTHON_RUNTIME=ubuntu@sha256:<approved-runtime> -t whim-foundation:ci backend`
and run isolated health and dependency checks. Do not pass secrets or publish
a candidate merely because it builds.

## Stop gates before P0 completion

- [x] PR #3 exact HEAD and merged main `257a87d` passed all eight checks. [Merged-main run 51947417248](https://github.com/11erorr583/whim-cart-dream/actions/runs/51947417248); review every subsequent revision.
- [ ] Owner approved free-only budget, no paid services or billing setup.
  Select and approve actual hosting, geographic/data boundaries and staging
  scope. Establish dedicated private PostgreSQL, separate roles, TLS with
  real trusted CA/hostname, encrypted storage and restricted networking.
- [ ] Configure scoped secret manager, rotation orchestration, backup schedule,
  encryption key custody, retention and deletion-journal procedure. Run the
  actual staged rotation and restore in an approved maintenance window.
- [ ] Record approved immutable release base and final image digests; review
  SBOM and image scans. No production registry or release is configured here.
- [x] Owner created main protection; GitHub branch metadata confirmed all eight required checks with enforcement for everyone. PR #3 merged after green CI. Detailed strict/no-bypass options are owner-managed, not independently readable through the integration.
- [ ] Review threat model and data inventory, and verify the exact resulting
  foundation revision before promoting the local account prototype.

The new tests and runbooks are not a claim that production infrastructure has
been created, that a real backup has been taken, or that all P0 exit criteria
have passed.

Owner chose free local laptop staging on 26 December 2026. See [LOCAL_STAGING.md](LOCAL_STAGING.md) for the persistent staging kit and actual host acceptance gates. Automated rehearsal on a disposable runner is not persistent owner-host acceptance.
