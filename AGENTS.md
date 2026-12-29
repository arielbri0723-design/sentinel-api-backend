# Sentinel API — contexto del proyecto

Backend de una red de alertas para conductores. Proyecto personal de aprendizaje:
está en desarrollo; ya incluye autenticación y alertas geolocalizadas, pero no la app móvil.

## Stack

- Python 3.12, FastAPI 0.165, Starlette 1.10, Uvicorn 0.55, Pydantic Settings
- PostgreSQL 16 + PostGIS 3.4 (`postgis/postgis:16-3.4`), GeoAlchemy2 0.21, RLS
- Redis 7 con contraseña y persistencia AOF: sesiones, lockout y rate limit
- SQLAlchemy 2.1, Alembic, psycopg 3.3, Argon2id (`pwdlib`)
- Docker Compose, pytest, httpx2, Ruff 0.17

## Estado

- Hito 0 (completado): infraestructura, API con `/health` y `/ready`, tests y CI.
- Hito 1: Fases 1 a 3 completadas y mergeadas en `main`.
  - Fase 1: Alembic, tabla `users`, roles separados para API y migraciones.
  - Fase 2: registro, login, logout y sesiones opacas en Redis.
  - Fase 3: alertas con PostGIS, consulta por cercanía y RLS.
  - Adelanto de Fase 6: cuota de publicación por cuenta (3/min, 10/h) y
    deduplicación de duplicados cercanos (100 m / 30 min).
- Fase 6 (documentación) completada: README, AGENTS.md, informe y PDF al día.
- Fase 7 (endurecimiento acotado) completada: rate limit por IP compartido en
  Redis, dedupe atómico con advisory lock por usuario, cuota deslizante con
  devolución de cupo, borrado de alertas propias vencidas y servicio `migrate`
  solo con la URL DDL. Python 3.15 sigue diferido.
- Fase 4 completada: ciclo de vida y confianza de alertas. Detalle, historial
  propio, `PATCH` para extender o cerrar, confirmaciones idempotentes con
  contadores y reportes privados con desglose en `/alerts/mine`. Bitácora:
  `docs/FASE4.md`.
- Cierre del backend completado: retiro de reportes propios y job de retención
  de alertas vencidas (`api/app/jobs/retention.py`), con migración `0007`.
  Bitácora: `docs/CIERRE_BACKEND.md`. Python 3.15 sigue diferido.
- Despliegue mínimo preparado: override `deploy/docker-compose.prod.yml` con
  Caddy y TLS, scripts `scripts/backup.sh`, `scripts/restore.sh` y
  `scripts/deploy.sh`, más el runbook `docs/DESPLIEGUE.md`. Falta ejecutarlo en
  un VPS real; Flutter y hardware siguen fuera de este backend.
- Cliente web / PWA listo para el piloto (`web/`): HTML, CSS y JavaScript
  nativos, Leaflet vendorizado, sin build ni Node. Caddy sirve la PWA en la raíz
  del mismo origen y hace proxy de `/auth`, `/alerts`, `/push`, `/events` y `/health`, así que no
  hace falta CORS. Cubre registro, login, mapa con agrupado de pines,
  búsqueda automática al mover el mapa y filtros por tipo, crear, confirmar,
  reportar, compartir por WhatsApp con enlace
  directo, notificaciones push de alertas cercanas, “Mis alertas”, extender,
  cerrar, eliminar y logout. Validado con Lighthouse (accesibilidad y buenas
  prácticas 100) y un flujo real de punta a punta.
- Detalle completo y prompt de traspaso: `docs/INFORME_HITO1.md`.

## Comandos

```bash
# levantar todo
docker compose up --build

# tests unitarios (no necesitan infraestructura)
docker compose run --rm --no-deps api python -m pytest -q

# lint (configuración en api/pyproject.toml)
docker compose run --rm --no-deps api ruff check .

# tests de integración (requieren Postgres y Redis arriba)
docker compose up -d
docker compose --profile migrate run --rm migrate-test python -m pytest -q -m integration

# PWA en desarrollo: Caddy sirve web/ y hace proxy same-origin de la API
docker compose --profile web up -d --build
# abrir http://127.0.0.1:8080

# validación estática de la PWA (sin Node)
python scripts/check_web.py

# job de retención: una pasada manual
docker compose --profile jobs run --rm retention python -m app.jobs.retention

# job de retención: loop cada RETENTION_INTERVAL_HOURS horas
docker compose --profile jobs up -d retention

# despliegue en el servidor (requiere .env de producción con DOMAIN)
./scripts/deploy.sh

# backup y simulacro de restore en una base descartable
./scripts/backup.sh
./scripts/restore.sh backups/sentinel-<fecha>.dump

# estado y logs
docker compose ps
docker compose logs -f api
```

## Convenciones

- Commits y documentación en español; mensajes con conventional commits
  (`feat:`, `fix:`, `docs:`, `ci:`, `test:`, `chore:`).
- Mantener las dependencias pinneadas en `api/requirements.txt`.
- `pip-audit -r requirements.txt` es bloqueante en CI: un aviso conocido rompe el job `pytest`. Actualizar la dependencia antes de mergear.
- `ruff check .` es bloqueante en CI y usa `api/pyproject.toml` (py312, línea 100, `E4/E7/E9/E501/F/I/B/UP/SIM/RUF`; `B008` ignorado por `Depends`).
- Los tests de integración llevan el marker `integration` y no corren por defecto.
- `tests/test_arranque.py` levanta uvicorn real y valida `/health` y `/ready` en el job de integración.
- `/docs`, `/redoc` y `/openapi.json` están desactivados a propósito.
- `main` está protegida: PR obligatorio y checks `pytest (Python 3.12)`, `integración (Postgres + Redis)` e `imagen Docker` estrictos; sin force push ni borrado.
- RLS controla autenticación y ownership; `is_active` y `expires_at` se filtran en la consulta. No mover ese filtro a la política `SELECT`.
- Toda lectura pública de `alerts` debe incluir `is_active` y `expires_at > now()`. Las excepciones deliberadas son `/alerts/mine` y el detalle del dueño, que ven también vencidas y cerradas.
- El estado de una alerta es derivado (`active`, `expired`, `closed`): no se guarda una columna nueva. `closed` manda sobre `expired`.
- `PATCH /alerts/{id}` bloquea la fila con `SELECT ... FOR UPDATE`, solo actúa sobre alertas activas del dueño y no permite reabrir. Extender y cerrar son excluyentes.
- `alert_confirmations` usa PK compuesta `(alert_id, user_id)`: la idempotencia la garantiza la base, no la aplicación. La política `INSERT` exige `user_id = usuario actual` y que la alerta sea ajena y esté activa; la `SELECT` incluye `user_id = usuario actual` para que cada uno vea y pueda retirar sus confirmaciones aunque la alerta ya esté cerrada (Postgres exige pasar la política `SELECT` para borrar la fila). Los contadores se calculan al leer con agregados; no se denormalizan.
- Confirmar la propia alerta devuelve 409; una alerta vencida o cerrada ajena devuelve 404. Retirar una confirmación es idempotente y no depende de que la alerta siga visible.
- `alert_reports` también usa PK compuesta `(alert_id, user_id)`: una fila por usuario y alerta. La política `SELECT` deja ver al reportero sus reportes y al dueño los de sus alertas, en cualquier estado; la `INSERT` exige un reporte propio sobre una alerta ajena y activa. La política `DELETE` (`0007`) y el grant permiten al reportero retirar solo su propia fila, aunque la alerta ya esté cerrada.
- Los reportes son privados: `/nearby` y el detalle no los exponen. `reports_count` y `reports_by_reason` solo aparecen en `/alerts/mine` y se agrupan con una sola consulta. Un reporte no oculta la alerta; no agregar moderación automática sin una fase aprobada.
- El job de retención (`api/app/jobs/retention.py`) borra alertas vencidas hace más de `ALERT_RETENTION_DAYS` días. Recorre a cada usuario y fija su contexto RLS antes del `DELETE`: no usa credenciales DDL ni `BYPASSRLS`. Las confirmaciones y reportes se eliminan por `ON DELETE CASCADE`. No ejecutarlo contra datos reales sin confirmación; en tests se limita con `usuario_ids`.
- `POST /alerts` pasa por `_verificar_publicacion` (`api/app/routers/alerts.py`): toma un `pg_advisory_xact_lock` por usuario, deduplica y recién después cobra cupo. Ese orden es deliberado; invertirlo quema cupo en un doble toque y corre la consulta de duplicado sin el GUC de RLS. El lock se libera en el commit o el rollback.
- `existe_similar` no filtra por `is_active` a propósito: desactivar y republicar sería el bypass obvio.
- La cuota vive en `api/app/limits.py` con constantes de módulo, igual que `sessions.py`. Usa sorted sets con ventana deslizante y devuelve el miembro exacto si el `INSERT` falla. No la muevas a `Settings` sin un commit aparte.
- La política `DELETE` solo exige ownership: el dueño puede borrar sus alertas activas, vencidas o desactivadas. RLS sigue impidiendo borrar las ajenas.
- `SessionLocal` usa `expire_on_commit=False` porque los servicios hacen `commit()` dentro de la transacción donde RLS fijó el GUC. Es un requisito de RLS, no una preferencia de rendimiento.
- Producción usa `deploy/docker-compose.prod.yml` como override del compose base; no duplicar servicios en un compose nuevo. Caddy es el único punto de entrada público y `/ready` queda bloqueado desde internet.
- La PWA es un cliente estático sin build: no agregar Node, bundlers ni frameworks. `web/js/app.js` importa `config.js` y `map.js` como módulos ES; `config.js` se carga por import, no por `<script>` global.
- La PWA comparte origen con la API a propósito: la API no tiene CORS. Si algún día se separan los dominios, hay que agregar CORS en el backend y actualizar `apiBase` en `web/js/config.js`.
- Cada alerta se comparte como `/a/<uuid>`. Caddy hace `try_files` a `index.html`, el service worker usa el shell como respaldo de navegación y la app valida el UUID antes de abrir el detalle. Al cerrar el detalle la URL vuelve a `/`; no agregar rutas nuevas sin actualizar `@revalidate` en los Caddyfile.
- La CSP es estricta: no hay scripts ni estilos inline, y todo se renderiza con `textContent`. `scripts/check_web.py` falla si aparece `eval`, `new Function` o un recurso local inexistente.
- Web Push: las claves VAPID viven en `.env` (nunca en el repo) y no se rotan sin volver a suscribir los dispositivos. `push_subscriptions` tiene RLS por usuario, PK propia y unicidad `(user_id, endpoint)`; el endpoint se valida contra una lista de servicios conocidos para evitar SSRF. El envío corre en una tarea de fondo al crear la alerta y en `/push/test`; los 404/410 borran la suscripción. El service worker (`sentinel-v10`) maneja `push` y `notificationclick` y abre `/a/<uuid>`. Sin HTTPS (o localhost) no hay push; en iPhone hace falta iOS 16.4+ y la PWA agregada a la pantalla de inicio.
- Los tiles son los estándar de OpenStreetMap (sin API key): la CSP permite `https://tile.openstreetmap.org` y `check_web.py` falla si desaparece. El `Referrer-Policy "strict-origin-when-cross-origin"` es obligatorio: sin Referer el servidor de OSM responde 403. CARTO Voyager, Stadia y MapTiler ahora exigen key (CARTO muestra “API KEY REQUIRED” en el tile), así que un estilo más lindo queda para cuando haya key o tiles propios en el VPS.
- Los pines del mapa usan `L.markerClusterGroup` (plugin vendorizado en `web/vendor/markercluster`): no reemplazar los `L.marker` por vectores o el agrupado deja de funcionar. El icono de cada pin es SVG estático por tipo (nunca datos del usuario); las confirmaciones agregan anillo y tilde verde, y las propias una estrella. Los pines tienen área táctil de 36 px. `renderAlerts` recibe solo las alertas visibles según el filtro por tipo (guardado en `localStorage`, `sentinel.kindFilter.v1`) más `myIds` y `selectedId`; `setSelectedAlert` resalta el pin y el círculo de la alerta abierta sin re-renderizar todo el mapa. Los círculos de radio viven en `areasLayer` y la cobertura punteada de 5 km en `coverageLayer`; los grupos toman el color del tipo predominante. Al mover o acercar el mapa, `moveend` recarga la zona visible con 650 ms de retraso; `focusOn` marca `quietUntil` para que los movimientos programáticos (ubicación, detalle, enlace compartido) no disparen esa recarga. El estado de búsqueda, el aviso de ubicación con botón «Reintentar» y el aviso de conexión/tiles se muestran en `.map-notices`; las notificaciones se arman con nodos DOM y `textContent`.
- Entrada v10: `/` y `/nuevos` muestran un hero con el sello «Piloto cerrado · Limpio y alrededores», 3 beneficios, 3 pasos y la tarjeta de ingreso; en móvil el formulario queda antes que los beneficios. La entrada aclara que Sentinel no es un navegador («Waze te dice cómo llegar; Sentinel te avisa qué está pasando en tu zona») y menciona a vecinos y conductores de apps, delivery y taxi. La categoría `otro` del backend se muestra como «Aviso» y al crear una alerta una ayuda explica qué entra ahí. El aviso de instalación escucha `beforeinstallprompt` (botón «Instalar Sentinel» en la entrada y banner descartable en `.map-notices`; posponerlo lo oculta 7 días con `sentinel.installDismissed.v1`) y en iPhone muestra «Compartir → Agregar a pantalla de inicio». Al terminar un registro se abre una guía descartable de 3 tips (`sentinel.onboarding.v1`, una sola vez) con una nota discreta sobre `[PRUEBA]`. El head incluye Open Graph/Twitter con `/assets/og-sentinel.png` (1200×630), apuntando al túnel fijo del piloto: si cambia el dominio hay que actualizar `og:url` y las URLs absolutas de `og:image`/`twitter:image`. `scripts/check_web.py` valida que la imagen OG exista y coincida con las dimensiones declaradas. Al tocar JS/CSS hay que subir `?v=10` y `sentinel-v10` en `index.html`, imports de `web/js/*.js`, `sw.js` (`VERSION` y `APP_SHELL`) y este documento.
- Las sesiones se renuevan con el uso: 30 días desde la última petición, no desde el login. `sessions.py` guarda además un set `sessions:<usuario_id>` con los hashes de los tokens para poder cerrar todas las sesiones de una cuenta al cambiar la contraseña. El cliente estira su `expiresAt` local en cada respuesta autenticada; si se toca el TTL, actualizar `SESSION_TTL_MS` en `web/js/api.js`.
- Recuperación de contraseña: `POST /auth/forgot-password` responde 204 siempre (exista o no la cuenta) y encola el correo en una tarea de fondo; `POST /auth/reset-password` consume el token una sola vez, cambia el hash, cierra todas las sesiones y libera el bloqueo por intentos. El token vive 30 minutos y en Redis solo queda su SHA-256. El enlace se arma con `PUBLIC_BASE_URL`, que tiene que ser la URL pública real, no la del contenedor. Sin SMTP configurado no se envía nada y queda un aviso en el log.
- El token se guarda en `localStorage` con su vencimiento y se limpia al recibir 401. Es aceptable para el piloto; una app con requisitos más altos debería migrar a cookies `HttpOnly` o un almacenamiento más seguro.
- No tocar `C:\Users\ariel\Downloads\mi-dinero`: es otro proyecto ajeno a Sentinel.
- Los init de Postgres (`api/db/init/01-app-role.sh` y `02-migrator-role.sh`) deben crear `sentinel_app` y `sentinel_migrator`; si se tocan, probarlos con un volumen vacío, no solo con el volumen existente.
- Los scripts de `scripts/` son de Linux y se validan en CI con `bash -n`. No commitear `.env` ni dumps: `backups/` está ignorado.
- Las migraciones son solo hacia adelante. Un rollback de código no revierte el esquema; para eso se restaura un backup, con la pérdida de datos posterior.

- Piloto medido (`0009`): `users.is_internal` marca cuentas de equipo, prueba, demo o siembra y las excluye de las métricas; el alta normal crea cuentas externas (`false`). `users.last_seen_at` guarda la última actividad registrada y se actualiza dentro de la misma transacción que cada evento. `pilot_events` es append-only: RLS por usuario, `sentinel_app` solo tiene `SELECT` e `INSERT` (sin `UPDATE` ni `DELETE`), `alert_id` es opcional y queda en `NULL` si la alerta se borra. No guarda IP, user-agent, ubicación ni texto libre.
- `POST /events` solo acepta eventos del cliente (`app_open`, `alert_view`, `push_click`); `alert_view` exige una alerta visible para el usuario (si no, 404) y es el único que lleva `alert_id`. Los eventos de servidor (`alert_publish`, `confirm`, `report`, `push_subscribe`) los registra la API en la misma transacción que la acción real: las confirmaciones y reportes idempotentes solo suman evento cuando insertan la fila, y `push_subscribe` solo en el alta de la suscripción. El cliente registra eventos best-effort: si fallan, la app sigue igual. Si se agrega una ruta de API nueva, actualizar `@api` en los tres Caddyfile (dev, deploy y piloto), `isApi` de `sw.js` y `scripts/check_web.py`.
- Las métricas del piloto se calculan con `sentinel-pilot/ops/metricas-piloto.ps1` (fuera del repo); `resumen-diario.ps1` usa `not u.is_internal`. No volver a filtrar cuentas por dominio de email: la marca es explícita.

## Entorno y datos (importante)

- El repo y `.env.example` usan `POSTGRES_DB=sentinel` y `POSTGRES_USER=sentinel`.
- El `.env` local de esta máquina todavía usa `redalerta`, a propósito, porque el
  volumen `sentinel-api-backend_pgdata` ya existe con ese nombre. Cambiarlo sin
  migrar la base rompe la conexión de la API.
- La API se conecta como `sentinel_app` (no superusuario), con `APP_PASSWORD`.
  El rol ya fue creado en el volumen existente; en un volumen nuevo lo crea
  `api/db/init/01-app-role.sh`. Nunca usar el superusuario: RLS no se aplicaría.
- No ejecutar `docker compose down -v` salvo que se quiera borrar los datos.
- Para migrar el entorno local: renombrar base y rol dentro de Postgres y actualizar
  `.env`, o recrear el volumen si no importan los datos.

## CI

`.github/workflows/tests.yml` corre en cada push a `main`: pytest con Python 3.12,
tests dentro de la imagen Docker, integración con servicios reales de PostGIS y
Redis, y validaciones del cliente web (`scripts/check_web.py`, compose con
`--profile web` y los dos Caddyfile).
