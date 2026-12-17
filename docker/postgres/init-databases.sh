#!/bin/sh
set -eu

# psql variables quote passwords as SQL literals, including special characters.
psql --username "$POSTGRES_USER" --dbname postgres --set ON_ERROR_STOP=1 \
  --set app_password="$APP_DB_PASSWORD" --set n8n_password="$N8N_DB_PASSWORD" <<'SQL'
CREATE USER competitor WITH PASSWORD :'app_password';
CREATE DATABASE competitor OWNER competitor;
REVOKE ALL ON DATABASE competitor FROM PUBLIC;
CREATE USER n8n WITH PASSWORD :'n8n_password';
CREATE DATABASE n8n OWNER n8n;
REVOKE ALL ON DATABASE n8n FROM PUBLIC;
SQL
