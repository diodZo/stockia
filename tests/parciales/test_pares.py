"""Pruebas de PARES: contrato entre dos componentes reales consecutivos (Bloque 39).

Cada prueba usa las funciones reales de ambos lados; solo se sustituye lo externo (red) por dobles.

    inventario      -> búsqueda          la búsqueda acepta lo que entrega el repositorio (real o doble)
    búsqueda        -> respuestas        la Identificacion produce el resultado que corresponde a su tipo
    respuestas      -> esquemas          ResultadoConsulta -> RespuestaConsulta / ContratoResultadoConsulta
    respuestas      -> adaptador HTTP    estados de la lógica que el adaptador entrega sin cambiar
    configuración   -> esquemas (salud)  información no sensible aceptada por RespuestaSalud
    errores         -> esquemas          cuerpos de error aceptados por ErrorConsulta / RespuestaError
    adaptador HTTP  -> adaptador interfaz  lo que serializa la API llega intacto a través del proxy
"""

import dataclasses
import io
import json

import pytest

from interfaz_web import main as interfaz
from servicio import config, errores, main, respaldo
from servicio.contratos import ContratoIdentificacion, ContratoProducto, ContratoResultadoConsulta
from servicio.esquemas import ErrorConsulta, PeticionConsulta, RespuestaConsulta, RespuestaError, RespuestaSalud
from servicio.logica import (
    PRODUCTOS_DEMO,
    Producto,
    RepositorioMemoria,
    ServicioConsulta,
    _texto_unidades,
    crear_servicio_demo,
    identificar,
)

PREGUNTAS = ["DEMO-001", "¿Hay stock del SKU DEMO-002?", "DEMO-999", "¿Cuántos filtros hay?", "¿Tienen repuestos?",
             "¿Tienen una cadena reforzada de 120 eslabones?", "Filtro de aceite FA-150", "DEMO-001 DEMO-003"]


@pytest.mark.parametrize("repo", [RepositorioMemoria(), RepositorioMemoria(
    (Producto("DEMO-901", "Pieza sintética", "Pieza de prueba para dobles", 0),), fuente="doble")])
def test_par_inventario_busqueda(repo):
    for p in repo.listar():
        ContratoProducto.model_validate(p, from_attributes=True)  # salida del inventario
        ident = identificar(f"¿Cuántas unidades hay de {p.sku}?", repo)  # entrada de la búsqueda
        assert ident.tipo == "producto" and ident.producto is repo.obtener(p.sku)


@pytest.mark.parametrize("pregunta", PREGUNTAS)
def test_par_busqueda_respuestas(pregunta):
    servicio = crear_servicio_demo()
    ident = identificar(pregunta, servicio.repositorio)
    ContratoIdentificacion.model_validate(ident, from_attributes=True)
    r = servicio.consultar(pregunta)
    if ident.tipo == "producto":
        assert r.estado == "respondida"
        assert (r.producto.sku, r.cantidad) == (ident.producto.sku, ident.producto.existencias)
        assert _texto_unidades(ident.producto.existencias) in r.respuesta
    else:
        assert r.estado == "abstencion" and r.cantidad is None
        if ident.sku_buscado:
            assert ident.sku_buscado in r.respuesta


@pytest.mark.parametrize("pregunta", PREGUNTAS)
def test_par_respuestas_esquemas(pregunta):
    r = crear_servicio_demo().consultar(pregunta)
    ContratoResultadoConsulta.model_validate(r, from_attributes=True)
    publico = RespuestaConsulta.model_validate(dataclasses.asdict(r))  # la conversión que usa el adaptador
    assert publico.model_dump() == dataclasses.asdict(r)  # sin pérdida ni conversión de valores


@pytest.mark.parametrize("pregunta", PREGUNTAS)
def test_par_respuestas_adaptador_http(pregunta):
    servicio = crear_servicio_demo()
    esperado = servicio.consultar(pregunta)
    entregado = main.consultar(PeticionConsulta(pregunta=pregunta), servicio)
    assert type(entregado) is RespuestaConsulta
    sin_traza = lambda d: {k: v for k, v in d.items() if k != "trace_id"}  # noqa: E731
    assert sin_traza(entregado.model_dump()) == sin_traza(dataclasses.asdict(esperado))


@pytest.mark.parametrize("entorno, clave", [(None, None), ("pruebas", "sintetica-b39"), ("otro", " ")])
def test_par_configuracion_salud(monkeypatch, entorno, clave):
    if entorno:
        monkeypatch.setenv("ENTORNO", entorno)
    if clave:
        monkeypatch.setenv("GEMINI_API_KEY", clave)
    salud = RespuestaSalud(estado="ok", servicio="StockIA", version="0.2.0", modo="DEMO",
                           entorno=config.entorno(), modelo=config.estado_modelo(),
                           motor=main.estado_motor_publico(respaldo.estado_motor()))
    assert salud == main.salud()
    assert salud.motor.activo == "simulado" and not salud.motor.respaldo_en_uso  # Bloque 41
    if clave:
        assert clave.strip() == "" or clave not in salud.model_dump_json()


def test_par_errores_esquemas():
    campos = errores.campos_invalidos([{"type": "string_too_short", "loc": ("body", "pregunta"), "input": ""}])
    cuerpo = json.loads(errores.respuesta_error_consulta("entrada_invalida", "a" * 32, "x", campos).body)
    assert ErrorConsulta.model_validate(cuerpo).campos[0].campo == "pregunta"
    for codigo in errores.ESTADO_HTTP:
        RespuestaError.model_validate(json.loads(errores.respuesta_error(codigo, "m").body))


class _Respuesta(io.BytesIO):
    status = 200

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


@pytest.mark.parametrize("pregunta", PREGUNTAS[:5])
def test_par_adaptador_http_interfaz(monkeypatch, pregunta):
    """La interfaz recibe exactamente el JSON que serializa el adaptador HTTP (API en proceso, sin red)."""
    servicio = crear_servicio_demo()
    serializado = {}

    def urlopen(peticion, timeout=None):
        enviado = json.loads(peticion.data)
        modelo = main.consultar(PeticionConsulta(**enviado), servicio)
        serializado["cuerpo"] = json.loads(modelo.model_dump_json())
        return _Respuesta(json.dumps(serializado["cuerpo"]).encode())

    monkeypatch.setattr(interfaz.urllib.request, "urlopen", urlopen)
    estado, datos = interfaz.reenviar_consulta(pregunta)
    assert (estado, datos) == (200, serializado["cuerpo"])
    ContratoResultadoConsulta.model_validate(datos)
    assert [p.existencias for p in PRODUCTOS_DEMO][:2] == [12, 0]  # el inventario no cambió
