"""Componente CONTRATOS: servicio.contratos (modelos Pydantic 2 de las interfaces internas).

Contrato: cada modelo acepta las salidas reales de su componente y rechaza las formas incorrectas
(campo renombrado o extra, tipo convertido, None en lugar de colección, invariantes rotas);
errores_de() nunca incluye los valores recibidos.
Doble de prueba: dataclasses y diccionarios sintéticos.
Lo consumen: las pruebas parciales, las de pares y cadena, y diagnostico.py.
"""

import ast
import dataclasses
from pathlib import Path

import pydantic
import pytest

from servicio import contratos as c
from servicio.esquemas import RespuestaConsulta
from servicio.logica import Identificacion, Producto, ProductoRef, ResultadoConsulta

P = Producto("DEMO-001", "Filtro de aceite FA-150", "Filtro de aceite de papel", 12)
R = ResultadoConsulta("respondida", "a" * 32, "Filtro (DEMO-001): 12 unidades disponibles.",
                      ProductoRef("DEMO-001", "Filtro de aceite FA-150"), 12, "inventario_simulado")
ABST = ResultadoConsulta("abstencion", "b" * 32, "No hay información suficiente.", None, None, None)
SENSIBLE = "valor-sensible-b39"


def test_producto_valido_e_invalidos():
    assert c.errores_de(c.ContratoProducto, P) == []
    for defecto in (dataclasses.replace(P, sku="demo-001"), dataclasses.replace(P, existencias=-1),
                    dataclasses.replace(P, existencias="12"), dataclasses.replace(P, nombre=""),
                    dataclasses.replace(P, existencias=1.5)):
        assert c.errores_de(c.ContratoProducto, defecto)
    assert c.errores_de(c.ContratoProducto, {**dataclasses.asdict(P), "precio": 1}) == ["precio: extra_forbidden"]


def test_identificacion_invariantes_y_colecciones():
    assert c.errores_de(c.ContratoIdentificacion, Identificacion("producto", producto=P)) == []
    assert c.errores_de(c.ContratoIdentificacion, Identificacion("sin_informacion")) == []
    assert c.errores_de(c.ContratoIdentificacion, Identificacion("ambigua", candidatos=())) == []  # lista vacía válida
    invalidas = [
        Identificacion("producto"),                                      # falta producto
        Identificacion("ambigua", producto=P),                           # producto sin tipo producto
        Identificacion("producto", producto=P, candidatos=(P,)),         # producto con candidatos
        Identificacion("sku_inexistente"),                               # falta sku_buscado
        Identificacion("sin_informacion", candidatos=(P,)),              # sin información con candidatos
        Identificacion("ambigua", candidatos=None),                      # None donde se exige colección
        Identificacion("otro"),                                          # tipo desconocido
    ]
    for ident in invalidas:
        assert c.errores_de(c.ContratoIdentificacion, ident), ident


def test_resultado_invariantes():
    assert c.errores_de(c.ContratoResultadoConsulta, R) == []
    assert c.errores_de(c.ContratoResultadoConsulta, ABST) == []
    assert c.errores_de(c.ContratoResultadoConsulta, dataclasses.replace(R, cantidad=0)) == []  # cero es válido
    invalidos = {
        "cantidad texto": dataclasses.replace(R, cantidad="12"),
        "cero como desconocido": dataclasses.replace(R, cantidad=None),
        "sin fuente": dataclasses.replace(R, fuente=None),
        "abstención con cantidad": dataclasses.replace(ABST, cantidad=3),
        "abstención con cifras": dataclasses.replace(ABST, respuesta="Quedan 4 unidades"),
        "trace_id inválido": dataclasses.replace(R, trace_id="xyz"),
        "estado desconocido": dataclasses.replace(R, estado="ok"),
    }
    for nombre, valor in invalidos.items():
        assert c.errores_de(c.ContratoResultadoConsulta, valor), nombre
    renombrado = {**dataclasses.asdict(R), "existencias": 12}
    del renombrado["cantidad"]
    assert set(c.errores_de(c.ContratoResultadoConsulta, renombrado)) == {"cantidad: missing", "existencias: extra_forbidden"}


def test_errores_sin_valores_recibidos():
    mensajes = c.errores_de(c.ContratoResultadoConsulta, dataclasses.replace(R, cantidad=SENSIBLE, fuente=SENSIBLE * 0))
    assert mensajes and SENSIBLE not in " ".join(mensajes)
    assert c.errores_de(c.ContratoConfiguracionPublica, {"entorno": SENSIBLE, "modelo": "sin clave"}) == \
        ["entorno: literal_error"]


def test_pydantic_2_sin_sintaxis_v1():
    assert pydantic.VERSION.startswith("2.")
    arbol = ast.parse(Path(c.__file__).read_text(encoding="utf-8"))
    importados = {a.name for n in ast.walk(arbol) if isinstance(n, ast.ImportFrom) and n.module == "pydantic"
                  for a in n.names}
    assert not importados & {"validator", "root_validator", "BaseConfig"}
    atributos = {n.attr for n in ast.walk(arbol) if isinstance(n, ast.Attribute)}
    assert not atributos & {"parse_obj", "parse_raw", "construct", "update_forward_refs", "schema_json", "__fields__"}
    assert "model_validator" in importados and "ConfigDict" in importados
    assert not [n for n in ast.walk(arbol) if isinstance(n, ast.ClassDef) and n.name == "Config"]


def test_contrato_modelos():
    """Forma de los contratos: estrictos, sin extras, compatibles con el esquema público."""
    for modelo in (c.ContratoProducto, c.ContratoProductoRef, c.ContratoIdentificacion,
                   c.ContratoResultadoConsulta, c.ContratoConfiguracionPublica):
        assert modelo.model_config["strict"] is True and modelo.model_config["extra"] == "forbid"
    assert issubclass(c.ContratoResultadoConsulta, RespuestaConsulta)
    assert set(c.ContratoResultadoConsulta.model_fields) == set(RespuestaConsulta.model_fields)
    validado = c.ContratoResultadoConsulta.model_validate(R, from_attributes=True)
    RespuestaConsulta.model_validate(validado.model_dump())  # lo que cumple el interno cumple el público
    assert c.ContratoIdentificacion.model_fields["candidatos"].default == ()
    assert set(c.ContratoProducto.model_fields) == {f.name for f in dataclasses.fields(Producto)}
    with pytest.raises(pydantic.ValidationError):
        c.ContratoProducto.model_validate({"sku": "DEMO-001"})
