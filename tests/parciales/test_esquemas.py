"""Componente ESQUEMAS: servicio.esquemas (contratos Pydantic públicos).

Contrato: PeticionConsulta exige "pregunta" de texto con 3 a 500 caracteres tras quitar espacios;
RespuestaConsulta tiene exactamente los 6 campos de la ficha; ErrorConsulta añade codigo, mensaje y campos.
Doble de prueba: ninguno (modelos puros); entradas sintéticas.
Lo consumen: el adaptador HTTP (validación de entrada y salida) y los manejadores de errores.
"""

import pytest
from pydantic import ValidationError

from servicio.esquemas import (
    MAX_LARGO_PREGUNTA,
    MIN_LARGO_PREGUNTA,
    ErrorConsulta,
    PeticionConsulta,
    ProductoDetalle,
    RespuestaConsulta,
    RespuestaError,
    RespuestaSalud,
)

CAMPOS = {"estado", "trace_id", "respuesta", "producto", "cantidad", "fuente"}
RESPONDIDA = {"estado": "respondida", "trace_id": "t", "respuesta": "12 unidades",
              "producto": {"sku": "DEMO-001", "nombre": "Filtro"}, "cantidad": 12, "fuente": "inventario_simulado"}


def test_entrada_valida_quita_espacios():
    assert PeticionConsulta.model_validate({"pregunta": "  ¿Cuántas unidades tenemos de DEMO-001?  "}).pregunta == \
        "¿Cuántas unidades tenemos de DEMO-001?"


@pytest.mark.parametrize("cuerpo, tipo_error", [
    ({}, "missing"), ({"texto": "DEMO-001"}, "missing"), ({"pregunta": 123}, "string_type"),
    ({"pregunta": None}, "string_type"), ({"pregunta": ""}, "string_too_short"),
    ({"pregunta": "     "}, "string_too_short"), ({"pregunta": "ab"}, "string_too_short"),
    ({"pregunta": "x" * 501}, "string_too_long"),
])
def test_entrada_invalida(cuerpo, tipo_error):
    with pytest.raises(ValidationError) as exc:
        PeticionConsulta.model_validate(cuerpo)
    assert exc.value.errors()[0]["type"] == tipo_error


def test_longitudes_limite():
    assert (MIN_LARGO_PREGUNTA, MAX_LARGO_PREGUNTA) == (3, 500)
    assert PeticionConsulta(pregunta="abc").pregunta == "abc"
    assert len(PeticionConsulta(pregunta="x" * 500).pregunta) == 500
    assert PeticionConsulta(pregunta="  abc  ").pregunta == "abc"


def test_salida_rechaza_cantidad_negativa_y_estado_desconocido():
    with pytest.raises(ValidationError):
        RespuestaConsulta.model_validate({**RESPONDIDA, "cantidad": -1})
    with pytest.raises(ValidationError):
        RespuestaConsulta.model_validate({**RESPONDIDA, "estado": "ok"})
    with pytest.raises(ValidationError):
        RespuestaConsulta.model_validate({k: v for k, v in RESPONDIDA.items() if k != "fuente"})


def test_contrato_esquemas():
    """Campos, obligatoriedad, nulos permitidos, estados posibles y ejemplos documentados."""
    assert set(RespuestaConsulta.model_fields) == CAMPOS
    esquema = RespuestaConsulta.model_json_schema()
    assert set(esquema["required"]) == CAMPOS
    assert set(esquema["properties"]["estado"]["enum"]) == {"respondida", "abstencion", "error_validacion", "error_interno",
                                                            "no_disponible"}  # Bloque 41 (503)
    abstencion = RespuestaConsulta.model_validate({**RESPONDIDA, "estado": "abstencion", "producto": None,
                                                   "cantidad": None, "fuente": None})
    assert abstencion.model_dump().keys() == CAMPOS
    assert RespuestaConsulta.model_validate({**RESPONDIDA, "cantidad": 0}).cantidad == 0  # 0 es válido, no null
    assert set(ErrorConsulta.model_fields) == CAMPOS | {"codigo", "mensaje", "campos"}
    assert set(RespuestaError.model_fields) == {"codigo", "mensaje", "campos"}
    assert set(RespuestaSalud.model_fields) == {"estado", "servicio", "version", "modo", "entorno", "modelo", "motor"}
    assert set(ProductoDetalle.model_fields) == {"sku", "nombre", "descripcion", "cantidad", "fuente"}
    for modelo in (RespuestaConsulta, ErrorConsulta, RespuestaError):
        for ejemplo in modelo.model_config["json_schema_extra"]["examples"]:
            modelo.model_validate(ejemplo)  # los ejemplos del OpenAPI cumplen su propio esquema
    # Ningún campo de salud puede transportar la clave: solo su estado ("configurado" | "sin clave").
    propiedades = RespuestaSalud.model_json_schema()["properties"]
    assert not [n for n in propiedades if any(p in n.lower() for p in ("clave", "key", "secret", "token"))]
    assert set(propiedades["modelo"]["enum"]) == {"configurado", "sin clave"}
