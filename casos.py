"""Tabla reutilizable de casos HTTP de StockIA (Bloque 36).

La misma tabla CASOS se ejecuta:
- en proceso, con fastapi.testclient.TestClient (tests/test_casos_http.py, pytest);
- contra Uvicorn real, con un cliente httpx2 (cliente_externo.py y registrar_pruebas.py).

Cada caso es un diccionario con:
    id           identificador estable: V-NN (válido) o I-NN (inválido)
    descripcion  finalidad concreta del caso (no repite la pregunta)
    metodo       método HTTP
    ruta         ruta relativa a la URL base
    estado       código HTTP esperado
    contiene     fragmento(s) estable(s) que deben aparecer en el cuerpo de la respuesta
    json         (opcional) cuerpo JSON
    contenido    (opcional) cuerpo crudo, para JSON malformado
    ca           (opcional) criterios de aceptación de la ficha con los que se relaciona;
                 relacionar un caso con un CA no significa que el CA esté cumplido (eso depende de su hito)

Los fragmentos usan el JSON compacto de Starlette (separadores "," y ":"), que es el mismo
en TestClient y en Uvicorn porque lo genera el servidor.
"""

from __future__ import annotations

import re
from typing import Any

FALTA_PREGUNTA = '"campo":"pregunta"'
ERROR_CONSULTA = ['"estado":"error_validacion"', '"codigo":"entrada_invalida"', '"cantidad":null']

CASOS: list[dict[str, Any]] = [
    # --- Casos válidos ---------------------------------------------------------------
    {"id": "V-01", "descripcion": "GET /salud responde sin credenciales de IA",
     "metodo": "GET", "ruta": "/salud", "estado": 200,
     "contiene": ['"estado":"ok"', '"modo":"DEMO"']},
    {"id": "V-02", "descripcion": "Consulta por SKU existente DEMO-001 con cantidad y fuente",
     "metodo": "POST", "ruta": "/consulta", "estado": 200, "ca": ["CA-01", "CA-08"],
     "json": {"pregunta": "¿Cuántas unidades hay del SKU DEMO-001?"},
     "contiene": ['"estado":"respondida"', '"sku":"DEMO-001"', '"cantidad":12', '"fuente":"inventario_simulado"']},
    {"id": "V-03", "descripcion": "GET /productos/DEMO-002: producto existente con cantidad cero (no 404)",
     "metodo": "GET", "ruta": "/productos/DEMO-002", "estado": 200,
     "contiene": ['"sku":"DEMO-002"', '"cantidad":0']},
    {"id": "V-04", "descripcion": "Consulta sin información suficiente: abstención con HTTP 200",
     "metodo": "POST", "ruta": "/consulta", "estado": 200, "ca": ["CA-12"],
     "json": {"pregunta": "¿Tienen repuestos?"},
     "contiene": ['"estado":"abstencion"', '"producto":null', '"cantidad":null'], "sin_informacion": True},
    {"id": "V-05", "descripcion": "Consulta de producto sin stock: respondida con cantidad 0, no abstención",
     "metodo": "POST", "ruta": "/consulta", "estado": 200, "ca": ["CA-09"],
     "json": {"pregunta": "¿Hay stock del SKU DEMO-002?"},
     "contiene": ['"estado":"respondida"', '"cantidad":0', "0 unidades"]},
    {"id": "V-06", "descripcion": "Consulta de SKU válido inexistente: abstención 200 (en /consulta no es 404)",
     "metodo": "POST", "ruta": "/consulta", "estado": 200, "ca": ["CA-07"],
     "json": {"pregunta": "¿Cuántas unidades hay del SKU DEMO-999?"},
     "contiene": ['"estado":"abstencion"', "DEMO-999", '"cantidad":null']},
    {"id": "V-07", "descripcion": "Pregunta en el límite mínimo (3 caracteres tras quitar espacios)",
     "metodo": "POST", "ruta": "/consulta", "estado": 200,
     "json": {"pregunta": "  abc  "}, "contiene": ['"estado":"abstencion"']},
    {"id": "V-08", "descripcion": "Pregunta en el límite máximo (500 caracteres)",
     "metodo": "POST", "ruta": "/consulta", "estado": 200, "ca": ["CA-03"],
     "json": {"pregunta": "x" * 500}, "contiene": ['"estado":"abstencion"']},

    # --- Casos inválidos -------------------------------------------------------------
    {"id": "I-01", "descripcion": "Pregunta vacía",
     "metodo": "POST", "ruta": "/consulta", "estado": 422, "ca": ["CA-02", "CA-19"],
     "json": {"pregunta": ""}, "contiene": [*ERROR_CONSULTA, FALTA_PREGUNTA, "vacía"]},
    {"id": "I-02", "descripcion": "Pregunta compuesta solo por espacios",
     "metodo": "POST", "ruta": "/consulta", "estado": 422,
     "json": {"pregunta": "     "}, "contiene": [*ERROR_CONSULTA, FALTA_PREGUNTA, "vacía"]},
    {"id": "I-03", "descripcion": "Falta el campo obligatorio 'pregunta'",
     "metodo": "POST", "ruta": "/consulta", "estado": 422, "ca": ["CA-03", "CA-19"],
     "json": {"texto": "DEMO-001"}, "contiene": [*ERROR_CONSULTA, FALTA_PREGUNTA, "Falta el campo"]},
    {"id": "I-04", "descripcion": "Pregunta con tipo incorrecto (número)",
     "metodo": "POST", "ruta": "/consulta", "estado": 422,
     "json": {"pregunta": 123}, "contiene": [*ERROR_CONSULTA, FALTA_PREGUNTA, "debe ser texto"]},
    {"id": "I-05", "descripcion": "Pregunta demasiado larga (501 caracteres)",
     "metodo": "POST", "ruta": "/consulta", "estado": 422, "ca": ["CA-03", "CA-19"],
     "json": {"pregunta": "x" * 501}, "contiene": [*ERROR_CONSULTA, FALTA_PREGUNTA, "longitud"]},
    {"id": "I-06", "descripcion": "Cuerpo JSON malformado",
     "metodo": "POST", "ruta": "/consulta", "estado": 422,
     "contenido": b'{"pregunta": ', "contiene": [*ERROR_CONSULTA, '"campo":"cuerpo"', "JSON"]},
    {"id": "I-07", "descripcion": "SKU con patrón incorrecto (DEMO-ABC)",
     "metodo": "GET", "ruta": "/productos/DEMO-ABC", "estado": 422,
     "contiene": ['"codigo":"entrada_invalida"', '"campo":"sku"']},
    {"id": "I-08", "descripcion": "SKU con formato válido pero inexistente (DEMO-999)",
     "metodo": "GET", "ruta": "/productos/DEMO-999", "estado": 404,
     "contiene": ['"codigo":"no_encontrado"']},
    {"id": "I-09", "descripcion": "GET sobre /consulta: método no permitido",
     "metodo": "GET", "ruta": "/consulta", "estado": 405,
     "contiene": ['"codigo":"metodo_no_permitido"']},
    {"id": "I-10", "descripcion": "Ruta inexistente",
     "metodo": "GET", "ruta": "/ruta-inexistente", "estado": 404,
     "contiene": ['"codigo":"no_encontrado"']},
    {"id": "I-11", "descripcion": "Pregunta no vacía bajo el mínimo (2 caracteres)",
     "metodo": "POST", "ruta": "/consulta", "estado": 422,
     "json": {"pregunta": "ab"}, "contiene": [*ERROR_CONSULTA, FALTA_PREGUNTA, "longitud"]},
]


def _fragmentos(caso: dict[str, Any]) -> list[str]:
    contiene = caso.get("contiene", [])
    return [contiene] if isinstance(contiene, str) else list(contiene)


def ejecutar_caso(cliente: Any, caso: dict[str, Any]) -> tuple[bool, int, Any]:
    """Ejecuta un caso con cualquier cliente compatible con `.request()` (TestClient o httpx2.Client).

    Devuelve (ok, estado_http, cuerpo): ok es True si el estado coincide y el cuerpo contiene
    todos los fragmentos; cuerpo es el JSON decodificado o, si no es JSON, el texto.
    """
    kwargs: dict[str, Any] = {}
    if "json" in caso:
        kwargs["json"] = caso["json"]
    if "contenido" in caso:
        kwargs["content"] = caso["contenido"]
        kwargs["headers"] = {"Content-Type": "application/json"}
    respuesta = cliente.request(caso["metodo"], caso["ruta"], **kwargs)
    texto = respuesta.text
    try:
        cuerpo = respuesta.json()
    except ValueError:
        cuerpo = texto
    ok = respuesta.status_code == caso["estado"] and all(f in texto for f in _fragmentos(caso))
    return ok, respuesta.status_code, cuerpo


# --- Cobertura mínima de la tabla ---------------------------------------------------

def _ruta_a_patron(plantilla: str) -> re.Pattern[str]:
    return re.compile("^" + re.sub(r"\\\{[^}]+\\\}", "[^/]+", re.escape(plantilla)) + "$")


def verificar_cobertura(casos: list[dict[str, Any]], rutas_expuestas: dict[str, set[str]]) -> list[str]:
    """Devuelve la lista de incumplimientos de cobertura (vacía si todo se cumple).

    rutas_expuestas: {plantilla de ruta: {métodos}} tomado de /openapi.json.
    """
    problemas = []
    validos = [c for c in casos if c["id"].startswith("V-")]
    invalidos = [c for c in casos if c["id"].startswith("I-")]
    ids = [c["id"] for c in casos]
    if len(ids) != len(set(ids)):
        problemas.append("hay identificadores de caso repetidos")
    if len(validos) < 3:
        problemas.append(f"solo {len(validos)} casos V- (mínimo 3)")
    if len(invalidos) < 5:
        problemas.append(f"solo {len(invalidos)} casos I- (mínimo 5)")
    for estado in (404, 405, 422):
        if not any(c["estado"] == estado for c in invalidos):
            problemas.append(f"ningún caso I- espera HTTP {estado}")
    for plantilla, metodos in sorted(rutas_expuestas.items()):
        patron = _ruta_a_patron(plantilla)
        for metodo in sorted(metodos):
            if not any(c["metodo"].lower() == metodo.lower() and patron.match(c["ruta"]) and 200 <= c["estado"] < 300
                       for c in validos):
                problemas.append(f"sin caso válido para {metodo.upper()} {plantilla}")
    if not any(c.get("sin_informacion") and '"estado":"abstencion"' in _fragmentos(c) for c in validos):
        problemas.append("sin caso de respuesta sin información (abstención)")
    return problemas


def rutas_de_openapi(esquema: dict[str, Any]) -> dict[str, set[str]]:
    metodos_http = {"get", "post", "put", "patch", "delete", "head", "options"}
    return {ruta: {m for m in ops if m in metodos_http} for ruta, ops in esquema.get("paths", {}).items()}
