"""Aplicación FastAPI de StockIA (capa HTTP, Bloque 35 / hito H1).

Solo define rutas, documentación OpenAPI, validación y traducción a HTTP.
Las reglas de inventario y la interpretación de preguntas están en servicio.logica.

Ejecutar:  py -m uvicorn servicio.main:app --reload   (desde la raíz, con el entorno virtual activo)
"""

from __future__ import annotations

import logging
from dataclasses import asdict
from typing import Annotated, Any

from fastapi import Body, Depends, FastAPI, Path, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from servicio import VERSION
from servicio.esquemas import (
    MAX_LARGO_PREGUNTA,
    ErrorDetalle,
    PeticionConsulta,
    ProductoDetalle,
    RespuestaConsulta,
    RespuestaSalud,
)
from servicio.logica import ServicioConsulta, crear_servicio_demo, nuevo_trace_id

logger = logging.getLogger("stockia.http")

DESCRIPCION = """
Servicio de consulta de inventario de **StockIA** para microempresas.

**MODO DEMO.** Esta versión usa solo un inventario simulado, de solo lectura, con 20 productos
ficticios (`DEMO-001` a `DEMO-020`), definidos en la sección 4 de `docs/ficha_diseno_funcional.md`.
La interpretación de preguntas es simulada con reglas deterministas: no usa Gemini ni otro modelo,
y no se conecta a inventarios ni bases de datos reales.

Las cantidades salen siempre de la fuente. Si no se identifica un único producto,
el servicio se abstiene (`estado = "abstencion"`, `cantidad = null`).
"""

TAG_CONSULTAS = "Consultas"
TAG_SERVICIO = "Servicio"
TAG_EXTENSION = "Extensión técnica de prueba"

app = FastAPI(
    title="StockIA",
    version=VERSION,
    summary="Consulta de existencias en lenguaje natural (MODO DEMO, datos ficticios).",
    description=DESCRIPCION,
    openapi_tags=[
        {"name": TAG_CONSULTAS, "description": "Ruta principal del MVP (RF-01 a RF-04): `POST /consulta`."},
        {"name": TAG_SERVICIO, "description": "Comprobaciones técnicas auxiliares; no son requisitos del MVP."},
        {"name": TAG_EXTENSION, "description": (
            "Rutas auxiliares para probar la lógica sobre el inventario DEMO. No forman parte del diseño "
            "aprobado en la sección 3 de la ficha ni tienen criterios de aceptación propios."
        )},
    ],
)

_SERVICIO = crear_servicio_demo()


def obtener_servicio() -> ServicioConsulta:
    """Dependencia sustituible: un conector futuro (H2/H3) se inyecta aquí sin cambiar las rutas."""
    return _SERVICIO


@app.middleware("http")
async def cabecera_modo(request: Request, call_next):
    respuesta = await call_next(request)
    respuesta.headers["X-StockIA-Modo"] = "DEMO"
    return respuesta


# --- Errores ------------------------------------------------------------------

def _motivo_validacion(errores: list[dict[str, Any]]) -> str:
    """Explica el error sin repetir el contenido enviado (puede ser largo o sensible)."""
    for e in errores:
        tipo, loc = e.get("type", ""), tuple(e.get("loc", ()))
        if tipo == "json_invalid":
            return "El cuerpo no es un JSON válido."
        if tipo == "missing" and loc == ("body",):
            return "Falta el cuerpo JSON con el campo 'pregunta'."
        if tipo == "missing":
            return "Falta el campo 'pregunta'."
        if tipo == "string_too_short":
            return "La pregunta no puede estar vacía."
        if tipo == "string_too_long":
            return f"La pregunta supera {MAX_LARGO_PREGUNTA} caracteres."
        if tipo == "string_type":
            return "El campo 'pregunta' debe ser texto."
        if tipo in ("model_attributes_type", "dict_type"):
            return "El cuerpo debe ser un objeto JSON con el campo 'pregunta'."
    return "La petición no cumple el esquema."


def _respuesta_error(estado: str, texto: str, trace_id: str, codigo: int) -> JSONResponse:
    cuerpo = RespuestaConsulta(estado=estado, trace_id=trace_id, respuesta=texto,
                               producto=None, cantidad=None, fuente=None)
    return JSONResponse(status_code=codigo, content=cuerpo.model_dump())


@app.exception_handler(RequestValidationError)
async def manejar_validacion(request: Request, exc: RequestValidationError) -> JSONResponse:
    if request.url.path != "/consulta":  # las rutas auxiliares conservan el 422 estándar documentado
        return await request_validation_exception_handler(request, exc)
    trace_id = nuevo_trace_id()
    logger.info("consulta trace_id=%s estado=error_validacion", trace_id)
    return _respuesta_error("error_validacion", f"Petición inválida: {_motivo_validacion(exc.errors())}",
                            trace_id, 422)


# --- Rutas --------------------------------------------------------------------

EJEMPLOS_CONSULTA = {
    "sku_existente": {
        "summary": "SKU existente (DEMO-001)",
        "description": "Devuelve estado 'respondida' y cantidad 12 (CA-01, CA-08).",
        "value": {"pregunta": "¿Cuántas unidades hay del SKU DEMO-001?"},
    },
    "sin_stock": {
        "summary": "Producto sin existencias (DEMO-002)",
        "description": "El producto existe y su cantidad es 0; no es una abstención (CA-09).",
        "value": {"pregunta": "¿Hay stock del SKU DEMO-002?"},
    },
    "sku_inexistente": {
        "summary": "SKU inexistente (DEMO-999)",
        "description": "Abstención con producto, cantidad y fuente en null (CA-07).",
        "value": {"pregunta": "¿Cuántas unidades hay del SKU DEMO-999?"},
    },
    "por_descripcion": {
        "summary": "Búsqueda por descripción (DEMO-003)",
        "description": "Identifica el producto sin SKU ni nombre (CA-05).",
        "value": {"pregunta": "¿Tienen una cadena reforzada de 120 eslabones?"},
    },
    "ambigua": {
        "summary": "Consulta ambigua",
        "description": "Coincide con DEMO-001 y DEMO-005: abstención que pide precisar (CA-12).",
        "value": {"pregunta": "¿Cuántos filtros hay?"},
    },
}


@app.get(
    "/salud",
    response_model=RespuestaSalud,
    tags=[TAG_SERVICIO],
    summary="Estado del servicio",
    description="Comprobación técnica auxiliar. Responde sin Gemini, sin claves y sin credenciales.",
    responses={200: {"description": "El servicio está disponible (JSON)."}},
)
def salud() -> RespuestaSalud:
    return RespuestaSalud(estado="ok", servicio="StockIA", version=VERSION, modo="DEMO")


@app.post(
    "/consulta",
    response_model=RespuestaConsulta,
    tags=[TAG_CONSULTAS],
    summary="Consultar existencias de un producto",
    description=(
        "Recibe una pregunta en lenguaje natural y responde con producto, cantidad y fuente, o con una "
        "abstención explícita si no se identifica un único producto. Siempre devuelve `trace_id` y `estado`. "
        "MODO DEMO: inventario simulado e interpretación por reglas, sin IA."
    ),
    responses={
        200: {"description": "Consulta resuelta: estado 'respondida' o 'abstencion' (JSON)."},
        422: {"model": RespuestaConsulta,
              "description": "Petición inválida: estado 'error_validacion', cantidad null (JSON)."},
        500: {"model": RespuestaConsulta,
              "description": "Error inesperado: estado 'error_interno', cantidad null (JSON)."},
    },
)
def consultar(
    peticion: Annotated[PeticionConsulta, Body(openapi_examples=EJEMPLOS_CONSULTA)],
    servicio: Annotated[ServicioConsulta, Depends(obtener_servicio)],
) -> RespuestaConsulta | JSONResponse:
    trace_id = nuevo_trace_id()
    try:
        resultado = servicio.consultar(peticion.pregunta, trace_id=trace_id)
    except Exception as exc:  # error controlado: nunca se filtra el detalle ni se inventa una cantidad
        logger.error("consulta trace_id=%s estado=error_interno tipo=%s", trace_id, type(exc).__name__)
        return _respuesta_error("error_interno",
                                "Ocurrió un error interno al procesar la consulta. Reporta el trace_id.",
                                trace_id, 500)
    return RespuestaConsulta.model_validate(asdict(resultado))


@app.get(
    "/productos/{sku}",
    response_model=ProductoDetalle,
    tags=[TAG_EXTENSION],
    summary="Obtener un producto DEMO por SKU",
    description=(
        "Extensión técnica de prueba, de solo lectura, sobre el inventario simulado. "
        "No está en el diseño aprobado de la sección 3 ni tiene criterios de aceptación propios."
    ),
    responses={
        200: {"description": "Producto encontrado (JSON)."},
        404: {"model": ErrorDetalle, "description": "El SKU no existe en el inventario de demostración (JSON)."},
    },
)
def obtener_producto(
    sku: Annotated[str, Path(description="SKU del producto, por ejemplo DEMO-002.", examples=["DEMO-002"])],
    servicio: Annotated[ServicioConsulta, Depends(obtener_servicio)],
) -> ProductoDetalle | JSONResponse:
    producto = servicio.obtener_producto(sku)
    if producto is None:
        detalle = ErrorDetalle(detalle="No existe ese SKU en el inventario de demostración.")
        return JSONResponse(status_code=404, content=detalle.model_dump())
    return ProductoDetalle(sku=producto.sku, nombre=producto.nombre, descripcion=producto.descripcion,
                           cantidad=producto.existencias, fuente=servicio.repositorio.fuente)
