"""Interfaz web mínima de StockIA (Bloque 38, segundo servicio de Docker Compose).

Propósito ACADÉMICO: demostrar que dos servicios se comunican dentro de una red de Compose.
No añade funciones de negocio: ni autenticación, ni administración, ni ventas, ni movimientos
de inventario. Solo muestra información del inventario FICTICIO que devuelve la API (MODO DEMO).

Comunicación:
    navegador --(mismo origen)--> interfaz:8080  /api/consulta
    interfaz  --(red interna)-->  http://api:8000/consulta      (variable API_URL)

El navegador nunca llama a la API directamente: no puede resolver el nombre interno "api" y así
se evita además cualquier configuración CORS. La interfaz es un pequeño proxy de UNA sola ruta
(POST /consulta); no reenvía otras rutas ni cabeceras del navegador.

No usa Gemini ni ninguna clave: no lee GEMINI_API_KEY.
"""

from __future__ import annotations

import json
import logging
import os
import re
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

VERSION = "0.1.0"
API_URL_POR_DEFECTO = "http://api:8000"
TIEMPO_ESPERA = 5.0
# Bloque 40 (iteración 1): límite de TRANSPORTE del proxy, no regla de negocio. La longitud válida de la
# pregunta (3 a 500, CA-03) la decide la API y su 422; antes este valor era 500 y la interfaz respondía 400.
MAX_LARGO = 10_000
ESTATICO = Path(__file__).resolve().parent / "estatico"

logger = logging.getLogger("stockia.interfaz")

# Entradas que parecen código Python, SQL o comandos de sistema. La API nunca ejecuta el texto
# (solo lo compara con el inventario DEMO); este filtro es una defensa adicional y deja claro
# al usuario que la interfaz solo admite preguntas en lenguaje natural.
PATRONES_CODIGO = (
    ("caracteres de código o de shell", re.compile(r"[`;|<>{}\\]|\$\(|\$\{|&&|--|/\*")),
    ("sintaxis de llamada a función", re.compile(r"[A-Za-z_]\w*\(")),
    ("palabra reservada de Python", re.compile(r"\b(import|from\s+\w+\s+import|exec|eval|lambda|__\w+__|os\.system|subprocess)\b", re.I)),
    ("palabra reservada de SQL", re.compile(r"\b(select|insert|update|delete|drop|alter|truncate|union|grant|revoke)\b", re.I)),
    ("comando de sistema", re.compile(r"\b(rm|sudo|curl|wget|chmod|chown|bash|powershell|cmd\.exe|nc|ncat)\b", re.I)),
)

CABECERAS_SEGURIDAD = {
    "Content-Security-Policy": ("default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
                                "img-src 'self'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"),
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
}


def api_url() -> str:
    """URL base de la API leída en cada petición (lectura diferida)."""
    return os.environ.get("API_URL", API_URL_POR_DEFECTO).strip().rstrip("/") or API_URL_POR_DEFECTO


def motivo_rechazo(pregunta: str) -> str | None:
    """Devuelve el motivo si la pregunta parece código; None si es texto admisible."""
    for motivo, patron in PATRONES_CODIGO:
        if patron.search(pregunta):
            return motivo
    return None


def error(http: int, codigo: str, mensaje: str) -> JSONResponse:
    return JSONResponse(status_code=http, content={"origen": "interfaz", "codigo": codigo, "mensaje": mensaje})


def reenviar_consulta(pregunta: Any) -> tuple[int, Any]:
    """Envía la pregunta a POST {API_URL}/consulta. Devuelve (estado_http, cuerpo_json).

    Lanza ConnectionError si la API no responde o no devuelve JSON.
    """
    datos = json.dumps({"pregunta": pregunta}).encode("utf-8")
    peticion = urllib.request.Request(f"{api_url()}/consulta", data=datos, method="POST",
                                      headers={"Content-Type": "application/json; charset=utf-8",
                                               "Accept": "application/json"})
    try:
        with urllib.request.urlopen(peticion, timeout=TIEMPO_ESPERA) as r:  # noqa: S310 - URL fija de configuración
            estado, cuerpo = r.status, r.read()
    except urllib.error.HTTPError as exc:  # 4xx/5xx de la API: se reenvía su contrato de error
        estado, cuerpo = exc.code, exc.read()
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise ConnectionError(type(exc).__name__) from None
    try:
        return estado, json.loads(cuerpo.decode("utf-8"))
    except ValueError:
        raise ConnectionError("respuesta no JSON") from None


app = FastAPI(title="StockIA — interfaz de demostración", version=VERSION,
              docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware("http")
async def cabeceras(request: Request, call_next):
    respuesta = await call_next(request)
    for nombre, valor in CABECERAS_SEGURIDAD.items():
        respuesta.headers.setdefault(nombre, valor)
    respuesta.headers["X-StockIA-Modo"] = "DEMO"
    return respuesta


@app.exception_handler(StarletteHTTPException)
async def manejar_http(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    if exc.status_code == 405:
        return error(405, "metodo_no_permitido", "El método HTTP no está permitido en esta ruta.")
    return error(404, "no_encontrado", "El recurso solicitado no existe.")


@app.exception_handler(RequestValidationError)
async def manejar_validacion(request: Request, exc: RequestValidationError) -> JSONResponse:
    return error(400, "entrada_rechazada", "La petición debe ser un objeto JSON con el campo 'pregunta'.")


@app.exception_handler(Exception)
async def manejar_error(request: Request, exc: Exception) -> JSONResponse:
    logger.error("interfaz estado=error_interno tipo=%s", type(exc).__name__)
    return error(500, "error_interno", "Ocurrió un error inesperado en la interfaz.")


@app.get("/")
def pagina() -> FileResponse:
    return FileResponse(ESTATICO / "index.html", media_type="text/html; charset=utf-8")


@app.get("/app.js")
def guion() -> FileResponse:
    return FileResponse(ESTATICO / "app.js", media_type="text/javascript; charset=utf-8")


@app.get("/estilos.css")
def estilos() -> FileResponse:
    return FileResponse(ESTATICO / "estilos.css", media_type="text/css; charset=utf-8")


@app.get("/salud")
def salud() -> dict[str, str]:
    """Salud PROPIA de la interfaz (no consulta la API: eso lo decide depends_on y el verificador)."""
    destino = urlsplit(api_url())
    return {"estado": "ok", "servicio": "StockIA-interfaz", "version": VERSION, "modo": "DEMO",
            "api_host": destino.hostname or "-"}


@app.post("/api/consulta")
async def consulta(request: Request) -> JSONResponse:
    try:
        cuerpo = await request.json()
    except ValueError:
        return error(400, "entrada_rechazada", "El cuerpo no es un JSON válido.")
    if not isinstance(cuerpo, dict):
        return error(400, "entrada_rechazada", "El cuerpo debe ser un objeto JSON con el campo 'pregunta'.")
    pregunta = cuerpo.get("pregunta")
    # Bloque 40 (iteración 2): una "pregunta" ausente o no textual se reenvía a la API, que responde 422
    # con su contrato (antes la interfaz respondía 400). El filtro de código solo se aplica al texto.
    if not isinstance(pregunta, str):
        if len(json.dumps(pregunta)) > MAX_LARGO:
            return error(400, "entrada_rechazada", f"La pregunta supera los {MAX_LARGO} caracteres.")
        return _reenviar(pregunta)
    if len(pregunta) > MAX_LARGO:
        return error(400, "entrada_rechazada", f"La pregunta supera los {MAX_LARGO} caracteres.")
    motivo = motivo_rechazo(pregunta)
    if motivo:
        return error(400, "entrada_rechazada",
                     f"Solo se admiten preguntas de inventario en lenguaje natural ({motivo}).")
    return _reenviar(pregunta)


def _reenviar(pregunta: Any) -> JSONResponse:
    try:
        estado, datos = reenviar_consulta(pregunta)
    except ConnectionError as exc:
        logger.warning("interfaz api_no_disponible tipo=%s", exc)
        return error(502, "api_no_disponible", "La API de StockIA no está disponible. Inténtalo más tarde.")
    # Se reenvían el código HTTP y el JSON de la API, que ya siguen el contrato común de errores.
    return JSONResponse(status_code=estado, content=datos, headers={"X-StockIA-Origen": "api"})
