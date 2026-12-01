"""Verificador del servicio HTTP de StockIA (Bloque 35 / hito H1).

Usa fastapi.testclient.TestClient: no necesita levantar Uvicorn ni accede a la red.

Parte A — Documentación y comprobaciones técnicas:
    /docs, /redoc y /openapi.json; ruta POST /consulta; esquemas con descripciones;
    ejemplos ejecutables y coherentes con la ficha; catálogo DEMO idéntico a la ficha;
    arranque sin claves de IA; importación sin red; separación HTTP / lógica.

Parte B — Criterios de aceptación reales (docs/ficha_diseno_funcional.md, sección 4):
    Las entradas y los valores esperados se leen del texto de cada CA.
    - Criterio de un hito evaluado ahora (H1)      -> PASA o FALLA.
    - Criterio de un hito posterior (H2 a H4)      -> PENDIENTE. Si la comprobación ya se puede
      ejecutar con el inventario DEMO, se ejecuta como verificación preliminar: si falla, FALLA
      (algo ya implementado está roto); si pasa, sigue PENDIENTE hasta cerrar su hito.
    - Criterio sin comprobación posible todavía (Docker) -> PENDIENTE.

Uso (con el entorno virtual activo):
    py verificar_servicio.py

Código de salida: 0 si no hay ninguna comprobación FALLA; 1 en caso contrario.
"""

from __future__ import annotations

import ast
import json
import logging
import os
import re
import subprocess
import sys
import time
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

RAIZ = Path(__file__).resolve().parent
sys.path.insert(0, str(RAIZ))

import ficha_datos as fd  # noqa: E402

PASA, FALLA, PENDIENTE = "PASA", "FALLA", "PENDIENTE"
HITOS_EVALUADOS = {"H1"}  # hito que cierra el Bloque 35
CAMPOS_CONTRATO = {"estado", "trace_id", "respuesta", "producto", "cantidad", "fuente"}
ESTADOS_VALIDOS = {"respondida", "abstencion", "error_validacion", "error_interno"}
RUTAS_PERMITIDAS = {"/salud", "/consulta", "/productos/{sku}"}
# Bloque 36: ErrorDetalle se sustituye por el contrato común de error (RespuestaError, CampoInvalido)
# y por ErrorConsulta (6 campos de la ficha + codigo, mensaje y campos) en los errores de POST /consulta.
MODELOS_STOCKIA = ("PeticionConsulta", "RespuestaConsulta", "ProductoResumen", "RespuestaSalud",
                   "ProductoDetalle", "CampoInvalido", "RespuestaError", "ErrorConsulta")
TERMINOS_PRODUCCION = ("repuestosgl", "mysql", "gemini.googleapis", "generativelanguage")
MODULOS_HTTP = {"fastapi", "starlette", "uvicorn", "httpx", "httpx2"}
VARIABLES_IA = ("GEMINI_API_KEY", "GOOGLE_API_KEY")
SKU_INEXISTENTE_DOCUMENTADO = "DEMO-999"
CLAVE_FICTICIA = "clave-ficticia-de-prueba"
RE_CIFRA_UNIDADES = re.compile(r"\d+\s+unidad", re.IGNORECASE)


@dataclass
class Comprobacion:
    id: str
    requerimientos: str
    hitos: str
    estado: str
    evidencia: str


class Fallo(AssertionError):
    """Una comprobación concreta no se cumple."""


def exigir(condicion: bool, mensaje: str) -> None:
    if not condicion:
        raise Fallo(mensaje)


# --- Contexto de ejecución ----------------------------------------------------

class Contexto:
    def __init__(self, app, ficha: fd.Ficha):
        from fastapi.testclient import TestClient

        from servicio import logica
        from servicio.main import obtener_servicio

        self.app = app
        self.ficha = ficha
        self.logica = logica
        self.obtener_servicio = obtener_servicio
        self.cliente = TestClient(app, raise_server_exceptions=False)

    def consultar(self, pregunta: str):
        r = self.cliente.post("/consulta", json={"pregunta": pregunta})
        try:
            cuerpo = r.json()
        except ValueError:
            cuerpo = None
        return r, cuerpo

    @contextmanager
    def servicio_temporal(self, servicio):
        """Sustituye temporalmente el servicio inyectado (p. ej., inventario modificado o espía)."""
        anterior = self.app.dependency_overrides.get(self.obtener_servicio)
        self.app.dependency_overrides[self.obtener_servicio] = lambda: servicio
        try:
            yield servicio
        finally:
            if anterior is None:
                self.app.dependency_overrides.pop(self.obtener_servicio, None)
            else:
                self.app.dependency_overrides[self.obtener_servicio] = anterior

    def preguntas_por_sku(self, desde: int, hasta: int) -> list[str]:
        return [f"¿Cuántas unidades hay del SKU DEMO-{n:03d}?" for n in range(desde, hasta + 1)]


# --- Expectativas leídas del texto de los criterios ---------------------------

RE_PREGUNTA = re.compile(r'\{"pregunta": "([^"]*)"\}')
RE_HTTP = re.compile(r"HTTP (\d{3})")
RE_ESTADO = re.compile(r'`estado = "(\w+)"`')
RE_SKU = re.compile(r'producto\.sku = "([^"]+)"')
RE_NOMBRE = re.compile(r'producto\.nombre = "([^"]+)"')
RE_CANTIDAD = re.compile(r"`cantidad = (\d+|null)`")
RE_FUENTE = re.compile(r'`fuente = (?:"([^"]+)"|(null))`')


def expectativas(texto: str) -> dict:
    esperado: dict = {}
    if m := RE_HTTP.search(texto):
        esperado["http"] = int(m.group(1))
    if m := RE_ESTADO.search(texto):
        esperado["estado"] = m.group(1)
    if m := RE_SKU.search(texto):
        esperado["sku"] = m.group(1)
    if m := RE_NOMBRE.search(texto):
        esperado["nombre"] = m.group(1)
    if m := RE_CANTIDAD.search(texto):
        esperado["cantidad"] = None if m.group(1) == "null" else int(m.group(1))
    if m := RE_FUENTE.search(texto):
        esperado["fuente"] = None if m.group(2) else m.group(1)
    if "`producto = null`" in texto:
        esperado["producto"] = None
    return esperado


def comprobar_texto_del_criterio(ctx: Contexto, criterio: fd.Criterio) -> list[str]:
    """Ejecuta cada pregunta citada en el criterio y contrasta cada valor esperado citado."""
    preguntas = RE_PREGUNTA.findall(criterio.texto)
    exigir(bool(preguntas), "el criterio no cita ninguna pregunta ejecutable")
    esperado = expectativas(criterio.texto)
    evidencias = []
    for pregunta in preguntas:
        r, b = ctx.consultar(pregunta)
        etiqueta = f"'{pregunta[:45]}'"
        exigir(b is not None, f"{etiqueta}: la respuesta no es JSON")
        if "http" in esperado:
            exigir(r.status_code == esperado["http"], f"{etiqueta}: HTTP {r.status_code}, se esperaba {esperado['http']}")
        if "estado" in esperado:
            exigir(b.get("estado") == esperado["estado"], f"{etiqueta}: estado={b.get('estado')!r}")
        if "sku" in esperado:
            exigir((b.get("producto") or {}).get("sku") == esperado["sku"], f"{etiqueta}: producto={b.get('producto')}")
        if "nombre" in esperado:
            exigir((b.get("producto") or {}).get("nombre") == esperado["nombre"], f"{etiqueta}: nombre distinto")
        if "cantidad" in esperado:
            exigir(b.get("cantidad") == esperado["cantidad"], f"{etiqueta}: cantidad={b.get('cantidad')!r}")
        if "fuente" in esperado:
            exigir(b.get("fuente") == esperado["fuente"], f"{etiqueta}: fuente={b.get('fuente')!r}")
        if "producto" in esperado:
            exigir(b.get("producto") is None, f"{etiqueta}: producto no es null")
        evidencias.append(f"HTTP {r.status_code} estado={b.get('estado')} "
                          f"sku={(b.get('producto') or {}).get('sku')} cantidad={b.get('cantidad')}")
    return evidencias


# --- Comprobaciones por criterio ----------------------------------------------

def ca_01(ctx, c):
    r, b = ctx.consultar(RE_PREGUNTA.findall(c.texto)[0])
    exigir(r.status_code == 200, f"HTTP {r.status_code}")
    exigir(r.headers.get("content-type", "").startswith("application/json"), "Content-Type no es application/json")
    exigir(isinstance(b, dict) and set(b) == CAMPOS_CONTRATO, f"campos={sorted(b or {})}")
    return f"HTTP 200, application/json, campos={sorted(b)}"


def ca_02(ctx, c):
    espia = ServicioEspia(ctx.logica)
    with ctx.servicio_temporal(espia):
        evidencias = comprobar_texto_del_criterio(ctx, c)
        r, b = ctx.consultar("")
    exigir(bool(b.get("trace_id")), "trace_id vacío")
    exigir(espia.llamadas == 0, f"se consultó el inventario {espia.llamadas} veces")
    return "; ".join(evidencias) + "; trace_id presente; 0 lecturas del inventario"


def ca_03(ctx, c):
    sin_campo = ctx.cliente.post("/consulta", json={"texto": "DEMO-001"})
    larga = ctx.cliente.post("/consulta", json={"pregunta": "x" * 501})
    for nombre, r in (("sin 'pregunta'", sin_campo), ("501 caracteres", larga)):
        exigir(r.status_code == 422, f"{nombre}: HTTP {r.status_code}")
        exigir(r.json().get("estado") == "error_validacion", f"{nombre}: estado={r.json().get('estado')!r}")
    return "2 de 2 casos: HTTP 422 y estado=error_validacion"


def ca_generico(ctx, c):
    return "; ".join(comprobar_texto_del_criterio(ctx, c))


def ca_07(ctx, c):
    evidencias = comprobar_texto_del_criterio(ctx, c)
    _, b = ctx.consultar(RE_PREGUNTA.findall(c.texto)[0])
    exigir(SKU_INEXISTENTE_DOCUMENTADO in b["respuesta"] and "no encontr" in b["respuesta"].casefold(),
           "la respuesta no indica que el SKU no se encontró")
    return "; ".join(evidencias) + "; la respuesta indica SKU no encontrado"


def ca_09(ctx, c):
    evidencias = comprobar_texto_del_criterio(ctx, c)
    _, b = ctx.consultar(RE_PREGUNTA.findall(c.texto)[0])
    exigir("0 unidades" in b["respuesta"], "la respuesta no contiene '0 unidades'")
    return "; ".join(evidencias) + "; respuesta contiene '0 unidades'"


def ca_10(ctx, c):
    antes = [(p.sku, p.existencias) for p in ctx.obtener_servicio().repositorio.listar()]
    for pregunta in ctx.preguntas_por_sku(1, 20):
        ctx.consultar(pregunta)
    despues = [(p.sku, p.existencias) for p in ctx.obtener_servicio().repositorio.listar()]
    ficha = [(p.sku, p.existencias) for p in ctx.ficha.productos]
    exigir(antes == despues == ficha, "las existencias cambiaron o no coinciden con la ficha")
    esquema = ctx.cliente.get("/openapi.json").json()
    escritura = [f"{m.upper()} {r}" for r, ops in esquema["paths"].items() for m in ops if m in ("put", "patch", "delete")]
    exigir(not escritura, f"operaciones de escritura: {escritura}")
    return "0 diferencias en 20 productos tras 20 consultas; 0 operaciones PUT/PATCH/DELETE"


def ca_11(ctx, c):
    evidencias = comprobar_texto_del_criterio(ctx, c)
    _, b = ctx.consultar(RE_PREGUNTA.findall(c.texto)[0])
    esperado = expectativas(c.texto)
    exigir(str(esperado["cantidad"]) in b["respuesta"] and esperado["nombre"] in b["respuesta"],
           "la respuesta no contiene la cantidad y el nombre")
    exigir(bool(b.get("fuente")), "fuente vacía")
    return "; ".join(evidencias) + "; respuesta con nombre y cantidad"


def ca_12(ctx, c):
    evidencias = comprobar_texto_del_criterio(ctx, c)
    for pregunta in RE_PREGUNTA.findall(c.texto):
        _, b = ctx.consultar(pregunta)
        texto = b["respuesta"].casefold()
        exigir("precis" in texto and all(t in texto for t in ("sku", "nombre", "descripci")),
               f"'{pregunta}': la respuesta no pide precisar SKU, nombre o descripción")
    return "; ".join(evidencias) + "; ambas piden precisar SKU, nombre o descripción"


def ca_13(ctx, c):
    criterios = {x.id: x for x in ctx.ficha.criterios}
    abstenciones = RE_PREGUNTA.findall(criterios["CA-07"].texto) + RE_PREGUNTA.findall(criterios["CA-12"].texto)
    exigir(len(abstenciones) == 3, f"se esperaban 3 consultas de abstención, hay {len(abstenciones)}")
    for pregunta in abstenciones:
        _, b = ctx.consultar(pregunta)
        exigir(b.get("cantidad") is None, f"'{pregunta}': cantidad={b.get('cantidad')!r}")
        exigir(not RE_CIFRA_UNIDADES.search(b["respuesta"]), f"'{pregunta}': la respuesta cita unidades")
    L = ctx.logica
    modificados = tuple(L.Producto(p.sku, p.nombre, p.descripcion, 7 if p.sku == "DEMO-001" else p.existencias)
                        for p in L.PRODUCTOS_DEMO)
    with ctx.servicio_temporal(L.ServicioConsulta(L.RepositorioMemoria(modificados))):
        _, b = ctx.consultar(RE_PREGUNTA.findall(criterios["CA-08"].texto)[0])
    exigir(b.get("cantidad") == 7, f"con DEMO-001=7 se obtuvo cantidad={b.get('cantidad')!r}")
    return "3 abstenciones con cantidad=null y sin cifras de unidades; inventario modificado -> cantidad=7"


def ca_14(ctx, c):
    tiempos = []
    for pregunta in ctx.preguntas_por_sku(1, 10):
        inicio = time.perf_counter()
        r, _ = ctx.consultar(pregunta)
        tiempos.append(time.perf_counter() - inicio)
        exigir(r.status_code == 200, f"HTTP {r.status_code}")
    rapidas = sum(t <= 5 for t in tiempos)
    exigir(rapidas >= 9, f"{rapidas} de 10 en 5 s o menos")
    return (f"{rapidas} de 10 en <=5 s; máx {max(tiempos) * 1000:.1f} ms "
            f"(medido en proceso con TestClient, no en el entorno de prueba definido)")


def ca_15(ctx, c):
    aciertos = 0
    for producto in ctx.ficha.productos:
        _, b = ctx.consultar(f"¿Cuántas unidades hay del SKU {producto.sku}?")
        if b.get("estado") == "respondida" and b.get("cantidad") == producto.existencias:
            aciertos += 1
    exigir(len(ctx.ficha.productos) == 20, f"la ficha tiene {len(ctx.ficha.productos)} productos")
    exigir(aciertos == 20, f"{aciertos} de 20 cantidades coinciden")
    return "20 de 20 cantidades coinciden con la tabla de la ficha"


def ca_16(ctx, c):
    capturador = CapturaLogs()
    raiz = logging.getLogger("stockia")
    nivel_anterior = raiz.level
    raiz.addHandler(capturador)
    raiz.setLevel(logging.INFO)
    anterior = os.environ.get("GEMINI_API_KEY")
    os.environ["GEMINI_API_KEY"] = CLAVE_FICTICIA
    try:
        preguntas = ctx.preguntas_por_sku(1, 20)
        trazas = [(ctx.consultar(p)[1] or {}) for p in preguntas]
    finally:
        raiz.removeHandler(capturador)
        raiz.setLevel(nivel_anterior)
        if anterior is None:
            os.environ.pop("GEMINI_API_KEY", None)
        else:
            os.environ["GEMINI_API_KEY"] = anterior
    texto = "\n".join(capturador.lineas)
    exigir(CLAVE_FICTICIA not in texto, "la clave aparece en los logs")
    filtradas = [p for p in preguntas if p in texto]
    exigir(not filtradas, f"{len(filtradas)} preguntas completas aparecen en los logs")
    sin_log = [t.get("trace_id") for t in trazas
               if not any(t.get("trace_id", "-") in l and f"estado={t.get('estado')}" in l for l in capturador.lineas)]
    exigir(not sin_log, f"{len(sin_log)} consultas sin línea de log con trace_id y estado")
    return f"{len(capturador.lineas)} líneas de log: 0 claves, 0 preguntas completas, 20 de 20 con trace_id y estado"


def ca_18(ctx, c):
    cuerpos = [ctx.consultar(p)[1] or {} for p in ctx.preguntas_por_sku(1, 20)]
    validos = [b for b in cuerpos if b.get("trace_id") and b.get("estado") in ESTADOS_VALIDOS]
    distintos = {b.get("trace_id") for b in cuerpos}
    exigir(len(validos) == 20, f"{len(validos)} de 20 con trace_id y estado válidos")
    exigir(len(distintos) == 20, f"{len(distintos)} trace_id distintos de 20")
    return "20 de 20 con trace_id y estado válidos; 20 trace_id distintos"


def ca_19(ctx, c):
    criterios = {x.id: x for x in ctx.ficha.criterios}
    respuestas = [ctx.cliente.post("/consulta", json={"pregunta": p})
                  for ca in ("CA-02", "CA-07", "CA-12") for p in RE_PREGUNTA.findall(criterios[ca].texto)]
    respuestas += [ctx.cliente.post("/consulta", json={"texto": "DEMO-001"}),
                   ctx.cliente.post("/consulta", json={"pregunta": "x" * 501})]
    validos = [r for r in respuestas if r.json().get("trace_id") and r.json().get("estado") in ESTADOS_VALIDOS]
    exigir(len(respuestas) == 6, f"se esperaban 6 peticiones negativas, hay {len(respuestas)}")
    exigir(len(validos) == 6, f"{len(validos)} de 6 con trace_id y estado válidos")
    return "6 de 6 respuestas negativas con trace_id y estado válidos"


COMPROBACIONES: dict[str, Callable | None] = {
    "CA-01": ca_01, "CA-02": ca_02, "CA-03": ca_03, "CA-04": ca_generico, "CA-05": ca_generico,
    "CA-06": ca_generico, "CA-07": ca_07, "CA-08": ca_generico, "CA-09": ca_09, "CA-10": ca_10,
    "CA-11": ca_11, "CA-12": ca_12, "CA-13": ca_13, "CA-14": ca_14, "CA-15": ca_15, "CA-16": ca_16,
    "CA-17": None,  # Docker (H4): no se implementa en el Bloque 35
    "CA-18": ca_18, "CA-19": ca_19,
}
MOTIVO_SIN_COMPROBACION = {"CA-17": "requiere Dockerfile y prueba cronometrada desde un clon limpio (hito H4)"}


class ServicioEspia:
    """Servicio que cuenta lecturas del inventario (para CA-02)."""

    def __init__(self, logica):
        self._real = logica.crear_servicio_demo()
        self.llamadas = 0
        self.repositorio = self._real.repositorio

    def consultar(self, pregunta, trace_id=None):
        self.llamadas += 1
        return self._real.consultar(pregunta, trace_id=trace_id)

    def obtener_producto(self, sku):
        self.llamadas += 1
        return self._real.obtener_producto(sku)


class CapturaLogs(logging.Handler):
    def __init__(self):
        super().__init__(logging.DEBUG)
        self.lineas: list[str] = []

    def emit(self, record):
        self.lineas.append(record.getMessage())


def parte_b(ctx: Contexto) -> list[Comprobacion]:
    resultados = []
    ultimo = ctx.ficha.hitos[-1].id if ctx.ficha.hitos else None
    for c in ctx.ficha.criterios:
        hitos = [h for h in ctx.ficha.hitos_de(c.id) if h != ultimo]
        refs, texto_hitos = ", ".join(c.refs), ", ".join(hitos) or "-"
        evaluado = bool(set(hitos) & HITOS_EVALUADOS)
        funcion = COMPROBACIONES.get(c.id)
        if funcion is None:
            motivo = MOTIVO_SIN_COMPROBACION.get(c.id, "sin comprobación implementada")
            resultados.append(Comprobacion(c.id, refs, texto_hitos, PENDIENTE if not evaluado else FALLA, motivo))
            continue
        try:
            evidencia = funcion(ctx, c)
            estado = PASA if evaluado else PENDIENTE
            if not evaluado:
                evidencia = f"preliminar OK con inventario DEMO; se cierra en {texto_hitos}: {evidencia}"
        except Fallo as exc:
            estado, evidencia = FALLA, str(exc)
        except Exception as exc:  # noqa: BLE001 - un error del servicio es un fallo, no un crash del verificador
            estado, evidencia = FALLA, f"error al comprobar: {type(exc).__name__}: {exc}"
        resultados.append(Comprobacion(c.id, refs, texto_hitos, estado, evidencia))
    return resultados


# --- Parte A ------------------------------------------------------------------

def _operaciones(esquema: dict):
    for ruta, ops in esquema.get("paths", {}).items():
        for metodo, op in ops.items():
            yield ruta, metodo, op


def _ref(contenido: dict) -> str | None:
    esquema = contenido.get("application/json", {}).get("schema", {})
    return esquema.get("$ref", "").rsplit("/", 1)[-1] or None


def doc_paginas(ctx):
    docs, redoc = ctx.cliente.get("/docs"), ctx.cliente.get("/redoc")
    exigir(docs.status_code == 200 and "swagger-ui" in docs.text and "/openapi.json" in docs.text,
           f"/docs HTTP {docs.status_code} sin Swagger UI")
    exigir(redoc.status_code == 200 and "redoc" in redoc.text.casefold(), f"/redoc HTTP {redoc.status_code}")
    return "/docs (Swagger UI) y /redoc responden 200 y apuntan a /openapi.json"


def doc_openapi(ctx):
    from servicio import VERSION

    r = ctx.cliente.get("/openapi.json")
    exigir(r.status_code == 200, f"HTTP {r.status_code}")
    esquema = json.loads(r.text)
    exigir(str(esquema.get("openapi", "")).startswith("3."), f"openapi={esquema.get('openapi')}")
    info = esquema.get("info", {})
    exigir(info.get("title") == "StockIA" and info.get("version") == VERSION, f"info={info.get('title')} {info.get('version')}")
    exigir(bool(info.get("description")), "sin descripción del servicio")
    return f"OpenAPI {esquema['openapi']}, título StockIA, versión {VERSION}"


def doc_rutas(ctx):
    esquema = ctx.cliente.get("/openapi.json").json()
    rutas = set(esquema["paths"])
    exigir("post" in esquema["paths"].get("/consulta", {}), "no existe POST /consulta")
    exigir("/consultas" not in rutas, "existe /consultas (la ruta aprobada es singular)")
    exigir(rutas <= RUTAS_PERMITIDAS, f"rutas no previstas: {sorted(rutas - RUTAS_PERMITIDAS)}")
    texto = json.dumps(esquema).casefold()
    hallados = [t for t in TERMINOS_PRODUCCION if t in texto]
    exigir(not hallados, f"referencias de producción: {hallados}")
    return f"rutas: {', '.join(f'{m.upper()} {p}' for p, m, _ in _operaciones(esquema))}; sin rutas de producción"


def doc_operaciones(ctx):
    esquema = ctx.cliente.get("/openapi.json").json()
    for ruta, metodo, op in _operaciones(esquema):
        nombre = f"{metodo.upper()} {ruta}"
        exigir(bool(op.get("summary")) and bool(op.get("description")), f"{nombre}: falta summary o description")
        exigir(bool(op.get("tags")), f"{nombre}: sin tags")
        exigir("application/json" in op["responses"]["200"].get("content", {}), f"{nombre}: 200 sin application/json")
    consulta = esquema["paths"]["/consulta"]["post"]
    exigir(_ref(consulta["requestBody"]["content"]) == "PeticionConsulta", "el cuerpo no es PeticionConsulta")
    esperados = {"200": "RespuestaConsulta", "422": "ErrorConsulta", "500": "ErrorConsulta"}
    for codigo, modelo in esperados.items():
        exigir(_ref(consulta["responses"].get(codigo, {}).get("content", {})) == modelo,
               f"POST /consulta {codigo} no documenta {modelo}")
    return ("todas las operaciones con summary, description, tags y JSON; /consulta: 200 -> RespuestaConsulta, "
            "422/500 -> ErrorConsulta")


def doc_campos(ctx):
    esquemas = ctx.cliente.get("/openapi.json").json()["components"]["schemas"]
    total = 0
    for modelo in MODELOS_STOCKIA:
        exigir(modelo in esquemas, f"no se publica el modelo {modelo}")
        for campo, prop in esquemas[modelo].get("properties", {}).items():
            total += 1
            exigir(bool(prop.get("description", "").strip()), f"{modelo}.{campo} sin descripción")
            exigir(bool(prop.get("examples")), f"{modelo}.{campo} sin ejemplo")
    return f"{len(MODELOS_STOCKIA)} modelos publicados; {total} de {total} campos con descripción y ejemplo"


def doc_ejemplos(ctx):
    from servicio.esquemas import RespuestaConsulta

    esquema = ctx.cliente.get("/openapi.json").json()
    ejemplos = esquema["paths"]["/consulta"]["post"]["requestBody"]["content"]["application/json"].get("examples", {})
    exigir(len(ejemplos) >= 3, f"solo {len(ejemplos)} ejemplos de entrada")
    skus_ficha = {p.sku for p in ctx.ficha.productos}
    for nombre, ej in ejemplos.items():
        pregunta = ej["value"]["pregunta"]
        for sku in fd.RE_SKU.findall(pregunta):
            exigir(sku in skus_ficha or sku == SKU_INEXISTENTE_DOCUMENTADO, f"ejemplo {nombre}: {sku} no está en la ficha")
        r, b = ctx.consultar(pregunta)
        exigir(r.status_code == 200, f"ejemplo {nombre}: HTTP {r.status_code}")
        RespuestaConsulta.model_validate(b)
        if b["estado"] == "respondida":
            p = ctx.ficha.producto(b["producto"]["sku"])
            exigir(p is not None and b["cantidad"] == p.existencias, f"ejemplo {nombre}: cantidad incoherente con la ficha")
    for modelo in ("RespuestaConsulta",):
        for ej in esquema["components"]["schemas"][modelo].get("examples", []):
            if ej.get("producto"):
                p = ctx.ficha.producto(ej["producto"]["sku"])
                exigir(p is not None and p.nombre == ej["producto"]["nombre"] and p.existencias == ej["cantidad"],
                       f"ejemplo de {modelo} incoherente con la ficha")
    return f"{len(ejemplos)} ejemplos de entrada ejecutados (HTTP 200, esquema válido, coherentes con la ficha)"


def tec_catalogo(ctx):
    demo = [(p.sku, p.nombre, p.descripcion, p.existencias) for p in ctx.logica.PRODUCTOS_DEMO]
    ficha = [(p.sku, p.nombre, p.descripcion, p.existencias) for p in ctx.ficha.productos]
    distintos = [d[0] for d, f in zip(demo, ficha) if d != f]
    exigir(len(demo) == len(ficha) == 20, f"DEMO={len(demo)} ficha={len(ficha)} productos")
    exigir(not distintos, f"filas distintas de la ficha: {distintos}")
    exigir(ctx.logica.RepositorioMemoria().obtener(SKU_INEXISTENTE_DOCUMENTADO) is None, "DEMO-999 existe")
    return "20 de 20 productos idénticos a la tabla de la ficha; DEMO-999 no existe"


def _subproceso(codigo: str) -> subprocess.CompletedProcess:
    entorno = {k: v for k, v in os.environ.items() if k not in VARIABLES_IA}
    return subprocess.run([sys.executable, "-c", codigo], cwd=RAIZ, env=entorno,
                          capture_output=True, text=True, timeout=120)


def tec_sin_claves(ctx):
    r = _subproceso(
        "import os; assert not any(os.environ.get(k) for k in ('GEMINI_API_KEY','GOOGLE_API_KEY'))\n"
        "from fastapi.testclient import TestClient\nfrom servicio.main import app\n"
        "r = TestClient(app).get('/salud'); assert r.status_code == 200, r.status_code; print(r.json()['modo'])"
    )
    exigir(r.returncode == 0, f"falló sin claves: {r.stderr.strip().splitlines()[-1:]}")
    return f"sin GEMINI_API_KEY ni GOOGLE_API_KEY: la app importa y /salud responde 200 (modo {r.stdout.strip()})"


def tec_sin_red(ctx):
    r = _subproceso(
        "import socket\n"
        "def bloqueado(*a, **k): raise RuntimeError('conexión de red durante la importación')\n"
        "socket.socket.connect = bloqueado; socket.create_connection = bloqueado; socket.getaddrinfo = bloqueado\n"
        "import servicio.main"
    )
    exigir(r.returncode == 0, f"la importación intentó usar la red: {r.stderr.strip().splitlines()[-1:]}")
    return "import servicio.main con sockets bloqueados: sin intentos de red"


def tec_separacion(ctx):
    arbol = ast.parse((RAIZ / "servicio" / "logica.py").read_text(encoding="utf-8"))
    importados = {a.name.split(".")[0] for n in ast.walk(arbol) if isinstance(n, ast.Import) for a in n.names}
    importados |= {n.module.split(".")[0] for n in ast.walk(arbol) if isinstance(n, ast.ImportFrom) and n.module}
    exigir(not (importados & MODULOS_HTTP), f"logica.py importa {sorted(importados & MODULOS_HTTP)}")
    fuente_logica = (RAIZ / "servicio" / "logica.py").read_text(encoding="utf-8")
    # Identificadores de HTTP, no números sueltos: los datos DEMO contienen "CE-200" o "220 mm".
    exigir(not re.search(r"status_code|HTTPException|JSONResponse|Request\b", fuente_logica),
           "logica.py usa objetos o códigos de estado HTTP")
    arbol_main = ast.parse((RAIZ / "servicio" / "main.py").read_text(encoding="utf-8"))
    desde_logica = {a.name for n in ast.walk(arbol_main) if isinstance(n, ast.ImportFrom)
                    and n.module == "servicio.logica" for a in n.names}
    prohibidos = desde_logica & {"identificar", "normalizar", "palabras_clave", "PRODUCTOS_DEMO", "RepositorioMemoria"}
    exigir(not prohibidos, f"main.py usa directamente reglas o datos de la lógica: {sorted(prohibidos)}")
    return f"logica.py sin {', '.join(sorted(MODULOS_HTTP))} ni códigos HTTP; main.py solo importa {sorted(desde_logica)}"


def tec_error_interno(ctx):
    class ServicioRoto:
        repositorio = None

        def consultar(self, pregunta, trace_id=None):
            raise RuntimeError("fallo simulado")

    capturador, log_http = CapturaLogs(), logging.getLogger("stockia.http")
    log_http.addHandler(capturador)
    propagar, log_http.propagate = log_http.propagate, False  # el error simulado no ensucia la salida
    try:
        with ctx.servicio_temporal(ServicioRoto()):
            r, b = ctx.consultar("¿Cuántas unidades hay del SKU DEMO-001?")
    finally:
        log_http.removeHandler(capturador)
        log_http.propagate = propagar
    exigir(any("estado=error_interno" in l and (b or {}).get("trace_id", "-") in l for l in capturador.lineas),
           "el error interno no quedó registrado con su trace_id")
    exigir(r.status_code == 500 and b and b.get("estado") == "error_interno", f"HTTP {r.status_code} {b}")
    exigir(b.get("cantidad") is None and b.get("trace_id"), "error sin trace_id o con cantidad")
    exigir("fallo simulado" not in b.get("respuesta", ""), "se filtra el detalle interno")
    return "excepción controlada: HTTP 500, estado=error_interno, cantidad=null, sin detalle interno"


PARTE_A = (
    ("A-01", "Swagger UI y ReDoc", doc_paginas),
    ("A-02", "/openapi.json válido", doc_openapi),
    ("A-03", "Rutas: POST /consulta, sin /consultas ni rutas de producción", doc_rutas),
    ("A-04", "Operaciones documentadas y modelos de petición/respuesta", doc_operaciones),
    ("A-05", "Campos de los esquemas con descripción y ejemplo", doc_campos),
    ("A-06", "Ejemplos de entrada ejecutables y coherentes con la ficha", doc_ejemplos),
    ("A-07", "Catálogo DEMO idéntico a la ficha", tec_catalogo),
    ("A-08", "Arranque sin claves de IA", tec_sin_claves),
    ("A-09", "Importación sin llamadas de red", tec_sin_red),
    ("A-10", "Separación entre HTTP y lógica", tec_separacion),
    ("A-11", "Error interno controlado", tec_error_interno),
)


def parte_a(ctx: Contexto) -> list[Comprobacion]:
    resultados = []
    for ident, nombre, funcion in PARTE_A:
        try:
            estado, evidencia = PASA, funcion(ctx)
        except Fallo as exc:
            estado, evidencia = FALLA, str(exc)
        except Exception as exc:  # noqa: BLE001
            estado, evidencia = FALLA, f"error al comprobar: {type(exc).__name__}: {exc}"
        resultados.append(Comprobacion(ident, nombre, "H1", estado, evidencia))
    return resultados


# --- Ejecución ----------------------------------------------------------------

def ejecutar(app=None, ficha: fd.Ficha | None = None) -> tuple[list[Comprobacion], list[Comprobacion]]:
    if app is None:
        from servicio.main import app
    ctx = Contexto(app, ficha or fd.leer_ficha())
    return parte_a(ctx), parte_b(ctx)


def imprimir(a: list[Comprobacion], b: list[Comprobacion]) -> None:
    print("VERIFICACIÓN DEL SERVICIO — StockIA (Bloque 35, hito H1)")
    print("\nParte A — Documentación y comprobaciones técnicas:")
    for r in a:
        print(f"  [{r.estado}] {r.id} {r.requerimientos}\n      {r.evidencia}")
    print("\nParte B — Criterios de aceptación de la ficha (hito evaluado: H1):")
    for r in b:
        print(f"  [{r.estado}] {r.id} ({r.requerimientos}) hitos {r.hitos}\n      {r.evidencia}")
    conteo = {e: sum(r.estado == e for r in b) for e in (PASA, PENDIENTE, FALLA)}
    print(f"\nCriterios: {conteo[PASA]} PASA, {conteo[PENDIENTE]} PENDIENTE, {conteo[FALLA]} FALLA "
          f"(de {len(b)}). Parte A: {sum(r.estado == PASA for r in a)} de {len(a)} PASA.")


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    try:
        import fastapi  # noqa: F401
    except ModuleNotFoundError:
        print("ERROR: FastAPI no está instalado. Activa el entorno virtual (.venv) y ejecuta py verificar_fastapi.py.")
        return 1
    a, b = ejecutar()
    imprimir(a, b)
    fallos = [r for r in a + b if r.estado == FALLA]
    if fallos:
        print(f"RESULTADO: {len(fallos)} comprobaciones FALLAN: {', '.join(r.id for r in fallos)}.")
        return 1
    print("RESULTADO: ninguna comprobación falla. Los criterios PENDIENTE corresponden a hitos posteriores.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
