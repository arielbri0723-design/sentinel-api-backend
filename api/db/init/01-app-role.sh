#!/bin/sh
# Se ejecuta una sola vez, cuando el volumen de Postgres está vacío.
# La API no usa el superusuario del cluster: RLS no se aplicaría a él.
# El rol de migraciones lo crea 02-migrator-role.sh.
set -eu

psql -v ON_ERROR_STOP=1 \
  --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
  -v db_name="$POSTGRES_DB" \
  -v app_password="$APP_PASSWORD" <<'SQL'
-- psql no sustituye variables dentro de bloques DO $$...$$. Por eso el rol
-- se crea con \gexec: la consulta arma el SQL y psql lo ejecuta después.
SELECT 'CREATE ROLE sentinel_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE'
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'sentinel_app')
\gexec
SELECT format('ALTER ROLE sentinel_app WITH PASSWORD %L', :'app_password')
\gexec

GRANT CONNECT ON DATABASE :"db_name" TO sentinel_app;
GRANT USAGE ON SCHEMA public TO sentinel_app;
SQL
