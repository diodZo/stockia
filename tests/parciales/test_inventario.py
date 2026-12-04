"""Componente INVENTARIO: servicio.logica.RepositorioMemoria (conector DEMO de solo lectura).

Contrato: obtener(sku) -> Producto | None; listar() -> tuple[Producto, ...]; fuente -> str no vacío.
Doble de prueba: un RepositorioMemoria construido con productos sintéticos (o vacío).
Lo consume: la búsqueda (servicio.logica.identificar) y ServicioConsulta.
"""

import dataclasses

import pytest

import ficha_datos
from servicio.contratos import ContratoProducto
from servicio.logica import FUENTE_DEMO, PRODUCTOS_DEMO, Producto, RepositorioMemoria

SINTETICOS = (Producto("DEMO-901", "Pieza sintética A", "Pieza de prueba para dobles", 3),
              Producto("DEMO-902", "Pieza sintética B", "Otra pieza de prueba", 0))


@pytest.fixture
def repo():
    return RepositorioMemoria()


def test_obtener_sku_existente(repo):
    p = repo.obtener("DEMO-001")
    assert (p.sku, p.nombre, p.existencias) == ("DEMO-001", "Filtro de aceite FA-150", 12)


def test_obtener_normaliza_mayusculas_y_espacios(repo):
    assert repo.obtener("  demo-004 ") is repo.obtener("DEMO-004")
    assert repo.obtener("demo-002").existencias == 0


@pytest.mark.parametrize("sku", ["DEMO-999", "", "   ", "DEMO-1", "DEMO-0011", "FA-150"])
def test_sku_inexistente_o_vacio_devuelve_none(repo, sku):
    assert repo.obtener(sku) is None


def test_cantidad_cero_no_es_producto_inexistente(repo):
    p = repo.obtener("DEMO-002")
    assert p is not None
    assert p.existencias == 0


def test_listado_coincide_con_la_ficha(repo):
    ficha = {p.sku: p.existencias for p in ficha_datos.leer_ficha().productos}
    assert {p.sku: p.existencias for p in repo.listar()} == ficha
    assert len(repo.listar()) == 20


def test_no_modifica_existencias(repo):
    antes = [(p.sku, p.existencias) for p in repo.listar()]
    for _ in range(3):
        repo.obtener("DEMO-001")
        repo.listar()
    with pytest.raises(dataclasses.FrozenInstanceError):
        repo.obtener("DEMO-001").existencias = 0
    with pytest.raises(TypeError):
        repo._por_sku["DEMO-001"] = SINTETICOS[0]  # el índice interno es de solo lectura
    assert [(p.sku, p.existencias) for p in repo.listar()] == antes
    assert [(p.sku, p.existencias) for p in PRODUCTOS_DEMO] == antes
    publicos = {n for n in dir(repo) if not n.startswith("_")}
    assert publicos == {"obtener", "listar", "fuente"}  # ninguna operación de escritura


def test_doble_con_datos_sinteticos_y_vacio():
    doble = RepositorioMemoria(SINTETICOS, fuente="fuente_doble")
    assert doble.obtener("demo-902").existencias == 0
    assert doble.obtener("DEMO-001") is None  # no mezcla el inventario DEMO
    assert doble.fuente == "fuente_doble"
    vacio = RepositorioMemoria(())
    assert vacio.listar() == () and vacio.obtener("DEMO-001") is None


def test_contrato_inventario(repo):
    """Forma de la salida en todas sus variantes: Producto completo, None, tupla, fuente."""
    listado = repo.listar()
    assert isinstance(listado, tuple)
    for p in listado:
        assert isinstance(p, Producto)
        ContratoProducto.model_validate(p, from_attributes=True)
        assert type(p.existencias) is int and p.existencias >= 0
        assert [f.name for f in dataclasses.fields(p)] == ["sku", "nombre", "descripcion", "existencias"]
    assert len({p.sku for p in listado}) == len(listado)  # sin SKU duplicados
    for sku, esperado in (("DEMO-001", 12), ("demo-002", 0), ("DEMO-020", 5)):
        assert repo.obtener(sku).existencias == esperado
    for sku in ("DEMO-999", ""):
        assert repo.obtener(sku) is None
    assert isinstance(repo.fuente, str) and repo.fuente == FUENTE_DEMO
    assert isinstance(RepositorioMemoria(()).listar(), tuple)
