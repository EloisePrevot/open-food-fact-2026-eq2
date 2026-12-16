#!/bin/sh
set -eu

dump=/snapshots/postgres.dump

query() {
  psql "$POSTGRES_URI" --quiet --tuples-only --no-align --command "$1"
}

is_filled() {
  [ "$(query "SELECT to_regclass('public.raw_artifacts') IS NOT NULL")" = "t" ] &&
    [ "$(query "SELECT EXISTS (SELECT 1 FROM raw_artifacts)")" = "t" ]
}

log_tables() {
  for table in raw_artifacts raw_records off_products; do
    query "ALTER TABLE IF EXISTS $table SET LOGGED"
  done
}

if [ ! -f "$dump" ]; then
  echo "PostgreSQL : aucun dump disponible, le pipeline remplira la base"
  exit 0
fi

if is_filled; then
  echo "PostgreSQL : base déjà remplie, restauration ignorée"
  exit 0
fi

echo "PostgreSQL : restauration depuis $dump"
query "DROP TABLE IF EXISTS raw_records, raw_artifacts, off_products, off_groupes"
pg_restore --no-owner --no-privileges --exit-on-error --dbname="$POSTGRES_URI" "$dump"
log_tables
