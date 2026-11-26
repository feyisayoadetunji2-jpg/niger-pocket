#!/usr/bin/env bash
set -e

PG_DATA="/tmp/pg_naijapocket"
PG_PORT="5433"
PG_SOCKET="/tmp"
DB_NAME="naijapocket_test"

echo "=== 1. Stopping any existing Postgres instance ==="
/usr/lib/postgresql/16/bin/pg_ctl -D "$PG_DATA" stop -m immediate 2>/dev/null || true
killall -9 postgres 2>/dev/null || true
rm -rf "$PG_DATA"
rm -f /tmp/.s.PGSQL.${PG_PORT}*

echo "=== 2. Initializing clean Postgres cluster ==="
mkdir -p "$PG_DATA"
/usr/lib/postgresql/16/bin/initdb -D "$PG_DATA" -U postgres >/dev/null
echo "port = ${PG_PORT}" >> "$PG_DATA/postgresql.conf"
echo "listen_addresses = ''" >> "$PG_DATA/postgresql.conf"
echo "unix_socket_directories = '${PG_SOCKET}'" >> "$PG_DATA/postgresql.conf"

echo "=== 3. Starting Postgres daemon ==="
/usr/lib/postgresql/16/bin/pg_ctl -D "$PG_DATA" -l "$PG_DATA/logfile" start
sleep 2

echo "=== 4. Creating Superuser and Database ==="
/usr/lib/postgresql/16/bin/psql -h "$PG_SOCKET" -p "$PG_PORT" -U postgres -d postgres -c "
DO \$\$
BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'l2e') THEN
    CREATE ROLE l2e WITH SUPERUSER LOGIN;
  END IF;
END
\$\$;
"
/usr/lib/postgresql/16/bin/psql -h "$PG_SOCKET" -p "$PG_PORT" -U postgres -d postgres -c "CREATE DATABASE ${DB_NAME};"

echo "=== 5. Mocking Supabase Auth and Roles ==="
/usr/lib/postgresql/16/bin/psql -h "$PG_SOCKET" -p "$PG_PORT" -U postgres -d "$DB_NAME" -c "
CREATE SCHEMA IF NOT EXISTS auth;
CREATE TABLE IF NOT EXISTS auth.users (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  email text,
  raw_user_meta_data jsonb
);
CREATE OR REPLACE FUNCTION auth.uid() RETURNS uuid AS \$\$
  SELECT NULLIF(current_setting('request.jwt.claim.sub', true), '')::uuid;
\$\$ LANGUAGE sql STABLE;

CREATE OR REPLACE FUNCTION auth.role() RETURNS text AS \$\$
  SELECT NULLIF(current_setting('request.jwt.claim.role', true), '')::text;
\$\$ LANGUAGE sql STABLE;

DO \$\$
BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'authenticated') THEN
    CREATE ROLE authenticated NOLOGIN;
    GRANT USAGE ON SCHEMA public TO authenticated;
    GRANT ALL ON ALL TABLES IN SCHEMA public TO authenticated;
  END IF;
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'anon') THEN
    CREATE ROLE anon NOLOGIN;
    GRANT USAGE ON SCHEMA public TO anon;
  END IF;
END
\$\$;
"

echo "=== 6. Applying Base Schema & All Migrations ==="
REPO_DIR="/home/l2e/Documents/niger-pocket"
/usr/lib/postgresql/16/bin/psql -h "$PG_SOCKET" -p "$PG_PORT" -U postgres -d "$DB_NAME" -f "$REPO_DIR/supabase/schema.sql" >/dev/null
for f in "$REPO_DIR"/supabase/migrations/*.sql; do
  echo "Applying migration: $(basename "$f")"
  /usr/lib/postgresql/16/bin/psql -h "$PG_SOCKET" -p "$PG_PORT" -U postgres -d "$DB_NAME" -f "$f" >/dev/null
done

/usr/lib/postgresql/16/bin/psql -h "$PG_SOCKET" -p "$PG_PORT" -U postgres -d "$DB_NAME" -c "
GRANT ALL ON ALL TABLES IN SCHEMA public TO authenticated;
GRANT ALL ON ALL SEQUENCES IN SCHEMA public TO authenticated;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON TABLES TO authenticated;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO anon;
" >/dev/null

echo "=== 7. Verification: Public Tables and RLS Status ==="
/usr/lib/postgresql/16/bin/psql -h "$PG_SOCKET" -p "$PG_PORT" -U postgres -d "$DB_NAME" -c "
SELECT count(*) as total_tables,
       count(*) FILTER (WHERE relrowsecurity) as rls_enabled_tables
FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname = 'public' AND c.relkind = 'r';
"

echo "=== Clean Postgres Rebuild Complete ==="
