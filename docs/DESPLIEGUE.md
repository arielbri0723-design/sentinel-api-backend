# Despliegue mínimo de Sentinel API

Guía para llevar el backend a un VPS con HTTPS, backups y actualizaciones
seguras. Es deliberadamente un solo servidor: alcanza para un piloto cerrado y
se puede reemplazar por infraestructura administrada cuando haya usuarios.

## 1. Qué incluye y qué no

Incluye:

- Docker Compose con `api`, `postgres`, `redis`, `retention` y `caddy`.
- PWA instalable servida por Caddy en la raíz del dominio, sin build ni Node.
- TLS automático con Let's Encrypt y redirección HTTP → HTTPS.
- `/ready` bloqueado desde internet; el monitoreo externo usa `/health`.
- Migraciones con el rol `sentinel_migrator`, separado de la API.
- Backup lógico, retención de backups y simulacro de restore.
- Script de despliegue con backup previo y espera de healthchecks.

No incluye:

- Alta disponibilidad, réplicas, balanceo ni multi-región.
- Base de datos administrada, WAF, CDN ni protección DDoS dedicada.
- Secretos en un vault; se usa un `.env` con permisos `600`.
- App Flutter ni hardware.
- Proveedor de tiles: el piloto usa los tiles estándar de OpenStreetMap, que no
  están pensados para tráfico alto.

## 2. Requisitos

- VPS Linux (Ubuntu 24.04 LTS o Debian 12), 2 vCPU y 2 GB de RAM como mínimo.
- Dominio propio con un registro `A` (y `AAAA` si hay IPv6) apuntando a la IP
  del VPS.
- Puertos `22`, `80` y `443` abiertos. **No** abras `5432` ni `8000`.
- Docker Engine y el plugin `docker compose` instalados.
- Acceso SSH con clave, sin contraseña.

Costo orientativo: USD 5 a 10 por mes de VPS y USD 10 a 15 por año de dominio.
Let's Encrypt no tiene costo.

## 3. Preparar el servidor

```bash
# Como root, una sola vez.
adduser --gecos "" sentinel
usermod -aG sudo sentinel
rsync --archive --chown=sentinel:sentinel ~/.ssh /home/sentinel/
mkdir -p /opt/sentinel
chown sentinel:sentinel /opt/sentinel

# Firewall.
ufw default deny incoming
ufw default allow outgoing
ufw allow 22/tcp
ufw allow 80/tcp
ufw allow 443/tcp
ufw enable

# Actualizaciones de seguridad automáticas.
apt update && apt install -y unattended-upgrades
dpkg-reconfigure --priority=low unattended-upgrades
```

Instalá Docker siguiendo la documentación oficial del proveedor de tu
distribución, agregá tu usuario al grupo `docker` y verificá:

```bash
sudo usermod -aG docker sentinel
# Cerrá y volvé a abrir la sesión SSH para que tome el grupo.
docker --version
docker compose version
```

## 4. Primer despliegue

```bash
sudo -iu sentinel
cd /opt/sentinel
git clone https://github.com/arielbri0723-design/sentinel-api-backend.git .

cp deploy/.env.prod.example .env
chmod 600 .env
```

Editá `.env`:

- `DOMAIN`: el dominio real, sin `https://`.
- `ACME_EMAIL`: un correo válido para Let's Encrypt.
- Las cuatro contraseñas: generá cada una con `openssl rand -hex 32`.
- No uses símbolos en las contraseñas: rompen las URLs de conexión.
- `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY` y `VAPID_SUBJECT`: generá un par
  propio para producción (no reutilices el del piloto) y pegalo en `.env`.
  Sin las dos claves el push queda apagado. Con el código ya desplegado:

  ```bash
  docker compose --profile migrate run --rm --no-deps migrate python - <<'PY'
  import base64
  from cryptography.hazmat.primitives import serialization
  from cryptography.hazmat.primitives.asymmetric import ec

  clave = ec.generate_private_key(ec.SECP256R1())
  privada = clave.private_bytes(
      serialization.Encoding.DER,
      serialization.PrivateFormat.PKCS8,
      serialization.NoEncryption(),
  )
  publica = clave.public_key().public_bytes(
      serialization.Encoding.X962,
      serialization.PublicFormat.UncompressedPoint,
  )
  codificar = lambda b: base64.urlsafe_b64encode(b).decode().rstrip("=")
  print("VAPID_PUBLIC_KEY=" + codificar(publica))
  print("VAPID_PRIVATE_KEY=" + codificar(privada))
  PY
  ```

Antes de levantar, confirmá que el dominio ya resuelve al VPS:

```bash
getent hosts "$(grep '^DOMAIN=' .env | cut -d= -f2 | tr -d '\r')"
```

Desplegar:

```bash
chmod +x scripts/*.sh
./scripts/deploy.sh
```

El script valida el compose, hace un backup si ya había datos, aplica las
migraciones, levanta los servicios y espera los healthchecks.

Verificar:

```bash
curl -fsS "https://$(grep '^DOMAIN=' .env | cut -d= -f2 | tr -d '\r')/health"
# {"status":"ok"}

curl -o /dev/null -s -w '%{http_code}\n' \
  "https://$(grep '^DOMAIN=' .env | cut -d= -f2 | tr -d '\r')/ready"
# 404: /ready está bloqueado desde internet

docker compose -f docker-compose.yml -f deploy/docker-compose.prod.yml ps
docker compose -f docker-compose.yml -f deploy/docker-compose.prod.yml logs -f caddy
```

### Cliente web y primer piloto

Caddy ya sirve `./web:/srv/web:ro` en la raíz del dominio. No hay un contenedor
aparte ni un paso de build: el mismo `deploy.sh` publica la PWA. Verificá:

```bash
curl -sI "https://$(grep '^DOMAIN=' .env | cut -d= -f2 | tr -d '\r')/" \
  | grep -iE 'HTTP/|content-security-policy|referrer-policy'
# 200, CSP estricta y strict-origin-when-cross-origin

curl -s "https://<dominio>/manifest.webmanifest" | head
```

En el navegador, la app debe cargar sin errores en consola, mostrar los tiles,
permitir instalar la PWA y sobrevivir a un recargado sin conexión (shell). El
service worker nunca cachea `/auth`, `/alerts`, `/push`, `/events`, `/health` ni los tiles.

Con dos cuentas, activá la campana en una y publicá una alerta desde la otra
dentro del radio (`PUSH_RADIUS_M`, 15 km por defecto): debe aparecer la
notificación y, al tocarla, abrir el detalle. Revisá además que el botón de
prueba (`/push/test` desde la app) llegue al dispositivo. En iPhone el push
requiere iOS 16.4+ y la PWA agregada a la pantalla de inicio.

Antes de abrir el registro, probá el flujo completo con dos cuentas: crear,
confirmar, reportar, extender, cerrar, eliminar y salir. El piloto debe ser
cerrado y con invitación: 10 a 20 personas de una misma comunidad o barrio,
durante 2 o 3 semanas.

Qué mirar en el piloto:

- Cuántas cuentas vuelven a abrir la app al menos dos días distintos.
- Alertas creadas por persona y cuántas reciben confirmaciones.
- Reportes por motivo y alertas eliminadas por sus dueños.
- Errores de consola y respuestas 4xx/5xx en los logs de Caddy y la API.

Sentinel no es un servicio de emergencia. Antes de invitar gente, dejá claro que
no reemplaza al 911 y que no se toleran datos personales, acusaciones ni
vigilantismo. Si aparecen reportes de doxxing, cortá el piloto y revisá el caso
antes de seguir.

## 5. Backups y restore

Backup manual:

```bash
./scripts/backup.sh
# backup OK: backups/sentinel-20261204T030000Z.dump
```

El script usa `pg_dump -Fc`, verifica que el archivo sea legible y borra los
backups más viejos que `BACKUP_RETENTION_DAYS` (14 por defecto). El directorio
`backups/` queda fuera de Git y con permisos `700`.

Cron diario a las 03:15:

```cron
15 3 * * * cd /opt/sentinel && ./scripts/backup.sh >> /opt/sentinel/backup.log 2>&1
```

Simulacro de restore (mensual, obligatorio antes de confiar en el backup):

```bash
./scripts/restore.sh backups/sentinel-20261204T030000Z.dump
# restore OK en 'sentinel_restore'
```

El restore va a `sentinel_restore` por defecto y se niega a tocar la base de
producción salvo `ALLOW_PROD_RESTORE=1`. Verificá los conteos que imprime y que
`users` y `alerts` sigan siendo de `sentinel_migrator`; si el dueño cambia, las
migraciones futuras fallan. Después borrá la base de prueba:

```bash
docker compose -f docker-compose.yml -f deploy/docker-compose.prod.yml \
  exec -T postgres dropdb -U "$(grep '^POSTGRES_USER=' .env | cut -d= -f2 | tr -d '\r')" sentinel_restore
```

Guardá una copia del backup fuera del VPS (por ejemplo, almacenamiento de
objetos cifrado). Un backup que vive en el mismo disco no protege de perder el
servidor.

## 6. Actualizar

```bash
cd /opt/sentinel
git pull --ff-only
./scripts/deploy.sh
```

El script hace backup antes de migrar. Las migraciones son **solo hacia
adelante**: si una versión nueva rompe el esquema, volver a un commit anterior
no revierte la base. En ese caso se restaura el backup, con la pérdida de datos
posterior a ese backup.

## 7. Rollback

```bash
cd /opt/sentinel
git checkout <commit-o-tag-anterior>
./scripts/deploy.sh
```

Si el esquema cambió de forma incompatible, el rollback de código no alcanza:
pará la API y la retención, restaurá el backup previo sobre la base de producción
y asumí la pérdida de datos posteriores. Por eso el backup previo al deploy es
obligatorio.

```bash
cd /opt/sentinel
docker compose -f docker-compose.yml -f deploy/docker-compose.prod.yml \
  --profile jobs stop api retention
ALLOW_PROD_RESTORE=1 ./scripts/restore.sh backups/sentinel-<fecha>.dump \
  "$(grep '^POSTGRES_DB=' .env | cut -d= -f2 | tr -d '\r')"
docker compose -f docker-compose.yml -f deploy/docker-compose.prod.yml \
  --profile jobs up -d --wait
```

## 8. Monitoreo mínimo

- Uptime externo cada minuto contra `https://<dominio>/health`.
- Alerta si el chequeo falla dos veces seguidas.
- Espacio en disco del VPS por debajo del 80 %.
- Reinicios inesperados de contenedores (`docker compose ps`).
- Vencimiento del certificado: Caddy renueva solo; igual conviene una alerta a
  14 días.
- Revisión semanal de `docker compose logs --tail=200 api` y `caddy`.

Opcional: Uptime Kuma en el mismo VPS o un servicio externo gratuito.

## 9. Checklist de seguridad

- [ ] `.env` con permisos `600` y fuera de Git.
- [ ] Contraseñas distintas, largas y sin símbolos.
- [ ] `5432` y `8000` cerrados en el firewall.
- [ ] SSH solo con clave; contraseña y login de root deshabilitados.
- [ ] `/ready` responde 404 desde internet.
- [ ] La PWA carga en la raíz, con CSP y `Referrer-Policy` correctos.
- [ ] HTTPS válido y HSTS presente.
- [ ] Backup diario y restore de prueba exitoso.
- [ ] Copia externa del backup.
- [ ] Actualizaciones de seguridad automáticas.
- [ ] Alerta de caída configurada.

## 10. Criterios de aceptación de la fase

- `https://<dominio>/health` responde `200` con `{"status":"ok"}`.
- `/ready` responde `404` desde internet.
- El certificado TLS es válido y renueva sin intervención.
- Un backup diario se genera y un restore en `sentinel_restore` devuelve los
  mismos conteos de `users` y `alerts`.
- Un deploy desde `main` termina con los servicios sanos y la retención
  corriendo.
- Reiniciar el VPS deja los servicios arriba sin pasos manuales.
- `https://<dominio>/` sirve la PWA instalable y el flujo de dos cuentas
  (crear, confirmar, reportar, cerrar y eliminar) funciona sin errores.
- El piloto cerrado mide retorno real: al menos una parte de los invitados
  vuelve a abrir la app en días distintos, no solo el día de la invitación.
