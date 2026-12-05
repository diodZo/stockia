"""Aplicación FastAPI de StockIA (capa HTTP, Bloques 35 y 36 / hito H1).

Solo define rutas, documentación OpenAPI, validación y traducción a HTTP.
Las reglas de inventario y la interpretación de preguntas están en servicio.logica.
El formato común de errores (404, 405, 422 y 500) está en servicio.errores.

Ejecutar:  py -m uvicorn servicio.main:app --reload   (desde la raíz, con el entorno virtual activo)
"""

from __future__ import annotations

import logging
from dataclasses import asdict
from typing import Annotated

from fastapi import Body, Depends, FastAPI, Path, Request
from fastapi.responses import JSONResponse

from servicio import VERSION, config, respaldo
from servicio.errores import (
    MENSAJE_SKU_NO_ENCONTRADO,
    RESPUESTA_CONSULTA_ERROR_INTERNO,
    ErrorAPI,
    mensaje_no_disponible,
    registrar_manejadores,
    respuesta_error_consulta,
)
from servicio.esquemas import (
    PATRON_SKU_DEMO,
    ErrorConsulta,
    ErrorSalud,
    EstadoMotorSalud,
    PeticionConsulta,
    ProductoDetalle,
    RespuestaConsulta,
    RespuestaError,
    RespuestaSalud,
)
from servicio.logica import ServicioConsulta, nuevo_trace_id

logger = logging.getLogger("stockia.http")

DESCRIPCION = """
Servicio de consulta de inventario de **StockIA** para microempresas.

**MODO DEMO.** Esta versión usa solo un inventario simulado, de solo lectura, con 20 productos
ficticios (`DEMO-001` a `DEMO-020`), definidos en la sección 4 de `docs/ficha_diseno_funcional.md`.
La interpretación de preguntas es simulada con reglas deterministas: no usa Gemini ni otro modelo,
y no se conecta a inventarios ni bases de datos reales.

Las cantidades salen siempre de la fuente. Si no se identifica un único producto,
el servicio se abstiene (`estado = "abstencion"`, `cantidad = null`).

**Errores.** Todos los errores comparten el contrato `RespuestaError`: `codigo` estable
(`entrada_invalida` 422, `no_encontrado` 404, `metodo_no_permitido` 405, `error_interno` 500),
`mensaje` y, en los 422, `campos`. Nunca repiten el valor recibido ni el detalle interno.
En `POST /consulta` los errores conservan además los 6 campos del contrato de la ficha (`ErrorConsulta`).

**Motor de interpretación (Bloque 41).** `MODELO=simulado` (por defecto) usa las reglas DEMO. `MODELO=real` pide
el modelo real, que **no está integrado**: sin `PERMITIR_RESPALDO=1` todas las rutas de negocio y `/salud`
responden **503** (`servicio_no_disponible`); con `PERMITIR_RESPALDO=1` atiende el **respaldo** (las mismas reglas
DEMO, declaradas como `respaldo` en `/salud` y en la cabecera `X-StockIA-Motor`). Ningún modo llama a Gemini.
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

def obtener_servicio() -> ServicioConsulta:
    """Dependencia sustituible: un conector futuro (H2/H3) se inyecta aquí sin cambiar las rutas.

    Bloque 41: el motor se elige en CADA petición según MODELO y PERMITIR_RESPALDO (lectura diferida).
    Si el motor solicitado no está disponible y el respaldo no está permitido, la ruta responde 503:
    nunca se sustituye en silencio.
    """
    try:
        return respaldo.crear_servicio()
    except respaldo.MotorNoDisponible as exc:
        raise ErrorAPI("servicio_no_disponible", mensaje_no_disponible(exc.motivo)) from None


def estado_motor_publico(estado: respaldo.EstadoMotor) -> EstadoMotorSalud:
    return EstadoMotorSalud(solicitado=estado.solicitado, activo=estado.activo,
                            respaldo_permitido=estado.respaldo_permitido, respaldo_en_uso=estado.respaldo_en_uso,
                            integracion_disponible=estado.integracion_disponible)


@app.middleware("http")
async def cabecera_modo(request: Request, call_next):
    respuesta = await call_next(request)
    respuesta.headers["X-StockIA-Modo"] = "DEMO"
    # Bloque 41: el motor que atendió (simulado | respaldo | ninguno), visible en toda respuesta.
    respuesta.headers["X-StockIA-Motor"] = respaldo.estado_motor().activo
    return respuesta


registrar_manejadores(app)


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
    description=(
        "Comprobación técnica auxiliar. Responde sin Gemini, sin claves y sin credenciales. Informa el entorno "
        "y si GEMINI_API_KEY está definida ('configurado') o no ('sin clave'), nunca su valor. 'configurado' no "
        "valida la clave ni comprueba la conexión con Gemini. Bloque 41: `motor` declara el modo solicitado y el "
        "activo; con respaldo autorizado `motor.activo` es 'respaldo'. Si el motor solicitado no está disponible "
        "y el respaldo no está permitido responde 503 (el healthcheck de Docker marca el contenedor 'unhealthy')."
    ),
    responses={
        200: {"description": "El servicio está disponible (JSON): motor 'simulado' o 'respaldo'."},
        503: {"model": ErrorSalud,
              "description": "Motor solicitado no disponible y respaldo no permitido: codigo 'servicio_no_disponible'."},
    },
)
def salud() -> RespuestaSalud | JSONResponse:
    # Lectura diferida: el entorno se consulta en cada petición, no al importar el módulo.
    estado = respaldo.estado_motor()
    motor = estado_motor_publico(estado)
    if not estado.operativo:
        cuerpo = ErrorSalud(codigo="servicio_no_disponible", mensaje=mensaje_no_disponible(estado.motivo or ""),
                            motor=motor)
        return JSONResponse(status_code=503, content=cuerpo.model_dump(exclude_none=True))
    return RespuestaSalud(estado="ok", servicio="StockIA", version=VERSION, modo="DEMO",
                          entorno=config.entorno(), modelo=config.estado_modelo(), motor=motor)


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
        422: {"model": ErrorConsulta,
              "description": ("Petición inválida: codigo 'entrada_invalida' con `campos`, estado "
                              "'error_validacion' y cantidad null (JSON).")},
        500: {"model": ErrorConsulta,
              "description": "Error inesperado: codigo y estado 'error_interno', cantidad null (JSON)."},
        503: {"model": ErrorConsulta,
              "description": ("Motor solicitado no disponible y respaldo no permitido: codigo 'servicio_no_disponible', "
                              "estado 'no_disponible', cantidad null (JSON).")},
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
        return respuesta_error_consulta("error_interno", trace_id, RESPUESTA_CONSULTA_ERROR_INTERNO)
    return RespuestaConsulta.model_validate(asdict(resultado))


@app.get(
    "/productos/{sku}",
    response_model=ProductoDetalle,
    tags=[TAG_EXTENSION],
    summary="Obtener un producto DEMO por SKU",
    description=(
        "Extensión técnica de prueba, de solo lectura, sobre el inventario simulado. "
        "No está en el diseño aprobado de la sección 3 ni tiene criterios de aceptación propios. "
        "El SKU debe tener el formato `DEMO-NNN`: `DEMO-ABC` es una petición inválida (422); "
        "`DEMO-999` es válido pero no existe (404); `DEMO-002` existe con 0 unidades (200)."
    ),
    responses={
        200: {"description": "Producto encontrado, incluso con cantidad 0 (JSON)."},
        404: {"model": RespuestaError,
              "description": "SKU con formato válido que no existe en el inventario de demostración: codigo 'no_encontrado'."},
        422: {"model": RespuestaError,
              "description": "SKU mal formado (no cumple DEMO-NNN): codigo 'entrada_invalida' con `campos`."},
        500: {"model": RespuestaError, "description": "Error inesperado: codigo 'error_interno', sin detalle interno."},
        503: {"model": RespuestaError,
              "description": "Motor solicitado no disponible y respaldo no permitido: codigo 'servicio_no_disponible'."},
    },
)
def obtener_producto(
    sku: Annotated[str, Path(description="SKU del producto con formato DEMO-NNN, por ejemplo DEMO-002.",
                             pattern=PATRON_SKU_DEMO, examples=["DEMO-002"])],
    servicio: Annotated[ServicioConsulta, Depends(obtener_servicio)],
) -> ProductoDetalle:
    # El código HTTP lo decide esta capa: la lógica solo informa si el producto existe (None).
    producto = servicio.obtener_producto(sku)
    if producto is None:
        raise ErrorAPI("no_encontrado", MENSAJE_SKU_NO_ENCONTRADO)
    return ProductoDetalle(sku=producto.sku, nombre=producto.nombre, descripcion=producto.descripcion,
                           cantidad=producto.existencias, fuente=servicio.repositorio.fuente)
