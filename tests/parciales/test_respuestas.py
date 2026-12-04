"""Componente RESPUESTAS: servicio.logica.ServicioConsulta (consultar, _respondida, _abstencion).

Contrato: consultar(pregunta, trace_id=None) -> ResultadoConsulta con los 6 campos de la ficha.
"respondida": producto, cantidad (int >= 0, 0 = sin stock) y fuente del repositorio.
"abstencion": producto, cantidad y fuente en None y sin cantidades en el texto.
El trace_id se construye AQUÍ (uuid4 hex) si el llamador no lo da.
Doble de prueba: RepositorioMemoria con fuente y productos sintéticos.
Lo consume: el adaptador HTTP (servicio.main.consultar -> RespuestaConsulta).
"""

import dataclasses
import logging
import re

import pytest

from servicio.contratos import ContratoResultadoConsulta
from servicio.logica import Producto, RepositorioMemoria, ResultadoConsulta, ServicioConsulta, crear_servicio_demo

CAMPOS = ["estado", "trace_id", "respuesta", "producto", "cantidad", "fuente"]
RE_UNIDADES = re.compile(r"\d+\s+unidad")


@pytest.fixture
def servicio():
    return crear_servicio_demo()


def test_producto_existente_con_cantidad(servicio):
    r = servicio.consultar("¿Cuántas unidades tenemos de DEMO-001?", trace_id="a" * 32)
    assert (r.estado, r.cantidad, r.fuente, r.trace_id) == ("respondida", 12, "inventario_simulado", "a" * 32)
    assert (r.producto.sku, r.producto.nombre) == ("DEMO-001", "Filtro de aceite FA-150")
    assert "12 unidades disponibles" in r.respuesta


def test_cantidad_cero_frente_a_cantidad_desconocida(servicio):
    cero = servicio.consultar("¿Hay stock del SKU DEMO-002?")
    assert (cero.estado, cero.cantidad) == ("respondida", 0)
    assert "0 unidades" in cero.respuesta
    desconocida = servicio.consultar("¿Hay stock del SKU DEMO-999?")
    assert (desconocida.estado, desconocida.cantidad) == ("abstencion", None)


def test_singular_una_unidad(servicio):
    assert "1 unidad disponible" in servicio.consultar("DEMO-015").respuesta


@pytest.mark.parametrize("pregunta, fragmento", [
    ("¿Tienen repuestos?", "No hay información suficiente"),
    ("¿Cuántas unidades hay del SKU DEMO-999?", "No encontré el SKU DEMO-999"),
    ("¿Cuántos filtros hay?", "posibles: DEMO-001"),
    ("DEMO-001 y DEMO-004", "varios SKU"),
])
def test_abstencion(servicio, pregunta, fragmento):
    r = servicio.consultar(pregunta)
    assert (r.estado, r.producto, r.cantidad, r.fuente) == ("abstencion", None, None, None)
    assert fragmento in r.respuesta
    assert not RE_UNIDADES.search(r.respuesta)


def test_fuente_declarada_viene_del_repositorio():
    doble = RepositorioMemoria((Producto("DEMO-901", "Pieza sintética", "Pieza de prueba", 7),), fuente="fuente_doble")
    r = ServicioConsulta(doble).consultar("DEMO-901")
    assert (r.cantidad, r.fuente) == (7, "fuente_doble")
    assert "según fuente_doble" in r.respuesta


def test_trace_id_generado_y_unico(servicio):
    ids = {servicio.consultar("DEMO-001").trace_id for _ in range(5)}
    assert len(ids) == 5 and all(re.fullmatch(r"[0-9a-f]{32}", t) for t in ids)


def test_log_sin_pregunta(servicio, caplog):
    with caplog.at_level(logging.INFO, logger="stockia.consulta"):
        r = servicio.consultar("pregunta-privada DEMO-001")
    assert f"trace_id={r.trace_id} estado=respondida" in caplog.text
    assert "pregunta-privada" not in caplog.text


@pytest.mark.parametrize("pregunta", ["DEMO-001", "DEMO-002", "DEMO-015", "DEMO-999", "¿Cuántos filtros hay?",
                                      "¿Tienen repuestos?", "DEMO-001 DEMO-002"])
def test_contrato_resultado(servicio, pregunta):
    """6 campos exactos, tipos estrictos, nulos solo en abstención, estados reconocidos."""
    r = servicio.consultar(pregunta)
    assert isinstance(r, ResultadoConsulta)
    assert [f.name for f in dataclasses.fields(r)] == CAMPOS
    ContratoResultadoConsulta.model_validate(r, from_attributes=True)
    assert r.estado in {"respondida", "abstencion"}  # la lógica nunca produce estados de error HTTP
    if r.estado == "respondida":
        assert type(r.cantidad) is int and r.cantidad >= 0
        assert r.fuente == servicio.repositorio.fuente
        assert r.cantidad == servicio.repositorio.obtener(r.producto.sku).existencias
    else:
        assert r.producto is None and r.cantidad is None and r.fuente is None
