#!/usr/bin/env bash
# Disposable private production-mode rehearsal. Run only on a trusted Docker host.
# No external DB target, no published ports, no real accounts or credentials.
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
root=$(mktemp -d)
suffix=$(openssl rand -hex 8)
network="whim-net-$suffix"
db="whim-db-$suffix"
app="whim-app-$suffix"
volume="whim-data-$suffix"
cleanup() {
  docker rm -f "$app" "$db" >/dev/null 2>&1 || :
  docker volume rm "$volume" >/dev/null 2>&1 || :
  docker network rm "$network" >/dev/null 2>&1 || :
  rm -rf -- "$root"
}
trap cleanup EXIT
# Do not use shell tracing: these are generated, single-run credentials.
set +x
admin="9-$(openssl rand -hex 32)"
migrator="9-$(openssl rand -hex 32)"
runtime="9-$(openssl rand -hex 32)"
host=postgres.whim.invalid
openssl req -new -x509 -newkey rsa:2048 -nodes -sha256 -days 2 \
  -subj /CN=Whim-Fixture-CA -addext basicConstraints=critical,CA:TRUE \
  -keyout "$root/ca.key" -out "$root/ca.crt" >/dev/null 2>&1
openssl req -new -newkey rsa:2048 -nodes -subj "/CN=$host" \
  -keyout "$root/server.key" -out "$root/server.csr" >/dev/null 2>&1
printf 'subjectAltName=DNS:%s\nextendedKeyUsage=serverAuth\n' "$host" > "$root/ext"
openssl x509 -req -in "$root/server.csr" -CA "$root/ca.crt" -CAkey "$root/ca.key" \
  -CAcreateserial -days 2 -sha256 -extfile "$root/ext" -out "$root/server.crt" >/dev/null 2>&1
rm "$root/ca.key"
chmod 644 "$root/ca.crt"
printf 'POSTGRES_USER=fixture_admin\nPOSTGRES_PASSWORD=%s\nPOSTGRES_DB=postgres\n' "$admin" > "$root/db.env"
cat > "$root/hba" <<'HBA'
local all fixture_admin trust
local all all reject
hostnossl all all all reject
hostssl all all all scram-sha-256
HBA
for role in migrator runtime; do
  if [[ "$role" == migrator ]]; then prefix=MIGRATION_DB; pw="$migrator"; else prefix=APP_DB; pw="$runtime"; fi
  printf 'WHIM_ENV=production\n%s_NAME=whim_production\n%s_USER=whim_%s\n%s_PASSWORD=%s\n%s_HOST=%s\n%s_PORT=5432\n%s_SSLMODE=verify-full\n%s_SSLROOTCERT=/fixture-ca.crt\n' \
    "$prefix" "$prefix" "$role" "$prefix" "$pw" "$prefix" "$host" "$prefix" "$prefix" "$prefix" > "$root/$role.env"
done
docker pull postgres:16 >/dev/null
docker network create --internal "$network" >/dev/null
docker volume create "$volume" >/dev/null
docker create --name "$db" --network "$network" --network-alias "$host" \
  --env-file "$root/db.env" -v "$volume:/var/lib/postgresql/data" \
  --entrypoint /bin/bash postgres:16 -c '
    install -o postgres -g postgres -m 600 /fixture.key /tmp/fixture.key
    install -o postgres -g postgres -m 644 /fixture.crt /tmp/fixture.crt
    install -o postgres -g postgres -m 644 /fixture.hba /tmp/fixture.hba
    rm /fixture.key /fixture.crt /fixture.hba
    exec docker-entrypoint.sh postgres -c ssl=on -c ssl_cert_file=/tmp/fixture.crt -c ssl_key_file=/tmp/fixture.key -c hba_file=/tmp/fixture.hba -c ssl_min_protocol_version=TLSv1.2 -c password_encryption=scram-sha-256 -c log_statement=none -c log_min_error_statement=panic
  ' >/dev/null
docker cp "$root/server.key" "$db:/fixture.key"
docker cp "$root/server.crt" "$db:/fixture.crt"
docker cp "$root/hba" "$db:/fixture.hba"
docker start "$db" >/dev/null
# Wait for the final named server, not the temporary init process.
for attempt in {1..60}; do
  if docker exec --user postgres "$db" pg_isready -h "$host" -U fixture_admin -d postgres >/dev/null 2>&1; then break; fi
  if [[ "$attempt" == 60 ]]; then echo 'FAIL: fixture database unavailable'; exit 1; fi
  sleep 1
done
# SQL only through stdin; credentials never become process arguments or logs.
# Reuse the maintained grants for production database naming.
python3 - "$root" <<'PYTHON'
import sys
from pathlib import Path
root = Path(sys.argv[1])
template = Path("sql/bootstrap_roles.sql").read_text().replace("whim_foundation", "whim_production")
for role, prefix in (("migrator", "MIGRATION_DB"), ("runtime", "APP_DB")):
    env = dict(line.split("=", 1) for line in (root / f"{role}.env").read_text().splitlines())
    value = env[f"{prefix}_PASSWORD"]
    assert value.startswith("9-") and len(value) == 66 and all(c in "0123456789abcdef" for c in value[2:])
    template = template.replace(r"\password whim_" + role, f"ALTER ROLE whim_{role} PASSWORD '{value}';")
(root / "bootstrap.sql").write_text(template)
PYTHON
docker exec -i --user postgres "$db" psql -X -q -U fixture_admin -d postgres < "$root/bootstrap.sql" >/dev/null 2>&1
common=(--network "$network" --read-only --tmpfs /tmp:rw,noexec,nosuid,nodev --cap-drop ALL --security-opt no-new-privileges -v "$root/ca.crt:/fixture-ca.crt:ro")
docker run --rm "${common[@]}" --env-file "$root/migrator.env" whim-foundation:ci -m alembic upgrade head
docker run --rm "${common[@]}" --env-file "$root/migrator.env" whim-foundation:ci -m alembic check
sed 's/whim_foundation/whim_production/g' sql/grant_runtime.sql | docker exec -i --user postgres "$db" psql -X -q -U fixture_admin -d whim_production >/dev/null
docker run --rm "${common[@]}" --env-file "$root/runtime.env" whim-foundation:ci -c 'from app.database import get_engine; from sqlalchemy import text; c=get_engine().connect(); assert c.execute(text("SELECT ssl FROM pg_stat_ssl WHERE pid=pg_backend_pid()")).scalar() is True; c.close()'
docker run -d --name "$app" "${common[@]}" --env-file "$root/runtime.env" whim-foundation:ci >/dev/null
for attempt in {1..30}; do
  if docker exec "$app" /usr/bin/python3.12 -c 'import json, urllib.request; assert json.load(urllib.request.urlopen("http://127.0.0.1:8000/api/v1/ready", timeout=3)) == {"status":"ready"}' 2>/dev/null; then
    echo 'PASS: private production-mode image, verifying PostgreSQL TLS, separate role migration and readiness'
    exit 0
  fi
  sleep 1
done
echo 'FAIL: production-mode readiness'
exit 1
