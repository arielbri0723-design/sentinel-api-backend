#!/usr/bin/env bash
# Utilidades compartidas por los scripts de despliegue.
# No ejecutar directamente: se carga con `source`.
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."

# Lee una clave del .env sin ejecutarlo como shell.
leer_env() {
  local clave="$1"
  { grep -E "^${clave}=" .env 2>/dev/null || true; } \
    | tail -n1 | cut -d= -f2- | tr -d '\r'
}

POSTGRES_USER="${POSTGRES_USER:-$(leer_env POSTGRES_USER)}"
POSTGRES_DB="${POSTGRES_DB:-$(leer_env POSTGRES_DB)}"
export POSTGRES_USER POSTGRES_DB

# Si el .env define DOMAIN, se asume producción y se suma el override.
COMPOSE=(docker compose)
if [[ -n "$(leer_env DOMAIN)" ]]; then
  COMPOSE+=(-f docker-compose.yml -f deploy/docker-compose.prod.yml)
fi
