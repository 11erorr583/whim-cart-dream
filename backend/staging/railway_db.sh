#!/bin/bash
# Railway private synthetic staging only. The database administrator is
# accessible only over the protected local Unix socket, never over TCP.
set -euo pipefail
umask 077
fail() { echo "Database staging bootstrap refused" >&2; exit 1; }
for name in WHIM_DB_ADMIN WHIM_DB_MIGRATOR WHIM_DB_RUNTIME WHIM_DB_BACKUP; do
  [[ ${!name:-} =~ ^9-[a-f0-9]{64}$ ]] || fail
done
[[ "$WHIM_DB_ADMIN" != "$WHIM_DB_MIGRATOR" && "$WHIM_DB_ADMIN" != "$WHIM_DB_RUNTIME" &&
   "$WHIM_DB_ADMIN" != "$WHIM_DB_BACKUP" && "$WHIM_DB_MIGRATOR" != "$WHIM_DB_RUNTIME" &&
   "$WHIM_DB_MIGRATOR" != "$WHIM_DB_BACKUP" && "$WHIM_DB_RUNTIME" != "$WHIM_DB_BACKUP" ]] || fail
[[ ${RAILWAY_VOLUME_MOUNT_PATH:-} == /var/lib/postgresql/data ]] || fail
# Volume mount is verified on Railway; for CI the Docker named volume
# is attached at the identical path.
data=/var/lib/postgresql/data/pgdata
cert=/run/whim-tls
install -d -o postgres -g postgres -m 700 "$cert" "$data"
printf '%s' "${WHIM_TLS_KEY_B64:?}" | base64 -d > "$cert/server.key" || fail
printf '%s' "${WHIM_TLS_CERT_B64:?}" | base64 -d > "$cert/server.crt" || fail
chown postgres:postgres "$cert/server.key" "$cert/server.crt"
chmod 600 "$cert/server.key" "$cert/server.crt"
cat > "$cert/hba" <<'HBA'
local all whim_stage_admin trust
local all all reject
host all whim_stage_admin all reject
hostnossl all all all reject
hostssl all all all scram-sha-256
HBA
chown postgres:postgres "$cert/hba"
pg() { setpriv --reuid=postgres --regid=postgres --init-groups "$@"; }
if [[ ! -f "$data/PG_VERSION" ]]; then
  [[ -z "$(find "$data" -mindepth 1 -maxdepth 1 -print -quit)" ]] || fail
  printf '%s\n' "$WHIM_DB_ADMIN" > "$cert/initial"
  chown postgres:postgres "$cert/initial"
  pg initdb -D "$data" -U whim_stage_admin --pwfile="$cert/initial" --auth-local=trust \
    --auth-host=scram-sha-256 --no-locale --encoding=UTF8 >/dev/null 2>&1 || fail
  rm "$cert/initial"
  pg pg_ctl -D "$data" -w -o "-c listen_addresses='' -c unix_socket_directories=$cert -c hba_file=$cert/hba -c log_statement=none -c log_min_error_statement=panic" start >/dev/null 2>&1 || fail
  # Never pass credentials as command-line arguments or write SQL to disk.
  if ! pg psql -h "$cert" -U whim_stage_admin -d postgres -X -q -v ON_ERROR_STOP=1 >/dev/null 2>&1 <<SQL
SET password_encryption='scram-sha-256';
CREATE ROLE whim_migrator LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS PASSWORD '$WHIM_DB_MIGRATOR';
CREATE ROLE whim_runtime LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS PASSWORD '$WHIM_DB_RUNTIME';
CREATE ROLE whim_backup LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS PASSWORD '$WHIM_DB_BACKUP';
CREATE DATABASE whim_production;
REVOKE ALL ON DATABASE whim_production FROM PUBLIC;
GRANT CONNECT ON DATABASE whim_production TO whim_migrator,whim_runtime,whim_backup;
\connect whim_production
REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT USAGE,CREATE ON SCHEMA public TO whim_migrator;
GRANT USAGE ON SCHEMA public TO whim_runtime,whim_backup;
SQL
  then
    pg pg_ctl -D "$data" -w stop >/dev/null 2>&1 || :
    fail
  fi
  pg pg_ctl -D "$data" -w stop >/dev/null 2>&1 || fail
  touch "$data/.whim-bootstrap-complete"
  chown postgres:postgres "$data/.whim-bootstrap-complete"
fi
[[ -f "$data/.whim-bootstrap-complete" && "$(cat "$data/PG_VERSION")" == 16 ]] || fail
unset WHIM_DB_ADMIN WHIM_DB_MIGRATOR WHIM_DB_RUNTIME WHIM_DB_BACKUP WHIM_TLS_KEY_B64 WHIM_TLS_CERT_B64
echo 'Private PostgreSQL bootstrap complete'
exec setpriv --reuid=postgres --regid=postgres --init-groups postgres -D "$data" \
  -c listen_addresses='*' -c unix_socket_directories="$cert" \
  -c ssl=on -c ssl_cert_file="$cert/server.crt" -c ssl_key_file="$cert/server.key" \
  -c hba_file="$cert/hba" -c ssl_min_protocol_version=TLSv1.2 \
  -c password_encryption=scram-sha-256 -c log_statement=none -c log_min_error_statement=panic \
  -c shared_buffers=32MB -c max_connections=20
