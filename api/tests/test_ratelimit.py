"""El límite de peticiones se aplica sin depender de infraestructura."""

from fastapi.testclient import TestClient

from app import main
from app.ratelimit import RedisStore
from app.routers import health

client = TestClient(main.app)


def test_ready_se_limita_despues_de_30_peticiones(monkeypatch):
    monkeypatch.setattr(health, "check_database", lambda: True)
    monkeypatch.setattr(health, "check_postgis", lambda: True)
    monkeypatch.setattr(health, "check_redis", lambda: True)

    for _ in range(30):
        assert client.get("/ready").status_code == 200

    respuesta = client.get("/ready")
    assert respuesta.status_code == 429
    assert respuesta.json() == {"detail": "Demasiadas peticiones"}
    assert int(respuesta.headers["Retry-After"]) > 0


def test_un_host_manipulado_no_esquiva_el_limite(monkeypatch):
    monkeypatch.setattr(health, "check_database", lambda: True)
    monkeypatch.setattr(health, "check_postgis", lambda: True)
    monkeypatch.setattr(health, "check_redis", lambda: True)

    # Un Host con barra alteraba request.url.path en las versiones afectadas
    # (CVE-2026-48710). El límite debe seguir usando la ruta real del scope.
    for _ in range(30):
        respuesta = client.get("/ready", headers={"Host": "evil.com/x"})
        assert respuesta.status_code == 200

    respuesta = client.get("/ready", headers={"Host": "evil.com/x"})
    assert respuesta.status_code == 429


def test_health_no_cuenta_para_el_mismo_limite(monkeypatch):
    monkeypatch.setattr(health, "check_database", lambda: True)
    monkeypatch.setattr(health, "check_postgis", lambda: True)
    monkeypatch.setattr(health, "check_redis", lambda: True)

    for _ in range(30):
        assert client.get("/health").status_code == 200
    assert client.get("/ready").status_code == 200


def test_sin_redis_permite_la_peticion_y_no_reintenta(monkeypatch):
    class ClienteCaido:
        def register_script(self, _script):
            def _falla(**_kwargs):
                raise ConnectionError("Redis caído")

            return _falla

    monkeypatch.setattr("app.ratelimit.get_redis", lambda: ClienteCaido())
    store = RedisStore()

    assert store.hit("prueba", 5, 60) == (True, 0)
    # El cortacircuito evita un segundo viaje fallido.
    assert store.hit("prueba", 5, 60) == (True, 0)
