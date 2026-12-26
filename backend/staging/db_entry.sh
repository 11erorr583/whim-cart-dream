#!/bin/bash
# Dedicated local staging DB only; root setup then exec as postgres.
set -euo pipefail
umask 077
data=/var/lib/postgresql/data
cert=/run/whim-tls
install -d -o postgres -g postgres -m 700 "$cert" "$data"
install -o postgres -g postgres -m 600 /run/server.key "$cert/server.key"
install -o postgres -g postgres -m 644 /run/server.crt "$cert/server.crt"
install -o postgres -g postgres -m 644 /run/stage.hba "$cert/hba"
if [[ ! -f "$data/PG_VERSION" ]]; then
  if [[ -n "$(find "$data" -mindepth 1 -maxdepth 1 -print -quit)" ]]; then
    echo 'Refusing to initialize a nonempty data volume' >&2
    exit 1
  fi
  install -o postgres -g postgres -m 600 /run/admin "$cert/initial-password"
  setpriv --reuid=postgres --regid=postgres --init-groups initdb -D "$data" \
    -U whim_stage_admin --pwfile="$cert/initial-password" --auth-local=trust \
    --auth-host=scram-sha-256 --no-locale --encoding=UTF8 >/dev/null
  rm "$cert/initial-password"
fi
[[ "$(cat "$data/PG_VERSION")" == 16 ]] || { echo 'PostgreSQL major mismatch' >&2; exit 1; }
exec setpriv --reuid=postgres --regid=postgres --init-groups postgres -D "$data" \
  -c listen_addresses='*' -c unix_socket_directories="$cert" \
  -c ssl=on -c ssl_cert_file="$cert/server.crt" -c ssl_key_file="$cert/server.key" \
  -c hba_file="$cert/hba" -c ssl_min_protocol_version=TLSv1.2 \
  -c password_encryption=scram-sha-256 -c log_statement=none -c log_min_error_statement=panic
