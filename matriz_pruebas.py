"""Matriz de pruebas de StockIA (Bloque 42): escenarios válidos, inválidos y de borde.

Cada escenario protege requerimientos y criterios REALES de docs/ficha_diseno_funcional.md
(RF-01 a RF-04 imprescindibles, RNF-05 y CA-01 a CA-19). Los valores esperados salen del contrato
observable de la ficha (sección 4) y de la tabla de datos de prueba ficticios; se fijaron ANTES de la
primera ejecución.

Tipos:
    valido    petición bien formada cuyo resultado normal está definido (respondida o abstención).
    invalido  petición que no cumple el contrato de entrada: debe rechazarse con un error estructurado.
    borde     petición en el límite de una regla (longitud, SKU con formato válido inexistente,
              coincidencia ambigua) donde un error de una unidad cambia el resultado.

Campos obligatorios: id, tipo, escenario, peticion {metodo, ruta, json?}, esperado {estado, ...}, cubre.

Comprobaciones admitidas en `esperado` (además del estado HTTP obligatorio):
    contiene / no_contiene   fragmentos que deben aparecer / no deben aparecer en el cuerpo
    estado_funcional         campo `estado` del JSON (respondida, abstencion, error_validacion)
    producto                 `producto.sku` esperado, o None si producto debe ser null
    nombre                   `producto.nombre` esperado
    cantidad                 entero exacto (0 no es null) o None
    fuente                   `fuente` exacta, o None si no debe informarse. StockIA usa un campo SINGULAR
                             `fuente` (texto o null), no una lista `fuentes` como el ejemplo del material.
    campos_json              {campo: valor} exactos de primer nivel (p. ej. codigo)
    campos_invalidos         nombres que deben figurar en `campos[].campo` de un error 422
    trace_id                 True: trace_id presente y no vacío (RNF-05)
    sin_cifras_de_unidades   True: la respuesta no contiene "N unidad(es)" (CA-13: no inventa cantidades)

HALLAZGOS guarda la clasificación de las fallas (defecto, expectativa, limitacion, entorno). No forma parte
de la huella: la huella describe la definición del conjunto de pruebas, no su ejecución.
"""

from __future__ import annotations

from typing import Any

FUENTE = "inventario_simulado"

# Pregunta realista con un SKU existente, rellenada hasta una longitud exacta sin espacios externos
# (el contrato cuenta la longitud tras quitar espacios en los extremos).
_BASE_LARGA = "¿Cuántas unidades hay del SKU DEMO-001? "


def _pregunta_de_largo(n: int) -> str:
    texto = _BASE_LARGA + "x" * (n - len(_BASE_LARGA))
    assert len(texto) == n and texto == texto.strip()
    return texto


PREGUNTA_500 = _pregunta_de_largo(500)
PREGUNTA_501 = _pregunta_de_largo(501)

_ERROR_CONSULTA = {"estado_funcional": "error_validacion", "campos_json": {"codigo": "entrada_invalida"},
                   "producto": None, "cantidad": None, "fuente": None, "trace_id": True}

MATRIZ: list[dict[str, Any]] = [
    {
        "id": "MP-01", "tipo": "valido",
        "escenario": "Producto existente por SKU: cantidad, nombre y fuente exactos con los 6 campos",
        "peticion": {"metodo": "POST", "ruta": "/consulta", "json": {"pregunta": "¿Cuántas unidades hay del SKU DEMO-001?"}},
        "esperado": {"estado": 200, "estado_funcional": "respondida", "producto": "DEMO-001",
                     "nombre": "Filtro de aceite FA-150", "cantidad": 12, "fuente": FUENTE, "trace_id": True,
                     "contiene": ["12 unidades"]},
        "cubre": ["RF-01", "RF-03", "RF-04", "RNF-05", "CA-01", "CA-08"],
    },
    {
        "id": "MP-02", "tipo": "valido",
        "escenario": "Producto agotado: cantidad 0 exacta (ni null ni abstención)",
        "peticion": {"metodo": "POST", "ruta": "/consulta", "json": {"pregunta": "¿Hay stock del SKU DEMO-002?"}},
        "esperado": {"estado": 200, "estado_funcional": "respondida", "producto": "DEMO-002", "cantidad": 0,
                     "fuente": FUENTE, "contiene": ["0 unidades"]},
        "cubre": ["RF-03", "RF-04", "CA-09"],
    },
    {
        "id": "MP-03", "tipo": "invalido",
        "escenario": "Cuerpo sin el campo obligatorio 'pregunta': 422 que nombra el campo y no repite lo recibido",
        "peticion": {"metodo": "POST", "ruta": "/consulta", "json": {"texto": "DEMO-001"}},
        "esperado": {"estado": 422, **_ERROR_CONSULTA, "campos_invalidos": ["pregunta"],
                     "no_contiene": ["DEMO-001", "texto"]},
        "cubre": ["RF-01", "CA-03", "CA-19"],
    },
    {
        "id": "MP-04", "tipo": "invalido",
        "escenario": "SKU mal formado en la búsqueda por SKU: 422 estructurado sobre el campo sku",
        "peticion": {"metodo": "GET", "ruta": "/productos/DEMO-ABC"},
        "esperado": {"estado": 422, "campos_json": {"codigo": "entrada_invalida"}, "campos_invalidos": ["sku"],
                     "no_contiene": ["DEMO-ABC", '"cantidad"']},
        "cubre": ["RF-02"],
    },
    {
        "id": "MP-05", "tipo": "borde",
        "escenario": "SKU con formato válido pero inexistente (DEMO-999): abstención, nunca otro producto",
        "peticion": {"metodo": "POST", "ruta": "/consulta", "json": {"pregunta": "¿Cuántas unidades hay del SKU DEMO-999?"}},
        "esperado": {"estado": 200, "estado_funcional": "abstencion", "producto": None, "cantidad": None,
                     "fuente": None, "trace_id": True, "contiene": ["DEMO-999"], "sin_cifras_de_unidades": True},
        "cubre": ["RF-02", "RF-04", "CA-07", "CA-13", "CA-19"],
    },
    {
        "id": "MP-06", "tipo": "borde",
        "escenario": "Pregunta de 501 caracteres (uno sobre el máximo) con un SKU válido: se rechaza",
        "peticion": {"metodo": "POST", "ruta": "/consulta", "json": {"pregunta": PREGUNTA_501}},
        "esperado": {"estado": 422, **_ERROR_CONSULTA, "campos_invalidos": ["pregunta"], "contiene": ["longitud"],
                     "no_contiene": ["12 unidades", "xxxxxxxxxx"]},
        "cubre": ["RF-01", "CA-03", "CA-19"],
    },
    {
        "id": "MP-07", "tipo": "borde",
        "escenario": "Pregunta de exactamente 500 caracteres: supera la validación y se responde",
        "peticion": {"metodo": "POST", "ruta": "/consulta", "json": {"pregunta": PREGUNTA_500}},
        "esperado": {"estado": 200, "estado_funcional": "respondida", "producto": "DEMO-001", "cantidad": 12,
                     "fuente": FUENTE},
        "cubre": ["RF-01", "RF-03", "CA-08"],
    },
    {
        "id": "MP-08", "tipo": "invalido",
        "escenario": "Pregunta formada solo por espacios: equivale a vacía tras normalizar y se rechaza",
        "peticion": {"metodo": "POST", "ruta": "/consulta", "json": {"pregunta": "     "}},
        "esperado": {"estado": 422, **_ERROR_CONSULTA, "campos_invalidos": ["pregunta"], "contiene": ["vacía"]},
        "cubre": ["RF-01", "CA-02", "CA-19"],
    },
    {
        "id": "MP-09", "tipo": "borde",
        "escenario": "Consulta ambigua (coincide con DEMO-001 y DEMO-005): abstención sin la cantidad de ninguno",
        "peticion": {"metodo": "POST", "ruta": "/consulta", "json": {"pregunta": "¿Cuántos filtros hay?"}},
        "esperado": {"estado": 200, "estado_funcional": "abstencion", "producto": None, "cantidad": None,
                     "fuente": None, "contiene": ["Precisa el SKU"], "sin_cifras_de_unidades": True,
                     "no_contiene": ['"cantidad":12', '"cantidad":7']},
        "cubre": ["RF-02", "RF-04", "CA-12", "CA-13"],
    },
    {
        "id": "MP-10", "tipo": "valido",
        "escenario": "Producto identificado solo por su descripción (sin SKU ni nombre)",
        "peticion": {"metodo": "POST", "ruta": "/consulta",
                     "json": {"pregunta": "¿Tienen una cadena reforzada de 120 eslabones?"}},
        "esperado": {"estado": 200, "estado_funcional": "respondida", "producto": "DEMO-003", "cantidad": 5,
                     "fuente": FUENTE},
        "cubre": ["RF-02", "RF-03", "CA-05"],
    },
    {
        "id": "MP-11", "tipo": "valido",
        "escenario": "Producto identificado por su nombre completo",
        "peticion": {"metodo": "POST", "ruta": "/consulta",
                     "json": {"pregunta": "¿Cuántas unidades quedan de Filtro de aceite FA-150?"}},
        "esperado": {"estado": 200, "estado_funcional": "respondida", "producto": "DEMO-001", "cantidad": 12,
                     "fuente": FUENTE},
        "cubre": ["RF-02", "CA-06"],
    },
    {
        "id": "MP-12", "tipo": "valido",
        "escenario": "Pregunta bien formada sin información en el inventario: abstención 200, no error",
        "peticion": {"metodo": "POST", "ruta": "/consulta", "json": {"pregunta": "¿Tienen repuestos?"}},
        "esperado": {"estado": 200, "estado_funcional": "abstencion", "producto": None, "cantidad": None,
                     "fuente": None, "trace_id": True, "contiene": ["Precisa el SKU"], "sin_cifras_de_unidades": True},
        "cubre": ["RF-04", "RNF-05", "CA-12", "CA-13"],
    },
]

# Hallazgos de las ejecuciones (id de escenario -> clasificación). Se completa DESPUÉS de ejecutar, nunca para
# ocultar una falla: una falla sigue siendo FALLA en el registro aunque tenga explicación.
#   clasificacion: defecto | expectativa | limitacion | entorno
#   estado: abierto | cerrado
#   decision: qué se hizo o por qué se mantiene (una limitación exige al menos 20 caracteres)
HALLAZGOS: dict[str, dict[str, str]] = {}
