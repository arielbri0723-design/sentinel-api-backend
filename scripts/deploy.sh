#!/usr/bin/env bash
# Despliegue o actualización en el servidor.
# Uso: ./scripts/deploy.sh
# Requiere un .env de producción con DOMAIN y ACME_EMAIL.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/_compose.sh"

DOMAIN="${DOMAIN:-$(leer_env DOMAIN)}"
if [[ -z "$DOMAIN" ]]; then
  echo "error: falta DOMAIN en .env (copiá deploy/.env.prod.example)" >&2
  exit 1
fi

COMPOSE=(docker compose -f docker-compose.yml -f deploy/docker-compose.prod.yml)
"${COMPOSE[@]}" config -q

if [[ "$(stat -c '%a' .env 2>/dev/null || echo '')" != "600" ]]; then
  echo "aviso: .env no tiene permisos 600; ejecutá: chmod 600 .env" >&2
fi

if "${COMPOSE[@]}" ps postgres --status running -q 2>/dev/null | grep -q .; then
  echo "== backup previo =="
  ./scripts/backup.sh
fi

echo "== migraciones =="
"${COMPOSE[@]}" --profile migrate run --rm --build migrate

echo "== servicios =="
"${COMPOSE[@]}" up -d --build --wait --remove-orphans

echo "== retención =="
"${COMPOSE[@]}" --profile jobs up -d --wait retention

"${COMPOSE[@]}" ps
echo "despliegue OK: https://$DOMAIN/health"
