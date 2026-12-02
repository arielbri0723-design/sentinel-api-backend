# Fase 4 — Ciclo de vida y confianza de alertas

Bitácora de la fase. Se actualiza a medida que avanza cada PR.

## Objetivo

Convertir la alerta de "publicar y esperar a que venza" en un ciclo de vida
con señal de confianza:

- El conductor puede **confirmar** que una alerta sigue vigente.
- Cualquier usuario puede **reportar** una alerta falsa o riesgosa, sin que el
  reporte la oculte automáticamente.
- El autor puede **cerrar** su alerta o **extender** su vigencia.
- La API expone **detalle**, **historial propio** y **paginación** para que la
  app móvil pueda mostrar todo esto.

Fase backend-only: no toca Flutter, no agrega servicios externos y no cambia
el contrato existente de forma incompatible.

## Decisiones de producto

1. **Los reportes no ocultan la alerta.** Son una señal privada para el autor;
   la moderación automática queda para otra fase. Evita *brigading*.
2. **Una alerta vencida o cerrada no se reabre.** Se publica una nueva, sujeta
   al dedupe existente.
3. **El estado se deriva**, no se guarda: `closed` si `is_active=false`;
   `expired` si está activa pero `expires_at <= now()`; `active` en el resto.
4. **Visibilidad:** el dueño ve sus alertas en cualquier estado. El resto solo
   ve las activas y vigentes; una alerta vencida o cerrada ajena devuelve 404.
5. **Privacidad:** `/nearby` y el detalle público nunca exponen reportes. El
   dueño ve el conteo y el desglose solo en `/alerts/mine`.
6. **Una confirmación y un reporte por usuario y alerta.** No se puede
   confirmar ni reportar la propia alerta.

## API de la fase

```text
GET    /alerts/{id}                          detalle visible
GET    /alerts/mine?status=&limit=&offset=   historial propio
PATCH  /alerts/{id}                          dueño: extender o cerrar
POST   /alerts/{id}/confirmations            204, idempotente
DELETE /alerts/{id}/confirmations            204, idempotente
POST   /alerts/{id}/reports                  204, motivo + comentario opcional
```

`/alerts/mine` y `/alerts/nearby` se declaran antes de `/alerts/{id}` para que
FastAPI no interprete `mine` o `nearby` como un UUID.

### Reglas de `PATCH /alerts/{id}`

- Solo el dueño; una alerta ajena o inexistente devuelve 404.
- Solo sobre alertas activas y vigentes; si ya venció o está cerrada, 409.
- `expires_at` debe estar en el futuro y a no más de 7 días desde ahora.
- `is_active=false` cierra la alerta.
- No se admite `is_active=true` (reabrir) ni enviar ambos campos.
- La fila se bloquea con `SELECT ... FOR UPDATE` hasta el commit: dos cambios
  simultáneos no se pisan.

### Reglas de `GET /alerts/mine`

- Solo las alertas del usuario autenticado, en cualquier estado.
- `status` opcional: `active`, `expired` o `closed`.
- `limit` entre 1 y 100 (por defecto 20) y `offset` desde 0.
- Orden: más recientes primero, con `id` como desempate estable.

## Modelo de datos

La tabla `alerts` no cambia. El estado se deriva de `is_active` y
`expires_at`. Las tablas nuevas llegan en los PR siguientes:

**`alert_confirmations`** (PR 2)

```text
alert_id UUID  FK alerts(id) ON DELETE CASCADE
user_id  UUID  FK users(id)  ON DELETE CASCADE
created_at timestamptz NOT NULL DEFAULT now()
PRIMARY KEY (alert_id, user_id)
```

**`alert_reports`** (PR 3)

```text
alert_id UUID  FK alerts(id) ON DELETE CASCADE
user_id  UUID  FK users(id)  ON DELETE CASCADE
reason   text  CHECK (falsa, duplicada, peligrosa, spam, otro)
comment  varchar(500) NULL
created_at timestamptz NOT NULL DEFAULT now()
PRIMARY KEY (alert_id, user_id)
```

Los contadores se calculan al leer con agregados sobre las filas devueltas; no
se denormalizan. Ambas tablas llevan `ENABLE` + `FORCE ROW LEVEL SECURITY` y
grants solo a `sentinel_app`.

## PRs

| PR | Alcance | Estado |
|---|---|---|
| 1 | Lectura (`GET /{id}`, `GET /mine`), `PATCH /{id}` y `status` en respuestas | Implementado y verificado |
| 2 | Confirmaciones: migración `0005`, endpoints y contadores | Pendiente |
| 3 | Reportes: migración `0006`, privacidad, documentación y PDF | Pendiente |

Cada PR va en su rama, con los 3 checks de CI en verde, squash y borrado de
rama.

## PR 1 — Detalle de lo implementado

Archivos tocados:

- `api/app/schemas/alert.py`: `EstadoAlerta`, `AlertUpdate`, `status` en
  `AlertResponse` y validación de vigencia compartida entre crear y extender.
- `api/app/services/alerts.py`: `estado_de`, `obtener_visible`,
  `listar_propias`, `actualizar_alerta` y consulta común con latitud/longitud.
- `api/app/routers/alerts.py`: `GET /alerts/mine`, `GET /alerts/{id}` y
  `PATCH /alerts/{id}`.
- `api/tests/test_alerts.py`: 15 tests nuevos de detalle, historial,
  paginación, ciclo de vida, autoría y validación.
- `api/tests/test_alert_schemas.py`: tests unitarios de `AlertUpdate`.
- `api/Dockerfile`: copia `pyproject.toml` y normaliza permisos para que
  `ruff check .` dentro de Docker use la misma configuración que CI.

No hay migración en este PR: no se agregan tablas ni columnas.

## Verificación ejecutada

```text
ruff check . (host)                          All checks passed
ruff check . (Docker, misma config que CI)   All checks passed
pytest unitarios                             46 passed
pytest integración (Postgres + Redis)        64 passed
```

Los 15 tests de integración nuevos cubren:

- detalle de alerta activa, vencida y cerrada;
- visibilidad del dueño frente a otro usuario (404);
- historial propio sin alertas ajenas;
- filtro por `status` y paginación `limit`/`offset`;
- extensión de vigencia y cierre;
- rechazo de reapertura, campos combinados, campos vacíos y vigencias inválidas;
- 404 para alerta ajena o inexistente;
- 401 sin token.

## Riesgos y mitigaciones

| Riesgo | Mitigación |
|---|---|
| Cuentas múltiples inflan confirmaciones | Una por usuario; rate limit por IP y cuota de publicación ya existen |
| Reportes usados para atacar a un autor | Reportes privados y sin auto-ocultamiento; el autor decide cerrar o borrar |
| Costo de agregados en `/nearby` | Índices por `alert_id`, límite 100 y agregados solo sobre las filas devueltas |
| RLS mal configurada en tablas nuevas | Políticas explícitas y tests cruzados entre usuarios |
| Cambio de contrato | Campos nuevos son aditivos; no se renombra nada existente |

## Fuera de alcance

- Notificaciones push, WebSockets o app móvil.
- Moderación manual, panel admin, apelaciones o reputación.
- Ocultamiento automático por reportes.
- Verificación de email, recuperación de contraseña, OAuth o refresh tokens.
- HTTPS, reverse proxy, backups, métricas y despliegue productivo.
- Job de retención de alertas vencidas.

## Siguiente paso

PR 2: migración `0005` con `alert_confirmations`, endpoints idempotentes y
contadores en `/nearby`, detalle y `/mine`.
