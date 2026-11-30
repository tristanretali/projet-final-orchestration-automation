#!/bin/bash
# Exécuté par l'image PostgreSQL uniquement si le répertoire de données est vide.
set -euo pipefail

: "${AIRFLOW_DB_PASSWORD:?La variable AIRFLOW_DB_PASSWORD est obligatoire}"

psql -v ON_ERROR_STOP=1 \
     -v airflow_password="$AIRFLOW_DB_PASSWORD" \
     --username "$POSTGRES_USER" \
     --dbname postgres <<'SQL'
CREATE ROLE airflow LOGIN PASSWORD :'airflow_password';
CREATE DATABASE airflow OWNER airflow;

-- La base sales existe déjà si POSTGRES_DB=sales.
SELECT 'CREATE DATABASE sales'
WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = 'sales')
\gexec
SQL
