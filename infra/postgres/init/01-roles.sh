#!/usr/bin/env bash
# Runs once when the Postgres volume is first created (docker-entrypoint-initdb.d).
#
# Two roles, least privilege:
#   geo_owner — owns the schema; used ONLY by the migration job.
#   geo_app   — used by the running API; data access only (no DDL), so it cannot drop tables
#               or disable the audit_log immutability trigger.
set -euo pipefail

: "${GEO_OWNER_PASSWORD:?GEO_OWNER_PASSWORD must be set}"
: "${GEO_APP_PASSWORD:?GEO_APP_PASSWORD must be set}"

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
  -v owner_pw="$GEO_OWNER_PASSWORD" -v app_pw="$GEO_APP_PASSWORD" <<'SQL'
CREATE ROLE geo_owner LOGIN PASSWORD :'owner_pw';
CREATE ROLE geo_app LOGIN PASSWORD :'app_pw';
CREATE DATABASE geo OWNER geo_owner;
\connect geo
REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT USAGE, CREATE ON SCHEMA public TO geo_owner;
GRANT USAGE ON SCHEMA public TO geo_app;
ALTER DEFAULT PRIVILEGES FOR ROLE geo_owner IN SCHEMA public
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO geo_app;
ALTER DEFAULT PRIVILEGES FOR ROLE geo_owner IN SCHEMA public
  GRANT USAGE, SELECT ON SEQUENCES TO geo_app;
SQL
