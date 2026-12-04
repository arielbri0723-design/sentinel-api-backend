#!/usr/bin/env bash
# Restaura un backup en una base descartable y verifica que tenga datos.
# Uso: ./scripts/restore.sh <archivo.dump> [base_destino]
#
# Por defecto restaura en `sentinel_restore`. Nunca toca la base de producción
# salvo que se pase ALLOW_PROD_RESTORE=1 de forma explícita.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/_compose.sh"

if [[ $# -lt 1 || $# -gt 2 ]]; then
  echo "uso: $0 <archivo.dump> [base_destino]" >&2
  exit 2
fi

dump="$1"
target="${2:-sentinel_restore}"

if [[ ! -s "$dump" ]]; then
  echo "error: no existe o está vacío: $dump" >&2
  exit 1
fi
if [[ ! "$target" =~ ^[a-zA-Z_][a-zA-Z0-9_]*$ ]]; then
  echo "error: nombre de base inválido: $target" >&2
  exit 1
fi
if [[ -z "${POSTGRES_USER:-}" || -z "${POSTGRES_DB:-}" ]]; then
  echo "error: falta POSTGRES_USER o POSTGRES_DB en .env" >&2
  exit 1
fi

if [[ "$target" == "$POSTGRES_DB" && "${ALLOW_PROD_RESTORE:-0}" != "1" ]]; then
  echo "error: '$target' es la base de producción." >&2
  echo "Usá una base descartable o ALLOW_PROD_RESTORE=1 si es intencional." >&2
  exit 1
fi

existe="$("${COMPOSE[@]}" exec -T postgres psql -U "$POSTGRES_USER" \
  -d postgres -tAc "SELECT 1 FROM pg_database WHERE datname = '$target'")"
if [[ "$existe" != "1" ]]; then
  "${COMPOSE[@]}" exec -T postgres createdb -U "$POSTGRES_USER" "$target"
fi

# Sin --no-owner: el dump conserva que las tablas sean de sentinel_migrator,
# requisito para que las migraciones futuras puedan alterarlas.
"${COMPOSE[@]}" exec -T postgres pg_restore -U "$POSTGRES_USER" -d "$target" \
  --clean --if-exists --exit-on-error < "$dump"

"${COMPOSE[@]}" exec -T postgres psql -U "$POSTGRES_USER" -d "$target" \
  -v ON_ERROR_STOP=1 -c \
  "SELECT (SELECT count(*) FROM users) AS usuarios, (SELECT count(*) FROM alerts) AS alertas;"

echo "restore OK en '$target'"
