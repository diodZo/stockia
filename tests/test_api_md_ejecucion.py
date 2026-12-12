"""Ejecución REAL del generador de docs/api.md (Bloque 45): TestClient en proceso, sin red.

Complementa tests/parciales/test_api_md.py, que no puede usar TestClient. Si alguien cambia el servicio sin
regenerar docs/api.md, test_documento_del_repositorio_vigente falla.
"""

from __future__ import annotations

import os
import socket
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

import ejemplos_api as ea  # noqa: E402
import generar_api_md as g  # noqa: E402


def _sin_red(*args, **kwargs):
    raise AssertionError("el generador intentó resolver o abrir una conexión de red")


@pytest.fixture
def sin_red(monkeypatch):
    # Se bloquean la resolución de nombres y las conexiones salientes. socketpair (local, lo usa el bucle de eventos
    # de Windows) no se bloquea: no sale del proceso.
    monkeypatch.setattr(socket, "getaddrinfo", _sin_red)
    monkeypatch.setattr(socket, "create_connection", _sin_red)


def test_contrato_generacion_real_sin_problemas(sin_red):
    r = g.construir()
    assert r.problemas == []
    assert len([e for e in ea.EJEMPLOS]) == r.texto.count("Respuesta obtenida: **HTTP ")


def test_documento_del_repositorio_vigente(sin_red):
    assert g.comprobar_documento(RAIZ / g.DOCUMENTO, g.construir().texto) is None, \
        "docs/api.md no coincide: ejecutar generar_api_md.py y revisar el cambio"


def test_dos_ejecuciones_reales_identicas(sin_red):
    primera, segunda = g.ejecutar_real(ea.EJEMPLOS), g.ejecutar_real(ea.EJEMPLOS)
    assert primera["API-02"].texto != segunda["API-02"].texto  # el trace_id real cambia...
    assert g.construir(lambda _: primera).texto == g.construir(lambda _: segunda).texto  # ...el documento no


def test_entorno_restaurado_tras_ejecutar(monkeypatch, sin_red):
    monkeypatch.setenv("MODELO", "valor-previo")
    monkeypatch.delenv("PERMITIR_RESPALDO", raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", "sintetica-b45-" + "k" * 20)
    obs = g.ejecutar_real(ea.EJEMPLOS)
    assert obs["API-01"].estado == 200 and '"modelo":"sin clave"' in obs["API-01"].texto  # la clave no se usó
    assert obs["API-10"].estado == 503
    assert os.environ["MODELO"] == "valor-previo" and "PERMITIR_RESPALDO" not in os.environ
    assert os.environ["GEMINI_API_KEY"].startswith("sintetica-b45-")


def test_api10_no_contamina_los_demas(sin_red):
    obs = g.ejecutar_real(ea.EJEMPLOS)
    assert obs["API-11"].cabeceras["x-stockia-motor"] == "ninguno"
    assert obs["API-12"].cabeceras["x-stockia-motor"] == "simulado"


def test_comprobar_no_escribe(tmp_path, monkeypatch, sin_red, capsys):
    (tmp_path / "docs").mkdir()
    destino = tmp_path / g.DOCUMENTO
    destino.write_text("editado a mano\n", encoding="utf-8")
    assert g.main(["--comprobar"], raiz=tmp_path) == 1
    assert destino.read_text(encoding="utf-8") == "editado a mano\n"
    assert "desactualizado o editado a mano" in capsys.readouterr().out
    assert g.main([], raiz=tmp_path) == 0 and g.main(["--comprobar"], raiz=tmp_path) == 0
