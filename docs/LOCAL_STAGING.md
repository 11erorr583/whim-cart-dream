# Free private local staging — operator setup (P0)

Owner selected a laptop-hosted private staging environment on 26 December
2026. This is synthetic-data staging for the identity-schema foundation,
not public hosting, not a production release, and not a managed cloud vault.
Use a trusted Linux installation or a Linux Docker Engine in WSL2 with local
bind mounts that preserve Linux ownership and mode bits. Windows-native
Docker bind mounts and Docker Desktop are not verified by this workflow.

## Prerequisites and boundaries

* Non-root Linux operator, local trusted Docker daemon, Python 3, OpenSSL,
  age/age-keygen, Trivy, Git, enough storage and memory. Docker access is
  administrator-equivalent; do not expose its socket or add untrusted users.
* Confirm the disk containing the Docker data root, checkout, state, swap
  and vault keys is encrypted (e.g. OS/device encryption). The kit does not
  enable disk encryption; if unavailable, stop before persistent staging.
* Use an encrypted independent backup location and separate protected
  recovery key custody. Do not place keys, state, backups or journals in
  Git, synced unencrypted folders, or chat. Never use actual user accounts.
* Network: internal Docker bridge, no published ports. API binds only its
  own loopback; readiness is verified with Docker exec. Database requires
  SCRAM, TLS 1.2+, verified CA and hostname. Runtime, migrator, backup and
  recovery jobs receive only their own scoped credential. The operator
  and Docker daemon are trusted. Plaintext mount sources live in a private
  directory on a verified tmpfs; host swap must be disabled or encrypted.
* The age store is a local encrypted file vault, not a managed multi-user
  secrets service. Separate vault, backup-only job, and backup recovery
  keys restrict what each key decrypts. An operator with root/Docker access
  may inspect running containers. No application gets the vault identities.
  The database superuser is local to the DB container; the local trusted
  socket is for the operator only.

## 1. Review and build candidates

From the exact tested main checkout; first review the latest Foundation CI
run. Build with resolved registry digests and scan **all** images locally.
The runtime, operator and database images use different Dockerfile targets. The first PR attempt rejected the official Alpine database image (3 Alpine and 30 Go binary HIGH findings); database image now uses maintained Ubuntu PostgreSQL packages and no gosu.

```bash
docker pull python:3.12-slim-bookworm
docker pull ubuntu:24.04
builder=$(docker image inspect python:3.12-slim-bookworm --format '{{index .RepoDigests 0}}')
runtime=$(docker image inspect ubuntu:24.04 --format '{{index .RepoDigests 0}}')
docker build --build-arg "PYTHON_BUILDER=$builder" --build-arg "PYTHON_RUNTIME=$runtime" -t whim-local-api backend
docker build --target maintenance --build-arg "PYTHON_BUILDER=$builder" --build-arg "PYTHON_RUNTIME=$runtime" -t whim-local-ops backend
docker build --target database --build-arg "PYTHON_BUILDER=$builder" --build-arg "PYTHON_RUNTIME=$runtime" -t whim-local-db backend
db=$(docker image inspect whim-local-db --format '{{.Id}}')
for image in whim-local-api whim-local-ops "$db"; do
  trivy image --scanners vuln --severity HIGH,CRITICAL --ignore-unfixed=false --exit-code 1 "$image" || exit 1
done
docker run --rm --network none --entrypoint postgres "$db" --version
app_id=$(docker image inspect whim-local-api --format '{{.Id}}')
ops_id=$(docker image inspect whim-local-ops --format '{{.Id}}')
```

Keep the candidate base digests, image IDs, PostgreSQL version, complete
SBOMs and scan results. Check OS and application inventory coverage, compare
the recorded PostgreSQL 16 patch version with the upstream security releases
(the dedicated Ubuntu database image retains its package-manager inventory). Do not ignore unresolved high/critical findings.
A local image ID is not a published registry digest; no registry needed.
A rebuilt image is a new candidate, even with the same Git commit.

## 2. Create private key locations and initialize

Set paths to your **actual encrypted storage**. The placeholders below must
be replaced; use an already-mounted independent encrypted location for
archives and a separately protected recovery-key location. Make all folders
accessible only to their owner. The three identities must be different.
Keep copies of the recovery and vault identities securely; losing a key means
losing access to its ciphertext.

```bash
umask 077
export WHIM_STAGE_MEMORY_ROOT=/dev/shm
state="$HOME/.whim-stage"
vault="$HOME/.whim-keys"
archives="/ABSOLUTE/ENCRYPTED/BACKUP-DIRECTORY"
recovery="/ABSOLUTE/PROTECTED/RECOVERY-KEY-DIRECTORY"
mkdir -m 700 "$vault" "$archives" "$recovery"
age-keygen -o "$vault/stage.agekey"
age-keygen -o "$vault/backup-job.agekey"
age-keygen -o "$recovery/archive.agekey"
python3 backend/staging/local.py init "$state" \
  --vault-recipient "$(age-keygen -y "$vault/stage.agekey")" \
  --backup-role-recipient "$(age-keygen -y "$vault/backup-job.agekey")" \
  --backup-recipient "$(age-keygen -y "$recovery/archive.agekey")" \
  --app-image "$app_id" --ops-image "$ops_id" --db-image "$db"
```

Initialization creates only a new state directory (random identifiers,
public certificates and encrypted role secrets). It refuses an existing
state, to avoid replacing credentials. The database and Docker volumes are
created on `up`. No cloud credentials, billing, or Internet endpoint.

## 3. Start, check, stop, repeat

```bash
python3 backend/staging/local.py up "$state" --vault-key "$vault/stage.agekey" --backup-role-key "$vault/backup-job.agekey"
python3 backend/staging/local.py check "$state"
python3 backend/staging/local.py stop "$state"
python3 backend/staging/local.py up "$state" --vault-key "$vault/stage.agekey" --backup-role-key "$vault/backup-job.agekey"
python3 backend/staging/local.py check "$state"
```

The volume remains across restarts; stop removes the scoped containers and
memory-mounted credentials, never the data volume. If interrupted, run stop
before attempting up again; if setup only partly created SQL identities,
inspect and repair with the trusted DBA rather than deleting the volume.
No automatic restart after reboot. The CA has a 90-day lifetime and server
certificate 30 days; arrange an approved certificate rollover before expiry
(current kit does not automate it). Preserve the data volume through rollover.

## 4. Rotation, backup, isolated recovery

With the stage running, exercise the runtime password change:

```bash
python3 backend/staging/local.py rotate-runtime "$state" --vault-key "$vault/stage.agekey"
python3 backend/staging/local.py backup "$state" --backup-role-key "$vault/backup-job.agekey" --backup-dir "$archives"
```

Rotation drains the API, encrypts the pending value before changing the
role, proves new/old login behavior and updates the vault only on success.
If it fails, retain both encrypted versions and investigate with DBA before
restarting; do not manually delete the pending file. Migration and backup
credential rotation still use the role-specific actions in DATABASE_OPERATIONS.
The backup job sees only its backup-role secret, not the operator vault
identity or archive private key. Backups omit session/token rows and are
encrypted before publication. Record the returned archive filename and
SHA-256 in an independently controlled inventory; this is not automatic.

For a synthetic drill, prepare an independent, complete deletion journal
(see DATABASE_OPERATIONS.md). Never assert completeness for actual users
without an authoritative deletion service. Restore one exact backup:

```bash
python3 backend/staging/local.py restore-drill "$state" \
  --archive "$archives/EXACT-FILENAME.dump.age" \
  --sha256 EXACT_TRUSTED_DIGEST \
  --identity "$recovery/archive.agekey" \
  --journal /ABSOLUTE/PRIVATE/INDEPENDENT/JOURNAL.json
```

The drill creates a new network/database/roles/CA, never connects to the
source database, verifies quarantine and zero revived tokens/sessions, then
removes only its new test server and volume. Source and archive remain.
The recovery and deletion controls are limited to 0001_identity, 64 MiB,
synthetic data. No promotion/cutover.

## 5. Scheduling, alerts and owner acceptance

Once the actual host is approved, run the backup command in a trusted
operator scheduler while the stage is up, with only the backup-job identity
available to that job. If using cron, set the absolute checkout, private
memory path, trusted PATH, private destination and a failure notification
mechanism; configure the scheduler under a trusted operator account.
Do not give automation the vault or recovery identity. A nonzero exit or
missed backup is a failure; record time, archive ID, digest and outcome without
credentials or data. A daily backup frequency is proposed, not a configured
scheduler. Establish RPO/RTO, independently protected copies and retention
with the owner, and verify a real restore and alert before considering P0
infrastructure accepted. This kit does not silently prune backup files.

## Actual host sign-off (not performed in CI)

- [ ] Owner confirms private encrypted host and separate backup/key locations.
- [ ] Exact images scanned and approved, no public ports, trusted TLS verified.
- [ ] State survives restart with synthetic rows, least privilege checked.
- [ ] Runtime, migration and backup credentials rotated, failure handling verified.
- [ ] Scheduled backup and missed/failure alert verified; retention/RPO/RTO approved.
- [ ] Trusted digest/journal verified on separate recovery drill.
- [ ] Owner approves identity threat model and data inventory before P1 integration.

No real user identity data, public deployment or production readiness
is established by the disposable CI test.
