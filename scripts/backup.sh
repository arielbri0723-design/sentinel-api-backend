#!/usr/bin/env bash
# Backup lógico de Postgres en formato custom de pg_dump.
# Uso: ./scripts/backup.sh
# Variables opcionales: BACKUP_DIR (backups), BACKUP_RETENTION_DAYS (14).
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/_compose.sh"

if [[ -z "${POSTGRES_USER:-}" || -z "${POSTGRES_DB:-}" ]]; then
  echo "error: falta POSTGRES_USER o POSTGRES_DB en .env" >&2
  exit 1
fi

backup_dir="${BACKUP_DIR:-backups}"
retention_days="${BACKUP_RETENTION_DAYS:-14}"
mkdir -p "$backup_dir"
chmod 700 "$backup_dir"

stamp="$(date -u +%Y%m%dT%H%M%SZ)"
file="$backup_dir/sentinel-$stamp.dump"
tmp="$file.part"
trap 'rm -f "$tmp"' EXIT

"${COMPOSE[@]}" exec -T postgres \
  sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' > "$tmp"

if [[ ! -s "$tmp" ]]; then
  echo "error: el backup quedó vacío" >&2
  exit 1
fi

# Verifica que el archivo sea un dump legible antes de darlo por bueno.
"${COMPOSE[@]}" exec -T postgres pg_restore -l < "$tmp" > /dev/null
mv "$tmp" "$file"
trap - EXIT

find "$backup_dir" -type f -name 'sentinel-*.dump' \
  -mtime +"$retention_days" -delete

echo "backup OK: $file"
