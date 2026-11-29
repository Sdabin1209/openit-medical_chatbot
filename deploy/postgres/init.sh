#!/bin/sh
# Runs once, when PostgreSQL makes its data directory (the official image's
# /docker-entrypoint-initdb.d). One account and one database each for the app and for
# Keycloak; neither account may connect to the other's database, and neither is a
# superuser. The passwords are read by psql from the environment, so they are in no
# command line. Changing a password later is ALTER ROLE, not this script.
set -eu
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname postgres <<'SQL'
\getenv app_password OPENIT_APP_DB_PASSWORD
\getenv keycloak_password OPENIT_KEYCLOAK_DB_PASSWORD
CREATE ROLE openit LOGIN PASSWORD :'app_password';
CREATE ROLE keycloak LOGIN PASSWORD :'keycloak_password';
CREATE DATABASE openit OWNER openit;
CREATE DATABASE keycloak OWNER keycloak;
-- Keep this the last statement: compose.yaml's healthcheck takes it as done.
REVOKE CONNECT, TEMPORARY ON DATABASE openit, keycloak, postgres, template1 FROM PUBLIC;
SQL
