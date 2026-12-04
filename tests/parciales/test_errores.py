"""Componente ERRORES: servicio.errores (traducción de errores a respuestas con contrato común).

Contrato: campos_invalidos(errores Pydantic) -> list[CampoInvalido] sin duplicados ni valores recibidos;
respuesta_error(codigo, ...) -> JSONResponse con RespuestaError y su código HTTP;
respuesta_error_consulta(...) -> JSONResponse con ErrorConsulta (6 campos + codigo, mensaje, campos?).
Doble de prueba: listas de errores Pydantic sintéticas (como las que produce FastAPI).
Lo consume: los manejadores registrados en la app (adaptador HTTP).
Los manejadores async no se ejecutan aquí (requieren el bucle de eventos): los cubren las pruebas HTTP.
"""

import json

import pytest

from servicio import errores
from servicio.esquemas import CampoInvalido, ErrorConsulta, RespuestaError

SENSIBLE = "dato-sensible-b39"


def cuerpo(respuesta):
    return json.loads(respuesta.body)


@pytest.mark.parametrize("loc, nombre", [(("body", "pregunta"), "pregunta"), (("path", "sku"), "sku"),
                                         (("body",), "cuerpo"), ((), "cuerpo")])
def test_nombre_de_campo(loc, nombre):
    assert errores._nombre_campo(loc) == nombre


@pytest.mark.parametrize("error, problema", [
    ({"type": "json_invalid", "loc": ("body", 0)}, errores.PROBLEMA_JSON),
    ({"type": "missing", "loc": ("body", "pregunta")}, errores.PROBLEMA_AUSENTE),
    ({"type": "missing", "loc": ("body",)}, errores.PROBLEMA_CUERPO_AUSENTE),
    ({"type": "string_type", "loc": ("body", "pregunta")}, errores.PROBLEMA_TIPO_TEXTO),
    ({"type": "string_too_short", "loc": ("body", "pregunta"), "input": "   "}, errores.PROBLEMA_VACIA),
    ({"type": "string_too_short", "loc": ("body", "pregunta"), "input": "ab"}, errores.PROBLEMA_LONGITUD),
    ({"type": "string_too_long", "loc": ("body", "pregunta"), "input": "x" * 501}, errores.PROBLEMA_LONGITUD),
    ({"type": "string_pattern_mismatch", "loc": ("path", "sku"), "input": "DEMO-ABC"}, errores.PROBLEMA_SKU),
    ({"type": "desconocido", "loc": ("body", "pregunta")}, errores.PROBLEMA_GENERICO),
])
def test_traduccion_de_problemas(error, problema):
    assert errores.campos_invalidos([error])[0].problema == problema


def test_campos_sin_duplicados_y_campo_desconocido_no_se_refleja():
    lista = [{"type": "missing", "loc": ("body", "pregunta")}] * 3
    assert len(errores.campos_invalidos(lista)) == 1
    raro = errores.campos_invalidos([{"type": "extra_forbidden", "loc": ("body", SENSIBLE), "input": SENSIBLE}])
    assert raro[0].campo == "cuerpo"
    assert errores.campos_invalidos([]) == []


def test_respuesta_error_consulta_422_y_500():
    campos = errores.campos_invalidos([{"type": "string_too_long", "loc": ("body", "pregunta"), "input": SENSIBLE}])
    r422 = errores.respuesta_error_consulta("entrada_invalida", "a" * 32, "Petición inválida", campos)
    assert r422.status_code == 422
    assert cuerpo(r422)["estado"] == "error_validacion" and cuerpo(r422)["cantidad"] is None
    r500 = errores.respuesta_error_consulta("error_interno", "b" * 32, errores.RESPUESTA_CONSULTA_ERROR_INTERNO)
    assert r500.status_code == 500 and "campos" not in cuerpo(r500)
    assert cuerpo(r500)["estado"] == "error_interno"


@pytest.mark.parametrize("codigo, http", [("entrada_invalida", 422), ("no_encontrado", 404),
                                          ("metodo_no_permitido", 405), ("error_interno", 500)])
def test_contrato_errores(codigo, http):
    """Código HTTP estable, campos del contrato común, sin valores recibidos, campos solo en 422."""
    entrada = [{"type": "string_too_long", "loc": ("body", "pregunta"), "input": SENSIBLE, "msg": SENSIBLE,
                "ctx": {"max_length": 500, "dato": SENSIBLE}}]
    campos = errores.campos_invalidos(entrada) if codigo == "entrada_invalida" else None
    for c in campos or []:
        assert isinstance(c, CampoInvalido) and set(c.model_dump()) == {"campo", "problema"}
    comun = errores.respuesta_error(codigo, "Mensaje fijo.", campos)
    assert comun.status_code == http == errores.ESTADO_HTTP[codigo]
    RespuestaError.model_validate(cuerpo(comun))
    assert set(cuerpo(comun)) == ({"codigo", "mensaje", "campos"} if campos else {"codigo", "mensaje"})
    assert SENSIBLE not in comun.body.decode()
    if codigo in ("entrada_invalida", "error_interno"):
        consulta = errores.respuesta_error_consulta(codigo, "c" * 32, "Texto fijo.", campos)
        datos = cuerpo(consulta)
        ErrorConsulta.model_validate(datos)
        assert {"estado", "trace_id", "respuesta", "producto", "cantidad", "fuente", "codigo", "mensaje"} <= set(datos)
        assert (datos["producto"], datos["cantidad"], datos["fuente"]) == (None, None, None)
        assert SENSIBLE not in consulta.body.decode()
