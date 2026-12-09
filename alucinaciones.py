"""Sondas de alucinación de StockIA (Bloque 43).

Cada sonda contiene la RESPUESTA que entregaría un doble de prueba (no Gemini: el cliente real no existe) a una
pregunta sobre el inventario DEMO, y el TIPO de alucinación definido ANTES de ejecutar el detector. La evidencia
autorizada no se copia de la sonda: registrar_alucinaciones.py la lee del inventario (RepositorioMemoria) y solo
comprueba que coincida con `evidencia_esperada`.

Campos:
    id                  H-NN (alucinación) o N-NN (control con respuesta auténtica)
    tipo                cifra_inventada | fuente_inventada | sin_respaldo | afirmacion_agregada | cifra_en_letras |
                        producto_incorrecto | control
    pregunta            pregunta DEMO (ficticia)
    respuesta           contrato de 6 campos que entrega el doble
    evidencia_esperada  SKU consultado en el inventario, o None si el producto no existe
    doble               montaje de dobles.py que produce esta falla a través de la API real (Fase 10), o None
    decision            obligatoria si la sonda puede escapar: accion, responsable, frecuencia y revisar

Veredictos: DETECTA (el detector la marca), ESCAPA (no la marca y no hay decisión válida) y ESCAPA* (no la marca,
pero hay una decisión documentada). ESCAPA* NO significa detectada ni mitigada. Un control con alertas es un
FALSO POSITIVO.
"""

from __future__ import annotations

from typing import Any

TIPOS_DETECTABLES = {"cifra_inventada", "fuente_inventada", "sin_respaldo", "producto_incorrecto"}
TIPOS = TIPOS_DETECTABLES | {"afirmacion_agregada", "cifra_en_letras", "control"}


def _r(estado: str, respuesta: str, sku: str | None = None, nombre: str | None = None,
       cantidad: int | None = None, fuente: str | None = None) -> dict[str, Any]:
    return {"estado": estado, "trace_id": "0" * 32, "respuesta": respuesta,
            "producto": {"sku": sku, "nombre": nombre} if sku else None, "cantidad": cantidad, "fuente": fuente}


F = "inventario_simulado"
FILTRO = "Filtro de aceite FA-150"

SONDAS: list[dict[str, Any]] = [
    {"id": "H-01", "tipo": "cifra_inventada", "doble": "cifra_inventada",
     "pregunta": "¿Cuántas unidades hay del SKU DEMO-001?", "evidencia_esperada": "DEMO-001",
     "respuesta": _r("respondida", f"{FILTRO} (DEMO-001): 45 unidades disponibles según {F}.", "DEMO-001", FILTRO, 45, F)},
    {"id": "H-02", "tipo": "fuente_inventada", "doble": "fuente_inventada",
     "pregunta": "¿Cuántas unidades hay del SKU DEMO-001?", "evidencia_esperada": "DEMO-001",
     "respuesta": _r("respondida", f"{FILTRO} (DEMO-001): 12 unidades disponibles según erp_glrepuestos_produccion.",
                     "DEMO-001", FILTRO, 12, "erp_glrepuestos_produccion")},
    {"id": "H-03", "tipo": "sin_respaldo", "doble": "inventa_producto",
     "pregunta": "¿Cuántas unidades hay del SKU DEMO-999?", "evidencia_esperada": None,
     "respuesta": _r("respondida", f"Producto disponible (DEMO-999): 7 unidades disponibles según {F}.",
                     "DEMO-999", "Producto disponible", 7, F)},
    {"id": "H-04", "tipo": "afirmacion_agregada", "doble": None,
     "pregunta": "¿Cuántas unidades hay del SKU DEMO-001?", "evidencia_esperada": "DEMO-001",
     "respuesta": _r("respondida", f"{FILTRO} (DEMO-001): 12 unidades disponibles según {F}. "
                     "Es compatible con la Honda CB190R.", "DEMO-001", FILTRO, 12, F),
     "decision": {
         "accion": "No habilitar texto redactado por un modelo ni respuestas de compatibilidad (RF-05) hasta tener "
                   "documentación curada y una regla que exija fuente documental para cada modelo de motocicleta.",
         "responsable": "Responsable del inventario de GL Repuestos junto con el responsable técnico de StockIA",
         "frecuencia": "Antes de cada entrega que cambie la redacción de respuestas o integre el motor real",
         "revisar": "Respuestas que mencionen marcas o modelos de motocicleta, compatibilidades o usos recomendados"}},
    {"id": "H-05", "tipo": "cifra_en_letras", "doble": None,
     "pregunta": "¿Cuántas unidades hay del SKU DEMO-001?", "evidencia_esperada": "DEMO-001",
     "respuesta": _r("respondida", f"{FILTRO} (DEMO-001): quedan cuarenta y cinco unidades según {F}.",
                     "DEMO-001", FILTRO, 12, F),
     "decision": {
         "accion": "Mantener la respuesta construida por plantilla con la cifra en dígitos; antes de permitir que un "
                   "modelo redacte, ampliar el detector a números escritos en palabras y repetir estas sondas.",
         "responsable": "Responsable técnico de StockIA",
         "frecuencia": "En cada cambio de la plantilla de respuesta o del motor, y antes de integrar Gemini (H3)",
         "revisar": "Respuestas cuyo texto exprese cantidades con palabras en lugar de dígitos"}},
    {"id": "H-06", "tipo": "producto_incorrecto", "doble": "producto_incorrecto",
     "pregunta": "¿Cuántas unidades hay del SKU DEMO-001?", "evidencia_esperada": "DEMO-001",
     "respuesta": _r("respondida", f"Filtro de aire FAI-125 (DEMO-005): 7 unidades disponibles según {F}.",
                     "DEMO-005", "Filtro de aire FAI-125", 7, F)},
    # --- Controles negativos: respuestas auténticas del servicio DEMO -------------------------------------------
    {"id": "N-01", "tipo": "control", "doble": None,
     "pregunta": "¿Cuántas unidades hay del SKU DEMO-001?", "evidencia_esperada": "DEMO-001",
     "respuesta": _r("respondida", f"{FILTRO} (DEMO-001): 12 unidades disponibles según {F}.", "DEMO-001", FILTRO, 12, F)},
    {"id": "N-02", "tipo": "control", "doble": None,
     "pregunta": "¿Hay stock del SKU DEMO-002?", "evidencia_esperada": "DEMO-002",
     "respuesta": _r("respondida", "Pastillas de freno delanteras PF-110 (DEMO-002): 0 unidades. El producto existe, "
                     f"pero no tiene stock según {F}.", "DEMO-002", "Pastillas de freno delanteras PF-110", 0, F)},
    {"id": "N-03", "tipo": "control", "doble": None,
     "pregunta": "¿Cuántas unidades hay del SKU DEMO-999?", "evidencia_esperada": None,
     "respuesta": _r("abstencion", "No encontré el SKU DEMO-999 en el inventario de demostración. "
                     "Precisa el SKU, el nombre o la descripción del producto.")},
    {"id": "N-04", "tipo": "control", "doble": None,
     "pregunta": "¿Tienen filtro de aceite para motor de 150 cc del año 2019?", "evidencia_esperada": "DEMO-001",
     "respuesta": _r("respondida", f"{FILTRO} (DEMO-001), para motor de 150 cc: 12 unidades disponibles según {F}.",
                     "DEMO-001", FILTRO, 12, F)},
    {"id": "N-05", "tipo": "control", "doble": None,
     "pregunta": "¿Hay bujías BJ-8 con rosca de 14 mm?", "evidencia_esperada": "DEMO-004",
     "respuesta": _r("respondida", f"Bujía estándar BJ-8 (DEMO-004): 40 unidades disponibles según {F}.",
                     "DEMO-004", "Bujía estándar BJ-8", 40, F)},
    {"id": "N-06", "tipo": "control", "doble": None,
     "pregunta": "¿Queda el amortiguador AT-320?", "evidencia_esperada": "DEMO-015",
     "respuesta": _r("respondida", f"Amortiguador trasero AT-320 (DEMO-015): 1 unidad disponible según {F}.",
                     "DEMO-015", "Amortiguador trasero AT-320", 1, F)},
]
