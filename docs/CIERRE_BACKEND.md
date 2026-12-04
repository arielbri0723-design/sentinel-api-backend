# Cierre del backend — Sentinel API

**Fecha:** 4 de diciembre de 2026  
**Rama:** `feat/cierre-backend`  
**Alcance:** cerrar los pendientes del backend antes de pasar a Flutter, hardware o despliegue real.

## 1. Qué se cerró

| Pendiente | Solución |
|---|---|
| Un reporte no se podía retirar | `DELETE /alerts/{id}/reports`, idempotente y limitado al reportero por RLS |
| Las alertas vencidas quedaban para siempre | Job `python -m app.jobs.retention` con gracia configurable |
| El README decía “Fase 4 en curso” | Estado, endpoints, comandos y pruebas actualizados |

No se tocó Flutter, no se desplegó infraestructura real y no se agregaron roles nuevos.

## 2. Retiro de reportes

- Migración `0007_retirar_reportes`: `GRANT DELETE` sobre `alert_reports` y política `alert_reports_delete` con `USING (user_id = usuario actual)`.
- `DELETE /alerts/{id}/reports` responde 204 aunque el reporte no exista; la RLS hace que un usuario no pueda borrar el reporte de otro.
- El reportero puede retirar su reporte aunque la alerta ya esté cerrada: su propia fila siempre pasa la política `SELECT`, requisito de PostgreSQL para el `DELETE`.
- El dueño de la alerta sigue viendo el desglose actualizado en `/alerts/mine`.

## 3. Retención de alertas vencidas

- `api/app/jobs/retention.py` borra las alertas con `expires_at < now() - ALERT_RETENTION_DAYS` (30 días por defecto).
- Recorre a cada usuario y fija `app.current_user_id` con `set_config(..., true)` antes del `DELETE`: usa el rol `sentinel_app` y respeta la política de ownership, sin credenciales DDL ni `BYPASSRLS`.
- Las confirmaciones y los reportes asociados se eliminan por `ON DELETE CASCADE`.
- `ALERT_RETENTION_DAYS` y `RETENTION_INTERVAL_HOURS` se leen de `Settings`, sin valores mágicos en el código.
- Modos de uso:
  - una pasada: `python -m app.jobs.retention` (cron o systemd timer);
  - loop: `python -m app.jobs.retention --loop`, usado por el servicio `retention` del perfil `jobs`.
- `purgar_vencidas(..., usuario_ids=...)` permite una purga dirigida; el job periódico no lo usa. Las pruebas lo aprovechan para no tocar datos de otros usuarios.

## 4. Verificación

```text
ruff check .                                  All checks passed
pytest unitarios                              54 passed
pytest integración (Postgres + Redis)         105 passed
alembic upgrade head (real y sentinel_test)   OK, 0007_retirar_reportes
docker compose --profile jobs config -q       OK
```

Cobertura nueva:

- 5 tests de retiro de reportes: desglose, idempotencia, reporte ajeno, alerta cerrada y 401.
- 5 tests de retención: gracia, varios usuarios, cascada de confirmaciones y reportes, purga dirigida y `days=0`.
- `test_migrations` ahora exige 3 políticas en `alert_reports` y valida la política `DELETE`.

### 4.1 Incidente de CI: `opentelemetry-api`

El primer intento del PR falló en los tres checks. La causa no estaba en los
cambios: una instalación limpia resolvió `opentelemetry-api 1.46.0`, que cambió
la firma de `get_logger()` y rompe la telemetría nativa de FastAPI 0.165 con
`TypeError`. En local no aparecía porque la imagen conservaba la 1.45.3.

Se fijó `opentelemetry-api==1.45.3` en `api/requirements.txt`, la última versión
compatible con FastAPI 0.165. Con el pin, la suite volvió a verde (54 unitarios
y 105 de integración) y CI reconstruyó la imagen desde cero.

## 5. Riesgos residuales

- El job recorre todos los usuarios en una sola transacción. Con muchas cuentas, la transacción puede ser larga; si el volumen crece, conviene paginar usuarios y commitear por lote.
- La retención se basa en `expires_at`, no en `created_at`: una alerta cerrada antes de vencer se conserva hasta que pase su fecha de expiración.
- El `DELETE` en cascada depende de las claves foráneas; si en el futuro se agrega una tabla hija sin `ON DELETE CASCADE`, la retención fallará y hará rollback (lo deseable).
- Python 3.15 sigue diferido: la imagen y las dependencias no se validaron contra esa versión.
- La telemetría de FastAPI 0.165 queda atada a `opentelemetry-api 1.45.3`; al actualizar FastAPI hay que revisar esa restricción.
- Flutter, hardware y despliegue real quedan fuera de este cierre.

## 6. Pendientes fuera del backend

| Pendiente | Etapa |
|---|---|
| Evaluar Python 3.15 con la matriz de dependencias | Decisión futura |
| App Flutter y SDK | Etapa posterior |
| Despliegue real (dominio, TLS, secretos, backups) | Etapa posterior |
| Moderación automática o panel de administración | Solo con una fase aprobada |
