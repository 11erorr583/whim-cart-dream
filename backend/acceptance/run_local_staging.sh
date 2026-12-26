#!/usr/bin/env bash
# CI-only synthetic persistent staging lifecycle; never run on owner data.
set -euo pipefail
umask 077
export WHIM_STAGE_MEMORY_ROOT=/dev/shm
cd "$(dirname "$0")/.."
base=$(mktemp -d)
state="$base/state"
stage=''
cleanup() {
  if [[ -f "$state/meta.json" ]]; then
    python3 staging/local.py stop "$state" || :
    stage=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["stage"])' "$state/meta.json")
    [[ "$stage" =~ ^whim-stage-[a-f0-9]{16}$ ]] || return
    [[ "$(docker volume inspect "$stage-data" --format '{{index .Labels "whim.stage"}}' 2>/dev/null || :)" != "$stage" ]] || docker volume rm "$stage-data" >/dev/null
    [[ "$(docker network inspect "$stage-net" --format '{{index .Labels "whim.stage"}}' 2>/dev/null || :)" != "$stage" ]] || docker network rm "$stage-net" >/dev/null
  fi
  rm -rf -- "$base"
}
trap cleanup EXIT
age-keygen -o "$base/vault" >/dev/null 2>&1
age-keygen -o "$base/backup-role" >/dev/null 2>&1
age-keygen -o "$base/recovery" >/dev/null 2>&1
mkdir -m 700 "$base/backups"
python3 staging/local.py init "$state" \
  --vault-recipient "$(age-keygen -y "$base/vault")" \
  --backup-recipient "$(age-keygen -y "$base/recovery")" \
  --backup-role-recipient "$(age-keygen -y "$base/backup-role")" \
  --app-image "$(docker image inspect whim-foundation:ci --format '{{.Id}}')" \
  --ops-image "$(docker image inspect whim-maintenance:ci --format '{{.Id}}')" \
  --db-image "$STAGING_POSTGRES_DIGEST"
python3 staging/local.py up "$state" --vault-key "$base/vault" --backup-role-key "$base/backup-role"
stage=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["stage"])' "$state/meta.json")
# Keep one synthetic row through a stop/restart to prove persistence.
uid=00000000-0000-4000-8000-000000000099
docker exec --user postgres "$stage-db" psql -h /run/whim-tls -X -q -v ON_ERROR_STOP=1 -U whim_stage_admin -d whim_production -c "INSERT INTO users(id,email,password_hash,display_name) VALUES ('$uid','local-stage@example.invalid','synthetic','staging-only')"
python3 staging/local.py stop "$state"
python3 staging/local.py up "$state" --vault-key "$base/vault" --backup-role-key "$base/backup-role"
test "$(docker exec --user postgres "$stage-db" psql -h /run/whim-tls -X -At -U whim_stage_admin -d whim_production -c "SELECT count(*) FROM users WHERE id='$uid'")" = 1
echo 'PASS: staging row persists across container recreation'
python3 staging/local.py rotate-runtime "$state" --vault-key "$base/vault"
result=$(python3 staging/local.py backup "$state" --backup-role-key "$base/backup-role" --backup-role-key "$base/backup-role" --backup-dir "$base/backups")
printf '%s\n' "$result"
name=$(printf '%s\n' "$result" | sed -n 's/^Encrypted archive: //p')
digest=$(printf '%s\n' "$result" | sed -n 's/^SHA256 //p')
printf '{"source":"whim_production","complete":true,"deleted":["%s"]}\n' "$uid" > "$base/journal.json"
python3 staging/local.py restore-drill "$state" --archive "$base/backups/$name" \
    --sha256 "$digest" --identity "$base/recovery" --journal "$base/journal.json"
test "$(docker exec --user postgres "$stage-db" psql -h /run/whim-tls -X -At -U whim_stage_admin -d whim_production -c "SELECT count(*) FROM users WHERE id='$uid'")" = 1
python3 staging/local.py check "$state"
python3 staging/local.py stop "$state"
echo 'PASS: owner-style local staging lifecycle; source unchanged by restore'
