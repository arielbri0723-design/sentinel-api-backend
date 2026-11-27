# Informe del Hito 1 — Sentinel API Backend

**Generado:** 27 de noviembre de 2026  
**Repositorio:** https://github.com/arielbri0723-design/sentinel-api-backend  
**Rama de trabajo:** `main`  
**Último commit funcional en `main`:** `6c46f3c feat(auth): agregar registro, login y sesiones opacas`  
**Estado general:** Hito 0 cerrado; Hito 1 completado hasta la Fase 2. Fase 3 (alertas PostGIS) planeada, no iniciada.  
**Cobertura:** Hito 0 completo desde el esqueleto inicial (sección 2.1), Fase 1 y Fase 2 del Hito 1; Fase 3 queda documentada como plan.

Este documento resume desde el comienzo hasta hoy: qué se hizo, por qué, qué decisiones quedaron fijadas, qué comandos se ejecutaron, qué incidentes ocurrieron y qué sigue. Está pensado para que pueda entregarse a otro agente sin pérdida de contexto.

---

## 1. Resumen ejecutivo

| Fase | Estado | Commit en `main` | PR | CI |
|---|---|---|---|---|
| Fase 0 — Línea base | Completada | `b938a83` | — | Verde |
| Fase 1 — Base de datos y usuarios | Completada | `49c1457` | #8 | Verde |
| Fase 2 — Autenticación y sesiones | Completada | `6c46f3c` | #9 | Verde |
| Fase 3 — Alertas con PostGIS y RLS | **Planeada, sin iniciar** | — | — | — |
| Fase 5 — ruff / pip-audit / Dependabot | Pendiente | — | — | — |
| Fase 6 — Documentación final | Pendiente | — | — | — |
| Fase 7 — Endurecimiento / producción | Pendiente | — | — | — |

Resultados de tests al cierre:

- **21 tests unitarios** verdes.
- **17 tests de integración** verdes.
- `alembic check`: sin operaciones pendientes.
- `/health` y `/ready`: 200, con `database`, `postgis` y `redis` en `true`.
- `docker compose config -q`: OK.
- `pip-audit`: 16 avisos conocidos de la línea base (`pytest 8.3.4`, `starlette 0.41.3`). No agregaron avisos las dependencias nuevas.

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
- Los tests limpian el contador con `reset_rate_limits()` en cada caso. Este mecanismo sigue siendo **en memoria y por proceso**; el lockout de login real quedó en Redis en la Fase 2.

#### 2.1.7 Cierre del Hito 0 (`b938a83`, 25 de noviembre)

- `pip-audit` quedó como paso **informativo** porque las versiones fijadas tienen avisos conocidos; hacerlo bloqueante exigía subir FastAPI y pytest.
- Dependabot activo con actualizaciones semanales. Esos 7 PRs se dejaron abiertos para la Fase 5.
- Línea base de vulnerabilidades: **16 avisos** en `pytest 8.3.4` y `starlette 0.41.3`.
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
| `api/app/database.py` | Engine SQLAlchemy 2.0 síncrono, `SessionLocal`, `get_session()`, `probe_connection()`. Normaliza `postgresql://` a `postgresql+psycopg://`. |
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

---

## 3. Estado actual del repositorio y del entorno

| Ítem | Valor |
|---|---|
| `origin/main` | `6c46f3c` |
| `main` local | Sincronizado, árbol limpio |
| Ramas mergeadas en remoto | `hito-1` (`c0cb410`), `hito-1-auth` (`41dc177`) |
| PRs propios | #8 y #9, ambos mergeados con CI verde |
| PRs de Dependabot | 7 abiertos (#1 a #7), para Fase 5 |
| Servicios Docker | `api`, `postgres`, `redis` healthy |
| Base real | `redalerta`, tabla `users` propiedad de `sentinel_migrator` |
| Base de tests | `sentinel_test`, descartable, con PostGIS |
| Migración actual | `0001_usuarios (head)` |

No se hizo `push --force`, no se borraron volúmenes, no se ejecutó `docker compose down -v`, no se hizo `DROP DATABASE` y no se mergeó ningún PR de Dependabot.

---

## 4. Decisiones que no se deben revertir

1. **Una sola capa de datos:** SQLAlchemy 2.0 síncrono + Alembic. No mezclar con psycopg crudo para la misma entidad.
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
13. **Redis aislado para tests:** DB 15 en `migrate` / `migrate-test` y en el CI; DB 0 para la API.
14. **Sin `TODO`, placeholders vacíos, mocks sin tipar ni valores mágicos.**
15. **Nunca commitear `.env` ni imprimir claves.** `.env` está en `.gitignore`.
16. **No tocar Flutter** hasta que haya proyecto y SDK.
17. **No actualizar README/AGENTS.md salvo en Fase 6** (la excepción ya ejecutada fue `d455b9c`).
18. **No hacer push sin permiso explícito** y no mergear sin CI verde.

---

## 5. Comandos que funcionan hoy

Ejecutar desde `C:\Users\ariel\Downloads\red-alerta-hito0\red-alerta`. En PowerShell usar `cmd /c '... 2>&1'` para evitar el falso `Exit code: 1` del progreso de Docker en `stderr`.

```powershell
docker compose up -d --build
docker compose ps
curl.exe -s -i http://127.0.0.1:8000/health
curl.exe -s -i http://127.0.0.1:8000/ready

cmd /c 'docker compose run --rm --no-deps api python -m pytest -q 2>&1'
cmd /c 'docker compose --profile migrate run --rm migrate python -m pytest -q -m integration 2>&1'

cmd /c 'docker compose --profile migrate run --rm migrate alembic upgrade head 2>&1'
cmd /c 'docker compose --profile migrate run --rm migrate alembic current 2>&1'
cmd /c 'docker compose --profile migrate run --rm migrate alembic check 2>&1'
cmd /c 'docker compose --profile migrate run --rm migrate-test alembic downgrade base 2>&1'
cmd /c 'docker compose --profile migrate run --rm migrate-test alembic upgrade head 2>&1'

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

---

## 7. Riesgos y pendientes

| Pendiente | Fase |
|---|---|
| 7 PRs de Dependabot (psycopg 3.3.9, redis 8.2.0, pydantic-settings 2.16.3, pytest 9.2.0, uvicorn 0.54.0, actions/checkout 7, setup-python 7) | 5 |
| Instalar `ruff` y hacer que `pip-audit` sea bloqueante (16 avisos actuales) | 5 |
| Actualizar README y `AGENTS.md` con auth, sesiones, lockout y el rate limit en memoria | 6 |
| Rama principal sin protección (GitHub mostró el aviso; es opcional) | 7 |
| Servicio `migrate` de desarrollo lleva `DATABASE_URL` y `TEST_MIGRATION_DATABASE_URL` para correr la suite; en producción debe llevar solo la URL DDL | 7 |
| Rate limit por IP en memoria y por proceso | 6 |
| Borrar ramas ya mergeadas `hito-1` y `hito-1-auth` | Cuando el usuario lo autorice |

---

## 8. Fase 3 — Plan propuesto (pendiente de aprobación)

**No se escribió código de esta fase.** Es el próximo paso cuando el usuario diga `continuar`.

### 8.1 Dependencia

```text
geoalchemy2[shapely]==0.21.0
```

Versión verificada en PyPI: `0.21.0`, Python ≥ 3.10, compatible con SQLAlchemy ≥ 1.4. Permite mapear `geography(Point,4326)` de forma tipada y evita mezclar SQL crudo.

### 8.2 Migración `0002_alertas.py`

Columnas: `id uuid PK`, `user_id uuid FK → users(id) ON DELETE CASCADE`, `kind varchar(24)` con CHECK en `accidente|obra|cierre|clima|otro`, `description varchar(500)`, `location geography(Point,4326)`, `radius_m integer DEFAULT 500 CHECK 50..5000`, `created_at timestamptz DEFAULT now()`, `expires_at timestamptz`, `is_active boolean DEFAULT true`.

Índices: GiST sobre `location`, índice en `user_id`, índice en `(is_active, expires_at)`.

RLS:

```sql
ALTER TABLE alerts ENABLE ROW LEVEL SECURITY;
ALTER TABLE alerts FORCE ROW LEVEL SECURITY;

CREATE POLICY alerts_select ON alerts FOR SELECT TO sentinel_app
  USING (is_active AND expires_at > now());
CREATE POLICY alerts_insert ON alerts FOR INSERT TO sentinel_app
  WITH CHECK (user_id = current_setting('app.current_user_id', true)::uuid);
CREATE POLICY alerts_update ON alerts FOR UPDATE TO sentinel_app
  USING (user_id = current_setting('app.current_user_id', true)::uuid)
  WITH CHECK (user_id = current_setting('app.current_user_id', true)::uuid);
CREATE POLICY alerts_delete ON alerts FOR DELETE TO sentinel_app
  USING (user_id = current_setting('app.current_user_id', true)::uuid);

GRANT SELECT, INSERT, UPDATE, DELETE ON alerts TO sentinel_app;
```

Si falta el contexto, `current_setting(..., true)` devuelve NULL: **fail-closed**, no se ve ni se inserta nada.

### 8.3 Cambio en código existente

Agregar a `get_current_user` en `api/app/dependencies.py`:

```python
session.execute(
    select(func.set_config("app.current_user_id", str(usuario.id), True))
)
```

Es el equivalente parametrizado a `SET LOCAL`: dura solo la transacción y no es DDL. Sin esto, RLS devolvería cero filas.

### 8.4 Archivos nuevos

| Archivo | Responsabilidad |
|---|---|
| `api/app/models/alert.py` | Modelo `Alert` con `Geography`. |
| `api/app/schemas/alert.py` | `AlertCreate`, `AlertResponse`, `AlertNearbyResponse`. |
| `api/app/services/alerts.py` | Crear, listar cercanas, borrar. |
| `api/app/routers/alerts.py` | Endpoints. |
| `api/migrations/versions/0002_alertas.py` | Migración. |
| `api/tests/test_alert_schemas.py` | Unitarios. |
| `api/tests/test_alerts.py` | Integración con PostGIS y RLS reales. |

Modificados: `models/__init__.py`, `dependencies.py`, `main.py`, `requirements.txt`.

### 8.5 Endpoints

- `POST /alerts` → 201. Body: `kind`, `description`, `latitude`, `longitude`, `radius_m`, `expires_at`.
- `GET /alerts/nearby?lat=&lon=&radius_m=&limit=` → 200, ordenado por distancia, con `distance_m`. Usa `ST_DWithin` sobre `geography`.
- `DELETE /alerts/{id}` → 204 si es propia; 404 si es ajena, inexistente, expirada o inactiva.

### 8.6 Tests

Unitarios: kind inválido, coordenadas fuera de rango, radio fuera de 50..5000, descripción corta, `expires_at` pasada o naive.

Integración: crear alerta; búsqueda por radio (100 m vs 50 km); orden por distancia; expiradas invisibles; usuario B no puede borrar la de A; `user_id` forjado falla por `WITH CHECK`; sin contexto RLS → 0 filas; `upgrade`/`downgrade` en `sentinel_test`.

### 8.7 Verificación y commit

```powershell
cmd /c 'docker compose run --rm --no-deps api python -m pytest -q 2>&1'
cmd /c 'docker compose --profile migrate run --rm migrate python -m pytest -q -m integration 2>&1'
cmd /c 'docker compose --profile migrate run --rm migrate alembic check 2>&1'
docker compose config -q
```

Commit: `feat(geo): agregar alertas PostGIS con RLS`. Luego push, PR, CI verde y merge.

### 8.8 Riesgos

- geoalchemy2 puede generar deriva en `alembic check`; se verifica antes de commitear.
- `ST_DWithin` sobre `geography` usa esferoide; los tests usan márgenes amplios.
- `FORCE RLS` también afecta al dueño de la tabla; no es problema porque solo corre DDL.
- Si una ruta futura consulta alertas sin `get_current_user`, verá cero filas.

---

## 9. Prompt de traspaso para otro agente

Copiar y pegar el bloque siguiente:

~~~text
Actuá como Senior Backend Engineer + AppSec. Continuá el Hito 1 de Sentinel API Backend desde el estado exacto que se describe. Antes de editar, inspeccioná el repo y mostrá un plan breve. Si el usuario no dice "continuar" o "modo autónomo", esperá confirmación. Responder siempre en español.

REPOSITORIO Y ESTADO
- Repo: https://github.com/arielbri0723-design/sentinel-api-backend
- Local: C:\Users\ariel\Downloads\red-alerta-hito0\red-alerta
- Rama actual: main
- Commit actual: 6c46f3c feat(auth): agregar registro, login y sesiones opacas
- Hito 0: terminado (38f3755 a b938a83). Historia completa del esqueleto y los 20 cambios iniciales en docs/INFORME_HITO1.md sección 2.1; no hace falta reconstruirla.
- Fase 1 y Fase 2: terminadas, mergeadas y con CI verde (PR #8 y #9).
- Fase 3: planeada en docs/INFORME_HITO1.md sección 8, NO iniciada.
- Tests: 21 unitarios + 17 de integración verdes. alembic check limpio. /ready con database/postgis/redis en true.
- Docker Desktop puede estar apagado tras un reinicio: esperar a que el daemon responda antes de build.

REGLAS INQUEBRANTABLES
1. No TODO, placeholders, mocks sin tipar ni valores mágicos.
2. No commitear secretos ni imprimir claves, tokens ni URLs con contraseña. .env está en .gitignore.
3. No ejecutar docker compose down -v, DROP DATABASE ni push --force sin confirmación.
4. Una sola capa de datos: SQLAlchemy 2.0 síncrono + Alembic. Nada de psycopg crudo para la misma entidad.
5. api solo tiene DATABASE_URL con sentinel_app, sin credenciales DDL. Las migraciones corren en migrate/migrate-test con MIGRATION_DATABASE_URL.
6. Cada fase termina con tests verdes, CI verde y un commit temático. No mezclar fases. No push sin permiso.
7. No tocar Flutter. No mergear los 7 PRs de Dependabot hasta Fase 5. No agregar ruff hasta Fase 5.
8. README/AGENTS.md se actualizan en Fase 6.

DECISIONES YA FIJADAS
- SQLAlchemy 2.0.58, Alembic 1.20.1, psycopg[binary] 3.2.3, redis 5.2.1, fastapi 0.115.6, pytest 8.3.4, pwdlib[argon2] 0.4.2, email-validator 2.4.0.
- Rol sentinel_app: DML, sin DDL. Rol sentinel_migrator: dueño de tablas, CREATE/USAGE en public, sin CREATEDB/CREATEROLE.
- Base real redalerta; base descartable sentinel_test para upgrade/downgrade.
- migrations/env.py ignora spatial_ref_sys, layer y topology en autogenerate.
- Auth: Argon2id con hash señuelo, tokens opacos de 256 bits, solo SHA-256 en Redis, TTL 7 días, lockout 5/15 min con counter para todos los emails, 401 genérico con WWW-Authenticate.
- Redis DB 15 para tests, DB 0 para la API.
- El middleware de rate limit por IP es en memoria y por proceso: no reemplazar en esta fase.

COMANDOS QUE FUNCIONAN (PowerShell, usar cmd /c '... 2>&1')
- docker compose up -d --build
- cmd /c 'docker compose run --rm --no-deps api python -m pytest -q 2>&1'
- cmd /c 'docker compose --profile migrate run --rm migrate python -m pytest -q -m integration 2>&1'
- cmd /c 'docker compose --profile migrate run --rm migrate alembic upgrade head 2>&1'
- cmd /c 'docker compose --profile migrate run --rm migrate alembic check 2>&1'
- cmd /c 'docker compose --profile migrate run --rm migrate-test alembic downgrade base 2>&1'
- docker compose config -q
NO usar: docker compose run --rm api alembic upgrade head (api no tiene URL DDL a propósito).

ERRORES YA RESUELTOS (no repetir)
- pytest imprime valores de fixtures al fallar: nunca devolver URLs ni secretos desde un fixture.
- create_engine con postgresql:// intenta psycopg2: usar _normalizar_url de app.database.
- alembic check ve tablas de PostGIS: ya están excluidas en migrations/env.py.
- TestClient de Starlette 0.41.3 no acepta client=: para simular otra IP, reiniciar reset_rate_limits().
- psql no interpola variables en DO $$: usar format(%L) + \gexec.
- PowerShell marca Exit code 1 por stderr de Docker: envolver con cmd /c.

TAREA SIGUIENTE: FASE 3 (solo si el usuario dice continuar)
Implementar el plan de la sección 8 de docs/INFORME_HITO1.md:
- Agregar geoalchemy2[shapely]==0.21.0.
- Migración 0002_alertas con geography(Point,4326), índice GiST, RLS ENABLE + FORCE y policies con current_setting('app.current_user_id', true)::uuid.
- Modelo Alert, schemas, servicio, router con POST /alerts, GET /alerts/nearby y DELETE /alerts/{id}.
- Agregar set_config('app.current_user_id', id, true) a get_current_user.
- Tests unitarios y de integración, incluyendo fail-closed de RLS y búsqueda por distancia.
- Verificación completa, commit "feat(geo): agregar alertas PostGIS con RLS", push y PR con CI verde.

Si algo es ambiguo, preguntar. Si es un detalle menor, elegir la opción más segura y anotarla para Fase 6.
~~~

---

## 10. Cómo retomar

```powershell
cd C:\Users\ariel\Downloads\red-alerta-hito0\red-alerta
docker compose up -d
curl.exe -s http://127.0.0.1:8000/ready
git status
```

Si se pierde `.env`, hay que recrearlo desde `.env.example` con contraseñas nuevas y volver a crear los roles; la `MIGRATION_PASSWORD` actual solo vive en `.env` y no está en el repositorio.
