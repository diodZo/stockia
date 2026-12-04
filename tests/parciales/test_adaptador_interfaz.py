"""Componente ADAPTADOR DE LA INTERFAZ: lógica pura de interfaz/interfaz_web/main.py.

Funciones: motivo_rechazo(pregunta) -> str | None; api_url() -> str; reenviar_consulta(pregunta) ->
(estado_http, cuerpo_json) o ConnectionError; error(...) -> JSONResponse {origen, codigo, mensaje}.
Doble de prueba: urllib.request.urlopen sustituido con monkeypatch por una API simulada (sin red).
Lo consume: la ruta POST /api/consulta de la interfaz y, a través de ella, el navegador.
"""

import io
import json
import urllib.error

import pytest

from interfaz_web import main as interfaz

DEMO = "¿Cuántas unidades tenemos de DEMO-001?"
RESPONDIDA = {"estado": "respondida", "trace_id": "a" * 32, "respuesta": "12 unidades disponibles",
              "producto": {"sku": "DEMO-001", "nombre": "Filtro de aceite FA-150"}, "cantidad": 12,
              "fuente": "inventario_simulado"}
ABSTENCION = {**RESPONDIDA, "estado": "abstencion", "respuesta": "No hay información suficiente",
              "producto": None, "cantidad": None, "fuente": None}
ERROR_422 = {**ABSTENCION, "estado": "error_validacion", "codigo": "entrada_invalida",
             "mensaje": "La petición no cumple el formato esperado."}


class Respuesta(io.BytesIO):
    def __init__(self, datos, status=200):
        super().__init__(datos if isinstance(datos, bytes) else json.dumps(datos).encode())
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


@pytest.fixture
def api(monkeypatch):
    """API simulada: registra las peticiones y responde lo que se le indique."""
    estado = {"cuerpo": RESPONDIDA, "http": 200, "error": None, "peticiones": []}

    def urlopen(peticion, timeout=None):
        estado["peticiones"].append(peticion)
        if estado["error"]:
            raise estado["error"]
        if estado["http"] >= 400:
            raise urllib.error.HTTPError(peticion.full_url, estado["http"], "x", {},
                                         io.BytesIO(json.dumps(estado["cuerpo"]).encode()))
        return Respuesta(estado["cuerpo"], estado["http"])

    monkeypatch.setattr(interfaz.urllib.request, "urlopen", urlopen)
    return estado


@pytest.mark.parametrize("pregunta", [DEMO, "¿Cuántos filtros hay?", "¿Hay stock del SKU DEMO-002?",
                                      "¿Tienen una cadena reforzada de 120 eslabones?", "x" * 500])
def test_preguntas_naturales_admitidas(pregunta):
    assert interfaz.motivo_rechazo(pregunta) is None


@pytest.mark.parametrize("pregunta", ["import os", "eval(1)", "DROP TABLE productos", "SELECT * FROM x",
                                      "rm -rf /", "$(whoami)", "a; b", "a | b", "<script>", "DEMO-001 -- x"])
def test_codigo_rechazado(pregunta):
    assert interfaz.motivo_rechazo(pregunta)


def test_api_url_por_defecto_y_configurada(monkeypatch):
    assert interfaz.api_url() == "http://api:8000"
    monkeypatch.setenv("API_URL", "http://otra:9000/")
    assert interfaz.api_url() == "http://otra:9000"
    monkeypatch.setenv("API_URL", "   ")
    assert interfaz.api_url() == "http://api:8000"


def test_reenvio_exitoso(api):
    assert interfaz.reenviar_consulta(DEMO) == (200, RESPONDIDA)
    peticion = api["peticiones"][0]
    assert (peticion.full_url, peticion.get_method()) == ("http://api:8000/consulta", "POST")
    assert json.loads(peticion.data) == {"pregunta": DEMO}
    assert peticion.get_header("Content-type").startswith("application/json")


@pytest.mark.parametrize("error", [urllib.error.URLError("refused"), TimeoutError(), OSError("red")])
def test_api_no_disponible(api, error):
    api["error"] = error
    with pytest.raises(ConnectionError):
        interfaz.reenviar_consulta(DEMO)


def test_api_responde_algo_que_no_es_json(api):
    api["cuerpo"] = b"<html>proxy</html>"
    with pytest.raises(ConnectionError):
        interfaz.reenviar_consulta(DEMO)


@pytest.mark.parametrize("cuerpo, http", [(RESPONDIDA, 200), (ABSTENCION, 200), (ERROR_422, 422)])
def test_contrato_adaptador_interfaz(api, cuerpo, http):
    """El reenvío devuelve (int, dict) con el cuerpo de la API intacto y envía solo la pregunta."""
    api["cuerpo"], api["http"] = cuerpo, http
    estado, datos = interfaz.reenviar_consulta(DEMO)
    assert type(estado) is int and estado == http
    assert datos == cuerpo  # sin campos añadidos, quitados ni convertidos
    assert set(json.loads(api["peticiones"][-1].data)) == {"pregunta"}
    propio = interfaz.error(400, "entrada_rechazada", "Mensaje fijo.")
    assert propio.status_code == 400
    assert json.loads(propio.body) == {"origen": "interfaz", "codigo": "entrada_rechazada", "mensaje": "Mensaje fijo."}
