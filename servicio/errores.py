"""Formato común de errores HTTP de StockIA (Bloque 36).

Todas las respuestas de error usan el contrato RespuestaError:

    {"codigo": "entrada_invalida", "mensaje": "...", "campos": [{"campo": "...", "problema": "..."}]}

`campos` solo aparece en los errores 422. En POST /consulta los errores 422 y 500 usan
ErrorConsulta: el mismo contrato común más los 6 campos de la ficha (estado, trace_id,
respuesta, producto, cantidad y fuente), para no romper CA-02, CA-03 y CA-19.

Reglas de privacidad (RNF-03):
- Los textos son fijos: nunca se copian `input`, `msg` ni `ctx` de Pydantic, ni el texto de
  una excepción, ni rutas de archivos o trazas.
- El log de StockIA registra solo trace_id, estado y el tipo de la excepción.
- Riesgo residual: en un 500 no controlado, Starlette vuelve a lanzar la excepción después de
  este manejador y Uvicorn la registra con su traza completa (logger "uvicorn.error"). Ver README.
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from servicio.esquemas import (
    MAX_LARGO_PREGUNTA,
    MIN_LARGO_PREGUNTA,
    CampoInvalido,
    CodigoError,
    ErrorConsulta,
    RespuestaError,
)
from servicio.logica import nuevo_trace_id

logger = logging.getLogger("stockia.http")

RUTA_CONSULTA = "/consulta"

MENSAJE_ENTRADA_INVALIDA = "La petición no cumple el formato esperado."
MENSAJE_NO_ENCONTRADO = "El recurso solicitado no existe."
MENSAJE_SKU_NO_ENCONTRADO = "No existe ese SKU en el inventario de demostración."
MENSAJE_METODO_NO_PERMITIDO = "El método HTTP no está permitido en esta ruta."
MENSAJE_ERROR_INTERNO = "Ocurrió un error inesperado."
# Bloque 41 (HTTP 503). Textos fijos: no dependen del valor de MODELO ni de ninguna variable sensible.
MENSAJE_NO_DISPONIBLE_REAL = (
    "El motor de interpretación solicitado no está disponible y el respaldo no está permitido."
)
MENSAJE_NO_DISPONIBLE_CONFIG = (
    "La configuración del motor de interpretación no es válida (MODELO o PERMITIR_RESPALDO)."
)
RESPUESTA_CONSULTA_NO_DISPONIBLE = (
    "StockIA no puede interpretar consultas ahora: el motor solicitado no está disponible. No se informa ninguna cantidad."
)
# Texto del campo `respuesta` de POST /consulta en un 500 (se conserva el del Bloque 35).
RESPUESTA_CONSULTA_ERROR_INTERNO = "Ocurrió un error interno al procesar la consulta. Reporta el trace_id."

PROBLEMA_LONGITUD = (
    f"La pregunta no cumple la longitud permitida ({MIN_LARGO_PREGUNTA} a {MAX_LARGO_PREGUNTA} caracteres)."
)
PROBLEMA_VACIA = "La pregunta está vacía o solo contiene espacios."
PROBLEMA_SKU = "El SKU debe tener el formato DEMO-NNN (tres dígitos)."
PROBLEMA_JSON = "El cuerpo no es un JSON válido."
PROBLEMA_CUERPO_AUSENTE = "Falta el cuerpo JSON con el campo 'pregunta'."
PROBLEMA_CUERPO_TIPO = "El cuerpo debe ser un objeto JSON con el campo 'pregunta'."
PROBLEMA_AUSENTE = "Falta el campo obligatorio."
PROBLEMA_TIPO_TEXTO = "El campo debe ser texto."
PROBLEMA_GENERICO = "El valor no cumple el formato esperado."

ESTADO_HTTP: dict[str, int] = {
    "entrada_invalida": 422,
    "no_encontrado": 404,
    "metodo_no_permitido": 405,
    "error_interno": 500,
    "servicio_no_disponible": 503,
}

ESTADO_CONSULTA: dict[str, str] = {
    "entrada_invalida": "error_validacion",
    "servicio_no_disponible": "no_disponible",
}


def mensaje_no_disponible(motivo: str) -> str:
    """Mensaje fijo según el motivo estable de servicio.respaldo (nunca el valor recibido)."""
    return MENSAJE_NO_DISPONIBLE_CONFIG if motivo == "configuracion_invalida" else MENSAJE_NO_DISPONIBLE_REAL


class ErrorAPI(Exception):
    """Error de negocio que una ruta traduce a HTTP con un código y un mensaje estables."""

    def __init__(self, codigo: CodigoError, mensaje: str):
        super().__init__(codigo)
        self.codigo = codigo
        self.mensaje = mensaje


# --- Traducción de errores de validación ---------------------------------------

def _nombre_campo(loc: tuple[Any, ...]) -> str:
    """('body', 'pregunta') -> 'pregunta'; ('path', 'sku') -> 'sku'; ('body',) -> 'cuerpo'."""
    partes = [str(p) for p in loc if p not in ("body", "path", "query", "header", "cookie")]
    return partes[0] if partes else "cuerpo"


def _problema(error: dict[str, Any], campo: str) -> str:
    """Texto fijo según el tipo de error. Solo mira la longitud de `input`, nunca lo copia."""
    tipo = error.get("type", "")
    if tipo == "json_invalid":
        return PROBLEMA_JSON
    if tipo == "missing":
        return PROBLEMA_CUERPO_AUSENTE if campo == "cuerpo" else PROBLEMA_AUSENTE
    if tipo in ("model_attributes_type", "dict_type"):
        return PROBLEMA_CUERPO_TIPO
    if tipo == "string_type":
        return PROBLEMA_TIPO_TEXTO
    if tipo == "string_pattern_mismatch" and campo == "sku":
        return PROBLEMA_SKU
    if tipo == "string_too_short" and campo == "pregunta":
        entrada = error.get("input")
        vacia = isinstance(entrada, str) and not entrada.strip()
        return PROBLEMA_VACIA if vacia else PROBLEMA_LONGITUD
    if tipo == "string_too_long" and campo == "pregunta":
        return PROBLEMA_LONGITUD
    return PROBLEMA_GENERICO


def campos_invalidos(errores: list[dict[str, Any]]) -> list[CampoInvalido]:
    """Lista sin duplicados de campos inválidos, sin valores recibidos."""
    vistos: dict[tuple[str, str], CampoInvalido] = {}
    for e in errores:
        campo = _nombre_campo(tuple(e.get("loc", ())))
        # Un nombre no previsto (enviado por el cliente) no se refleja: se informa como "cuerpo".
        nombre = campo if campo in ("pregunta", "sku", "cuerpo") else "cuerpo"
        problema = _problema(e, nombre)
        vistos.setdefault((nombre, problema), CampoInvalido(campo=nombre, problema=problema))
    return list(vistos.values())


# --- Construcción de respuestas ------------------------------------------------

def _es_consulta(request: Request) -> bool:
    return request.url.path == RUTA_CONSULTA and request.method == "POST"


def respuesta_error(codigo: CodigoError, mensaje: str, campos: list[CampoInvalido] | None = None,
                    headers: dict[str, str] | None = None) -> JSONResponse:
    cuerpo = RespuestaError(codigo=codigo, mensaje=mensaje, campos=campos or None)
    return JSONResponse(status_code=ESTADO_HTTP[codigo], content=cuerpo.model_dump(exclude_none=True),
                        headers=headers)


def respuesta_error_consulta(codigo: CodigoError, trace_id: str, respuesta: str,
                             campos: list[CampoInvalido] | None = None, mensaje: str | None = None) -> JSONResponse:
    estado = ESTADO_CONSULTA.get(codigo, "error_interno")
    mensaje = mensaje or {"entrada_invalida": MENSAJE_ENTRADA_INVALIDA,
                          "servicio_no_disponible": MENSAJE_NO_DISPONIBLE_REAL}.get(codigo, MENSAJE_ERROR_INTERNO)
    cuerpo = ErrorConsulta(estado=estado, trace_id=trace_id, respuesta=respuesta, producto=None,
                           cantidad=None, fuente=None, codigo=codigo, mensaje=mensaje, campos=campos or None)
    contenido = cuerpo.model_dump()
    if contenido["campos"] is None:  # producto/cantidad/fuente siguen en null; solo se omite `campos`
        del contenido["campos"]
    return JSONResponse(status_code=ESTADO_HTTP[codigo], content=contenido)


# --- Manejadores ------------------------------------------------------------------

async def manejar_validacion(request: Request, exc: RequestValidationError) -> JSONResponse:
    campos = campos_invalidos(list(exc.errors()))
    if _es_consulta(request):
        trace_id = nuevo_trace_id()
        logger.info("consulta trace_id=%s estado=error_validacion", trace_id)
        motivo = campos[0].problema if campos else PROBLEMA_GENERICO
        return respuesta_error_consulta("entrada_invalida", trace_id, f"Petición inválida: {motivo}", campos)
    return respuesta_error("entrada_invalida", MENSAJE_ENTRADA_INVALIDA, campos)


async def manejar_http(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    """404 y 405 de enrutamiento de Starlette, con mensajes fijos (no se usa exc.detail)."""
    if exc.status_code == 405:
        return respuesta_error("metodo_no_permitido", MENSAJE_METODO_NO_PERMITIDO, headers=exc.headers)
    if exc.status_code == 404:
        return respuesta_error("no_encontrado", MENSAJE_NO_ENCONTRADO, headers=exc.headers)
    # Ninguna ruta de StockIA lanza otros HTTPException; si ocurre, se trata como error interno.
    logger.error("http estado_inesperado=%s", exc.status_code)
    return respuesta_error("error_interno", MENSAJE_ERROR_INTERNO)


async def manejar_error_api(request: Request, exc: ErrorAPI) -> JSONResponse:
    if exc.codigo == "servicio_no_disponible" and _es_consulta(request):
        # POST /consulta conserva los 6 campos de la ficha también en el 503 (cantidad null, sin fuente).
        trace_id = nuevo_trace_id()
        logger.warning("consulta trace_id=%s estado=no_disponible", trace_id)
        return respuesta_error_consulta(exc.codigo, trace_id, RESPUESTA_CONSULTA_NO_DISPONIBLE, mensaje=exc.mensaje)
    return respuesta_error(exc.codigo, exc.mensaje)


async def manejar_error_interno(request: Request, exc: Exception) -> JSONResponse:
    """500 genérico. Solo se registra el tipo de la excepción, nunca su texto."""
    trace_id = nuevo_trace_id()
    logger.error("http trace_id=%s estado=error_interno tipo=%s", trace_id, type(exc).__name__)
    if _es_consulta(request):
        return respuesta_error_consulta("error_interno", trace_id, RESPUESTA_CONSULTA_ERROR_INTERNO)
    return respuesta_error("error_interno", MENSAJE_ERROR_INTERNO)


def registrar_manejadores(app: FastAPI) -> None:
    app.add_exception_handler(RequestValidationError, manejar_validacion)
    app.add_exception_handler(StarletteHTTPException, manejar_http)
    app.add_exception_handler(ErrorAPI, manejar_error_api)
    app.add_exception_handler(Exception, manejar_error_interno)
