# Informe del Hito 1 — Sentinel API Backend

**Actualizado:** 5 de diciembre de 2026  
**Repositorio:** https://github.com/arielbri0723-design/sentinel-api-backend  
**Rama de trabajo:** `feat/pwa-piloto` (pendiente de PR)  
**Último commit en `origin/main` antes de este cambio:** `f409603 feat: preparar despliegue minimo con Caddy, backups y runbook (#36)`  
**Estado general:** Hito 0 cerrado; Hito 1 con Fases 1, 2, 3, 4, 5, 6 y 7 cerradas, más el cierre del backend, el kit de despliegue mínimo y la PWA para el piloto.  
**Cobertura:** Hito 0 completo desde el esqueleto inicial (sección 2.1), Fases 1, 2, 3, 4, 5 y 7 del Hito 1, cierre del backend (sección 13), preparación del despliegue (sección 14) y PWA del piloto (sección 15). Los pendientes conocidos están en la sección 7.

Este documento resume desde el comienzo hasta hoy: qué se hizo, por qué, qué decisiones quedaron fijadas, qué comandos se ejecutaron, qué incidentes ocurrieron y qué sigue. Está pensado para que pueda entregarse a otro agente sin pérdida de contexto.

---

## 1. Resumen ejecutivo

| Fase | Estado | Commit en `main` | PR | CI |
|---|---|---|---|---|
| Fase 0 — Línea base | Completada | `b938a83` | — | Verde |
| Fase 1 — Base de datos y usuarios | Completada | `49c1457` | #8 | Verde |
| Fase 2 — Autenticación y sesiones | Completada | `6c46f3c` | #9 | Verde |
| Fase 3 — Alertas con PostGIS y RLS | Completada | `ed9b214` + `fcf4b16` | Mergeado (squash) | Verde |
| Adelanto Fase 6 — cuota y deduplicación | Completada | `f07a8de` | #11 | Verde |
| Fase 5 — ruff / pip-audit / Dependabot | Completada | `3a3cbbe`, `5ddc4c3`, `1062ee8`, `180d167`, `238db36`, `c0fef94`, `c3c9174`, `6d6888f`, `5d6a2ac`, `c4d3b5f`, `04ce2bc`, `e4e0711`, `b003c0b` | #1 a #7, #15 a #24 | Verde |
| Fase 6 — Documentación final | Completada (README, AGENTS y PDF) | — | — | — |
| Fase 7 — Endurecimiento acotado | Completada | `345eb61`, `7dcca0e`, `815ebea` | #27, #28, #29 | Verde |
| Fase 4 — Ciclo de vida y confianza | Completada | `4f37dd9`, `d97074c`, `e97fbab` | #31, #32, #33 | Verde |
| Cierre del backend — reportes y retención | Completada | `4f0dfce` | #35 | Verde |
| Despliegue mínimo — Compose, Caddy y backups | Completada | `f409603` | #36 | Verde |
| PWA para el piloto — cliente web same-origin | Preparada en rama | Pendiente de PR | — | Local verde |

Resultados de tests al cierre:

- **54 tests unitarios** verdes.
- **105 tests de integración** verdes.
- `alembic check`: sin operaciones pendientes.
- `/health` y `/ready`: 200, con `database`, `postgis` y `redis` en `true`.
- `docker compose config -q`: OK, también con el override de producción.
- Caddyfile: `Valid configuration`; init en volumen limpio: roles, logins y PostGIS OK.
- Backup y restore de prueba: 1 usuario, 0 alertas, OK.
- `pip-audit` (2/12): **0 avisos** en las dependencias fijadas y paso **bloqueante** en CI (#18). Antes eran 14 avisos (7 únicos) en `starlette 0.41.3`; la corrección exigió subir FastAPI y Starlette.
- `ruff` (2/12): **0 hallazgos** con la configuración de `api/pyproject.toml`; `ruff check .` corre en el job `pytest` (#23).

> El PR de la Fase 3 se integró con squash, por eso los commits locales `e4db557` y `e3e5c20` aparecen en `origin/main` como `ed9b214` y `fcf4b16`. El contenido es idéntico.

---

## 2. Línea de tiempo detallada

### 2.1 Hito 0 — Desde el esqueleto hasta la línea base

**Período:** 23–25 de noviembre de 2026  
**Commits:** `38f3755` → `b938a83` (20 commits)  
**Resultado:** infraestructura reproducible, API con `/health` y `/ready`, 7 unitarios + 5 de integración verdes, CI con auditoría de dependencias y Dependabot activo.

#### 2.1.1 El esqueleto inicial (`38f3755`, 23 de noviembre)

Primer commit del repositorio. No había aplicación previa: se creó la estructura completa en una sola entrega.

| Archivo | Contenido original |
|---|---|
| `docker-compose.yml` | Tres servicios: `postgres` (`postgis/postgis:16-3.4`, volumen `pgdata`, puerto `127.0.0.1:5432`), `redis` (`redis:7`, `appendonly yes`, `requirepass`, volumen `redisdata`) y `api` (build `./api`, puerto `127.0.0.1:8000`, `depends_on` con healthchecks). Después se sumó `pgadmin` bajo el perfil `tools`. |
| `.env.example` | `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `REDIS_PASSWORD`, `PGADMIN_EMAIL`, `PGADMIN_PASSWORD`. `.env` quedó excluido por `.gitignore` desde el primer commit. |
| `api/Dockerfile` | `python:3.12-slim`, `WORKDIR /srv`, instalación de requirements, usuario no root `appuser`, `CMD uvicorn app.main:app`. |
| `api/requirements.txt` | `fastapi==0.115.6`, `uvicorn[standard]==0.34.0`, `psycopg[binary,pool]==3.2.3`, `redis==5.2.1`, `pydantic-settings==2.7.0`, `pytest==8.3.4`, `httpx==0.28.1`. |
| `api/app/config.py` | `Settings(BaseSettings)` con `database_url` y `redis_url`, inyectadas por compose. |
| `api/app/db.py` | `check_database()` con `psycopg.connect(...).execute("SELECT 1")`; `check_postgis()` consultaba `pg_available_extensions`. |
| `api/app/cache.py` | `check_redis()` con `redis.Redis.from_url(...).ping()`. |
| `api/app/routers/health.py` | `GET /health` → `{"status":"ok"}` sin tocar dependencias; `GET /ready` → `200` / `503` con `{"status", "checks": {database, postgis, redis}}`, sin filtrar detalles internos. |
| `api/app/main.py` | `FastAPI(title="Red de alerta - API", version="0.1.0")`, sin `/docs`, `/redoc` ni `/openapi.json`. |
| `api/tests/test_health.py` | 4 unitarios: `/health`, `/ready` OK, `/ready` degradado y documentación privada. Las dependencias se simulaban con `monkeypatch`. |

Decisiones del esqueleto que se mantuvieron: sin documentación pública, endpoints separados para "vivo" y "listo", y credenciales solo por entorno.

#### 2.1.3 Documentación, licencia y nombres (23–24 de noviembre)

| Commit | Cambio | Motivo |
|---|---|---|
| `f608f2f` | `Remove rule from README` | Se sacó una nota duplicada del README. |
| `6626b05` | README detallado | Se agregaron tecnologías, arquitectura, funciones, configuración, ejecución local, verificación y seguridad. |
| `e3c83f3` | `docs: migrate README to Sentinel API` | El README todavía hablaba del nombre anterior. |
| `5614a45` | Estado del proyecto y datos del autor | Se actualizó la descripción y la sección de autor. |
| `5adbd3d` | Licencia MIT | Sin licencia, el código queda con todos los derechos reservados por defecto. |
| `d4f1406` | README con tecnologías | Se completó la lista de stack. |
| `22fc0a8` | Restaurar la introducción | La descripción del repositorio se había pegado dentro del README y duplicaba la sección "Tecnologías"; esa descripción es metadata de GitHub, no del archivo. |
| `0d07447` | Unificar `sentinel-api-backend` | Nombre del proyecto, del repositorio y del compose alineados. |
| `527c603` | Renombrar base y usuario a `sentinel` | Un clon nuevo arrancaba consistente de punta a punta. **Nota importante:** un volumen `pgdata` ya inicializado conserva la base y el rol viejos. Por eso el `.env` local sigue con `POSTGRES_DB=redalerta` y `POSTGRES_USER=redalerta` y **no se recreó el volumen**. |
| `b84e2f9` | Alinear ejemplos de `.env` | El comentario pedía contraseñas solo con letras y números, pero los ejemplos tenían guiones; además decía que agregaras `.env` a `.gitignore` cuando ya estaba. |
| `1e2b4a4` | `AGENTS.md` | OpenCode lo carga en cada sesión: stack, comandos, convenciones, estado del hito y advertencia sobre el `.env` local y el volumen existente. |

#### 2.1.4 Correcciones funcionales y endurecimiento (24 de noviembre)

**`f99c975 fix: check_postgis verificaba disponibilidad, no instalacion`**

- `pg_available_extensions` responde que PostGIS *puede* instalarse, así que `/ready` daba verde aunque faltara `CREATE EXTENSION`.
- Se cambió por `SELECT postgis_version()`, que obliga a cargar la extensión y falla si no está.
- Se agregaron `statement_timeout=3000` y `connect_timeout=3` en los chequeos de base, logging del error en el servidor (el cliente solo ve un booleano), `socket_timeout` y cliente Redis único, y `@lru_cache` en `get_settings()`.
- Compose: variables obligatorias con `${VAR:?mensaje}`, `pg_isready -h 127.0.0.1` con `start_period: 40s` (durante `initdb` el entrypoint levanta un Postgres temporal que solo escucha por socket), `REDISCLI_AUTH` para no mandar la clave por argumento visible en `ps`, `shm_size`, `stop_grace_period` y volumen para pgAdmin.

**`2b1dc0d fix(docker): /srv escribible por appuser`**

- pytest no podía crear `/srv/.pytest_cache` y avisaba `Permission denied` en cada corrida.
- `appuser` pasó a ser dueño de `/srv` y los `COPY` usan `--chown`.

#### 2.1.5 CI y tests de integración (24 de noviembre)

**`a1c4f8d ci: correr tests en cada push y validar el compose`**

- Dos jobs: `pytest (Python 3.12)` y build de la imagen + tests dentro del contenedor + `docker compose config`.
- Se agregó el badge del workflow al README.

**`d9c8bd5 test: tests de integracion contra Postgres/PostGIS y Redis`**

- Nuevo `api/tests/test_dependencies.py` con el marker `integration` y `api/pytest.ini` para dejar esa suite fuera de la corrida por defecto; el Dockerfile copia `pytest.ini` para que la configuración exista dentro de la imagen.
- `test_postgis_ausente_devuelve_false` protege el fix de `/ready`. Originalmente creaba una base temporal; con la implementación vieja el test fallaba (`assert True is False`), verificado por mutación.
- Después de `361dc08` la API perdió `CREATEDB`, así que el test se adaptó: usa `SET search_path = pg_catalog` para simular una base sin PostGIS sin crear ni borrar bases. Esa es la versión que describe el README corregido en `d455b9c`.

**`c71c2a4 ci: job de integracion con servicios de PostGIS y Redis`**

- Postgres y Redis como `services` de GitHub Actions con healthchecks.
- El job corre `pytest -m integration`, de modo que el arreglo de `/ready` queda protegido en el CI.

#### 2.1.6 Seguridad (25 de noviembre)

**`361dc08 fix(seguridad): la API usa un rol de Postgres sin privilegios`**

- El superusuario del cluster hacía que RLS no se aplicara y que cualquier bug de SQL tuviera control total.
- Se creó `api/db/init/01-app-role.sh`: rol `sentinel_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE` con `CONNECT` en la base y `USAGE` en `public`. El script es idempotente y también se aplicó al volumen existente.
- `DATABASE_URL` de la API pasó a usar ese rol; `APP_PASSWORD` se agregó a `.env.example`.
- Nuevo test de integración `test_la_api_no_usa_superusuario`: comprueba `rolsuper = false` y `rolcreatedb = false`.

**`b053d44 feat(seguridad): limite de peticiones y cabeceras de respuesta`**

- `api/app/ratelimit.py`: ventana deslizante en memoria por `(IP, ruta)`, con `RateLimitMiddleware`. Límites originales: `/ready` 30/min, `/auth/login` 5/15 min, resto 120/min; respuesta `429` con `Retry-After`.
- Todas las respuestas llevan cabeceras restrictivas (`X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Content-Security-Policy`) y no se exponen CORS.
- Los tests limpian el contador con `reset_rate_limits()` en cada caso. El backend en memoria sigue disponible para tests y un solo worker; desde la Fase 7 `docker-compose.yml` usa Redis para compartirlo entre procesos (sección 9). El lockout de login real quedó en Redis en la Fase 2.

#### 2.1.7 Cierre del Hito 0 (`b938a83`, 25 de noviembre)

- `pip-audit` quedó como paso **informativo** porque las versiones fijadas tienen avisos conocidos; hacerlo bloqueante exigía subir FastAPI y pytest (resuelto en #18).
- Dependabot activo con actualizaciones semanales. En ese momento los 7 PRs quedaron abiertos para la Fase 5.
- Línea base de vulnerabilidades al cierre del Hito 0: **16 avisos** en `pytest 8.3.4` y `starlette 0.41.3`. Al cierre de este informe quedan **0**: #18 subió FastAPI/starlette y dejó `pip-audit` bloqueante (detalle en 2.6).
- Chequeo final: `/health` → `200 {"status":"ok"}`; `/ready` → `200` con `database`, `postgis` y `redis` en `true`; 7 unitarios y 5 de integración verdes; `docker compose config -q` → OK.

#### 2.1.8 Estado del Hito 0 al iniciar el Hito 1

- `main` sincronizado en `b938a83`, árbol limpio.
- Docker Desktop estaba apagado; se inició y se levantó el stack.
- Se creó la rama `hito-1` para la Fase 1.
- Los volúmenes `pgdata` y `redisdata` se conservaron: no se ejecutó `docker compose down -v` ni se borró ninguna base.

### 2.2 Fase 1 — Capa de datos y tabla de usuarios

**Commit local:** `c0cb410 feat(db): agregar Alembic y la tabla de usuarios`  
**Merge en `main`:** `49c1457` (PR #8, CI verde)  
**Tests:** 9 unitarios + 8 de integración.

Archivos creados:

| Archivo | Contrato |
|---|---|
| `api/app/database.py` | Engine SQLAlchemy 2.x síncrono, `SessionLocal`, `get_session()`, `probe_connection()`. Normaliza `postgresql://` a `postgresql+psycopg://`. |
| `api/app/models/base.py` | `Base(DeclarativeBase)`. |
| `api/app/models/user.py` | Modelo `User`: UUID, email normalizado, `password_hash`, `created_at`, `is_active`. |
| `api/app/models/__init__.py` | Exporta `Base` y `User` para Alembic. |
| `api/alembic.ini` | Configuración sin URL hardcodeada. |
| `api/migrations/env.py` | Lee `MIGRATION_DATABASE_URL`, falla si falta y excluye tablas internas de PostGIS del autogenerate. |
| `api/migrations/script.py.mako` | Plantilla de revisiones. |
| `api/migrations/versions/0001_usuarios.py` | Crea `users`, constraints y GRANT DML a `sentinel_app`. |
| `api/db/init/02-migrator-role.sh` | Crea `sentinel_migrator` y `sentinel_test` de forma idempotente. |
| `api/tests/test_database.py` | Normalización de URL. |
| `api/tests/test_user_model.py` | Email en minúsculas. |
| `api/tests/test_migrations.py` | `upgrade head` / `downgrade base` en `sentinel_test`. |
| `api/tests/test_permisos_db.py` | `sentinel_app` no puede DDL; dueño es `sentinel_migrator`. |

Archivos modificados:

| Archivo | Cambio |
|---|---|
| `api/app/db.py` | Los chequeos de `/ready` usan el engine de SQLAlchemy, sin psycopg crudo. |
| `api/requirements.txt` | `sqlalchemy==2.0.58`, `alembic==1.20.1`; psycopg sin el extra `pool`. |
| `api/Dockerfile` | Copia `alembic.ini` y `migrations/`. |
| `api/tests/test_dependencies.py` | Adaptado a `probe_connection()` y `SET LOCAL search_path`. |
| `docker-compose.yml` | Servicios `migrate` y `migrate-test` bajo el perfil `migrate`. |
| `.env.example` | Documenta `MIGRATION_PASSWORD`. |
| `.github/workflows/tests.yml` | Crea roles, `sentinel_test`, aplica migraciones y corre integración. |

### 2.3 Documentación intermedia

- `1940891 docs: aclarar el uso de asistentes de IA en el desarrollo` (creado y pusheado por Ariel).
- `d455b9c docs: actualizar el README con la Fase 1` (push a `main`). Corrige:
  - Estado del proyecto: Hito 1 en curso, Fase 1 completada.
  - Tecnologías: agrega SQLAlchemy, Alembic y psycopg.
  - Árbol de archivos con los archivos nuevos.
  - Cantidad de contraseñas: cinco, con `MIGRATION_PASSWORD`.
  - Comando correcto de integración: `docker compose --profile migrate run --rm migrate ...`.
  - Descripción real del test de PostGIS ausente (`search_path=pg_catalog`, no base temporal).
  - Sección nueva de migraciones y separación de roles.

### 2.4 Fase 2 — Autenticación y sesiones

**Commit local:** `41dc177 feat(auth): agregar registro, login y sesiones opacas`  
**Merge en `main`:** `6c46f3c` (PR #9, CI verde)  
**Tests:** 21 unitarios + 17 de integración.

Archivos creados:

| Archivo | Contrato |
|---|---|
| `api/app/security.py` | Argon2id vía `pwdlib`, hash señuelo, token opaco, SHA-256. |
| `api/app/sessions.py` | Sesiones en Redis (TTL 7 días), revocación y lockout por cuenta. |
| `api/app/schemas/auth.py` | `RegisterRequest`, `LoginRequest`, `TokenResponse`, `UserResponse`. |
| `api/app/services/auth.py` | Registro, login, logout y búsqueda de usuario. |
| `api/app/dependencies.py` | `get_current_user` y `get_token` con `HTTPBearer(auto_error=False)`. |
| `api/app/routers/auth.py` | `/auth/register`, `/auth/login`, `/auth/logout`, `/auth/me`. |
| `api/tests/test_security.py` | Hash, verify, token y hash señuelo. |
| `api/tests/test_auth_schemas.py` | Validación Pydantic y normalización de email. |
| `api/tests/test_auth.py` | 9 tests de integración de los endpoints. |

Archivos modificados:

| Archivo | Cambio |
|---|---|
| `api/app/main.py` | Incluye el router de auth. |
| `api/app/cache.py` | `get_redis()` público; un solo cliente por proceso. |
| `api/app/ratelimit.py` | `/auth/register` con 5 intentos / 15 min. |
| `api/requirements.txt` | `pwdlib[argon2]==0.4.2`, `email-validator==2.4.0`. |
| `api/tests/conftest.py` | Fixture que aísla Redis DB 15 y borra usuarios de prueba. |
| `docker-compose.yml` | `migrate` y `migrate-test` usan Redis DB 15. |
| `.github/workflows/tests.yml` | Job de integración usa Redis DB 15. |

### 2.5 Fase 3 — Alertas geolocalizadas con PostGIS y RLS

**Commits locales:** `e4db557 feat(geo): agregar alertas PostGIS con RLS` y `e3e5c20 fix(geo): desacoplar la visibilidad de las alertas de su estado`  
**Merge en `origin/main`:** `ed9b214` y `fcf4b16` (PR mergeado con squash, CI verde)  
**Tests:** 36 unitarios + 43 de integración (32 al cerrar la Fase 3; 43 tras sumar cuota y deduplicación).

Decisiones de diseño:

- RLS controla **autenticación y ownership**; el estado de la alerta (`is_active`, `expires_at`) se filtra en la consulta, no en la política `SELECT` (ver 2.5.2).
- Cualquier usuario autenticado puede **leer** alertas activas; insertar, modificar y borrar queda restringido al dueño.
- Borrar una alerta ajena o inexistente devuelve **404**, sin revelar si existe. Desde la migración `0004_alertas_borrado`, el dueño también puede borrar sus alertas vencidas o desactivadas.
- Las respuestas no exponen `user_id` ni datos del autor.

Archivos creados:

| Archivo | Contrato |
|---|---|
| `api/app/models/alert.py` | Modelo `Alert` con `geography(Point,4326)`, checks e índices. |
| `api/app/schemas/alert.py` | `AlertCreate`, `AlertResponse`, `AlertNearbyResponse`; valida kind, coordenadas, radio 50..5000 y vigencia máxima de 7 días. |
| `api/app/services/alerts.py` | Crear, buscar cercanas con `ST_DWithin`/`ST_Distance` y borrar. |
| `api/app/routers/alerts.py` | `POST /alerts`, `GET /alerts/nearby`, `DELETE /alerts/{id}`. |
| `api/migrations/versions/0002_alertas.py` | Tabla, índices GiST/DML, RLS `ENABLE` + `FORCE` y 4 políticas. |
| `api/migrations/versions/0003_alertas_visibilidad.py` | Desacopla la política `SELECT` del estado de la alerta. |
| `api/tests/test_alert_schemas.py` | 12 unitarios de validación. |
| `api/tests/test_alerts.py` | 13 de integración con PostGIS y RLS reales. |

Archivos modificados:

| Archivo | Cambio |
|---|---|
| `api/app/dependencies.py` | `get_current_user` fija `set_config('app.current_user_id', ..., true)` en la transacción. |
| `api/app/main.py` | Incluye el router de alertas. |
| `api/app/models/__init__.py` | Exporta `Alert`. |
| `api/requirements.txt` | `geoalchemy2==0.21.0`. |
| `api/tests/test_migrations.py` | Verifica geografía, índices, RLS y que la política `SELECT` no dependa del estado. |

#### 2.5.1 Esquema y políticas

Columnas: `id uuid PK`, `user_id uuid FK → users(id) ON DELETE CASCADE`, `kind varchar(24)` con CHECK en `accidente|obra|cierre|clima|otro`, `description varchar(500)`, `location geography(Point,4326)`, `radius_m integer DEFAULT 500 CHECK 50..5000`, `created_at timestamptz DEFAULT now()`, `expires_at timestamptz`, `is_active boolean DEFAULT true`.

Índices: GiST sobre `location`, índice en `user_id`, índice en `(is_active, expires_at)`.

```sql
ALTER TABLE alerts ENABLE ROW LEVEL SECURITY;
ALTER TABLE alerts FORCE ROW LEVEL SECURITY;

CREATE POLICY alerts_select ON alerts FOR SELECT TO sentinel_app
  USING ((nullif(current_setting('app.current_user_id', true), ''))::uuid IS NOT NULL);
CREATE POLICY alerts_insert ON alerts FOR INSERT TO sentinel_app
  WITH CHECK (user_id = (nullif(current_setting('app.current_user_id', true), ''))::uuid);
CREATE POLICY alerts_update ON alerts FOR UPDATE TO sentinel_app
  USING (user_id = (nullif(current_setting('app.current_user_id', true), ''))::uuid)
  WITH CHECK (user_id = (nullif(current_setting('app.current_user_id', true), ''))::uuid);
CREATE POLICY alerts_delete ON alerts FOR DELETE TO sentinel_app
  USING (user_id = (nullif(current_setting('app.current_user_id', true), ''))::uuid
         AND is_active AND expires_at > now());

GRANT SELECT, INSERT, UPDATE, DELETE ON alerts TO sentinel_app;
```

`nullif(..., '')` es necesario porque, al cerrar la transacción, Postgres deja el GUC en cadena vacía en lugar de `NULL`; sin eso, el cast a `uuid` fallaría. Sin contexto de usuario la política `SELECT` devuelve cero filas: **fail-closed**.

#### 2.5.2 Por qué la vigencia salió de la política `SELECT`

La política original era `is_active AND expires_at > now()`. Eso impedía vencer o desactivar una alerta con `UPDATE`: PostgreSQL reaplica la política de `SELECT` a la **fila nueva**, así que la operación abortaba con `new row violates row-level security policy`. Lo mismo pasaba con `INSERT ... RETURNING` de una fila vencida.

Se agregó `0003_alertas_visibilidad`, que deja la política `SELECT` solo con el contexto de usuario, y se movieron `is_active` y `expires_at > now()` al `WHERE` de `buscar_cercanas`. RLS sigue impidiendo leer sin sesión y tocar filas ajenas; el estado se filtra en la capa de consulta.

Consecuencia a cuidar: **toda lectura nueva de `alerts` debe usar el mismo filtro**. Hoy hay una sola ruta de lectura y está cubierta por tests.

`crear_alerta` y `eliminar_alerta` hacen `commit()` dentro del servicio, lo que cierra la transacción donde `get_current_user` fijó el GUC. Funciona porque `SessionLocal` usa `expire_on_commit=False`: los atributos ya cargados se leen sin disparar un `SELECT` de refresco, que volvería sin filas por RLS. Ese flag es un requisito de RLS, no una preferencia de rendimiento.

#### 2.5.3 Verificación

```text
36 passed, 32 deselected       # unitarios
32 passed, 36 deselected       # integración (PostGIS + RLS)
alembic check → No new upgrade operations detected
docker compose --profile tools config -q → exit 0
/ready → {"status":"ok","checks":{"database":true,"postgis":true,"redis":true}}
```

Prueba en vivo con la API levantada:

```text
registro: 201
crear alerta: 201 → id, kind, description, latitude, longitude, radius_m, created_at, expires_at
X-Content-Type-Options: nosniff
cercanas: 1 | distancia_m: 0.0
borrar: 204
sin token: 401
```

Casos cubiertos por la suite: orden por distancia, búsqueda a 100 m vs 20 km, alertas vencidas y desactivadas invisibles, usuario B no puede borrar la de A, inserción con `user_id` forjado rechazada, sesión sin contexto RLS devuelve cero filas, y `upgrade`/`downgrade` completos en `sentinel_test`.

### 2.6 Fase 5 — Dependencias, auditoría y CI (30 de noviembre – 2 de diciembre)

La Fase 5 se cerró por partes, cada una con su PR y CI verde:

| PR | Cambio | Por qué |
|---|---|---|
| #15 | Rate limit con `request.scope["path"]` | `request.url.path` se envenenaba con un `Host` manipulado (BadHost, CVE-2026-48710) y esquivaba el límite de `/auth/login` |
| #6 | `redis` 5.2.1 → 8.2.0 | Cerrar la brecha de versiones; los 43 tests de integración ya cubrían el uso real |
| #16 | Smoke test de arranque real | `TestClient` habla ASGI directo: ningún test ejercitaba uvicorn |
| #3 | `uvicorn` 0.34.0 → 0.54.0 | Dependencia mayor pendiente, ya con el smoke test como red |
| #17 | Informe, README, AGENTS y PDF | Documentar redis/uvicorn y el fix de seguridad |
| #18 | `fastapi` 0.115.6 → 0.165.0, `starlette` 1.10.0, `httpx2`, `pip-audit` bloqueante | Eliminar los 14 avisos (7 únicos) de `starlette 0.41.3` |
| #23 | `ruff` 0.17.6, `api/pyproject.toml` y `ruff check .` en CI | Cerrar el lint pendiente de la fase |
| #21 | `uvicorn` 0.54.0 → 0.55.0 | Actualización semanal de Dependabot; el smoke test de arranque cubre el cambio |
| #22 | `sqlalchemy` 2.0.58 → 2.1.9 | Actualización semanal de Dependabot; integración con PostGIS y RLS como red |

**Revisión de breaking changes.** Se leyeron los changelogs antes de cada bump:

- **redis-py 6/7/8:** `ssl_check_hostname=True` por defecto y cambios de cluster que no aplican (usamos `redis://` sin TLS ni cluster). RESP3 mantiene las formas legacy; `get/set/delete`, `incr/expire` y `eval` con Lua no cambian.
- **uvicorn 0.35–0.54:** caída de Python 3.9 (usamos 3.12), cambios de códigos de salida y de WebSockets (no usamos), HTTP/2 experimental opt-in.
- **uvicorn 0.55:** deja de soportar Python 3.10 y agrega 3.15; mejora keep-alive y casos de WebSocket/HTTP2 que no usamos. Sin impacto.
- **SQLAlchemy 2.1:** el mínimo pasa a Python 3.11 (usamos 3.12); `autoflush=False` se sigue respetando, no usamos dataclasses ORM, asyncio ni `filter_by`, y el driver por defecto ya es psycopg 3. La integración con PostGIS y RLS pasó completa.
- **Starlette 1.0:** elimina APIs deprecadas que no usamos (`on_startup`, `on_event`, decoradores de `Starlette`, firmas viejas de plantillas). `BaseHTTPMiddleware`, `Request`, `JSONResponse` y `TestClient` siguen disponibles.
- **FastAPI 0.115 → 0.165:** `strict_content_type` para JSON (0.132), `HTTPBearer` devuelve 401 en vez de 403 (0.122, no aplica porque usamos `auto_error=False`), `router.routes` pasa a árbol interno (0.137, no iteramos rutas), `root_path` deprecado y `**extra` eliminado (no se usan).

Starlette 1.x deprecó `httpx` en `TestClient`; se pasó a `httpx2` y se retiró `httpx` para no dejar dos clientes HTTP. El smoke test usa `httpx2` directamente.

**Dependabot.** Se mergearon #21 (uvicorn 0.55.0) y #22 (SQLAlchemy 2.1.9) tras revisar sus changelogs y con los tres checks en verde. El PR #20 (Python 3.12 → 3.15) se cerró: es un salto mayor de runtime y queda para la Fase 7, donde se evaluará con la matriz completa de dependencias.

**Lint.** El último pendiente fue `ruff` (#23). `api/pyproject.toml` fija Python 3.12, línea de 100 caracteres y las reglas `E4`, `E7`, `E9`, `E501`, `F`, `I`, `B`, `UP`, `SIM` y `RUF`; `B008` se ignora porque FastAPI resuelve `Depends(...)` en los valores por defecto. Los 17 hallazgos iniciales se corrigieron sin cambiar comportamiento: `datetime.UTC`, orden de imports, `with` combinados en tests de migraciones, `ClassVar` en el rate limit, una variable sin usar y `raise ... from None` en los errores de auth. El paso `ruff check .` corre en el job `pytest` antes de la auditoría, así que queda cubierto por el check requerido sin tocar la protección de `main`.

**Verificación:**

```text
ruff check .                  → All checks passed
pip-audit -r requirements.txt → No known vulnerabilities found   (antes 14 avisos)
unitarios                     → 37 passed, sin warnings
integración                   → 44 passed (Postgres + Redis reales)
imagen Docker                 → /health ok; /ready database/postgis/redis true
contenedor                    → fastapi 0.165.0, starlette 1.10.0, httpx2 2.17.0
import con -W default         → sin deprecaciones
```

Con la línea base limpia, el paso de auditoría dejó de ser informativo: `continue-on-error` se quitó y `pip-audit` ahora bloquea el job `pytest`.

---

## 3. Estado actual del repositorio y del entorno

| Ítem | Valor |
|---|---|
| `origin/main` (último commit funcional) | `f409603` (kit de despliegue mínimo) |
| `main` local | Sincronizada con `origin/main` |
| Ramas locales | `main` y `feat/pwa-piloto` (pendiente de PR) |
| Ramas remotas | Solo `main` |
| Ramas mergeadas eliminadas | `hito-1`, `hito-1-auth`, `hito-1-fase-3`, `chore/rename-sentinel`, `hito-1-cuota-dedupe`, `docs/cierre-hito1`, `fix/rate-limit-ruta-real`, `test/arranque-uvicorn`, `docs/fase5-deps`, `chore/fastapi-starlette-1`, `chore/ruff`, `feat/fase4-detalle`, `feat/fase4-confirmaciones`, `feat/fase4-reportes` |
| PRs propios | Fases 1, 2, 3 y 4, cuota/deduplicación, documentación, endurecimiento del rate limit, smoke test de arranque, upgrade de FastAPI/starlette y lint con `ruff`, mergeados con CI verde; cierre del backend pendiente de PR |
| PRs de Dependabot | 7 mergeados (#1 a #7); #21 (uvicorn 0.55.0) y #22 (SQLAlchemy 2.1.9) mergeados; #20 (Python 3.15) cerrado y diferido a Fase 7 |
| Protección de `main` | PR obligatorio + 4 checks estrictos; force push y borrado bloqueados |
| Seguridad | vulnerability alerts, Dependabot security updates, secret scanning y push protection activos |
| Servicios Docker | `api`, `postgres` y `redis`; `web` (perfil `web`) para la PWA y `retention` (perfil `jobs`); volúmenes conservados |
| Base real | `redalerta`, tablas `users`, `alerts`, `alert_confirmations` y `alert_reports` propiedad de `sentinel_migrator` |
| Base de tests | `sentinel_test`, descartable, con PostGIS |
| Migración actual | `0007_retirar_reportes (head)` |

No se hizo `push --force`, no se borraron volúmenes, no se ejecutó `docker compose down -v` ni `DROP DATABASE`. Los merges de Dependabot se hicieron por PR y con CI verde.

---

## 4. Decisiones que no se deben revertir

1. **Una sola capa de datos:** SQLAlchemy 2.1 síncrono + Alembic. No mezclar con psycopg crudo para la misma entidad.
2. **API sin credenciales DDL:** el servicio `api` solo tiene `DATABASE_URL` con `sentinel_app`.
3. **Migraciones separadas:** las credenciales DDL viven en los servicios `migrate` / `migrate-test` bajo el perfil `migrate`.
4. **Base descartable:** `upgrade` / `downgrade` completos se prueban solo en `sentinel_test`.
5. **Roles sin privilegios:** `sentinel_app` y `sentinel_migrator` son `NOSUPERUSER NOCREATEDB NOCREATEROLE`. El migrador tiene `CREATE`/`USAGE` en `public`, pero no `CREATE ON DATABASE`.
6. **PostGIS en autogenerate:** `migrations/env.py` ignora `spatial_ref_sys`, `layer` y `topology` para que `alembic check` no reporte tablas borradas falsas.
7. **UUID nativo:** `gen_random_uuid()` de PostgreSQL 16, sin `pgcrypto`.
8. **Email normalizado:** en el ORM y reforzado con `CHECK (email = lower(email))` + `UNIQUE`.
9. **Argon2id forzado:** sin bcrypt; hash señuelo para igualar tiempos.
10. **Tokens opacos:** no JWT. En Redis solo `sha256(token)`; clave `session:<sha256>`; TTL 7 días.
11. **Lockout por cuenta:** 5 fallos / 15 min en Redis, aplicado también a emails inexistentes.
12. **Respuestas genéricas:** 401 con `WWW-Authenticate: Bearer`; mismo cuerpo para usuario inexistente y clave incorrecta.
13. **Redis aislado para tests:** DB 15 en `migrate-test` y en el CI; DB 0 para la API.
14. **Sin `TODO`, placeholders vacíos, mocks sin tipar ni valores mágicos.**
15. **Nunca commitear `.env` ni imprimir claves.** `.env` está en `.gitignore`.
16. **No tocar Flutter** hasta que haya proyecto y SDK.
17. **README/AGENTS.md se actualizan al cerrar una fase de documentación**, no en cada cambio de código.
18. **No hacer push sin permiso explícito** y no mergear sin CI verde.
19. **RLS separado del estado:** las políticas controlan autenticación y ownership; `is_active` y `expires_at` se filtran en la consulta (`0003_alertas_visibilidad`). No volver a meter el estado en la política `SELECT`: rompe los `UPDATE` que vencen o desactivan una alerta.
20. **GUC con `nullif`:** las políticas RLS usan `(nullif(current_setting('app.current_user_id', true), ''))::uuid`. Al cerrar la transacción el GUC queda en `''`, y sin `nullif` el cast a `uuid` falla.
21. **Contexto RLS transaccional:** `get_current_user` fija el usuario con `set_config(..., true)`. No reemplazar por un `SET` de sesión: el contexto debe morir con la transacción.
22. **GeoAlchemy2 fijado:** `geoalchemy2==0.21.0`, sin `shapely` (no se usa en el código).
23. **Rate limit por IP configurable:** `RATE_LIMIT_BACKEND=memory` por defecto; compose y el job de integración usan `redis`. No volver a memoria en compose: cada proceso tendría su propio contador.
24. **Orden de publicación:** advisory lock por usuario → dedupe → cuota. El cupo se devuelve si el `INSERT` falla.
25. **Borrado propio:** la política `DELETE` solo exige ownership (`0004_alertas_borrado`); el estado se filtra en las lecturas.
26. **`migrate` solo con URL DDL:** la suite de integración usa `migrate-test`, que tiene además las URLs de la app y de `sentinel_test`.
27. **Retiro de reportes con RLS:** la política `DELETE` de `alert_reports` exige `user_id = usuario actual`; el dueño de la alerta no puede borrar reportes ajenos. El `DELETE` necesita pasar también la política `SELECT`, y la rama `user_id = usuario actual` ya la cumple.
28. **Retención sin credenciales DDL:** el job recorre usuarios y fija el GUC de RLS de cada dueño antes del `DELETE`; no usa `BYPASSRLS` ni el rol migrador. La gracia y el intervalo salen de `Settings`, no de constantes mágicas.

---

## 5. Comandos que funcionan hoy

Ejecutar desde `C:\Users\ariel\Downloads\red-alerta-hito0\red-alerta`. En PowerShell usar `cmd /c '... 2>&1'` para evitar el falso `Exit code: 1` del progreso de Docker en `stderr`.

```powershell
docker compose up -d --build
docker compose ps
curl.exe -s -i http://127.0.0.1:8000/health
curl.exe -s -i http://127.0.0.1:8000/ready

cmd /c 'docker compose run --rm --no-deps api python -m pytest -q 2>&1'
cmd /c 'docker compose --profile migrate run --rm migrate-test python -m pytest -q -m integration 2>&1'

cmd /c 'docker compose --profile migrate run --rm migrate alembic upgrade head 2>&1'
cmd /c 'docker compose --profile migrate run --rm migrate alembic current 2>&1'
cmd /c 'docker compose --profile migrate run --rm migrate alembic check 2>&1'
cmd /c 'docker compose --profile migrate run --rm migrate-test alembic downgrade base 2>&1'
cmd /c 'docker compose --profile migrate run --rm migrate-test alembic upgrade head 2>&1'

cmd /c 'docker compose --profile jobs run --rm retention python -m app.jobs.retention 2>&1'
docker compose --profile jobs up -d retention

docker compose config -q
```

Comando que **no** debe usarse:

```powershell
docker compose run --rm api alembic upgrade head
```

Falla por diseño: `api` no tiene `MIGRATION_DATABASE_URL`. No "arreglar" agregándosela.

Para apagar sin perder datos:

```powershell
docker compose down
```

Nunca `docker compose down -v`.

---

## 6. Incidentes y soluciones

| Incidente | Causa | Solución aplicada |
|---|---|---|
| Clave de `sentinel_migrator` apareció en la salida de pytest | Un fixture devolvía `TEST_MIGRATION_DATABASE_URL` y pytest la imprimió al fallar | Se rotó la clave (`ALTER ROLE`), se actualizó `.env` y se cambió el fixture para que no devuelva la URL. La clave vieja quedó inválida. |
| `alembic check` reportaba tablas borradas | PostGIS instala `spatial_ref_sys`, `layer` y `topology`, que Alembic interpretaba como propias | `include_object` en `migrations/env.py` con `_TABLAS_DE_POSTGIS`. |
| `create_engine("postgresql://...")` intentaba psycopg2 | SQLAlchemy necesita el dialecto explícito | `_normalizar_url()` en `app/database.py`; `.env` no se tocó. |
| PowerShell mostraba `Exit code: 1` aunque los tests pasaban | Progreso de Docker en `stderr` | Envolver con `cmd /c '... 2>&1'`. |
| `TestClient(app, client=("ip", puerto))` falló | Starlette 0.41.3 no acepta `client=` | El test de lockout reinicia el límite en memoria (`reset_rate_limits()`) para simular otra IP; el contador de la cuenta sigue en Redis. |
| Docker Desktop apagado al retomar | Reinicio de la máquina | Se esperó a que el daemon respondiera antes de construir. |
| `psql` no interpola variables dentro de `DO $$ ... $$` | Limitación de psql | `format(..., %L)` + `\gexec` en `02-migrator-role.sh`. |
| `UPDATE` de una alerta a vencida o inactiva fallaba con `new row violates row-level security policy` | Postgres reaplica la política de `SELECT` a la fila nueva del `UPDATE` | Migración `0003_alertas_visibilidad`: la política `SELECT` solo exige contexto y el estado se filtra en la consulta. |
| `INSERT ... RETURNING` de una alerta vencida fallaba por RLS | `RETURNING` exige que la fila nueva sea visible según la política `SELECT` | Los tests preparan filas vencidas con `INSERT` sin `RETURNING`; el caso válido se cubre por la API. |
| El cast `current_setting(...)::uuid` fallaba tras cerrar la transacción | El GUC queda en `''`, no en `NULL` | `nullif(current_setting('app.current_user_id', true), '')` en las cuatro políticas. |

---

## 7. Riesgos y pendientes

### 7.1 Completado el 30 de noviembre y el 2 de diciembre

- PR #11 (cuota y deduplicación) mergeado con squash (`f07a8de`) y CI verde.
- `main` protegida: PR obligatorio, `pytest`, `integración`, `imagen Docker` y `cliente web` estrictos, sin force push ni borrado.
- Vulnerability alerts, Dependabot security updates, secret scanning y push protection activos.
- 7 PRs de Dependabot mergeados: #1 a #7 (redis 8.2.0 y uvicorn 0.54.0 incluidos).
- Dependabot #21 (uvicorn 0.55.0) y #22 (SQLAlchemy 2.1.9) mergeados con CI verde; #20 (Python 3.15) cerrado y diferido a Fase 7.
- Rate limit con la ruta real del scope (#15) y smoke test de arranque real de uvicorn (#16).
- FastAPI 0.165.0 + Starlette 1.10.0 + `httpx2` (#18); `pip-audit` pasó de 14 avisos a 0 y ahora es bloqueante.
- `ruff` 0.17.6 con configuración propia y `ruff check .` en CI (#23); 17 hallazgos corregidos.
- README, `AGENTS.md` e informe actualizados; PDF regenerado.
- Fase 7 acotada cerrada en tres PRs con CI verde: #27 (`345eb61`), #28 (`7dcca0e`) y #29 (`815ebea`).
- Migración `0004_alertas_borrado`: el dueño puede borrar sus alertas vencidas o desactivadas; `migrate` quedó solo con la URL DDL.
- Rate limit por IP compartido en Redis, dedupe atómico con advisory lock, cuota deslizante con devolución y test de distancia desacoplado de `DEDUP_RADIO_M`.
- Suite al cierre de la Fase 7: 38 unitarios y 49 de integración; README, `AGENTS.md`, informe y PDF actualizados.
- Fase 4 cerrada en tres PRs con CI verde: #31 (`4f37dd9`), #32 (`d97074c`) y #33 (`e97fbab`). Detalle, historial propio, `PATCH` de ciclo de vida, confirmaciones y reportes privados; migraciones `0005` y `0006`.
- Suite al cierre de la Fase 4: 54 unitarios y 95 de integración; README, `AGENTS.md`, informe y PDF actualizados.
- Cierre del backend implementado y mergeado en #35 (`4f0dfce`): migración `0007_retirar_reportes`, `DELETE /alerts/{id}/reports` y job de retención con gracia configurable.
- Suite al cierre del backend: 54 unitarios y 105 de integración; `ruff` limpio y `alembic upgrade head` aplicado en la base real y en `sentinel_test`.
- Despliegue mínimo mergeado en #36 (`f409603`): override de producción con Caddy/TLS, scripts de backup/restore/deploy y runbook. No se ejecutó en un VPS real.
- PWA del piloto preparada en `feat/pwa-piloto`: cliente same-origin sin build, mapa, ciclo completo de alertas, manifest, service worker, CSP y validación estática en CI.

### 7.2 Pendientes

| Pendiente | Fase |
|---|---|
| Evaluar el salto a Python 3.15 (PR #20 cerrado) junto con la matriz de dependencias | Decisión del usuario |
| App Flutter y SDK | Solo después de validar el piloto |
| Despliegue real (VPS, dominio, TLS, backups) | Kit listo; falta ejecutarlo en un servidor |
| Piloto cerrado con 10 a 20 personas durante 2 o 3 semanas | PWA lista; faltan VPS, dominio e invitados |
| Proveedor de tiles para tráfico real | Antes de crecer más allá del piloto |
| Moderación automática o panel de administración | Solo con una fase aprobada |

---

## 8. Fase 3 — Implementada

La Fase 3 se implementó, mergeó y verificó. Esta sección resume lo que quedó en `main` y las diferencias con el plan original.

### 8.1 Dependencia

```text
geoalchemy2==0.21.0
```

Se fijó sin el extra `shapely`: el código no usa geometrías de Shapely, solo WKT y funciones de PostGIS.

### 8.2 Migraciones

| Revisión | Contenido |
|---|---|
| `0002_alertas` | Tabla `alerts`, checks, índices (`location` GiST, `user_id`, `is_active`+`expires_at`), GRANT DML, RLS `ENABLE` + `FORCE` y 4 políticas. |
| `0003_alertas_visibilidad` | Reemplaza `alerts_select` para que no dependa de `is_active` ni `expires_at`. Tiene `downgrade`. |

Ambas se aplicaron en `redalerta` y en `sentinel_test`; `alembic check` queda sin deriva.

### 8.3 Cambio en código existente

`get_current_user` ejecuta:

```python
session.execute(
    select(func.set_config("app.current_user_id", str(usuario.id), True))
)
```

Es el equivalente parametrizado a `SET LOCAL`: dura solo la transacción y no es DDL. Sin esto, RLS devuelve cero filas.

### 8.4 Archivos

Los archivos y sus responsabilidades están en la sección 2.5. No hay `TODO`, placeholders ni mocks sin tipar.

### 8.5 Endpoints

| Endpoint | Respuesta |
|---|---|
| `POST /alerts` | 201 con `id`, `kind`, `description`, `latitude`, `longitude`, `radius_m`, `created_at`, `expires_at`. Requiere sesión. |
| `GET /alerts/nearby?lat=&lon=&radius_m=&limit=` | 200, ordenado por distancia, con `distance_m`. Usa `ST_DWithin` sobre `geography`. |
| `DELETE /alerts/{id}` | 204 si es propia, aunque esté vencida o desactivada; 404 si es ajena o inexistente. |

### 8.6 Tests

- Unitarios: kind inválido, coordenadas fuera de rango, radio fuera de 50..5000, descripción corta, `expires_at` pasada, naive o mayor a 7 días.
- Integración: creación; búsqueda a 100 m y a 20 km; orden por distancia; vencidas y desactivadas invisibles; usuario B no puede borrar la de A; `user_id` forjado rechazado; sesión sin contexto RLS devuelve cero filas; `upgrade`/`downgrade` en `sentinel_test`.
- Integración de cuota y dedup: cuarta alerta en el mismo minuto da 429 con `Retry-After`; límite por hora; dos usuarios no comparten cupo; el cupo se repone al cerrarse la ventana; duplicado a 100 m y 30 min da 409; misma categoría lejos, otra categoría en el mismo punto y duplicado fuera de la ventana dan 201; un duplicado no consume cupo; `GET /alerts/nearby` y `DELETE` no consumen cupo; sin token no se consume cupo.

### 8.7 Verificación y cierre

```text
36 passed, 43 deselected       # unitarios
43 passed, 36 deselected       # integración (PostGIS + RLS + cuota/dedup)
alembic check → No new upgrade operations detected
```

Cierre: PR mergeado con squash (`ed9b214`, `fcf4b16`), CI verde y rama local/remota eliminada.

### 8.8 Riesgos residuales

- Toda lectura nueva de `alerts` debe filtrar `is_active` y `expires_at > now()`, o mostrará alertas vencidas.
- Desde la migración `0004_alertas_borrado`, el dueño puede borrar también sus alertas vencidas o desactivadas; RLS sigue aislando por dueño.
- `ST_DWithin` sobre `geography` usa esferoide; los tests usan márgenes amplios.
- `FORCE RLS` también afecta al dueño de la tabla; no es problema porque solo corre DDL.

### 8.9 Cuota y deduplicación de publicación (adelanto de Fase 6)

`POST /alerts` ahora pasa por `_verificar_publicacion`, que deduplica primero y cobra cupo después. El orden importa: un doble toque no gasta cupo, y la consulta de duplicado necesita el GUC de RLS que fija `get_current_user` en la misma transacción.

| Archivo | Contenido |
|---|---|
| `api/app/limits.py` | Cuota por usuario en Redis con un script Lua atómico: 3/min y 10/h. La Fase 7 la pasó a ventana deslizante y agregó devolución de cupo (sección 9). |
| `api/app/services/alerts.py` | `existe_similar` (100 m / 30 min, sin filtrar `is_active`), punto WKT en formato fijo y desempate por `created_at` en el orden por distancia. |
| `api/app/routers/alerts.py` | Dependencia `_verificar_publicacion`: 409 si hay duplicado, 429 con `Retry-After` si no hay cupo. |
| `api/tests/test_alert_limits.py` | 11 tests de integración contra PostGIS y Redis DB 15. |

Decisiones: la cuota usa constantes de módulo como `sessions.py`, no `Settings`; el 409 no devuelve el `id` de la alerta existente para no convertirse en oráculo de enumeración. El chequeo de duplicado y el `INSERT` no eran atómicos; la Fase 7 los serializó con un advisory lock por usuario (sección 9).

Cierre: PR #11 mergeado con squash (`f07a8de`), CI verde y rama eliminada. Desde ese cierre, `main` exige PR y los 3 checks estrictos.

---

## 9. Fase 7 — Endurecimiento acotado (2 de diciembre)

Se cerró en tres PRs, cada uno con los 3 checks estrictos y squash:

| PR | Commit | Cambio |
|---|---|---|
| #27 | `345eb61` | Migración `0004`: el dueño puede borrar sus alertas vencidas o desactivadas. `migrate` queda solo con `MIGRATION_DATABASE_URL`. El test de distancia deja de depender de `DEDUP_RADIO_M`. |
| #28 | `7dcca0e` | Rate limit por IP compartido en Redis (`RATE_LIMIT_BACKEND`), con ventana deslizante y fail-open con cortacircuito. |
| #29 | `815ebea` | Dedupe atómico con `pg_advisory_xact_lock` por usuario, cuota deslizante y devolución de cupo si falla el `INSERT`. |

### 9.1 Rate limit distribuido

`ratelimit.py` separa el contador en `MemoryStore` (tests y un solo worker) y `RedisStore` (varios workers o réplicas). `RATE_LIMIT_BACKEND` elige el backend y por defecto es `memory`; `docker-compose.yml` y el job de integración usan `redis`.

`RedisStore` usa un sorted set con script Lua atómico y el `TIME` de Redis, no el reloj de cada proceso. Si Redis falla, la petición se permite, se registra un warning y se abre un cortacircuito de 5 s para no sumar la espera del socket a cada request. Es seguro porque las sesiones también viven en Redis: sin Redis, la autenticación ya no funciona.

### 9.2 Atomicidad de la deduplicación y cuota

`_verificar_publicacion` toma `pg_advisory_xact_lock(hashtext('alerts:' || user_id))` antes de consultar duplicados. El lock es por usuario, se libera en el commit o el rollback y el `statement_timeout` de 3 s acota la espera. Dos peticiones idénticas simultáneas devuelven una `201` y una `409`.

`limits.py` pasó de contadores fijos con `INCR` a sorted sets con ventana deslizante de 60 s y 1 h. Un rechazo no agrega el miembro, así que no consume cupo, y el `Retry-After` sale del miembro más viejo de la ventana que bloqueó. Si el `INSERT`/commit falla después de cobrar, el endpoint quita el miembro exacto de ambas ventanas (`ZREM`) y propaga el error.

### 9.3 Borrado y credenciales DDL

La migración `0004_alertas_borrado` reemplaza la política `alerts_delete`: pasa de `user_id = current_user AND is_active AND expires_at > now()` a solo `user_id = current_user`. El dueño puede limpiar sus alertas vencidas o desactivadas; RLS sigue impidiendo borrar las ajenas. El `downgrade` restaura la política anterior.

El servicio `migrate` de `docker-compose.yml` quedó solo con `MIGRATION_DATABASE_URL`. La suite de integración usa `migrate-test`, que conserva la URL DDL de `sentinel_test` y la URL de la app. Así producción no lleva credenciales que no necesita.

### 9.4 Verificación

```text
ruff check .                                  All checks passed
unitarios (memory)                            38 passed
integración (Docker, dos corridas)            49 passed / 49 passed
migrate (slim) alembic upgrade head           0003 → 0004 aplicada
migrate (slim) alembic check                  No new upgrade operations detected
docker compose config -q                      OK
30 peticiones a /ready                        200
petición 31 a /ready                          429, Retry-After: 60
/ready tras reiniciar el proceso              429, Retry-After: 43
```

El último punto demuestra que el contador del rate limit sobrevive al reinicio del proceso, es decir, que el estado es compartido.

### 9.5 Riesgos residuales

- Si Redis cae, el rate limit por IP queda en fail-open. Las sesiones también fallan, así que la exposición es acotada.
- El advisory lock serializa las publicaciones de un mismo usuario. Bajo muchas peticiones concurrentes, la espera puede agotar el `statement_timeout` y devolver 500; no afecta la integridad.
- El job de retención ya existe (`api/app/jobs/retention.py`), pero recorre todos los usuarios en una sola transacción; con muchas cuentas conviene paginar y commitear por lote.
- Python 3.15 sigue diferido: la imagen y las dependencias no se validaron contra esa versión.

---

## 10. Prompt de traspaso para otro agente

Copiar y pegar el bloque siguiente:

~~~text
Actuá como Senior Backend Engineer + AppSec. Continuá el Hito 1 de Sentinel API Backend desde el estado exacto que se describe. Antes de editar, inspeccioná el repo y mostrá un plan breve. Si el usuario no dice "continuar" o "modo autónomo", esperá confirmación. Responder siempre en español.

REPOSITORIO Y ESTADO
- Repo: https://github.com/arielbri0723-design/sentinel-api-backend
- Local: C:\Users\ariel\Downloads\red-alerta-hito0\red-alerta
- Rama actual: feat/cierre-backend (pendiente de PR; main en 34c8c35)
- Último commit funcional en origin/main: 34c8c35 docs: fijar el commit de cierre de la fase 4 (#34)
- Hito 0: terminado (38f3755 a b938a83). Historia completa del esqueleto y los 20 cambios iniciales en docs/INFORME_HITO1.md sección 2.1; no hace falta reconstruirla.
- Fases 1, 2 y 3: terminadas, mergeadas y con CI verde. Detalle en las secciones 2.2, 2.4 y 2.5 del informe.
- Fase 6 (documentación): completada; README, AGENTS.md, informe y PDF actualizados.
- Fase 5: cerrada. Dependencias al día (#1 a #7, #18, #21 y #22), pip-audit en 0 y bloqueante, y ruff en CI (#23). #20 (Python 3.15) cerrado y diferido.
- Fase 7 (endurecimiento acotado): completada en #27, #28 y #29. Rate limit distribuido en Redis, dedupe atómico con advisory lock, cuota deslizante con devolución, DELETE de alertas propias y migrate solo con URL DDL. Detalle en la sección 9.
- Fase 4 (ciclo de vida y confianza): completada en #31, #32 y #33. Detalle, historial propio, PATCH para extender o cerrar, confirmaciones y reportes privados. Detalle en la sección 12.
- Cierre del backend: implementado en feat/cierre-backend. Migración 0007, DELETE /alerts/{id}/reports y job de retención. Detalle en docs/CIERRE_BACKEND.md y sección 13.
- Protección de main: PR obligatorio + checks pytest (Python 3.12), integración (Postgres + Redis) e imagen Docker, estrictos; force push y borrado bloqueados.
- Migración actual: 0007_retirar_reportes (head).
- Tests: 54 unitarios + 105 de integración verdes (incluye arranque real de uvicorn). alembic check limpio. /ready con database/postgis/redis en true.
- pip-audit: 0 avisos en las dependencias fijadas; el paso es bloqueante. Antes eran 14 avisos en starlette 0.41.3; #18 subió FastAPI/starlette.
- Docker Desktop puede estar apagado tras un reinicio: esperar a que el daemon responda antes de build.

REGLAS INQUEBRANTABLES
1. No TODO, placeholders, mocks sin tipar ni valores mágicos.
2. No commitear secretos ni imprimir claves, tokens ni URLs con contraseña. .env está en .gitignore.
3. No ejecutar docker compose down -v, DROP DATABASE ni push --force sin confirmación.
4. Una sola capa de datos: SQLAlchemy 2.1 síncrono + Alembic. Nada de psycopg crudo para la misma entidad.
5. api solo tiene DATABASE_URL con sentinel_app, sin credenciales DDL. El servicio migrate corre solo con MIGRATION_DATABASE_URL; migrate-test es el único con las URLs de la app y de sentinel_test.
6. Cada fase termina con tests verdes, CI verde y un commit temático. No mezclar fases. No push sin permiso.
7. No tocar Flutter. ruff ya está integrado; no agregar otras herramientas sin una fase aprobada.
8. README/AGENTS.md se actualizan al cerrar documentación, no en cada cambio de código.

DECISIONES YA FIJADAS
- SQLAlchemy 2.1.9, Alembic 1.20.1, psycopg[binary] 3.3.9, redis 8.2.0, uvicorn[standard] 0.55.0, fastapi 0.165.0, starlette 1.10.0, httpx2 2.17.0, pytest 9.2.0, ruff 0.17.6, pydantic-settings 2.16.3, pwdlib[argon2] 0.4.2, email-validator 2.4.0.
- Rol sentinel_app: DML, sin DDL. Rol sentinel_migrator: dueño de tablas, CREATE/USAGE en public, sin CREATEDB/CREATEROLE.
- Base real redalerta; base descartable sentinel_test para upgrade/downgrade.
- migrations/env.py ignora spatial_ref_sys, layer y topology en autogenerate.
- Auth: Argon2id con hash señuelo, tokens opacos de 256 bits, solo SHA-256 en Redis, TTL 7 días, lockout 5/15 min con counter para todos los emails, 401 genérico con WWW-Authenticate.
- Redis DB 15 para tests, DB 0 para la API.
- Alertas: RLS controla autenticación y ownership; is_active y expires_at se filtran en la consulta (migración 0003). No moverlos a la política SELECT. La política DELETE solo exige ownership (migración 0004).
- Fase 4: el estado es derivado (active/expired/closed), no una columna. El dueño ve sus alertas en cualquier estado; el resto, solo activas y vigentes.
- Confirmaciones y reportes: PK compuesta (alert_id, user_id), idempotentes, una por usuario y alerta; no se puede confirmar ni reportar la propia alerta ni una inactiva. La política SELECT de confirmaciones incluye las filas propias para que el DELETE funcione aunque la alerta ya esté cerrada.
- Reportes privados: el reportero ve los suyos y el dueño los de sus alertas; no ocultan la alerta. reports_count y reports_by_reason solo aparecen en /alerts/mine. El reportero puede retirar su reporte con DELETE /alerts/{id}/reports (política DELETE propia, migración 0007).
- Retención: el job fija el GUC RLS de cada dueño y borra sus alertas vencidas hace más de ALERT_RETENTION_DAYS (30 por defecto); no usa credenciales DDL ni BYPASSRLS. El servicio retention (perfil jobs) repite la pasada cada RETENTION_INTERVAL_HOURS (24 por defecto).
- Políticas RLS: (nullif(current_setting('app.current_user_id', true), ''))::uuid.
- geoalchemy2==0.21.0, sin shapely.
- Rate limit por IP: RATE_LIMIT_BACKEND elige memory o redis; compose y el job de integración usan redis. No volver a memory en compose.
- POST /alerts: advisory lock por usuario, luego dedupe y por último cupo. La cuota es deslizante y devuelve el cupo si el INSERT falla.

COMANDOS QUE FUNCIONAN (PowerShell, usar cmd /c '... 2>&1')
- docker compose up -d --build
- cmd /c 'docker compose run --rm --no-deps api python -m pytest -q 2>&1'
- cmd /c 'docker compose --profile migrate run --rm migrate-test python -m pytest -q -m integration 2>&1'
- cmd /c 'docker compose --profile migrate run --rm migrate alembic upgrade head 2>&1'
- cmd /c 'docker compose --profile migrate run --rm migrate alembic check 2>&1'
- cmd /c 'docker compose --profile migrate run --rm migrate-test alembic downgrade base 2>&1'
- cmd /c 'docker compose --profile jobs run --rm retention python -m app.jobs.retention 2>&1'
- docker compose config -q
- cd api; ..\.venv\Scripts\ruff.exe check .
NO usar: docker compose run --rm api alembic upgrade head (api no tiene URL DDL a propósito).

ERRORES YA RESUELTOS (no repetir)
- pytest imprime valores de fixtures al fallar: nunca devolver URLs ni secretos desde un fixture.
- create_engine con postgresql:// intenta psycopg2: usar _normalizar_url de app.database.
- alembic check ve tablas de PostGIS: ya están excluidas en migrations/env.py.
- TestClient de Starlette 1.x usa httpx2: httpx quedó fuera de las dependencias. Para simular otra IP, reiniciar reset_rate_limits().
- psql no interpola variables en DO $$: usar format(%L) + \gexec.
- PowerShell marca Exit code 1 por stderr de Docker: envolver con cmd /c.

TAREA SIGUIENTE
El backend está cerrado; no iniciar Flutter, hardware ni despliegue sin que el usuario lo indique. Pendientes conocidos (sección 7 del informe):
- Python 3.15: diferido; evaluar junto con la matriz de dependencias.
- App Flutter y SDK: etapa posterior.
- Despliegue real (dominio, TLS, secretos, backups): etapa posterior.
- Moderación automática o panel admin: solo con una fase aprobada.

Si algo es ambiguo, preguntar. Si es un detalle menor, elegir la opción más segura y anotarla en el informe.
~~~

---

## 11. Cómo retomar

```powershell
cd C:\Users\ariel\Downloads\red-alerta-hito0\red-alerta
docker compose up -d
curl.exe -s http://127.0.0.1:8000/ready
git status
```

Si se pierde `.env`, hay que recrearlo desde `.env.example` con contraseñas nuevas y volver a crear los roles; la `MIGRATION_PASSWORD` actual solo vive en `.env` y no está en el repositorio.

---

## 12. Fase 4 — Ciclo de vida y confianza de alertas (3 de diciembre)

### 12.1 Alcance y PRs

| PR | Alcance | Commit |
|---|---|---|
| #31 | `GET /alerts/{id}`, `GET /alerts/mine` con paginación, `PATCH /alerts/{id}` y `status` en respuestas | `4f37dd9` |
| #32 | Confirmaciones: migración `0005`, `POST`/`DELETE /alerts/{id}/confirmations` y contadores | `d97074c` |
| #33 | Reportes privados: migración `0006`, `POST /alerts/{id}/reports` y desglose en `/mine` | `e97fbab` |

Los tres PRs pasaron los checks `pytest (Python 3.12)`, `integración (Postgres + Redis)` e `imagen Docker` y se mergearon con squash.

### 12.2 Estado y visibilidad

- `status` es derivado: `closed` si `is_active=false`; `expired` si está activa y vencida; `active` en el resto. `closed` manda sobre `expired`.
- El dueño ve sus alertas en cualquier estado; el resto solo activas y vigentes. Una alerta vencida o cerrada ajena devuelve 404.
- `PATCH` solo actúa sobre alertas activas del dueño: extiende `expires_at` (futuro, máximo 7 días) o cierra con `is_active=false`. No reabre ni combina campos; bloquea la fila con `SELECT ... FOR UPDATE`.

### 12.3 Confirmaciones

- Una fila por usuario y alerta (`0005_alert_confirmaciones`), PK compuesta; `POST`/`DELETE` idempotentes (204).
- Solo se confirma una alerta ajena y activa: la propia devuelve 409; vencida, cerrada o inexistente, 404.
- `confirmations_count` y `last_confirmed_at` se calculan al leer en `/nearby`, el detalle y `/mine`; `is_confirmed_by_me` solo en el detalle.
- La política `SELECT` incluye las filas propias porque Postgres exige pasar esa política para poder borrarlas. Sin esa rama, retirar una confirmación de una alerta cerrada borraba cero filas en silencio.

### 12.4 Reportes

- Una fila por usuario y alerta (`0006_alert_reportes`), PK compuesta; motivos `falsa`, `duplicada`, `peligrosa`, `spam`, `otro`; comentario opcional de hasta 500 caracteres.
- Solo se reporta una alerta ajena y activa: la propia devuelve 409; vencida, cerrada o inexistente, 404. Repetir el reporte no lo duplica y prevalece el primero.
- El reporte es privado: el reportero ve los suyos y el dueño los de sus alertas. `/nearby` y el detalle no los exponen; `reports_count` y `reports_by_reason` solo aparecen en `/alerts/mine`.
- Un reporte no oculta la alerta. El reportero puede retirar el suyo con `DELETE /alerts/{id}/reports` (cierre del backend, sección 13); la moderación automática sigue fuera de alcance.

### 12.5 Verificación

```text
ruff check . (host y Docker)                 All checks passed
pytest unitarios                             54 passed
pytest integración (Postgres + Redis)        95 passed
alembic check                                No new upgrade operations detected
docker compose config -q                     OK
```

Cobertura nueva: 15 tests de detalle/historial/ciclo de vida (PR 1), 15 de confirmaciones (PR 2) y 15 de reportes (PR 3), más los tests de migraciones de `0005` y `0006` y los tests unitarios de `AlertUpdate`.

### 12.6 Riesgos residuales

- Cuentas múltiples pueden inflar confirmaciones; la cuota de publicación y el rate limit por IP acotan el abuso, pero no lo eliminan.
- Los reportes son una señal, no moderación: el dueño decide cerrar o borrar.
- Los agregados de confirmaciones se calculan al leer; el índice por `alert_id` y el límite de 100 acotan el costo.

---

## 13. Cierre del backend — Reportes y retención (4 de diciembre)

### 13.1 Alcance

Se cerraron los dos pendientes funcionales del backend sin tocar Flutter ni desplegar infraestructura:

| Pendiente | Solución |
|---|---|
| Un reporte no se podía retirar | `DELETE /alerts/{id}/reports`, idempotente y limitado al reportero por RLS |
| Las alertas vencidas quedaban para siempre | Job `python -m app.jobs.retention` con gracia configurable |

### 13.2 Retiro de reportes

- Migración `0007_retirar_reportes`: `GRANT DELETE` y política `alert_reports_delete` con `USING (user_id = usuario actual)`.
- El endpoint responde 204 aunque el reporte no exista. La RLS impide que un usuario borre el reporte de otro o que el dueño de la alerta retire reportes ajenos.
- El reportero puede retirar su reporte aunque la alerta ya esté cerrada, porque su propia fila siempre pasa la política `SELECT` que PostgreSQL exige para el `DELETE`.
- `/alerts/mine` refleja el desglose actualizado después del retiro.

### 13.3 Retención

- `api/app/jobs/retention.py` borra alertas con `expires_at < now() - ALERT_RETENTION_DAYS` (30 días por defecto).
- Recorre usuarios y fija `app.current_user_id` con `set_config(..., true)` antes de cada `DELETE`: usa `sentinel_app`, sin credenciales DDL ni `BYPASSRLS`.
- Las confirmaciones y reportes asociados se eliminan por `ON DELETE CASCADE`.
- `ALERT_RETENTION_DAYS` y `RETENTION_INTERVAL_HOURS` salen de `Settings`. El servicio `retention` (perfil `jobs`) corre en loop; `python -m app.jobs.retention` hace una sola pasada para cron o systemd.
- `purgar_vencidas(..., usuario_ids=...)` permite purgas dirigidas y evita que las pruebas toquen datos de otros usuarios.

### 13.4 Verificación

```text
ruff check .                                  All checks passed
pytest unitarios                              54 passed
pytest integración (Postgres + Redis)         105 passed
alembic upgrade head (real y sentinel_test)   OK, 0007_retirar_reportes
docker compose --profile jobs config -q       OK
```

Cobertura nueva: 5 tests de retiro de reportes y 5 de retención, más la actualización de `test_migrations` para exigir 3 políticas en `alert_reports`.

Incidente de CI: una instalación limpia resolvió `opentelemetry-api 1.46.0`, que cambió `get_logger()` y rompió la telemetría nativa de FastAPI 0.165. Se fijó `opentelemetry-api==1.45.3` en `api/requirements.txt`; la suite volvió a verde.

### 13.5 Riesgos residuales

- El job recorre todos los usuarios en una sola transacción; si el volumen crece, conviene paginar y commitear por lote.
- La retención se basa en `expires_at`, no en `created_at`: una alerta cerrada antes de vencer se conserva hasta su fecha de expiración.
- La telemetría de FastAPI 0.165 queda atada a `opentelemetry-api 1.45.3`; al actualizar FastAPI hay que revisar esa restricción.
- Python 3.15 sigue diferido; Flutter, hardware y despliegue real quedan fuera de este cierre.

---

## 14. Preparación del despliegue mínimo (4 de diciembre)

### 14.1 Alcance

Se preparó la Fase A del plan recomendado: dejar el backend listo para un VPS
con HTTPS, backups y actualizaciones seguras, **sin ejecutar todavía el
despliegue real**. No hay VPS, dominio ni secretos de producción en este
entorno, así que esa parte queda como paso operativo del usuario.

### 14.2 Artefactos

| Archivo | Función |
|---|---|
| `deploy/docker-compose.prod.yml` | Override de producción: Caddy, TLS, proxy headers y rotación de logs |
| `deploy/Caddyfile` | HTTPS automático, HSTS, bloqueo de `/ready` desde internet |
| `deploy/.env.prod.example` | Plantilla de entorno de producción, sin secretos reales |
| `scripts/deploy.sh` | Backup previo, migraciones, `up --wait` y retención |
| `scripts/backup.sh` | `pg_dump -Fc` verificado y retención de backups |
| `scripts/restore.sh` | Restore en base descartable, con protección de producción |
| `scripts/_compose.sh` | Utilidades compartidas y detección del override |
| `docs/DESPLIEGUE.md` | Runbook: VPS, DNS, TLS, backups, rollback, monitoreo |
| `.gitattributes` | Fuerza LF en los `.sh` para que el shebang funcione en Linux |

### 14.3 Bug encontrado y corregido

El init de Postgres tenía un fallo latente: `psql` no sustituye variables
dentro de bloques `DO $$ ... $$`, así que `01-app-role.sh` nunca creaba
`sentinel_app` en un volumen limpio. En el volumen local ya existía el rol
creado a mano, por eso no se había notado. Se reemplazó el bloque por
`\gexec`, que arma el SQL y lo ejecuta después. También se corrigió
`02-migrator-role.sh` para que `\gexec` esté en su propia línea y se forzó LF
en todos los scripts: un shebang con CRLF falla dentro del contenedor con
`bad interpreter`.

El caso se probó con un volumen descartable: se crearon `sentinel_app` y
`sentinel_migrator` sin superusuario, ambos con login, `sentinel_app` con
`USAGE` en `public`, `sentinel_migrator` con `CREATE`, y la base
`sentinel_test` con PostGIS.

### 14.4 Verificación

```text
ruff check .                                              All checks passed
pytest unitarios                                          54 passed
pytest integración (Postgres + Redis)                     105 passed
docker compose --profile tools config -q                  OK
docker compose --profile jobs config -q                   OK
compose de producción con deploy/.env.prod.example        OK
caddy validate                                            Valid configuration
bash -n scripts/*.sh api/db/init/*.sh                     OK
init en volumen limpio                                    roles, logins y PostGIS OK
backup + restore en sentinel_restore                      1 usuario, 0 alertas, dueño sentinel_migrator OK
```

No se ejecutó `scripts/deploy.sh` contra un servidor real: requiere VPS,
dominio y DNS, que no están disponibles en este entorno.

### 14.5 Riesgos residuales

- Un solo VPS: si se cae, el servicio se cae. Para un piloto cerrado es
  aceptable; para producción masiva hace falta alta disponibilidad.
- El backup vive en el mismo servidor hasta que se configure una copia externa.
- Los secretos están en `.env` con permisos `600`; no hay vault.
- Las migraciones son solo hacia adelante: un rollback de código no revierte el
  esquema. El backup previo al deploy es obligatorio.
- El init de producción también crea `sentinel_test`, una base vacía que no se
  usa. Es inocua y se puede eliminar en una fase posterior.
- Caddy y Let's Encrypt dependen de que el DNS esté bien configurado antes del
  primer arranque; si no, el certificado no se emite.

### 14.6 Criterios de aceptación del despliegue real

- `https://<dominio>/health` responde 200 con `{"status":"ok"}`.
- `/ready` responde 404 desde internet.
- El certificado TLS es válido y renueva sin intervención.
- Un backup diario se genera y un restore devuelve los mismos conteos.
- Reiniciar el VPS deja los servicios arriba sin pasos manuales.
- Un deploy desde `main` termina con los servicios sanos y la retención activa.

## 15. PWA para el piloto (5 de diciembre)

### 15.1 Alcance

Antes de invertir en Flutter, hardware o IA se decidió validar el producto con
usuarios reales mediante una PWA mínima. El objetivo no es una app completa: es
comprobar si la gente **vuelve a abrir Sentinel** después de la invitación y si
publica, confirma y reporta alertas de forma útil.

El backend quedó congelado salvo bugs. La PWA se construyó como cliente
same-origin: Caddy sirve `web/` en la raíz del dominio y hace proxy de `/auth`,
`/alerts` y `/health` a la API. Así no hace falta CORS ni un segundo dominio.

### 15.2 Artefactos

| Archivo | Función |
|---|---|
| `web/index.html` | Estructura de autenticación, mapa, panel lateral y avisos |
| `web/js/app.js` | Sesión, carga inicial, panel de detalle, creación y acciones |
| `web/js/api.js` | Cliente HTTP con token Bearer, vencimiento y manejo de 401 |
| `web/js/map.js` | Leaflet, capas, marcadores, círculos y borrador de alerta |
| `web/js/config.js` | Centro por defecto, radio, límites y URL de tiles |
| `web/assets/app.css` | Diseño responsive, panel móvil y contraste accesible |
| `web/manifest.webmanifest` | Instalación, iconos y color de tema |
| `web/sw.js` | Cache del shell; API y tiles siempre van a la red |
| `web/icons/` | Iconos 192, 512, maskable y Apple Touch |
| `web/vendor/leaflet/` | Leaflet 1.9.4 vendorizado, sin CDN |
| `web/Caddyfile.dev` | Proxy same-origin para desarrollo en `:8080` |
| `scripts/check_web.py` | Validación estática sin Node: manifiesto, iconos, recursos y CSP |

La PWA no tiene build ni dependencias de Node: HTML, CSS y JavaScript nativos.
El token se guarda en `localStorage` con su vencimiento y se limpia ante un 401.
Todo el contenido dinámico se renderiza con `textContent`, y la CSP no permite
scripts ni estilos inline.

### 15.3 Bugs encontrados y corregidos

1. **`config.js` no se cargaba.** Existía, pero ningún `<script>` lo importaba y
   `app.js` leía `window.SENTINEL_CONFIG`. La primera vez que se abría el panel
   de creación, `centerOf` recibía un controlador nulo y la consola mostraba
   `Cannot read properties of null (reading 'map')`. Se pasó a módulos ES y se
   agregaron guardas para que un fallo del mapa no rompa la sesión.
2. **Los tiles de OSM no cargaban.** La CSP era correcta, pero
   `Referrer-Policy: no-referrer` hacía que OSM rechazara las peticiones. Se
   cambió a `strict-origin-when-cross-origin`, que solo comparte el origen.
3. **La carga inicial esperaba el permiso de ubicación.** En algunos navegadores
   el diálogo tarda hasta 10 segundos y la pantalla quedaba vacía. Ahora se
   cargan las alertas del centro del mapa de inmediato y después se refinan con
   la ubicación real.
4. **Contraste insuficiente en el botón principal.** El naranja `#ff6b35` daba
   2.83:1 con texto blanco. Se oscureció a `#c2410c` y se agregó el landmark
   `main` que faltaba en el login. Lighthouse pasó de 0.94 a 1.00 en
   accesibilidad.

### 15.4 Verificación

Se levantó el stack completo (`postgres`, `redis`, `api` y `web`) y se probó el
flujo real en el navegador:

```text
GET /                                    200, CSP y headers correctos
GET /manifest.webmanifest                200, application/manifest+json
GET /sw.js                               200, service worker registrado
tiles de OpenStreetMap                   200
registro + login + /auth/me               OK
crear alerta + /alerts/nearby             OK
confirmar + retirar confirmación          OK
reportar (falso) + contador en /alerts/mine  1 reporte, motivo falsa
extender, cerrar y eliminar               OK
“Mis alertas” por estado                  OK
logout y sesión vencida                   vuelve al login
Lighthouse                                accesibilidad 1.00, buenas prácticas 1.00, SEO 1.00
scripts/check_web.py                      cliente web OK
```

Los datos de prueba se borraron al terminar. El volumen local quedó con el
usuario de diagnóstico que ya existía, sin alertas.

### 15.5 Plan del piloto

- **Alcance:** 10 a 20 personas de una misma comunidad o barrio, por invitación.
- **Duración:** 2 o 3 semanas.
- **Métrica principal:** cuántas personas vuelven a abrir la app en al menos dos
  días distintos. Es la señal más honesta de utilidad.
- **Métricas secundarias:** alertas publicadas por persona, confirmaciones por
  alerta, reportes por motivo y alertas cerradas o eliminadas por sus dueños.
- **Operación:** revisar a diario los logs de Caddy y la API, y la consola del
  navegador en los primeros usos.
- **Ética:** dejar claro que Sentinel no es un servicio de emergencia ni
  reemplaza al 911; prohibir datos personales, acusaciones y vigilantismo. Ante
  un reporte de doxxing, cortar el piloto y revisar el caso.

### 15.6 Riesgos residuales

- Los tiles estándar de OpenStreetMap no están pensados para tráfico alto. Con
  el piloto alcanzan; antes de crecer hace falta un proveedor de tiles.
- El token en `localStorage` es aceptable para el piloto, pero una app con
  requisitos más altos debería usar cookies `HttpOnly` o un almacenamiento más
  seguro.
- La PWA no tiene notificaciones push: la validación mide retorno voluntario,
  no retención por avisos.
- Sin moderación automática, los reportes son privados y no ocultan alertas.
  Agregar moderación requiere una fase aprobada, no un parche.
- El piloto real sigue bloqueado por VPS, dominio, DNS y correo ACME. La PWA
  está lista; falta el servidor.
