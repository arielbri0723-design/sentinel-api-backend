# Sentinel API

[![tests](https://github.com/arielbri0723-design/sentinel-api-backend/actions/workflows/tests.yml/badge.svg)](https://github.com/arielbri0723-design/sentinel-api-backend/actions/workflows/tests.yml)

Backend de una red de alerta para conductores, en desarrollo.
El Hito 1 deja lista la base técnica y las funciones principales: API, base de datos geoespacial, autenticación con sesiones y alertas geolocalizadas con consulta por cercanía.
Incluye además una PWA mínima para validar el producto con un piloto cerrado; la app móvil en Flutter todavía no existe.

## Estado del proyecto

- **Hito 0 (completado):** infraestructura con Docker Compose, API en FastAPI con endpoints de salud y pruebas automáticas.
- **Hito 1 (Fases 1 a 3 completadas):** usuarios, autenticación con sesiones y alertas geolocalizadas con PostGIS.
  - **Fase 1:** capa de datos con SQLAlchemy 2.x y Alembic, tabla `users`, roles separados para la API y las migraciones.
  - **Fase 2:** registro, login, logout y sesiones opacas en Redis, con Argon2id, lockout y rate limit.
  - **Fase 3:** alertas con `geography(Point,4326)`, búsqueda por cercanía y RLS de Postgres.
- **Fase 7 (completada):** rate limit por IP compartido en Redis, dedupe atómico con advisory lock por usuario, cuota deslizante con devolución de cupo y borrado de alertas propias. Las Fases 5 y 6 están cerradas: dependencias al día, `pip-audit` en 0 y bloqueante, y `ruff` en CI.
- **Fase 4 (completada):** ciclo de vida y confianza de alertas: detalle, historial propio, `PATCH` para extender o cerrar, confirmaciones idempotentes y reportes privados con desglose. Detalle en `docs/FASE4.md`.
- **Cierre del backend (completado):** retiro de reportes propios y job de retención de alertas vencidas, con documentación y suite al día. Detalle en `docs/CIERRE_BACKEND.md`.
- **Despliegue mínimo (preparado):** Compose de producción con Caddy y TLS, scripts de backup/restore/deploy y runbook para un VPS. Falta ejecutarlo en un servidor real. Detalle en `docs/DESPLIEGUE.md`.
- **Cliente web / PWA (listo para el piloto):** mapa, registro, login, creación de alertas, confirmaciones, reportes, “Mis alertas”, cierre o borrado, compartir por WhatsApp y notificaciones push de alertas cercanas. Es same-origin, sin build ni Node: Caddy sirve `web/` y hace proxy de la API. Falta probarlo con 10 a 20 personas en un VPS. Detalle en `docs/DESPLIEGUE.md`.
- **CI:** `main` protegida con PR obligatorio y 4 checks estrictos (`pytest`, `integración`, `imagen Docker` y `cliente web`); los jobs corren `ruff`, `pip-audit` y las validaciones de la PWA como pasos bloqueantes.

## Tecnologías

- Python 3.12 · FastAPI 0.165 · Starlette 1.10 · Uvicorn 0.55 · Pydantic Settings 2.16
- SQLAlchemy 2.1 · Alembic 1.20 · psycopg 3.3 · GeoAlchemy2 0.21
- PostgreSQL 16 con PostGIS 3.4 (`postgis/postgis:16-3.4`) y RLS
- Redis 7 (persistencia AOF, con contraseña) para sesiones y lockout
- Argon2id (`pwdlib`) · email-validator
- Web Push: `pywebpush` 2.5 con VAPID y cifrado `aes128gcm`
- Docker y Docker Compose
- Pytest 9.2 · httpx2 2.17 · Ruff 0.17
- PWA sin build: HTML, CSS y JavaScript nativos · Leaflet 1.9.4 vendorizado

## Estructura

```text
sentinel-api-backend/
├── .github/
│   ├── dependabot.yml         # actualizaciones semanales
│   └── workflows/
│       └── tests.yml          # CI: lint, tests, imagen Docker e integración
├── api/
│   ├── app/
│   │   ├── models/
│   │   │   ├── alert.py        # modelo Alert con geography(Point,4326)
│   │   │   ├── base.py         # DeclarativeBase de SQLAlchemy
│   │   │   └── user.py         # modelo User
│   │   ├── routers/
│   │   │   ├── alerts.py       # crear, cercanas, detalle, historial y PATCH
│   │   │   ├── auth.py         # registro, login, logout y /auth/me
│   │   │   └── health.py
│   │   ├── schemas/
│   │   │   ├── alert.py        # validación y schemas de alertas
│   │   │   └── auth.py         # validación de auth
│   │   ├── services/
│   │   │   ├── alerts.py       # crear, buscar, leer y actualizar alertas
│   │   │   └── auth.py         # registro, login y logout
│   │   ├── cache.py           # cliente Redis y chequeo de salud
│   │   ├── config.py          # configuración desde el entorno
│   │   ├── database.py        # engine, sesiones y conexión a Postgres
│   │   ├── db.py              # chequeos de /ready
│   │   ├── dependencies.py    # usuario actual y contexto RLS
│   │   ├── limits.py          # cuota deslizante de publicación en Redis
│   │   ├── main.py
│   │   ├── ratelimit.py       # límite por IP en memoria o Redis
│   │   ├── security.py        # Argon2id y tokens opacos
│   │   └── sessions.py        # sesiones y lockout en Redis
│   ├── db/
│   │   └── init/
│   │       ├── 01-app-role.sh      # crea el rol sin privilegios
│   │       └── 02-migrator-role.sh # crea el rol DDL y la base de tests
│   ├── migrations/
│   │   ├── versions/
│   │   │   ├── 0001_usuarios.py            # crea la tabla users
│   │   │   ├── 0002_alertas.py             # crea alerts, RLS y políticas
│   │   │   ├── 0003_alertas_visibilidad.py # desacopla la visibilidad del estado
│   │   │   └── 0004_alertas_borrado.py     # permite borrar alertas propias vencidas
│   │   ├── env.py
│   │   └── script.py.mako
│   ├── tests/
│   │   ├── conftest.py
│   │   ├── test_alerts.py          # integración de alertas y RLS
│   │   ├── test_alert_limits.py    # integración de cuota y deduplicación
│   │   ├── test_alert_schemas.py   # validación de alertas
│   │   ├── test_auth.py            # integración de auth
│   │   ├── test_auth_schemas.py    # validación de auth
│   │   ├── test_database.py        # engine y normalización de URL
│   │   ├── test_dependencies.py    # integración con Postgres y Redis reales
│   │   ├── test_health.py
│   │   ├── test_migrations.py      # upgrade/downgrade en sentinel_test
│   │   ├── test_permisos_db.py     # la API no puede hacer DDL
│   │   ├── test_ratelimit.py
│   │   ├── test_ratelimit_redis.py  # integración del límite compartido
│   │   ├── test_security.py        # hash y tokens
│   │   └── test_user_model.py
│   ├── .dockerignore
│   ├── Dockerfile
│   ├── alembic.ini
│   ├── pytest.ini
│   └── requirements.txt
├── docs/
│   ├── CIERRE_BACKEND.md     # cierre del backend y retención
│   ├── DESPLIEGUE.md         # runbook del VPS y del piloto
│   ├── FASE4.md              # bitácora de la fase 4
│   ├── INFORME_HITO1.md      # informe completo del hito
│   └── INFORME_HITO1.pdf     # versión imprimible
├── deploy/
│   ├── Caddyfile             # TLS, CSP, estáticos de la PWA y proxy de la API
│   ├── docker-compose.prod.yml
│   └── .env.prod.example
├── scripts/
│   ├── backup.sh
│   ├── check_web.py          # validación estática de la PWA (sin Node)
│   ├── deploy.sh
│   └── restore.sh
├── web/                      # PWA servida por Caddy en el mismo origen
│   ├── assets/app.css
│   ├── icons/
│   ├── js/{app,api,config,map}.js
│   ├── vendor/leaflet/
│   ├── Caddyfile.dev         # proxy same-origin para desarrollo
│   ├── index.html
│   ├── manifest.webmanifest
│   └── sw.js
├── .env.example
├── .gitignore
├── docker-compose.yml
├── LICENSE
└── README.md
```

## Cómo ejecutarlo

Requisito: Docker Desktop **iniciado** (si no, `docker compose` falla con `cannot connect to the Docker daemon`).

1. Crea tu archivo de entorno:
   - Windows PowerShell: `Copy-Item .env.example .env`
   - Linux / macOS: `cp .env.example .env`
2. Abre `.env` y reemplaza los valores de ejemplo por contraseñas propias, largas, distintas entre sí y solo con letras y números. Los símbolos (`@ : / # ?`) rompen las URLs de conexión. Hay cinco contraseñas: `POSTGRES_PASSWORD`, `REDIS_PASSWORD`, `PGADMIN_PASSWORD`, `APP_PASSWORD` (la que usa la API para conectarse a Postgres) y `MIGRATION_PASSWORD` (solo la usan las migraciones). Este archivo no se sube al repositorio. Opcionalmente, `ALERT_RETENTION_DAYS` (30 por defecto) y `RETENTION_INTERVAL_HOURS` (24 por defecto) ajustan el job de retención. Para las notificaciones push hay que generar un par VAPID con `python -c` o un script de una sola vez y completar `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY` y `VAPID_SUBJECT`; sin las dos claves el envío queda apagado y la PWA esconde el botón. `PUSH_RADIUS_M` (15 km por defecto) decide qué alertas se consideran de la zona.
3. Levanta los servicios:

```bash
docker compose up --build
```

4. Para usar la PWA en desarrollo, levantá también el perfil `web` y abrí
   <http://127.0.0.1:8080>. Caddy sirve `web/` y hace proxy de `/auth`, `/alerts`
   y `/health` a la API, así que no hace falta CORS:

```bash
docker compose --profile web up -d --build
```

## Comandos útiles

```bash
docker compose ps                    # estado y salud de cada contenedor
docker compose logs -f api           # ver los logs de la API en vivo
docker compose down                  # apagar (los datos se conservan)

# Job de retención: una pasada manual
docker compose --profile jobs run --rm retention python -m app.jobs.retention

# Job de retención: una pasada cada RETENTION_INTERVAL_HOURS horas
docker compose --profile jobs up -d retention
```

> `docker compose down -v` borra también los volúmenes: **se pierden todos los datos** de Postgres y Redis. Solo para empezar de cero.

## Migraciones

El esquema lo administra Alembic. Las migraciones corren con el rol `sentinel_migrator`, que es el único con permisos DDL; la API usa `sentinel_app` y no puede crear ni borrar tablas. El servicio `migrate` no se levanta con `docker compose up`: se ejecuta a pedido.

```bash
# Aplicar las migraciones pendientes
docker compose --profile migrate run --rm migrate alembic upgrade head

# Ver la revisión actual
docker compose --profile migrate run --rm migrate alembic current

# Comprobar que los modelos y las migraciones estén sincronizados
docker compose --profile migrate run --rm migrate alembic check
```

Para probar la subida y la bajada completas se usa `migrate-test`, que apunta a la base descartable `sentinel_test` y nunca toca los datos reales:

```bash
docker compose --profile migrate run --rm migrate-test alembic downgrade base
docker compose --profile migrate run --rm migrate-test alembic upgrade head
```

## Servicios y puertos

Todos se exponen solo en `127.0.0.1` (tu computadora).

| Servicio | Puerto |
|---|---|
| API | 8000 |
| PWA (opcional: `docker compose --profile web up -d`) | 8080 |
| PostgreSQL + PostGIS | 5432 |
| pgAdmin (opcional: `docker compose --profile tools up`) | 5050 |
| Job de retención (opcional: `docker compose --profile jobs up -d retention`) | sin puerto |

Redis solo es accesible desde la red interna de Docker.

## Endpoints

Salvo `/health` y `/ready`, todas las rutas requieren `Authorization: Bearer <token>`.

- `GET /health`: la API está viva. No toca la base ni Redis.

```json
{ "status": "ok" }
```

- `GET /ready`: revisa PostgreSQL, PostGIS y Redis. Responde 200 si todo está bien y 503 si alguna dependencia falla. Los tres chequeos se ejecutan siempre, así se ve todo lo que está roto y no solo la primera falla.

```json
{ "status": "ok", "checks": { "database": true, "postgis": true, "redis": true } }
```

```json
{ "status": "degraded", "checks": { "database": true, "postgis": true, "redis": false } }
```

El chequeo de PostGIS no se conforma con que la extensión esté *disponible*: llama a `postgis_version()`, así que si falta el `CREATE EXTENSION` responde `false` en vez de dar un falso positivo.

### Autenticación

- `POST /auth/register` → 201, crea el usuario.
- `POST /auth/login` → 200 con `access_token`; 401 genérico si el email no existe o la clave es incorrecta.
- `POST /auth/logout` → 204, revoca la sesión.
- `GET /auth/me` → 200 con el usuario actual.

Los tokens son opacos (no JWT): en Redis solo se guarda su SHA-256, con TTL de 7 días. Cinco fallos de login en 15 minutos bloquean la cuenta temporalmente.

### Alertas

- `POST /alerts` → 201. Cuerpo: `kind`, `description`, `latitude`, `longitude`, `radius_m` y `expires_at` opcional (máximo 7 días). Devuelve 409 si el mismo usuario ya publicó esa categoría a menos de 100 m en los últimos 30 minutos, y 429 con `Retry-After` si agotó la cuota de 3 por minuto o 10 por hora.
- `GET /alerts/nearby?lat=&lon=&radius_m=&limit=` → 200, alertas activas ordenadas por distancia, con `distance_m`, `status`, `confirmations_count` y `last_confirmed_at`.
- `GET /alerts/{id}` → 200 con el detalle, `status` (`active`, `expired` o `closed`), `confirmations_count`, `last_confirmed_at` e `is_confirmed_by_me`. Una alerta vencida o cerrada solo la ve su dueño; para el resto devuelve 404.
- `GET /alerts/mine?status=&limit=&offset=` → 200, historial propio en cualquier estado, con `confirmations_count`, `last_confirmed_at`, `reports_count` y `reports_by_reason`. `status` es opcional (`active`, `expired`, `closed`), `limit` va de 1 a 100 (por defecto 20) y `offset` desde 0.
- `PATCH /alerts/{id}` → 200. El dueño extiende `expires_at` (futuro, máximo 7 días) o cierra con `is_active=false`. Solo sobre alertas activas: si ya venció o está cerrada devuelve 409; si es ajena o inexistente, 404.
- `POST /alerts/{id}/confirmations` → 204, idempotente. Confirma que una alerta activa de otro usuario sigue vigente; la propia devuelve 409 y una vencida o cerrada ajena, 404.
- `DELETE /alerts/{id}/confirmations` → 204, idempotente. Retira la confirmación propia, aunque la alerta ya no sea visible.
- `POST /alerts/{id}/reports` → 204, idempotente. Cuerpo: `reason` (`falsa`, `duplicada`, `peligrosa`, `spam`, `otro`) y `comment` opcional (máximo 500 caracteres). Solo alertas ajenas y activas; la propia devuelve 409 y una vencida o cerrada ajena, 404. El reporte es privado y no oculta la alerta.
- `DELETE /alerts/{id}/reports` → 204, idempotente. Retira el reporte propio, aunque la alerta ya esté cerrada; no puede borrar el reporte de otro usuario.
- `DELETE /alerts/{id}` → 204 si la alerta es propia, aunque esté vencida o desactivada; 404 si es ajena o inexistente.

Las alertas activas las ve cualquier usuario autenticado; el detalle de una vencida o cerrada y el historial propio quedan limitados al dueño. Crear, actualizar y borrar también quedan limitados al dueño mediante RLS de Postgres.

Las confirmaciones son una por usuario y alerta: la clave primaria compuesta hace idempotente el `POST` y la RLS impide confirmar la propia alerta, una alerta inactiva o insertar filas a nombre de otro. Cada usuario siempre ve y puede retirar sus propias confirmaciones, incluso cuando la alerta ya está cerrada; el contador y `last_confirmed_at` se calculan al leer, sin denormalizar.

Los reportes siguen la misma regla de una fila por usuario y alerta. La RLS deja ver al reportero los suyos y al dueño los de sus alertas, en cualquier estado; el reportero puede retirar el suyo con `DELETE /alerts/{id}/reports`. `/nearby` y el detalle nunca exponen reportes: el conteo y el desglose por motivo (`reports_count`, `reports_by_reason`) solo aparecen en `/alerts/mine`. Reportar no oculta la alerta.

El job de retención borra las alertas que vencieron hace más de `ALERT_RETENTION_DAYS` días (30 por defecto). Recorre a cada dueño con su contexto RLS, así que no puede borrar alertas ajenas, y las confirmaciones y reportes asociados se eliminan en cascada. Se ejecuta con `python -m app.jobs.retention` desde cron o con el servicio `retention` (`--profile jobs`), que repite la pasada cada `RETENTION_INTERVAL_HOURS` horas (24 por defecto).

La cuota de publicación se controla por cuenta y vive en Redis, con un script Lua que poda, evalúa y agrega las dos ventanas deslizantes en un solo viaje atómico. Un `pg_advisory_xact_lock` por usuario serializa la deduplicación y el `INSERT`: dos peticiones idénticas simultáneas devuelven una 201 y una 409. La deduplicación consulta la misma transacción donde RLS tiene el usuario fijado, y no filtra por `is_active`: si lo hiciera, desactivar una alerta y volver a publicarla sería el bypass más obvio. El 409 no devuelve el `id` de la alerta existente, para no convertirse en un oráculo de enumeración por sondeo de coordenadas.

La documentación automática (`/docs`, `/redoc`, `/openapi.json`) está desactivada a propósito.

## Pruebas

Los tests de la API simulan las dependencias, así que no necesitan Postgres ni Redis levantados:

```bash
docker compose run --rm --no-deps api python -m pytest -q
```

Los tests de integración (marcados `integration`) sí hablan con Postgres y Redis reales, y requieren los servicios arriba. Se ejecutan en el servicio `migrate-test`, que tiene la URL DDL de la base descartable para probar las migraciones:

```bash
docker compose up -d
docker compose --profile migrate run --rm migrate-test python -m pytest -q -m integration
```

Al cierre del backend la suite tiene **54 tests unitarios** y **105 de integración**. Uno de los de integración levanta uvicorn real en un subproceso y valida `/health` y `/ready`.

El comando `docker compose run --rm api python -m pytest -m integration` **no** sirve: la API no recibe `MIGRATION_DATABASE_URL` a propósito.

Uno de los tests fuerza `search_path=pg_catalog` para que `postgis_version()` no se resuelva y verifica que `check_postgis()` devuelva `false`. Es el test que impide que se repita el falso verde de `/ready`: con la implementación vieja (`pg_available_extensions`) falla.

En cada push a `main` y en cada pull request, GitHub Actions corre cuatro jobs en paralelo: los tests unitarios con Python 3.12, los tests dentro de la imagen Docker construida, los de integración contra servicios reales de PostGIS y Redis, y las validaciones del cliente web. El job de integración crea los roles, la base `sentinel_test` y aplica las migraciones antes de correr los tests. El job de imagen también valida el compose base, el compose de producción, el Caddyfile, la sintaxis de los scripts y el init de Postgres en un volumen limpio. El job `cliente web` corre `scripts/check_web.py` y valida los Caddyfile de desarrollo y producción. El estado se ve en el badge de arriba.

La PWA se puede validar sin Node ni navegador:

```bash
python scripts/check_web.py
```

Comprueba el manifiesto, los iconos PNG, los recursos referenciados por el HTML y el service worker, que no haya scripts ni estilos inline incompatibles con la CSP y que los tiles de OpenStreetMap estén permitidos con el `Referer` correcto.

## Despliegue

El despliegue de referencia es un VPS Linux con Docker Compose, Caddy y TLS automático. La guía completa está en [`docs/DESPLIEGUE.md`](docs/DESPLIEGUE.md).

```bash
cp deploy/.env.prod.example .env
chmod 600 .env
# Completar DOMAIN, ACME_EMAIL y las contraseñas.
./scripts/deploy.sh
```

- `deploy/docker-compose.prod.yml` agrega Caddy y los ajustes de producción.
- Caddy sirve la PWA en la raíz del dominio y hace proxy de `/auth`, `/alerts`, `/push`, `/events` y `/health` a la API, todo en el mismo origen.
- `scripts/backup.sh` genera un dump verificable; `scripts/restore.sh` lo prueba en una base descartable.
- `scripts/deploy.sh` hace backup previo, aplica migraciones y espera los healthchecks.
- `/ready` queda bloqueado desde internet; el monitoreo externo usa `/health`.

## Seguridad (nivel desarrollo)

- La API se conecta a Postgres con el rol `sentinel_app`, sin `SUPERUSER` ni `CREATEDB`. Es necesario para que las políticas RLS del Hito 1 se apliquen de verdad.
- Las migraciones usan un rol aparte, `sentinel_migrator`, con `CREATE` solo en el esquema `public`. La API nunca recibe esa clave.
- Las contraseñas se guardan con Argon2id; los tokens de sesión son opacos y en Redis solo queda su SHA-256.
- Las alertas usan RLS: sin sesión no se devuelve ninguna fila y solo el dueño puede crear o borrar. El estado de la alerta se filtra en la consulta, no en la política.
- `/ready` acepta hasta 30 peticiones por minuto por IP (429 y `Retry-After` después); el resto de las rutas, 120. `/auth/login` y `/auth/register` aceptan 60 intentos cada 15 minutos por IP (ampliado mientras el piloto se difunde, para no bloquear redes móviles con CGNAT); el lockout por cuenta sigue limitando la fuerza bruta. Las respuestas llevan headers de seguridad y no exponen CORS. El backend del límite es `memory` por defecto; `docker-compose.yml` usa `redis` para compartirlo entre procesos.
- `POST /alerts` suma a ese límite por IP una cuota por cuenta en Redis: 3 publicaciones por minuto y 10 por hora, con ventana deslizante y `Retry-After` desde el miembro más viejo. Un rechazo no consume cupo y, si el `INSERT` falla, el cupo se devuelve. El middleware por IP no distingue usuarios; esta capa sí, y comparte estado entre workers.
- Las suscripciones push tienen RLS por usuario y una PK propia: un usuario puede tener varios dispositivos y el mismo endpoint se actualiza sin duplicarse. El endpoint que envía el navegador se valida contra una lista de servicios conocidos (FCM, Mozilla, WNS, Apple) para que el servidor no pueda ser usado como proxy hacia direcciones internas. Las suscripciones que el servicio da de baja (404/410) se borran solas.
- El contenedor de la API corre como usuario sin privilegios (`appuser`), no como root.
- Redis exige contraseña y guarda sus datos con persistencia AOF.
- Las contraseñas viven en `.env`, que está en `.gitignore`.
- Los servicios solo escuchan en localhost. En producción, Caddy es el único punto de entrada público (80/443) y termina TLS; Postgres y la API no se publican a internet.
- El acceso a la base se limita con `connect_timeout` y `statement_timeout`, para que `/ready` nunca quede colgado.

## Sobre el desarrollo

Este proyecto es mi práctica para aprender backend. Lo construyo con ayuda de asistentes de IA para planificar, revisar y entender el código, y voy documentando lo que aprendo en cada hito.

## Autor

**Ariel Britez**: maquinista industrial que se está formando en Python y desarrollo de software. Este es mi primer proyecto backend.

GitHub: https://github.com/arielbri0723-design

## Licencia

MIT — ver [LICENSE](LICENSE).
