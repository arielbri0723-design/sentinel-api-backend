"""El límite compartido en Redis se aplica entre procesos."""

import time

import pytest

from app.ratelimit import RedisStore

pytestmark = pytest.mark.integration


def test_dos_stores_comparten_el_limite(entorno_auth):
    primero = RedisStore()
    segundo = RedisStore()

    for _ in range(5):
        assert primero.hit("prueba", 5, 60) == (True, 0)

    permitido, espera = segundo.hit("prueba", 5, 60)
    assert permitido is False
    assert espera > 0


def test_la_ventana_deslizante_libera_al_vencer(entorno_auth):
    store = RedisStore()

    assert store.hit("ventana", 1, 1) == (True, 0)
    assert store.hit("ventana", 1, 1)[0] is False

    time.sleep(1.1)

    assert store.hit("ventana", 1, 1) == (True, 0)
