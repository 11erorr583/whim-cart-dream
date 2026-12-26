# Whim Cart Dream — Project status and production roadmap

**Last reviewed:** 26 December 2026 (Pakistan time)
**Reviewed baseline:** [`2687fd8`](https://github.com/11erorr583/whim-cart-dream/commit/2687fd800ac0d4124c8aa46ff8e42ac151438630), main before P0 integration
**Verified foundation code revision:** [`9a0f6c6`](https://github.com/11erorr583/whim-cart-dream/commit/9a0f6c65030c51be43e7401c89a6eb6cbb9c7221), [CI run 50922984184](https://github.com/11erorr583/whim-cart-dream/actions/runs/50922984184) (all five jobs passed).  
**Current stage:** P0 — foundation hardening; checked [PR #3](https://github.com/11erorr583/whim-cart-dream/pull/3) for runtime image and private staging rehearsal, PR #3 merged; owner-host persistent infrastructure acceptance outstanding; **not production-ready**. See [P0 acceptance](docs/P0_ACCEPTANCE.md).

This is a living progress register, not a substitute for the requirements.
The product baseline is [ROADMAP.md](docs/ROADMAP.md) (product requirements)
and [SRS.md](docs/SRS.md) (FR01–FR18, NFR01–NFR10). There is no separate PRD
file on the reviewed main branch; these documents together serve as the
proposed PRD/SRS. [REBUILD.md](docs/REBUILD.md) supersedes the legacy
frontend-retention plan, and [SECURITY_REQUIREMENTS.md](docs/SECURITY_REQUIREMENTS.md)
(SR01–SR14) is mandatory. The product baseline is not yet a signed acceptance contract.

**Legend:** Verified = implemented and matching test evidence exists for the stated
revision; Partial = scaffold or incomplete acceptance; Pending = absent from
main or required evidence/decision outstanding. A passing check in one
environment is not proof of production readiness.

## 1. What is complete, and what is not?

| Component | Status | Evidence / unfinished work |
|---|---|---|
| FastAPI skeleton and health/readiness | Verified at baseline | [main.py](backend/app/main.py), [database.py](backend/app/database.py); health and readiness tests, including generic 503 response. |
| PostgreSQL local services | Verified at baseline CI | [compose.yaml](compose.yaml), PostgreSQL 16 CI service; development only, not a production server. |
| Identity schema and migrations | Verified at baseline CI | [models.py](backend/app/models.py), [0001_identity.py](backend/migrations/versions/0001_identity.py); users, sessions, identity tokens, preferences; Alembic drift check and 10 constraint tests. No authentication endpoints. |
| Least-privilege database roles | Verified at baseline CI; partial SR10 | [bootstrap](backend/sql/bootstrap_roles.sql), [runtime grants](backend/sql/grant_runtime.sql); 8 permission tests. Production isolation, TLS, backups and secrets remain pending. |
| Backend CI and security scans | Verified at code revision | All five latest jobs passed, including Windows installation, tests and both audits. First-run installer finding remediated. |
| Dependency hardening | Verified at code revision | [App lock](backend/requirements.txt), [tool lock](backend/requirements-tools.txt), [maintenance](docs/DEPENDENCIES.md); hash-locked installation and audits passed on Linux/Windows, 94 Linux and 76 Windows tests passed without deprecation warnings. |
| Production environment validation | Verified at code revision | [config.py](backend/app/config.py), [environment policy](docs/PRODUCTION_ENVIRONMENT.md), [test_config.py](backend/tests/test_config.py); explicit mode, isolated role credentials, safe startup diagnostics and mandatory verify-full client configuration; real TLS and infrastructure verification pending. |
| TLS, rotation and recovery | Partial — code and disposable-test evidence | [TLS suite](backend/acceptance/run_tls.py), [recovery drill](backend/acceptance/run_recovery.py), [operations](docs/DATABASE_OPERATIONS.md). Previous isolated PostgreSQL 16/17 drills passed; this revision needs fresh CI and staging checks. |
| Requirements and design | Partial | [SRS](docs/SRS.md), [architecture](docs/SYSTEM_ARCHITECTURE.md), [database architecture/ERD](docs/DATABASE_ARCHITECTURE.md), [stories](docs/USER_STORIES.md), [use cases](docs/USE_CASE_DIAGRAM.md), [threat model](docs/THREAT_MODEL.md), [data protection](docs/DATA_PROTECTION.md), [security policy](SECURITY.md). Designs exist; owner approvals and implementation evidence are not complete. |
| React frontend | Partial — landing only | [main.tsx](frontend/src/main.tsx), [package.json](frontend/package.json); calls health API, states simulation; npm lock, local clean install/build/audit now verified; CI execution, complete UI, accessibility and browser tests pending. |
| Authentication, authorization, privacy/account lifecycle | Pending | Schema is not login or authorization. No registration, reset, session issuance, account API or deletion/export implementation in main. The separately prepared local prototype is not part of P0. |
| Vault, catalog, cart, checkout, orders, refunds | Pending | No corresponding migrations, routes/services or tests in main. |
| 3D mall, audio, calls, wellness, worker | Pending | No modules or acceptance tests in main. |
| Release/staging/production | Pending | No deployed application or release workflow verified. |

## 2. Does the implementation follow the product requirements?

**Yes for the current foundation and core stack; no, the complete PRD is
not implemented or accepted.** This matrix tracks features from the SRS.

| SRS requirement | Module | Status and acceptance target |
|---|---|---|
| FR01 | Registration, login, logout, ownership | Partial schema only; secure auth with cross-account denial, recovery, verified email and session revocation. |
| FR02 | Persistent virtual vault and ledger | Pending; opening balance once, durable balance and history. |
| FR03–04 | Server-time accrual and voluntary streaks | Pending; offline accrual, bounded/capped calculation, replay/concurrency tests; no missed-day loss or rewards for time spent shopping. |
| FR05–06 | Catalog, variants, search, cart, wishlist | Pending; same persistent cart between 2D/3D; authorized access and validation. |
| FR07–09 | Quote, simulated checkout, refund, receipt and tracking | Pending; server-owned price, atomic order/debit, no overspending, retry-safe refund, durable timeline. |
| FR10 | Walkable 3D aisle and mall | Pending; one aisle for MVP, accessible 2D fallback, measured performance. |
| FR11 | Realistic opt-in spatial sounds | Pending; license manifest, user gesture, mute/volume, captions and reduced motion. |
| FR12 | In-app audible confirmation | Pending; transcript and accept/decline, failure does not block simulated order. |
| FR13 | Optional real phone call | Pending and gated; verified number, per-call consent, quiet hours, quota and approved provider/legal review. |
| FR14 | Neutral spending insights and optional goals/pause | Pending; no manipulative engagement incentives. |
| FR15 | Privacy and accessible alternatives | Partial design; account export/correction/deletion, retention, consent revocation and accessibility tests pending. |
| FR16 | Catalog/asset administration | Pending; separate authorized admin role, MFA and permission tests. |
| FR17 | Durable background jobs | Pending; outbox, leases, retries, deduplication and crash tests. |
| FR18 | Simulation disclosure and no real payment details | Partial: landing/health identify simulation; future balances, orders, calls and receipts need disclosure tests. |

The simulation must never accept real payment/card or shipping-address details,
dispatch physical goods, or claim clinically proven treatment. Real telephone
calls are disabled until their separate release gate. No advertising trackers,
sale of personal data, spend rewards, punitive streaks or compulsive-engagement
mechanics are allowed.

**Nonfunctional requirements:** NFR08 (maintainability) has partial CI,
migration and tests; NFR01 (security) and NFR06 (privacy) have partial design
and database controls. NFR02 integrity needs ledger/checkout; NFR03–04
performance and UX, NFR05 accessibility, NFR07 recovery/reliability, NFR09
cross-browser compatibility and NFR10 responsible design require implementation
and measured verification. Do not treat design documentation as passing tests.

## 3. Technology stack compliance

| Area | Required / selected stack | Actual implementation |
|---|---|---|
| Backend | Python 3.12+, FastAPI modular monolith | CPython 3.12 tested; FastAPI 0.168.4 locked; health/readiness only, future service/repository boundaries pending. |
| Database | PostgreSQL, SQLAlchemy 2, Alembic | PostgreSQL 16; SQLAlchemy 2.0.36, Alembic 1.20.1, psycopg 3.3.10 locked. Matches foundation architecture. |
| Validation/API | Pydantic, REST /api/v1, OpenAPI | FastAPI/Pydantic 2.14.4 locked; basic endpoints only. Typed business contracts pending. |
| Frontend | React, TypeScript, Vite | React 19 and TypeScript/Vite declared in package.json; npm lock and Linux build/audit verified locally; fresh CI pending. Legacy TanStack/Tailwind retention recommendation superseded by clean rebuild; React Query/client generation proposed, not implemented. |
| 3D / sound | Three.js, React Three Fiber, Drei, Web Audio | Planned; no dependencies or assets committed. |
| Background processing | Database-backed worker/outbox | Planned; Redis/Celery optional, not required now. |
| Voice | In-app voice; later approved provider adapter | No provider chosen, no real calls enabled. |
| DevSecOps | pytest, GitHub Actions, pip-audit, Bandit, Gitleaks, Docker | All five current jobs pass; new pytest 9.2.0, HTTPX2 2.18.1, pip-audit 2.10.1 and Bandit 1.9.4 locks; Windows job added. Frontend build/audit, PostgreSQL drills and candidate image/SBOM/scan jobs added; fresh CI and release automation pending. |
| Hosting | TLS edge, private PostgreSQL, separate staging/production | Design only; production host, secrets manager, backups and recovery not selected/verified. |

## 4. Security and privacy acceptance register

| Control | Status | Remaining evidence |
|---|---|---|
| SR01–SR03 Identity, ownership, secure secrets/cookies/CSRF | Pending (identity tables partial) | Argon2id, email verification, password reset, rate limits, admin MFA, cookie and origin/CSRF tests, deny-by-default ownership. |
| SR04 Input, injection, headers, cache | Partial | SQLAlchemy and readiness cache protection; request validation, strict schemas/limits, browser headers, TLS and negative API tests. |
| SR05–SR06 Ledger/accrual integrity | Pending | Atomicity, concurrency, uniqueness, policy caps and replay tests. |
| SR07–SR08 Calls/webhook safety | Pending | Consent, verified number, abuse limits, signed/deduplicated webhook and no ambiguous retries. |
| SR09 Asset safety | Pending | Licensing, provenance, origin allowlist, limits, integrity and malformed input tests. |
| SR10 Database/secrets | Partial | Role separation and fail-closed configuration verified at baseline; TLS/rotation/encrypted backup/quarantine restore code integrated with earlier disposable fixture evidence. Fresh CI and actual managed DB, network, encryption at rest, secret-manager orchestration and staging restore still pending. |
| SR11 Supply chain/release | Partial | Hashed Python development and scanner locks, pinned actions, minimum CI permission and scans; Windows/PostgreSQL verification complete for the code revision; frontend lock/build/audit and runtime-only lock locally verified; CI image build/scan/SBOM defined but execution pending; approved image digest, required checks and release gate pending. |
| SR12 Privacy lifecycle | Partial design | Synthetic test data, minimal scaffold; export, correction, deletion, consent withdrawal, retention and redacted telemetry tests. |
| SR13 Worker reliability | Pending | Bounded retries, lease/dedupe, account/ownership check and no PII in payloads. |
| SR14 Incident readiness | Partial design | [Incident response](docs/INCIDENT_RESPONSE.md); restricted audit logs, alerting, recovery and incident exercise pending. |

## 5. Ordered work queue

| Phase | Status | Next tasks / exit criteria |
|---|---|---|
| P0 Foundation | In progress | Original five-job CI verified. TLS/rotation/recovery implementation integrated; runtime-only lock and frontend npm lock/build/audit verified locally. Rerun all eight CI jobs, approve base/image digest, provision isolated staging DB/secret-manager/backup services, verify infrastructure and enforce required checks. Confirm threat model/data inventory before auth. |
| P1 Identity | Not started | Secure register, verify and recover; opaque sessions, logout/revocation, RBAC and owner-scoped queries; preference and account privacy endpoints; negative authorization and CSRF tests. |
| P2 Vault | Not started | Approve currency, virtual policy and caps; ledger migration and transactions, idempotent accrual, voluntary streaks; real Postgres concurrency and reconciliation tests. |
| P3 Commerce | Not started | Catalog/variants, cart/wishlist, server-owned quote, order/debit, cancellation/refund, receipt and tracking; integration and e2e tests. |
| P4 Retail UI | Scaffold only | Responsive 2D catalog, account, vault and order screens; keyboard, reduced motion, accessibility and simulation disclosures. |
| P5 3D | Not started | Licensed assets, realistic one-aisle vertical slice, shared cart and 2D fallback; device performance and accessibility tests. Full mall after MVP. |
| P6 Audio | Not started | Licensed sound library, opt-in spatial audio, mute/volume/captions. |
| P7 Calls | Not started | Durable jobs/outbox, in-app voice and transcripts; sandbox provider only if approved; consent and webhook tests. |
| P8 Wellness | Not started | Neutral insights, user-defined voluntary goals/pause, privacy-safe feedback. |
| P9 Release | Not started | Private staging, security scan and authorized penetration test, accessibility/load tests, backup restore, incident drill, exact-commit rollout and rollback; owner sign-off. |

PR #3 merged at `257a87d`; [main CI run 51947417248](https://github.com/11erorr583/whim-cart-dream/actions/runs/51947417248) passed all eight required checks. The owner configured required checks for protected main, and selected free local laptop staging. The next milestone is review and verification of the [local staging kit](docs/LOCAL_STAGING.md) on the actual encrypted host.
Provision staging infrastructure only on verified zero-cost infrastructure with owner-approved provider and data policy. Do not activate billing or a paid trial. The disposable private Docker rehearsal verifies the production-mode API, migrations and TLS without persistent hosting; see [staging and release controls](docs/STAGING_RELEASE.md). Do not enable public registration or production
business logic while foundation gates are open.

## 6. Verification history

- Baseline [CI run 49228623167](https://github.com/11erorr583/whim-cart-dream/actions/runs/49228623167):
  foundation, dependency audit, static-security and secret-scanning succeeded;
  25 tests passed, 1 Starlette TestClient deprecation warning; Alembic check
  reported no new upgrade operations. Evidence applies only to that revision.
- This update: two actual universal hash locks generated with uv 0.13.15;
  installed separately in clean Linux CPython 3.12.16 virtual environments
  using pip hash/wheel enforcement. Both pip checks passed; both installed-version
  audits reported no known vulnerabilities. Bandit reported no findings in
  app/migrations and detected the isolated synthetic unsafe-code probe.
  Seven database-independent tests passed with no deprecation warnings;
  18 PostgreSQL tests skipped locally because no test DB was available.
- The new CI adds Windows lock installation, unit tests and audits.
  First locked [CI run 50920286174](https://github.com/11erorr583/whim-cart-dream/actions/runs/50920286174) passed all 25 Linux foundation tests without deprecation warnings, schema drift, Bandit, and Gitleaks. The dependency audit detected advisories in the virtual environment's seeded pip 25.0.1 (including PYSEC-2026-3721); the follow-up pins pip 26.3.1 in the development lock without suppressing advisories.
- Follow-up [CI run 50920544010](https://github.com/11erorr583/whim-cart-dream/actions/runs/50920544010) for code revision `5ca6c4a`: **all five jobs passed**. Linux: 25 passed with no skips or deprecation warnings, Alembic no drift. Windows: seven unit tests passed, both locks installed and audited. Dependency audits on both platforms reported no known vulnerabilities; Bandit and Gitleaks passed, including synthetic probes. This status-only documentation update records that evidence; future code changes require a fresh green run.
- Production environment policy: added fail-closed runtime/migration configuration, no secret values in diagnostics, isolated credentials and mandatory verify-full TLS settings. Local Linux: 76 unit tests passed (including 69 new configuration tests), 18 database tests skipped because a PostgreSQL service was not available locally. [CI run 50922984184](https://github.com/11erorr583/whim-cart-dream/actions/runs/50922984184) passed all five jobs on code revision `9a0f6c6`: 94 Linux tests (including all 18 real PostgreSQL tests), 76 Windows unit tests, no deprecation warning or migration drift; dependency audits, Bandit and Gitleaks passed. No production secrets provisioned or real production TLS handshake verified. This documentation-only update records that evidence.
- 26 December integration: the exact previously tested TLS and recovery patches
  applied cleanly to a byte-for-byte reconstruction of `2687fd8`. Previous
  disposable PostgreSQL 16/17 results are preserved as historical evidence.
  Fresh local regression: 97 passed and 18 skipped (no PostgreSQL server).
  Separate hash-locked development, runtime and scanner installs passed pip
  check and pip-audit; Bandit found no medium/high issues in application,
  migrations and maintenance code (5 low subprocess findings; see [P0 acceptance](docs/P0_ACCEPTANCE.md)). Runtime-only Uvicorn health check passed. Locked frontend install,
  TypeScript/Vite build and npm audit passed (0 known vulnerabilities).
  Docker/real PostgreSQL tests could not run in the local workspace.
- Integrated CI [run 51925363403](https://github.com/11erorr583/whim-cart-dream/actions/runs/51925363403)
  passed seven of eight jobs: 115 Linux and 97 Windows tests, TLS 10/10,
  rotation/recovery, frontend, dependency audit, static and secret scanning.
  Candidate image built, isolated smoke test passed, SBOM generated, but
  image scan blocked release (53 OS and one inherited setuptools high
  findings, zero critical; OS fixes not listed). Follow-up removes unused
  setuptools and updates Trivy; fresh CI needed. See [P0 acceptance](docs/P0_ACCEPTANCE.md).
- [PR #3 first run 51930971252](https://github.com/11erorr583/whim-cart-dream/actions/runs/51930971252) passed seven jobs and the candidate image
  build, no-pip non-root smoke test and isolated production-mode TLS/migration/readiness
  rehearsal. The SBOM OS coverage check failed because Trivy does not recognize
  the Chisel inventory. The replacement Ubuntu runtime retains the whole package
  database. [Run 51931177311](https://github.com/11erorr583/whim-cart-dream/actions/runs/51931177311)
  on `9762a2f` passed all eight jobs, 115 Linux and 97 Windows tests, TLS 10/10,
  encrypted recovery, production-mode rehearsal and scan of the full OS and
  Python inventory with 0 HIGH/CRITICAL findings and no suppressed advisories.
  See [evidence](docs/P0_ACCEPTANCE.md). The subsequent documentation revision
  needs fresh exact-HEAD checks; this is not a persistent deployment.
- No deep security scan, public deployment or production acceptance has been
  verified by this integration.

## 7. Decisions needed before release

The owner approved temporary reviewed branches with required CI checks and free-only hosting (no billing setup) on 26 December 2026. Actual staging host, data boundaries and branch-protection settings still need verification. Owner approval is needed for currency/budget/streak amounts and caps,
retention and privacy notice, target devices and accessibility targets,
asset licensing/budget, hosting/database/backup budget, pilot scope and
optional telephone provider/region/quota. Provisional amounts in the SRS
are examples, not approved pricing or financial claims.

Maintain this register after each milestone: note the exact commit, date,
test run/results, remaining risks and owner approvals. Never paste real
credentials, phone numbers, private customer data or unredacted scan logs
into the public repository.
