#!/bin/bash
# CI-only real PostgreSQL and runtime rehearsal of the Railway-specific startup.
set -euo pipefail
set +x
umask 077
cd "$(dirname "$0")/.."
root=$(mktemp -d)
suffix=$(openssl rand -hex 8)
net="whim-cloud-$suffix"
db="$net-db"
api="$net-api"
vol="$net-data"
host=postgres-private.railway.internal
cleanup() {
  docker rm -f "$api" "$db" >/dev/null 2>&1 || :
  docker volume rm "$vol" >/dev/null 2>&1 || :
  docker network rm "$net" >/dev/null 2>&1 || :
  rm -rf "$root"
}
trap cleanup EXIT
openssl req -new -x509 -newkey rsa:2048 -nodes -days 2 -sha256 \
  -subj /CN=Whim-CI-CA -addext basicConstraints=critical,CA:TRUE \
  -keyout "$root/ca.key" -out "$root/ca.crt" >/dev/null 2>&1
openssl req -new -newkey rsa:2048 -nodes -subj "/CN=$host" \
  -keyout "$root/server.key" -out "$root/server.csr" >/dev/null 2>&1
printf 'subjectAltName=DNS:%s\nextendedKeyUsage=serverAuth\n' "$host" > "$root/ext"
openssl x509 -req -in "$root/server.csr" -CA "$root/ca.crt" -CAkey "$root/ca.key" \
  -CAcreateserial -days 2 -sha256 -extfile "$root/ext" -out "$root/server.crt" >/dev/null 2>&1
admin=9-$(openssl rand -hex 32)
migrator=9-$(openssl rand -hex 32)
runtime=9-$(openssl rand -hex 32)
backup=9-$(openssl rand -hex 32)
cat > "$root/db.env" <<ENV
RAILWAY_VOLUME_MOUNT_PATH=/var/lib/postgresql/data
WHIM_DB_ADMIN=$admin
WHIM_DB_MIGRATOR=$migrator
WHIM_DB_RUNTIME=$runtime
WHIM_DB_BACKUP=$backup
WHIM_TLS_KEY_B64=$(base64 -w0 "$root/server.key")
WHIM_TLS_CERT_B64=$(base64 -w0 "$root/server.crt")
ENV
for role in migrator runtime; do
  if [[ "$role" == migrator ]]; then prefix=MIGRATION_DB; pw="$migrator"; else prefix=APP_DB; pw="$runtime"; fi
  cat > "$root/$role.env" <<ENV
WHIM_ENV=production
WHIM_CA_B64=$(base64 -w0 "$root/ca.crt")
${prefix}_NAME=whim_production
${prefix}_USER=whim_$role
${prefix}_PASSWORD=$pw
${prefix}_HOST=$host
${prefix}_PORT=5432
${prefix}_SSLMODE=verify-full
ENV
done
docker network create --internal "$net" >/dev/null
docker volume create "$vol" >/dev/null
start_db() {
  docker run -d --name "$db" --network "$net" --network-alias "$host" \
    --env-file "$root/db.env" -v "$vol:/var/lib/postgresql/data" \
    --read-only --tmpfs /run/whim-tls:rw,nosuid,noexec,nodev --tmpfs /tmp:rw,nosuid,noexec,nodev \
    whim-railway-db:ci >/dev/null
}
start_db
common=(--network "$net" --read-only --tmpfs /tmp:rw,noexec,nosuid,nodev --cap-drop ALL --security-opt no-new-privileges)
docker run --rm "${common[@]}" --env-file "$root/migrator.env" whim-foundation:ci -m app.railway_entry migration
docker run -d --name "$api" "${common[@]}" --network-alias whim-api.railway.internal -e RAILWAY_PRIVATE_DOMAIN=whim-api.railway.internal --env-file "$root/runtime.env" whim-foundation:ci -m app.railway_entry runtime >/dev/null
ready() {
  for attempt in {1..50}; do
    if docker exec "$api" /usr/bin/python3.12 -c 'import json,urllib.request; assert json.load(urllib.request.urlopen("http://whim-api.railway.internal:8000/api/v1/ready",timeout=3))=={"status":"ready"}' 2>/dev/null; then return; fi
    sleep 2
  done
  echo 'FAIL: cloud API readiness'; exit 1
}
ready
docker run --rm "${common[@]}" --env-file "$root/runtime.env" whim-foundation:ci -c '
from app.railway_entry import provision_ca
from app.database import get_engine
from app.config import load_database_config
from sqlalchemy import text
import psycopg
provision_ca("APP_DB")
c=load_database_config("APP_DB")
with get_engine().connect() as conn:
    assert conn.execute(text("SELECT ssl FROM pg_stat_ssl WHERE pid=pg_backend_pid()")).scalar_one()
    assert not conn.execute(text("SELECT has_schema_privilege(current_user,\x27public\x27,\x27CREATE\x27)")).scalar_one()
    assert not conn.execute(text("SELECT has_table_privilege(current_user,\x27public.alembic_version\x27,\x27SELECT\x27)")).scalar_one()
try:
    psycopg.connect(host=c.host,port=c.port,dbname=c.database,user=c.username,password=c.password,sslmode="disable",gssencmode="disable",connect_timeout=5)
except psycopg.OperationalError:
    pass
else:
    raise AssertionError("plaintext connection accepted")
'
uid=00000000-0000-4000-8000-000000000077
docker exec --user postgres "$db" psql -h /run/whim-tls -X -q -v ON_ERROR_STOP=1 -U whim_stage_admin -d whim_production -c "INSERT INTO users(id,email,password_hash,display_name) VALUES ('$uid','cloud-stage@example.invalid','synthetic','staging-only')"
docker rm -f "$db" >/dev/null
start_db
docker run --rm "${common[@]}" --env-file "$root/migrator.env" whim-foundation:ci -m app.railway_entry migration
ready
test "$(docker exec --user postgres "$db" psql -h /run/whim-tls -X -At -U whim_stage_admin -d whim_production -c "SELECT count(*) FROM users WHERE id='$uid'")" = 1
[[ -z "$(docker port "$db")" && -z "$(docker port "$api")" ]]
echo 'PASS: cloud startup, separate TLS roles, no host ports and persistence across DB recreation'
