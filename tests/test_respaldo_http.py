"""Bloque 41 — modos del motor por HTTP (TestClient sobre la app real, sin Docker ni red externa).

Comprueba, ruta por ruta, que:
- simulado (por defecto): 200 y cabecera X-StockIA-Motor: simulado;
- real sin respaldo: 503 en /salud, /consulta y /productos, con el contrato común (Bloque 36); nunca 200;
- real con PERMITIR_RESPALDO=1: 200, /salud declara "respaldo" y cada respuesta lleva X-StockIA-Motor: respaldo;
- el cambio de modo se aplica sin reiniciar (lectura diferida) y nada se sustituye en silencio.
Ninguna prueba verifica un modelo real: no existe cliente de Gemini.
"""

import pytest
from fastapi.testclient import TestClient

from servicio.esquemas import ErrorConsulta, ErrorSalud, RespuestaError, RespuestaSalud
from servicio.main import app

CAMPOS = {"estado", "trace_id", "respuesta", "producto", "cantidad", "fuente"}
SINTETICA = "sintetica-b41-" + "e" * 24  # no es una clave real


@pytest.fixture
def cliente(monkeypatch):
    for variable in ("MODELO", "PERMITIR_RESPALDO", "GEMINI_API_KEY", "GOOGLE_API_KEY", "ENTORNO"):
        monkeypatch.delenv(variable, raising=False)
    return TestClient(app, raise_server_exceptions=False)


def fijar(monkeypatch, **valores):
    for variable, valor in valores.items():
        monkeypatch.setenv(variable, valor)


def test_simulado_por_defecto(cliente):
    r = cliente.get("/salud")
    assert r.status_code == 200 and r.headers["X-StockIA-Motor"] == "simulado"
    assert RespuestaSalud.model_validate(r.json()).motor.activo == "simulado"
    c = cliente.post("/consulta", json={"pregunta": "¿Hay stock del SKU DEMO-002?"})
    assert c.status_code == 200 and set(c.json()) == CAMPOS and c.json()["cantidad"] == 0
    assert c.headers["X-StockIA-Motor"] == "simulado"


def test_real_sin_respaldo_503_en_todas_las_rutas(cliente, monkeypatch):
    fijar(monkeypatch, MODELO="real", GEMINI_API_KEY=SINTETICA)
    salud = cliente.get("/salud")
    assert salud.status_code == 503 and salud.headers["X-StockIA-Motor"] == "ninguno"
    ErrorSalud.model_validate(salud.json())
    assert salud.json()["motor"]["activo"] == "ninguno"
    consulta = cliente.post("/consulta", json={"pregunta": "¿Cuántas unidades hay del SKU DEMO-001?"})
    assert consulta.status_code == 503
    ErrorConsulta.model_validate(consulta.json())
    assert set(consulta.json()) == CAMPOS | {"codigo", "mensaje"}
    assert (consulta.json()["estado"], consulta.json()["cantidad"]) == ("no_disponible", None)
    producto = cliente.get("/productos/DEMO-001")
    assert producto.status_code == 503 and set(producto.json()) == {"codigo", "mensaje"}
    RespuestaError.model_validate(producto.json())
    for r in (salud, consulta, producto):
        assert SINTETICA not in r.text and "Traceback" not in r.text
        assert "12 unidades" not in r.text  # no se sustituyó en silencio por el inventario DEMO


def test_real_con_respaldo_declarado(cliente, monkeypatch):
    fijar(monkeypatch, MODELO="real", PERMITIR_RESPALDO="1")
    salud = cliente.get("/salud").json()
    assert salud["motor"] == {"solicitado": "real", "activo": "respaldo", "respaldo_permitido": True,
                              "respaldo_en_uso": True, "integracion_disponible": False}
    c = cliente.post("/consulta", json={"pregunta": "¿Cuántas unidades hay del SKU DEMO-001?"})
    assert c.status_code == 200 and set(c.json()) == CAMPOS and c.json()["cantidad"] == 12
    assert c.headers["X-StockIA-Motor"] == "respaldo"
    assert cliente.get("/productos/DEMO-999").status_code == 404


def test_cambio_de_modo_sin_reiniciar_y_regreso_a_simulado(cliente, monkeypatch):
    fijar(monkeypatch, MODELO="real")
    assert cliente.get("/salud").status_code == 503
    fijar(monkeypatch, PERMITIR_RESPALDO="1")
    assert cliente.get("/salud").json()["motor"]["activo"] == "respaldo"
    monkeypatch.delenv("MODELO")
    monkeypatch.delenv("PERMITIR_RESPALDO")
    r = cliente.get("/salud")
    assert r.status_code == 200 and r.json()["motor"]["activo"] == "simulado" and not r.json()["motor"]["respaldo_permitido"]


def test_validacion_sigue_siendo_422_en_modo_operativo(cliente, monkeypatch):
    fijar(monkeypatch, MODELO="real", PERMITIR_RESPALDO="1")
    r = cliente.post("/consulta", json={"pregunta": ""})
    assert r.status_code == 422 and r.json()["estado"] == "error_validacion"
