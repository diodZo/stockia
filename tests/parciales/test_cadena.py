"""Pruebas de CADENA: todo el flujo de consulta en proceso, sin servidor HTTP, red ni Docker (Bloque 39).

    PeticionConsulta (esquemas) -> identificar (búsqueda) -> RepositorioMemoria (inventario)
    -> ServicioConsulta (respuestas) -> main.consultar (adaptador HTTP) -> reenviar_consulta (interfaz)

Se comprueba el contrato en cada eslabón y que el resultado final coincide con la tabla DEMO.
"""

import dataclasses
import io
import json

import pytest

import casos
from interfaz_web import main as interfaz
from servicio import main
from servicio.contratos import ContratoIdentificacion, ContratoProducto, ContratoResultadoConsulta
from servicio.esquemas import PeticionConsulta, RespuestaConsulta
from servicio.logica import PRODUCTOS_DEMO, crear_servicio_demo, identificar


def cadena(pregunta):
    """Ejecuta el flujo eslabón a eslabón y valida cada contrato intermedio. Devuelve la respuesta pública."""
    peticion = PeticionConsulta(pregunta=pregunta)
    servicio = crear_servicio_demo()
    for p in servicio.repositorio.listar():
        ContratoProducto.model_validate(p, from_attributes=True)
    ident = identificar(peticion.pregunta, servicio.repositorio)
    ContratoIdentificacion.model_validate(ident, from_attributes=True)
    resultado = servicio.consultar(peticion.pregunta)
    ContratoResultadoConsulta.model_validate(resultado, from_attributes=True)
    respuesta = main.consultar(peticion, servicio)
    assert type(respuesta) is RespuestaConsulta
    return ident, respuesta


@pytest.mark.parametrize("producto", PRODUCTOS_DEMO, ids=lambda p: p.sku)
def test_cadena_los_20_productos(producto):
    _, r = cadena(f"¿Cuántas unidades tenemos de {producto.sku}?")
    assert (r.estado, r.producto.sku, r.cantidad, r.fuente) == \
        ("respondida", producto.sku, producto.existencias, "inventario_simulado")


@pytest.mark.parametrize("caso", [c for c in casos.CASOS if c["ruta"] == "/consulta" and c["estado"] == 200],
                         ids=lambda c: c["id"])
def test_cadena_casos_validos_de_casos_py(caso):
    """Los casos HTTP válidos de /consulta, ejecutados sin HTTP: mismo estado que exige casos.py."""
    _, r = cadena(caso["json"]["pregunta"])
    texto = r.model_dump_json()
    compacto = json.dumps(r.model_dump(), ensure_ascii=False, separators=(",", ":"))
    for fragmento in casos._fragmentos(caso):
        assert fragmento in compacto or fragmento in texto, (caso["id"], fragmento)


@pytest.mark.parametrize("pregunta, tipo, estado", [
    ("¿Cuántas unidades tenemos de DEMO-001?", "producto", "respondida"),
    ("¿Hay stock del SKU DEMO-002?", "producto", "respondida"),
    ("¿Cuántas unidades hay del SKU DEMO-999?", "sku_inexistente", "abstencion"),
    ("¿Cuántos filtros hay?", "ambigua", "abstencion"),
    ("¿Tienen repuestos?", "sin_informacion", "abstencion"),
])
def test_cadena_tipo_de_busqueda_determina_estado(pregunta, tipo, estado):
    ident, r = cadena(pregunta)
    assert (ident.tipo, r.estado) == (tipo, estado)


class _Respuesta(io.BytesIO):
    status = 200

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_cadena_completa_desde_la_interfaz(monkeypatch):
    """Interfaz -> (API en proceso, sustituyendo solo la red) -> lógica -> interfaz."""
    def urlopen(peticion, timeout=None):
        assert peticion.full_url == "http://api:8000/consulta"
        _, r = cadena(json.loads(peticion.data)["pregunta"])
        return _Respuesta(r.model_dump_json().encode())

    monkeypatch.setattr(interfaz.urllib.request, "urlopen", urlopen)
    pregunta = "¿Cuántas unidades tenemos de DEMO-001?"
    assert interfaz.motivo_rechazo(pregunta) is None
    estado, datos = interfaz.reenviar_consulta(pregunta)
    assert estado == 200 and (datos["cantidad"], datos["producto"]["sku"]) == (12, "DEMO-001")
    ContratoResultadoConsulta.model_validate(datos)
    assert dataclasses.asdict(PRODUCTOS_DEMO[0])["existencias"] == 12
