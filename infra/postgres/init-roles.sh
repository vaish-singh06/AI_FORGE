#!/usr/bin/env bash
# Runs once, when the Postgres data volume is first created.
# Creates least-privilege roles and the dev + test databases.
#
#   forge_owner    (POSTGRES_USER)  owns the schema; used only by migrations
#   forge_app                       read/write on tables; no DDL; used by the app
#   forge_readonly                  SELECT only; for debugging and reports
set -euo pipefail

: "${FORGE_APP_PASSWORD:?FORGE_APP_PASSWORD must be set}"
: "${FORGE_READONLY_PASSWORD:?FORGE_READONLY_PASSWORD must be set}"

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname postgres \
  -v app_pw="$FORGE_APP_PASSWORD" -v ro_pw="$FORGE_READONLY_PASSWORD" <<'SQL'
CREATE ROLE forge_app LOGIN PASSWORD :'app_pw'
  NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION CONNECTION LIMIT 50;
CREATE ROLE forge_readonly LOGIN PASSWORD :'ro_pw'
  NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION CONNECTION LIMIT 5;
SQL

for db in "$POSTGRES_DB" "${POSTGRES_DB}_test"; do
  if [ "$db" != "$POSTGRES_DB" ]; then
    psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname postgres \
      -c "CREATE DATABASE \"$db\" OWNER \"$POSTGRES_USER\""
  fi
  psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$db" \
    -v owner="$POSTGRES_USER" -v db="$db" <<'SQL'
-- Nobody gets anything by default.
REVOKE ALL ON DATABASE :"db" FROM PUBLIC;
REVOKE ALL ON SCHEMA public FROM PUBLIC;

GRANT CONNECT ON DATABASE :"db" TO forge_app, forge_readonly;
GRANT USAGE ON SCHEMA public TO forge_app, forge_readonly;

-- Tables and sequences the owner creates later get the right rights automatically.
ALTER DEFAULT PRIVILEGES FOR ROLE :"owner" IN SCHEMA public
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO forge_app;
ALTER DEFAULT PRIVILEGES FOR ROLE :"owner" IN SCHEMA public
  GRANT USAGE, SELECT ON SEQUENCES TO forge_app;
ALTER DEFAULT PRIVILEGES FOR ROLE :"owner" IN SCHEMA public
  GRANT SELECT ON TABLES TO forge_readonly;
SQL
done

echo "forge roles and databases created"
