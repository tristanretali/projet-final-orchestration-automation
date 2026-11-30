#!/bin/bash
# Crée le rôle de supervision utilisé par postgres-exporter.
#
# Droits limités au rôle prédéfini pg_monitor (lecture des statistiques).
# Variable requise : EXPORTER_DB_PASSWORD
set -euo pipefail

: "${EXPORTER_DB_PASSWORD:?La variable EXPORTER_DB_PASSWORD est obligatoire}"

psql -v ON_ERROR_STOP=1 \
     -v exporter_password="$EXPORTER_DB_PASSWORD" \
     --username "$POSTGRES_USER" \
     --dbname postgres <<'SQL'
CREATE ROLE exporter LOGIN PASSWORD :'exporter_password';
GRANT pg_monitor TO exporter;
SQL
