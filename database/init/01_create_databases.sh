#!/bin/bash
# Crée les bases de l'instance PostgreSQL unique et le rôle d'Airflow.
#
# À monter dans /docker-entrypoint-initdb.d. L'image officielle n'exécute ces
# scripts que si le répertoire de données est vide.
#
# Variable requise : AIRFLOW_DB_PASSWORD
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
