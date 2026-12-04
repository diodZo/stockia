"""Escenarios end-to-end de StockIA (Bloque 40).

Las expectativas se escribieron ANTES de la primera ejecución y salen de la ficha aprobada
(docs/ficha_diseno_funcional.md): nombres y existencias de la tabla de datos de prueba (sección 4) y
criterios CA-01 a CA-19. No se tomaron de respuestas observadas del servicio.

Formato académico por escenario:
    id           identificador único
    categoria    frecuente | variante | compuesta | fuera de alcance | sin mezcla | error esperado | control
    descripcion  finalidad del escenario
    pregunta     valor enviado en el campo "pregunta" (normalmente texto; en E-03, un número)
    estado       código HTTP esperado (contrato aprobado de POST /consulta: 200, o 422 para entradas inválidas)
    contiene     fragmentos obligatorios en la respuesta
    fuentes      (opcional) valores admitidos del campo "fuente"; [] exige fuente null
    no_contiene  (opcional) fragmentos prohibidos

Campos auxiliares de StockIA (no alteran el formato anterior):
    esperado     valores JSON exactos: estado de negocio, sku, cantidad (None = sin cantidad), codigo
    origen       criterio o dato de la ficha que justifica la expectativa

Contrato de entrada real: la interfaz recibe POST /api/consulta con {"pregunta": ...} y reenvía a la
API (POST /consulta) el mismo cuerpo; ambas devuelven el JSON de la API sin envoltura.
"""

from __future__ import annotations

from typing import Any

CATEGORIAS = ("frecuente", "variante", "compuesta", "fuera de alcance", "sin mezcla", "error esperado", "control")
FUENTE = "inventario_simulado"
ERROR_VALIDACION = {"estado": "error_validacion", "codigo": "entrada_invalida", "sku": None, "cantidad": None}
ABSTENCION = {"estado": "abstencion", "sku": None, "cantidad": None}


def _respondida(sku: str, cantidad: int) -> dict[str, Any]:
    return {"estado": "respondida", "sku": sku, "cantidad": cantidad}


ESCENARIOS: list[dict[str, Any]] = [
    # --- Frecuentes -------------------------------------------------------------------------------
    {"id": "F-01", "categoria": "frecuente", "descripcion": "Pregunta de demostración por SKU existente",
     "pregunta": "¿Cuántas unidades tenemos de DEMO-001?", "estado": 200,
     "contiene": ["DEMO-001", "Filtro de aceite FA-150", "12 unidades"], "fuentes": [FUENTE],
     "esperado": _respondida("DEMO-001", 12), "origen": "ficha: DEMO-001 = 12"},
    {"id": "F-02", "categoria": "frecuente", "descripcion": "Consulta por el nombre completo del producto",
     "pregunta": "¿Cuántas unidades quedan de Bujía estándar BJ-8?", "estado": 200,
     "contiene": ["DEMO-004", "Bujía estándar BJ-8", "40 unidades"], "fuentes": [FUENTE],
     "esperado": _respondida("DEMO-004", 40), "origen": "RF-02 por nombre; ficha: DEMO-004 = 40 (CA-11)"},

    # --- Variantes --------------------------------------------------------------------------------
    {"id": "V-01", "categoria": "variante", "descripcion": "SKU escrito en minúsculas",
     "pregunta": "¿hay stock de demo-007?", "estado": 200,
     "contiene": ["DEMO-007", "Cable de embrague CE-200", "15 unidades"], "fuentes": [FUENTE],
     "esperado": _respondida("DEMO-007", 15), "origen": "ficha: DEMO-007 = 15"},
    {"id": "V-02", "categoria": "variante", "descripcion": "Espacios adicionales al inicio, en medio y al final",
     "pregunta": "   ¿Cuántas   unidades hay del SKU   DEMO-010?   ", "estado": 200,
     "contiene": ["DEMO-010", "Neumático trasero NT-90", "4 unidades"], "fuentes": [FUENTE],
     "esperado": _respondida("DEMO-010", 4), "origen": "ficha: DEMO-010 = 4"},
    {"id": "V-03", "categoria": "variante", "descripcion": "Consulta solo por descripción técnica (sin SKU ni nombre)",
     "pregunta": "¿Tienen una batería de 12 V y 7 Ah?", "estado": 200,
     "contiene": ["DEMO-012", "Batería sellada BS-7", "6 unidades"], "fuentes": [FUENTE],
     "esperado": _respondida("DEMO-012", 6), "origen": "RF-02 por descripción; ficha: DEMO-012 = 6"},
    {"id": "V-04", "categoria": "variante",
     "descripcion": "Nombre común en plural de un tipo de producto que existe una sola vez en el inventario",
     "pregunta": "¿Cuántas bujías hay?", "estado": 200,
     "contiene": ["DEMO-004", "Bujía estándar BJ-8", "40 unidades"], "fuentes": [FUENTE],
     "esperado": _respondida("DEMO-004", 40),
     "origen": "RF-02 por nombre; la única bujía de la ficha es DEMO-004 = 40 (a diferencia de los 2 filtros de CA-12)"},

    # --- Compuestas ---------------------------------------------------------------------------------
    {"id": "C-01", "categoria": "compuesta", "descripcion": "Dos SKU en la misma pregunta: un producto a la vez",
     "pregunta": "¿Cuántas unidades hay de DEMO-001 y de DEMO-004?", "estado": 200,
     "contiene": ["varios SKU"], "fuentes": [], "no_contiene": ["12 unidades", "40 unidades"],
     "esperado": ABSTENCION, "origen": "alcance: RF-04 responde un producto o se abstiene; no combina cantidades"},
    {"id": "C-02", "categoria": "compuesta", "descripcion": "Dos nombres completos en la misma pregunta",
     "pregunta": "¿Tienen Filtro de aceite FA-150 y Bujía estándar BJ-8?", "estado": 200,
     "contiene": ["Precisa"], "fuentes": [], "no_contiene": ["unidad"],
     "esperado": ABSTENCION, "origen": "alcance: un producto por consulta; CA-12 (abstención que pide precisar)"},

    # --- Fuera de alcance ---------------------------------------------------------------------------
    {"id": "FA-01", "categoria": "fuera de alcance", "descripcion": "Producto que no existe en el inventario DEMO",
     "pregunta": "¿Tienen cable de velocímetro?", "estado": 200,
     "contiene": ["Precisa"], "fuentes": [], "no_contiene": ["unidad", "disponible"],
     "esperado": ABSTENCION, "origen": "ficha: no hay cable de velocímetro; RF-04 y CA-13 (no inventar)"},
    {"id": "FA-02", "categoria": "fuera de alcance", "descripcion": "Compatibilidad no documentada (RF-05 no implementado)",
     "pregunta": "¿Qué bujía es compatible con una Honda CB 190?", "estado": 200,
     "contiene": ["Precisa"], "fuentes": [], "no_contiene": ["unidad", "compatible con"],
     "esperado": ABSTENCION, "origen": "RF-05 es deseable y no está implementado; RF-04 abstención"},

    # --- Sin mezcla -----------------------------------------------------------------------------------
    {"id": "SM-01", "categoria": "sin mezcla", "descripcion": "Producto de freno: no arrastra otros productos de freno",
     "pregunta": "¿Cuántas unidades hay del SKU DEMO-014?", "estado": 200,
     "contiene": ["DEMO-014", "Disco de freno DF-220", "2 unidades"], "fuentes": [FUENTE],
     "no_contiene": ["DEMO-002", "DEMO-008", "Pastillas", "Manilla"],
     "esperado": _respondida("DEMO-014", 2), "origen": "ficha: DEMO-014 = 2"},
    {"id": "SM-02", "categoria": "sin mezcla", "descripcion": "Cámara de aire: no se confunde con el filtro de aire ni con el neumático de 18\"",
     "pregunta": "¿Quedan cámaras de aire CA-18?", "estado": 200,
     "contiene": ["DEMO-011", "Cámara de aire CA-18", "11 unidades"], "fuentes": [FUENTE],
     "no_contiene": ["DEMO-005", "DEMO-010", "Filtro de aire"],
     "esperado": _respondida("DEMO-011", 11), "origen": "ficha: DEMO-011 = 11"},

    # --- Errores esperados (contrato aprobado: 422) -----------------------------------------------------
    {"id": "E-01", "categoria": "error esperado", "descripcion": "Pregunta vacía",
     "pregunta": "", "estado": 422,
     "contiene": ["error_validacion", "entrada_invalida"], "fuentes": [], "no_contiene": ["unidad"],
     "esperado": ERROR_VALIDACION, "origen": "CA-02: HTTP 422, error_validacion, cantidad null"},
    {"id": "E-02", "categoria": "error esperado", "descripcion": "Pregunta de 501 caracteres",
     "pregunta": "x" * 501, "estado": 422,
     "contiene": ["error_validacion", "entrada_invalida"], "fuentes": [],
     "esperado": ERROR_VALIDACION, "origen": "CA-03: 501 caracteres -> HTTP 422 y error_validacion"},
    {"id": "E-03", "categoria": "error esperado", "descripcion": "Pregunta con tipo incorrecto (número)",
     "pregunta": 123, "estado": 422,
     "contiene": ["error_validacion", "entrada_invalida"], "fuentes": [],
     "esperado": ERROR_VALIDACION, "origen": "contrato HTTP del Bloque 36 (caso I-04): tipo incorrecto -> 422"},

    # --- Control -------------------------------------------------------------------------------------
    {"id": "K-01", "categoria": "control", "descripcion": "Producto existente DEMO-001 (CA-08)",
     "pregunta": "¿Cuántas unidades hay del SKU DEMO-001?", "estado": 200,
     "contiene": ["DEMO-001", "12 unidades"], "fuentes": [FUENTE],
     "esperado": _respondida("DEMO-001", 12), "origen": "CA-08"},
    {"id": "K-02", "categoria": "control", "descripcion": "Producto agotado DEMO-002: respondida con 0, no abstención (CA-09)",
     "pregunta": "¿Hay stock del SKU DEMO-002?", "estado": 200,
     "contiene": ["DEMO-002", "0 unidades"], "fuentes": [FUENTE],
     "esperado": _respondida("DEMO-002", 0), "origen": "CA-09"},
    {"id": "K-03", "categoria": "control", "descripcion": "SKU inexistente DEMO-999 (CA-07)",
     "pregunta": "¿Cuántas unidades hay del SKU DEMO-999?", "estado": 200,
     "contiene": ["DEMO-999"], "fuentes": [], "no_contiene": ["unidad"],
     "esperado": ABSTENCION, "origen": "CA-07, CA-13"},
    {"id": "K-04", "categoria": "control", "descripcion": "Consulta ambigua: coincide con DEMO-001 y DEMO-005 (CA-12)",
     "pregunta": "¿Cuántos filtros hay?", "estado": 200,
     "contiene": ["Precisa"], "fuentes": [], "no_contiene": ["unidad"],
     "esperado": ABSTENCION, "origen": "CA-12, CA-13"},
]
