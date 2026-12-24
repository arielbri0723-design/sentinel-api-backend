"""Las migraciones suben y bajan en una base descartable, nunca en la real."""

import os
from collections.abc import Generator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError

from app.database import _normalizar_url

pytestmark = pytest.mark.integration

API_DIR = Path(__file__).resolve().parents[1]


def _config() -> Config:
    config = Config(str(API_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(API_DIR / "migrations"))
    return config


@pytest.fixture()
def configurar_base_de_test(monkeypatch: pytest.MonkeyPatch) -> None:
    """Apunta Alembic a la base descartable.

    No devuelve la URL: si un test falla, pytest imprimiría el valor del
    fixture y con él la clave. El test la lee del entorno cuando la necesita.
    """
    url = os.environ.get("TEST_MIGRATION_DATABASE_URL")
    if not url:
        pytest.fail(
            "Falta TEST_MIGRATION_DATABASE_URL. Los tests de migraciones "
            "se corren en el servicio migrate."
        )
    monkeypatch.setenv("MIGRATION_DATABASE_URL", url)


@pytest.fixture()
def test_engine(
    configurar_base_de_test: None,
) -> Generator[Engine, None, None]:
    url = os.environ["TEST_MIGRATION_DATABASE_URL"]
    engine = create_engine(_normalizar_url(url))
    yield engine
    engine.dispose()


def test_la_tabla_de_alertas_tiene_geografia_y_rls(test_engine: Engine) -> None:
    command.upgrade(_config(), "head")

    inspector = inspect(test_engine)
    assert inspector.has_table("alerts")
    columnas = {columna["name"] for columna in inspector.get_columns("alerts")}
    assert columnas == {
        "id",
        "user_id",
        "kind",
        "description",
        "location",
        "radius_m",
        "created_at",
        "expires_at",
        "is_active",
    }
    indices = {indice["name"] for indice in inspector.get_indexes("alerts")}
    assert {
        "ix_alerts_user_id",
        "ix_alerts_activa_expira",
        "ix_alerts_location",
    } <= indices

    with test_engine.connect() as connection:
        tipo = connection.execute(
            text(
                "SELECT udt_name FROM information_schema.columns "
                "WHERE table_name = 'alerts' AND column_name = 'location'"
            )
        ).scalar_one()
        rls, forzada = connection.execute(
            text(
                "SELECT relrowsecurity, relforcerowsecurity FROM pg_class "
                "WHERE relname = 'alerts'"
            )
        ).one()
        politicas = connection.execute(
            text("SELECT count(*) FROM pg_policies WHERE tablename = 'alerts'")
        ).scalar_one()
        politica_select = connection.execute(
            text(
                "SELECT pg_get_expr(polqual, polrelid) FROM pg_policy "
                "WHERE polrelid = 'alerts'::regclass "
                "AND polname = 'alerts_select'"
            )
        ).scalar_one()

    assert tipo == "geography"
    assert rls is True
    assert forzada is True
    assert politicas == 4
    # El estado se filtra en la consulta: si vuelve a la política, un UPDATE
    # que vence o desactiva la alerta falla con violación de RLS.
    assert "expires_at" not in politica_select
    assert "is_active" not in politica_select


def test_la_tabla_de_confirmaciones_tiene_rls(test_engine: Engine) -> None:
    command.upgrade(_config(), "head")

    inspector = inspect(test_engine)
    assert inspector.has_table("alert_confirmations")
    columnas = {
        columna["name"]
        for columna in inspector.get_columns("alert_confirmations")
    }
    assert columnas == {"alert_id", "user_id", "created_at"}
    clave = inspector.get_pk_constraint("alert_confirmations")
    assert set(clave["constrained_columns"]) == {"alert_id", "user_id"}
    indices = {
        indice["name"]
        for indice in inspector.get_indexes("alert_confirmations")
    }
    assert "ix_alert_confirmations_user_id" in indices

    with test_engine.connect() as connection:
        rls, forzada = connection.execute(
            text(
                "SELECT relrowsecurity, relforcerowsecurity FROM pg_class "
                "WHERE relname = 'alert_confirmations'"
            )
        ).one()
        politicas = connection.execute(
            text(
                "SELECT count(*) FROM pg_policies "
                "WHERE tablename = 'alert_confirmations'"
            )
        ).scalar_one()
        politica_select = connection.execute(
            text(
                "SELECT qual FROM pg_policies "
                "WHERE tablename = 'alert_confirmations' AND cmd = 'SELECT'"
            )
        ).scalar_one()

    assert rls is True
    assert forzada is True
    assert politicas == 3
    # La rama propia es la que permite ver y retirar la confirmación cuando
    # la alerta ya está cerrada.
    assert politica_select.lstrip("(").startswith("user_id =")


def test_la_tabla_de_reportes_tiene_rls(test_engine: Engine) -> None:
    command.upgrade(_config(), "head")

    inspector = inspect(test_engine)
    assert inspector.has_table("alert_reports")
    columnas = {
        columna["name"] for columna in inspector.get_columns("alert_reports")
    }
    assert columnas == {
        "alert_id",
        "user_id",
        "reason",
        "comment",
        "created_at",
    }
    clave = inspector.get_pk_constraint("alert_reports")
    assert set(clave["constrained_columns"]) == {"alert_id", "user_id"}
    indices = {
        indice["name"] for indice in inspector.get_indexes("alert_reports")
    }
    assert "ix_alert_reports_user_id" in indices
    checks = {
        check["name"]
        for check in inspector.get_check_constraints("alert_reports")
    }
    assert "ck_alert_reports_reason" in checks

    with test_engine.connect() as connection:
        rls, forzada = connection.execute(
            text(
                "SELECT relrowsecurity, relforcerowsecurity FROM pg_class "
                "WHERE relname = 'alert_reports'"
            )
        ).one()
        politicas = connection.execute(
            text(
                "SELECT count(*) FROM pg_policies "
                "WHERE tablename = 'alert_reports'"
            )
        ).scalar_one()
        politica_select = connection.execute(
            text(
                "SELECT qual FROM pg_policies "
                "WHERE tablename = 'alert_reports' AND cmd = 'SELECT'"
            )
        ).scalar_one()
        politica_delete = connection.execute(
            text(
                "SELECT qual FROM pg_policies "
                "WHERE tablename = 'alert_reports' AND cmd = 'DELETE'"
            )
        ).scalar_one()

    assert rls is True
    assert forzada is True
    assert politicas == 3
    # El reportero siempre ve los suyos; el dueño ve los de sus alertas.
    assert politica_select.lstrip("(").startswith("user_id =")
    # Solo el reportero puede retirar su propio reporte.
    assert politica_delete.lstrip("(").startswith("user_id =")


def test_la_tabla_de_push_tiene_rls(test_engine: Engine) -> None:
    command.upgrade(_config(), "head")

    inspector = inspect(test_engine)
    assert inspector.has_table("push_subscriptions")
    columnas = {
        columna["name"]
        for columna in inspector.get_columns("push_subscriptions")
    }
    assert columnas == {
        "id",
        "user_id",
        "endpoint",
        "p256dh",
        "auth",
        "latitude",
        "longitude",
        "created_at",
        "last_seen_at",
    }
    unicas = inspector.get_unique_constraints("push_subscriptions")
    assert any(
        item["column_names"] == ["user_id", "endpoint"] for item in unicas
    )

    with test_engine.connect() as connection:
        rls, forzada = connection.execute(
            text(
                "SELECT relrowsecurity, relforcerowsecurity FROM pg_class "
                "WHERE relname = 'push_subscriptions'"
            )
        ).one()
        politicas = connection.execute(
            text(
                "SELECT count(*) FROM pg_policies "
                "WHERE tablename = 'push_subscriptions'"
            )
        ).scalar_one()
        politica_select = connection.execute(
            text(
                "SELECT qual FROM pg_policies "
                "WHERE tablename = 'push_subscriptions' AND cmd = 'SELECT'"
            )
        ).scalar_one()

    assert rls is True
    assert forzada is True
    assert politicas == 4
    assert politica_select.lstrip("(").startswith("user_id =")


def test_la_tabla_de_eventos_del_piloto_es_append_only(
    test_engine: Engine,
) -> None:
    command.upgrade(_config(), "head")

    inspector = inspect(test_engine)
    assert inspector.has_table("pilot_events")
    columnas = {
        columna["name"] for columna in inspector.get_columns("pilot_events")
    }
    assert columnas == {"id", "user_id", "event_type", "alert_id", "created_at"}
    indices = {
        indice["name"] for indice in inspector.get_indexes("pilot_events")
    }
    assert {
        "ix_pilot_events_user_created",
        "ix_pilot_events_type_created",
        "ix_pilot_events_created_at",
        "ix_pilot_events_alert_id",
    } <= indices
    checks = {
        check["name"]
        for check in inspector.get_check_constraints("pilot_events")
    }
    assert "ck_pilot_events_type" in checks

    with test_engine.connect() as connection:
        rls, forzada = connection.execute(
            text(
                "SELECT relrowsecurity, relforcerowsecurity FROM pg_class "
                "WHERE relname = 'pilot_events'"
            )
        ).one()
        politicas = connection.execute(
            text(
                "SELECT count(*) FROM pg_policies "
                "WHERE tablename = 'pilot_events'"
            )
        ).scalar_one()
        privilegios = {
            fila[0]
            for fila in connection.execute(
                text(
                    "SELECT privilege_type FROM "
                    "information_schema.role_table_grants "
                    "WHERE grantee = 'sentinel_app' "
                    "AND table_name = 'pilot_events'"
                )
            )
        }

    assert rls is True
    assert forzada is True
    assert politicas == 2
    # Append-only: la API solo lee e inserta; nunca actualiza ni borra.
    assert privilegios == {"SELECT", "INSERT"}


def test_la_migracion_marca_cuentas_de_prueba_como_internas(
    test_engine: Engine,
) -> None:
    config = _config()
    command.upgrade(config, "head")
    command.downgrade(config, "0008_push_suscripciones")

    with test_engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO users (email, password_hash) VALUES "
                "('demo-migracion@example.com', 'h'), "
                "('persona-migracion@ejemplo.com', 'h'), "
                "('real-migracion@gmail.com', 'h')"
            )
        )

    command.upgrade(config, "head")

    with test_engine.connect() as connection:
        marcas = dict(
            connection.execute(
                text(
                    "SELECT email, is_internal FROM users "
                    "WHERE email LIKE '%-migracion@%'"
                )
            ).all()
        )
        ultima = connection.execute(
            text(
                "SELECT last_seen_at FROM users "
                "WHERE email = 'real-migracion@gmail.com'"
            )
        ).scalar_one()

    assert marcas == {
        "demo-migracion@example.com": True,
        "persona-migracion@ejemplo.com": True,
        "real-migracion@gmail.com": False,
    }
    assert ultima is None

    with test_engine.begin() as connection:
        connection.execute(
            text("DELETE FROM users WHERE email LIKE '%-migracion@%'")
        )


def test_las_migraciones_suben_y_bajan(test_engine: Engine) -> None:
    config = _config()

    if inspect(test_engine).has_table("alembic_version"):
        command.downgrade(config, "base")

    command.upgrade(config, "head")

    inspector = inspect(test_engine)
    assert inspector.has_table("users")
    columnas = {
        columna["name"] for columna in inspector.get_columns("users")
    }
    assert columnas == {
        "id",
        "email",
        "password_hash",
        "created_at",
        "is_active",
        "is_internal",
        "last_seen_at",
    }
    unicas = inspector.get_unique_constraints("users")
    assert any(item["column_names"] == ["email"] for item in unicas)
    checks = inspector.get_check_constraints("users")
    assert any("lower" in item["sqltext"] for item in checks)

    with test_engine.connect() as connection:
        propietario = connection.execute(
            text(
                "SELECT tableowner FROM pg_tables "
                "WHERE schemaname = 'public' AND tablename = 'users'"
            )
        ).scalar_one()
    assert propietario == "sentinel_migrator"

    with test_engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO users (email, password_hash) "
                "VALUES (:email, :password_hash)"
            ),
            {"email": "persona@ejemplo.com", "password_hash": "hash-de-prueba"},
        )

    with pytest.raises(IntegrityError), test_engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO users (email, password_hash) "
                "VALUES (:email, :password_hash)"
            ),
            {"email": "persona@ejemplo.com", "password_hash": "otro-hash"},
        )

    with pytest.raises(IntegrityError), test_engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO users (email, password_hash) "
                "VALUES ('MAYUSCULAS@EJEMPLO.COM', 'hash-de-prueba')"
            )
        )

    command.downgrade(config, "base")
    assert not inspect(test_engine).has_table("users")

    command.upgrade(config, "head")
