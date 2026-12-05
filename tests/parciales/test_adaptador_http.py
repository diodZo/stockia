"""Componente ADAPTADOR HTTP: funciones de ruta de servicio.main, llamadas como funciones Python.

No se usa TestClient ni se arranca ningún servidor: se llama directamente a salud(), consultar(),
obtener_producto() y obtener_servicio(). Lo que hace este componente por sí mismo:
- salud: compone RespuestaSalud con la información no sensible de la configuración;
- consultar: convierte ResultadoConsulta en RespuestaConsulta y traduce una excepción a 500 controlado;
- obtener_producto: traduce "no existe" (None) a ErrorAPI("no_encontrado").
Dobles de prueba: un ServicioConsulta que lanza excepciones; un repositorio sintético.
Lo consume: FastAPI (serialización) y, fuera del proceso, la interfaz.
"""

import json

import pytest
from fastapi.responses import JSONResponse

from servicio import main
from servicio.errores import ErrorAPI
from servicio.esquemas import PeticionConsulta, ProductoDetalle, RespuestaConsulta, RespuestaSalud
from servicio.logica import Producto, RepositorioMemoria, ServicioConsulta, crear_servicio_demo

CAMPOS = {"estado", "trace_id", "respuesta", "producto", "cantidad", "fuente"}
SENSIBLE = "detalle-interno-b39"


class ServicioRoto(ServicioConsulta):
    def __init__(self):
        super().__init__(RepositorioMemoria())

    def consultar(self, pregunta, trace_id=None):
        raise RuntimeError(SENSIBLE)


def consultar(pregunta, servicio=None):
    return main.consultar(PeticionConsulta(pregunta=pregunta), servicio or crear_servicio_demo())


def test_salud_compone_configuracion(monkeypatch, clave_sintetica):
    assert main.salud().model_dump() == {"estado": "ok", "servicio": "StockIA", "version": "0.2.0", "modo": "DEMO",
                                         "entorno": "desarrollo", "modelo": "sin clave",
                                         "motor": {"solicitado": "simulado", "activo": "simulado", "respaldo_permitido": False, "respaldo_en_uso": False, "integracion_disponible": True}}  # Bloque 41
    monkeypatch.setenv("GEMINI_API_KEY", clave_sintetica)
    monkeypatch.setenv("ENTORNO", "pruebas")
    s = main.salud()
    assert (s.entorno, s.modelo) == ("pruebas", "configurado")
    assert clave_sintetica not in s.model_dump_json()


def test_consultar_convierte_resultado():
    r = consultar("¿Cuántas unidades tenemos de DEMO-001?")
    assert isinstance(r, RespuestaConsulta)
    assert (r.estado, r.cantidad, r.producto.sku) == ("respondida", 12, "DEMO-001")


def test_excepcion_de_la_logica_se_traduce_a_500_controlado(caplog):
    r = consultar("DEMO-001", ServicioRoto())
    assert isinstance(r, JSONResponse) and r.status_code == 500
    datos = json.loads(r.body)
    assert (datos["estado"], datos["codigo"], datos["cantidad"]) == ("error_interno", "error_interno", None)
    assert SENSIBLE not in r.body.decode() and SENSIBLE not in caplog.text


def test_obtener_producto_cero_e_inexistente():
    servicio = crear_servicio_demo()
    p = main.obtener_producto("DEMO-002", servicio)
    assert isinstance(p, ProductoDetalle) and p.cantidad == 0
    with pytest.raises(ErrorAPI) as exc:
        main.obtener_producto("DEMO-999", servicio)
    assert exc.value.codigo == "no_encontrado"


def test_dependencia_sustituible():
    assert isinstance(main.obtener_servicio(), ServicioConsulta)
    doble = ServicioConsulta(RepositorioMemoria((Producto("DEMO-901", "Pieza", "Pieza sintética", 4),), fuente="doble"))
    assert consultar("DEMO-901", doble).fuente == "doble"


@pytest.mark.parametrize("pregunta, estado", [("DEMO-001", "respondida"), ("DEMO-002", "respondida"),
                                              ("DEMO-999", "abstencion"), ("¿Tienen repuestos?", "abstencion")])
def test_contrato_adaptador_http(pregunta, estado):
    """El adaptador entrega un RespuestaConsulta (no un dict) con los 6 campos y el estado de la lógica."""
    r = consultar(pregunta)
    assert type(r) is RespuestaConsulta
    assert r.estado == estado
    assert set(r.model_dump()) == CAMPOS
    assert isinstance(main.salud(), RespuestaSalud)
    error = consultar(pregunta, ServicioRoto())
    assert set(json.loads(error.body)) == CAMPOS | {"codigo", "mensaje"}
