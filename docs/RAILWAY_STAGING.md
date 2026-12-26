# Private Railway staging — synthetic data only

The owner elected online staging instead of running the local Docker kit.
Use the private `whim-cart-dream-staging` project and its `staging`
environment, with the provider's free-only usage allowance. Never enter
payment details or enable upgrades. Current configured region is Amsterdam
(`ams`); provider-managed encryption at rest is not independent key custody.
The platform may sleep or stop services when the quota is exhausted.
This is not always-on production or a public app deployment.

## Service boundaries

- `postgres-private`: custom PostgreSQL 16 image; one 500 MB persistent
  volume at `/var/lib/postgresql/data`. Protected local socket for the
  administrator, remote admin disabled, TLS 1.2+, SCRAM. Only synthetic data.
- `schema-migration`: separate one-shot process using only
  `MIGRATION_DB_*`; applies Alembic and grants table-level runtime and
  read-only backup privileges. Restart disabled.
- `whim-api`: non-root production-mode runtime with only `APP_DB_*`,
  verified TLS, binds the private DNS address. No public domain or TCP proxy.
- Service-scope credentials injected by Railway. The database bootstrap
  authority receives separate generated initial role credentials and TLS
  key; the other services never receive them. Generate CA and server
  certificate for the actual private hostname outside the repository. The
  server key is scoped to the DB service and only the public CA is provided
  to application/migrator. Do not put secrets in shell history, GitHub,
  shared variables or diagnostic output.
- Bind an initial persistent volume before starting PostgreSQL. A partially
  initialized volume fails closed; do not auto-wipe it.
- The source is pinned to an exact reviewed commit, not automatic deployment
  of branch pushes. Provider rebuilds can differ from CI-built images:
  actual published immutable image digest and scan must be recorded before
  any production use.

Each service has a conservative 0.25 GB RAM / 0.25 vCPU ceiling. Enable
sleep for database and API. No egress keepalive or artificial wakeups.

## Verification before deploying

The runtime-image check builds and scans the cloud database candidate and
runs the private Docker network rehearsal using the cloud entrypoints.
It verifies migration, TLS, runtime privilege boundaries, plaintext
rejection, zero published ports and synthetic row persistence after DB
recreation. The separate local staging lifecycle tests credential rotation
and encrypted restore. Neither of these substitutes for provider checks.

After all eight required checks pass, pin the Railway service to the
verified commit. Deploy database first, then isolated migration and API.
Read back service domains and TCP proxies (both empty), verify successful
deployments and readiness, and record the actual region and current bill.
Do not use a public TCP proxy to inspect the database.

## Outstanding P0 operational gates

- Verify actual Railway TLS hostname, least privilege, restart persistence
  and credential rotation (new login and retired credential rejection).
- Establish independent encrypted logical backup storage and separately
  protected recovery key custody, verify a provider backup and quarantined
  restore, schedule backups and alert on failure/missed jobs.
- Approve recovery objectives and retention. The proposed daily backup,
  7-day retention, 24-hour RPO and 4-hour RTO are not automatically enabled.
- Confirm provider free quota continuity, owner access, region and release
  digest. Never expose genuine identity data or enable public domains.
