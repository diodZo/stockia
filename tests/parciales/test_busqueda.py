"""Componente BÚSQUEDA: servicio.logica.identificar (con normalizar y palabras_clave).

Contrato: identificar(pregunta: str, repositorio) -> Identificacion con tipo en
{producto, sku_inexistente, ambigua, sin_informacion}; producto solo si tipo == "producto";
candidatos siempre tupla. Reglas deterministas, sin IA.
Doble de prueba: RepositorioMemoria con productos sintéticos.
Lo consume: ServicioConsulta.consultar (respuestas).
"""

import pytest

from servicio.contratos import ContratoIdentificacion
from servicio.logica import Producto, RepositorioMemoria, identificar, normalizar, palabras_clave

TIPOS = {"producto", "sku_inexistente", "ambigua", "sin_informacion"}


@pytest.fixture
def repo():
    return RepositorioMemoria()


@pytest.mark.parametrize("pregunta, sku", [
    ("¿Cuántas unidades tenemos de DEMO-001?", "DEMO-001"),          # SKU
    ("¿hay stock de demo-004?", "DEMO-004"),                          # SKU en minúsculas
    ("¿Cuántos Filtro de aceite FA-150 quedan?", "DEMO-001"),         # nombre exacto
    ("¿Tienen una cadena reforzada de 120 eslabones?", "DEMO-003"),   # descripción
    ("necesito una bateria de 12 v libre de mantenimiento", "DEMO-012"),  # descripción sin tildes
])
def test_identifica_por_sku_nombre_y_descripcion(repo, pregunta, sku):
    ident = identificar(pregunta, repo)
    assert ident.tipo == "producto"
    assert ident.producto.sku == sku


def test_sku_inexistente(repo):
    ident = identificar("¿Cuántas unidades hay del SKU DEMO-999?", repo)
    assert (ident.tipo, ident.sku_buscado, ident.producto) == ("sku_inexistente", "DEMO-999", None)


def test_consultas_ambiguas(repo):
    filtros = identificar("¿Cuántos filtros hay?", repo)
    assert filtros.tipo == "ambigua" and filtros.producto is None
    assert {p.sku for p in filtros.candidatos} == {"DEMO-001", "DEMO-005"}
    varios = identificar("DEMO-001 y DEMO-004", repo)
    assert varios.tipo == "ambigua" and varios.sku_buscado == "DEMO-001, DEMO-004"


@pytest.mark.parametrize("pregunta", ["¿Tienen repuestos?", "abc", "x" * 500, "hola, ¿qué tal?"])
def test_sin_coincidencias(repo, pregunta):
    ident = identificar(pregunta, repo)
    assert (ident.tipo, ident.producto, ident.candidatos) == ("sin_informacion", None, ())


# --- Bloque 40 ----------------------------------------------------------------------------------------------

def test_nombre_comun_de_un_tipo_unico_identifica_el_producto(repo):
    """Escenario V-04: la única bujía del inventario es DEMO-004; no es una consulta ambigua."""
    ident = identificar("¿Cuántas bujías hay?", repo)
    assert ident.tipo == "producto" and ident.producto.sku == "DEMO-004"


@pytest.mark.parametrize("pregunta", [
    "¿Tienen cable de velocímetro?",                    # FA-01: "cable" coincide solo con DEMO-007 (embrague)
    "¿Qué bujía es compatible con una Honda CB 190?",  # FA-02: compatibilidad no documentada
    "¿Cuántos filtros hay?",                            # CA-12: DEMO-001 y DEMO-005
])
def test_control_una_palabra_parcial_no_identifica_un_producto(repo, pregunta):
    """Controles de sobreajuste: coincidir en una palabra no basta si el resto de la pregunta no coincide."""
    assert identificar(pregunta, repo).tipo != "producto"


@pytest.mark.parametrize("pregunta, sku", [("¿Tienen espejos?", "DEMO-009"), ("¿hay baterias?", "DEMO-012")])
def test_coincidencia_unica_completa(repo, pregunta, sku):
    assert identificar(pregunta, repo).producto.sku == sku


@pytest.mark.parametrize("pregunta", ["¿Tienen 14?", "¿Hay discos?", "¿Hay cadenas?", "¿Tienen aceite?"])
def test_coincidencia_unica_no_aplica_a_numeros_ni_empates(repo, pregunta):
    """Solo números (DEMO-004 tiene "14 mm") o empates entre productos: se mantiene la abstención."""
    assert identificar(pregunta, repo).tipo != "producto"


def test_normalizacion_y_palabras_clave():
    assert normalizar("BATERÍA Ñandú") == "bateria nandu"
    assert palabras_clave("¿Cuántas unidades tenemos de filtros?") == {"filtro"}  # sin palabras vacías, singular


def test_usa_solo_el_repositorio_recibido():
    doble = RepositorioMemoria((Producto("DEMO-901", "Pieza sintética", "Pieza de prueba para dobles", 1),))
    assert identificar("¿Hay pieza sintética?", doble).producto.sku == "DEMO-901"
    assert identificar("¿Cuántas unidades de DEMO-001?", doble).tipo == "sku_inexistente"
    assert identificar("filtro de aceite", RepositorioMemoria(())).tipo == "sin_informacion"


@pytest.mark.parametrize("pregunta", [
    "DEMO-001", "DEMO-002", "DEMO-999", "DEMO-001 DEMO-002 DEMO-999", "¿Cuántos filtros hay?",
    "¿Tienen repuestos?", "cadena reforzada de 120 eslabones", "Filtro de aceite FA-150", "",
])
def test_contrato_identificacion(repo, pregunta):
    """Tipo reconocido, invariantes producto/candidatos/sku_buscado y tipos exactos."""
    ident = identificar(pregunta, repo)
    ContratoIdentificacion.model_validate(ident, from_attributes=True)
    assert ident.tipo in TIPOS
    assert isinstance(ident.candidatos, tuple)
    if ident.tipo == "producto":
        assert ident.producto is repo.obtener(ident.producto.sku)  # el mismo objeto del inventario
        assert ident.candidatos == ()
    else:
        assert ident.producto is None
    if ident.tipo == "sku_inexistente":
        assert ident.sku_buscado and repo.obtener(ident.sku_buscado) is None
