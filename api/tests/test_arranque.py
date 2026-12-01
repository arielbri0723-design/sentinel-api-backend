"""Arranque real de uvicorn: TestClient no levanta el servidor."""

import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx2
import pytest

pytestmark = pytest.mark.integration

RAIZ_API = Path(__file__).resolve().parents[1]
ESPERA_ARRANQUE_S = 15
INTERVALO_S = 0.1


def _puerto_libre() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _esperar_ok(url: str, proceso: subprocess.Popen) -> httpx2.Response:
    limite = time.monotonic() + ESPERA_ARRANQUE_S
    while time.monotonic() < limite:
        if proceso.poll() is not None:
            pytest.fail(f"uvicorn terminó con código {proceso.returncode}")
        try:
            respuesta = httpx2.get(url, timeout=2)
        except httpx2.TransportError:
            time.sleep(INTERVALO_S)
            continue
        if respuesta.status_code == 200:
            return respuesta
        time.sleep(INTERVALO_S)
    pytest.fail(f"uvicorn no respondió 200 en {url} tras {ESPERA_ARRANQUE_S}s")


def test_uvicorn_arranca_y_responde():
    puerto = _puerto_libre()
    proceso = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "app.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(puerto),
            "--log-level",
            "warning",
        ],
        cwd=RAIZ_API,
    )
    try:
        salud = _esperar_ok(f"http://127.0.0.1:{puerto}/health", proceso)
        assert salud.json() == {"status": "ok"}

        listo = _esperar_ok(f"http://127.0.0.1:{puerto}/ready", proceso)
        assert listo.json()["checks"] == {
            "database": True,
            "postgis": True,
            "redis": True,
        }
    finally:
        proceso.terminate()
        try:
            proceso.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proceso.kill()
            proceso.wait(timeout=5)
