# P0 private staging and release controls (free-only)

## Scope and boundary

The owner approved temporary feature branches, checked pull requests, and a
strictly free budget with no paid services or billing setup on 26 December
2026. A disposable GitHub Actions/local Docker rehearsal uses only generated
synthetic data and an internal Docker network. It is not a persistent staging
deployment, and it is not evidence of hosted secret-manager or backup
retention operation. Do not use real users, production keys or public ports.

## Exact candidate rehearsal

The Foundation CI runtime-image job builds with immutable builder/runtime
digests, checks package imports, non-root UID, and read-only execution. It
then creates an internal, unpublished network and disposable PostgreSQL 16
volume with generated passwords and a fixture CA. It applies Alembic using
the dedicated migration role, grants restricted API privileges, verifies an
encrypted runtime session and checks the production-mode readiness endpoint
from inside the API container. Cleanup removes the containers, network,
volume and fixture files. Separately postgres-acceptance exercises TLS
rejection paths, rotation and encrypted quarantine recovery. The SBOM must
contain Ubuntu and Python packages; any high/critical advisory blocks the job.
The runner's repository permissions are read-only. No image is published.

On a trusted local Linux Docker host with OpenSSL, Python 3 and adequate
disk space, build the exact digest-pinned candidate documented in
DEPENDENCIES.md and tag it whim-foundation:ci. Then run:

    bash backend/acceptance/run_image_staging.sh

Do not enable shell tracing. The host Docker daemon and its administrators
are trusted in this disposable test; runtime env files are not a vault.
If a rehearsal is interrupted, remove only the uniquely suffixed whim
fixture containers, volume and network identified for that run. No external
database is accepted.

## Protect main and check before merging

Create every change on a short-lived branch and open a pull request into
main. On GitHub, under Settings > Branches (or Rules > Rulesets), configure
main to require pull requests and require status checks; require branches to
be up to date before merging; do not allow force pushes or deletions; apply
the rules to administrators without routine bypass. Select all eight checks
from an actual recent Foundation CI run:

- foundation
- dependency-audit
- static-security
- windows-dependencies
- secret-scanning
- postgres-acceptance
- frontend
- runtime-image

For solo development, require the PR and all checks, review the changes
yourself before merging, and do not require an independent approval unless
another collaborator can review (GitHub does not permit self-approval).
If a repository plan/permissions prevent enforcement, do not describe this
document as enforced protection. Verify the effective branch rule in Settings
and by checking the PR merge requirements. Delete the temporary branch only
after successful merge. Never bypass a failing security check.

## Remaining real staging prerequisites (not completed by CI)

Use only resources already available at zero cost, and only after confirming
the specific environment supports private networking, verified TLS and the
required privileges. Do not activate trials or enter payment details. A
local dedicated machine/VM controlled by the owner is an alternative, with
adequate storage, encrypted disks, access controls, and trusted backups.
Before approving a persistent environment, select and record its owner,
location/jurisdiction, budget and access boundary; confirm no public DB
endpoint and no real identity data. Configure isolated administrator,
migration, runtime, backup and recovery identities and a trusted CA.
Provision the scoped secret store, separately encrypted backup storage,
deletion journal, rotation orchestration, alerts and retention. Execute the
actual TLS, least-privilege, rotation, restore and health acceptance checks
from that environment under approved procedures in DATABASE_OPERATIONS.md.
Record redacted results and immutable release digest. Do not go live until
the owner signs off on these actual infrastructure checks.
