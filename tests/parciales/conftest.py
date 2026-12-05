"""Aislamiento de las pruebas parciales de StockIA (Bloque 39).

Se aplica automáticamente a cada prueba de tests/parciales/:
- Entorno controlado: se eliminan con monkeypatch las variables que lee StockIA (GEMINI_API_KEY,
  GOOGLE_API_KEY, ENTORNO, API_URL). Cada prueba que necesite un valor lo fija con monkeypatch.setenv,
  y pytest lo restaura al terminar. Ninguna prueba lee el entorno real del equipo.
- Sin red: socket.connect, connect_ex, create_connection y getaddrinfo fallan con AssertionError.
- Sin procesos: subprocess.Popen falla (no Docker, no servidores, no Uvicorn).

Ninguna prueba de esta carpeta usa TestClient, Docker, servidores HTTP ni claves.
"""

import socket
import subprocess
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[2]
for ruta in (RAIZ, RAIZ / "interfaz"):
    if str(ruta) not in sys.path:
        sys.path.insert(0, str(ruta))

VARIABLES_CONTROLADAS = ("GEMINI_API_KEY", "GOOGLE_API_KEY", "ENTORNO", "API_URL",
                         "MODELO", "PERMITIR_RESPALDO")  # Bloque 41: selección del motor


def _bloqueado(*args, **kwargs):
    raise AssertionError("prueba parcial: acceso a red o a procesos externos bloqueado")


@pytest.fixture(autouse=True)
def aislamiento(monkeypatch):
    for variable in VARIABLES_CONTROLADAS:
        monkeypatch.delenv(variable, raising=False)
    monkeypatch.setattr(socket.socket, "connect", _bloqueado)
    monkeypatch.setattr(socket.socket, "connect_ex", _bloqueado)
    monkeypatch.setattr(socket, "create_connection", _bloqueado)
    monkeypatch.setattr(socket, "getaddrinfo", _bloqueado)
    monkeypatch.setattr(subprocess, "Popen", _bloqueado)
    yield


@pytest.fixture
def clave_sintetica():
    """Valor sintético con aspecto de secreto (no es una clave real)."""
    return "sintetica-b39-" + "f" * 24
