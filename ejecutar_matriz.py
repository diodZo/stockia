"""Ejecutor de la matriz de pruebas de StockIA (Bloque 42).

Modo predeterminado (en proceso): fastapi.testclient.TestClient sobre servicio.main.app, sin Docker,
Internet, Gemini, .env ni bases de datos. Durante la ejecución, y solo dentro del proceso, se fija
MODELO=simulado y PERMITIR_RESPALDO=0 y se retiran GEMINI_API_KEY y GOOGLE_API_KEY; al terminar se
restauran los valores anteriores (el entorno real no se modifica de forma persistente).

Modo HTTP (--url): cliente httpx2 (requirements-dev.txt) contra un servidor ya iniciado. Solo usa
método, ruta y cuerpo de cada escenario: no necesita conocer la implementación interna.

Evaluación de cada escenario (sin detenerse al primer problema): estado HTTP, textos obligatorios y
prohibidos, estado funcional, producto, nombre, cantidad (0 no es null), fuente, valores null, campos
JSON, campos inválidos de un 422, trace_id y ausencia de cantidades inventadas. Un 200 con la cantidad de
otro repuesto es FALLA. Un error de conexión es un problema de ENTORNO: nunca se convierte en PASA.

La huella (12 caracteres de SHA-256 sobre JSON canónico) describe la DEFINICIÓN de la matriz: entradas,
esperados, tipos y cobertura. No incluye resultados, duraciones, fechas ni hallazgos.

Uso:
    .\\.venv\\Scripts\\python.exe ejecutar_matriz.py
    .\\.venv\\Scripts\\python.exe ejecutar_matriz.py --matriz matriz_pruebas
    .\\.venv\\Scripts\\python.exe ejecutar_matriz.py --url http://127.0.0.1:8099
    .\\.venv\\Scripts\\python.exe ejecutar_matriz.py --escribir
    .\\.venv\\Scripts\\python.exe ejecutar_matriz.py --defectos [--guardar-defectos]

Código de salida: 0 si todos los escenarios PASAN; 1 si alguno FALLA; 2 si ninguno pudo evaluarse
(entorno). Con --defectos: 0 si todos los defectos quedan DETECTADOS por el escenario previsto.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import importlib
import importlib.util
import json
import os
import re
import sys
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Iterator

RAIZ = Path(__file__).resolve().parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

MATRIZ_POR_DEFECTO = "matriz_pruebas"
REGISTRO = Path("docs") / "matriz_pruebas.md"
EVIDENCIA_DEFECTOS = Path("docs") / "evidencias_b42" / "defectos_matriz.json"
PRUEBA_MATRIZ = "tests/test_matriz_ejecucion.py"

TIPOS = ("valido", "invalido", "borde")
CLASIFICACIONES = ("defecto", "expectativa", "limitacion", "entorno")
PASA, FALLA = "PASA", "FALLA"
SIN_CONEXION = "sin conexión"
TIEMPO_ESPERA = 10.0

# Entorno estándar de la matriz académica: motor simulado, sin respaldo y sin clave de IA.
ENTORNO_ESTANDAR = {"MODELO": "simulado", "PERMITIR_RESPALDO": "0"}
VARIABLES_RETIRADAS = ("GEMINI_API_KEY", "GOOGLE_API_KEY")

COMPROBACIONES = ("contiene", "no_contiene", "estado_funcional", "producto", "nombre", "cantidad", "fuente",
                  "campos_json", "campos_invalidos", "trace_id", "sin_cifras_de_unidades")
RE_UNIDADES = re.compile(r"\d+\s+unidad(es)?\b", re.IGNORECASE)


class SinConexion(Exception):
    """El destino no respondió: problema de entorno, no un resultado funcional."""


@dataclass
class Resultado:
    id: str
    tipo: str
    resultado: str
    http: int | str
    duracion_ms: float = 0.0
    motivos: list[str] = field(default_factory=list)
    clasificacion: str | None = None
    estado_hallazgo: str | None = None
    decision: str = ""

    @property
    def aprobado(self) -> bool:
        return self.resultado == PASA


# --- Carga y huella --------------------------------------------------------------------------------------

def cargar(nombre: str = MATRIZ_POR_DEFECTO) -> tuple[list[dict[str, Any]], dict[str, dict[str, str]]]:
    """Carga MATRIZ y HALLAZGOS de un módulo (nombre importable o ruta a un .py)."""
    if nombre.endswith(".py") or os.sep in nombre or "/" in nombre:
        ruta = Path(nombre).resolve()
        spec = importlib.util.spec_from_file_location(f"_matriz_{ruta.stem}", ruta)
        if spec is None or spec.loader is None:
            raise ImportError(f"no se puede cargar {nombre}")
        modulo = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(modulo)
    else:
        modulo = importlib.import_module(nombre)
    matriz = getattr(modulo, "MATRIZ", None)
    if not isinstance(matriz, list):
        raise ValueError(f"{nombre} no define una lista MATRIZ")
    hallazgos = getattr(modulo, "HALLAZGOS", {}) or {}
    return matriz, hallazgos


def huella(matriz: list[dict[str, Any]]) -> str:
    """12 caracteres de SHA-256 sobre la representación JSON canónica de la definición."""
    canonica = json.dumps(matriz, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonica.encode("utf-8")).hexdigest()[:12]


# --- Clientes ----------------------------------------------------------------------------------------------

@contextlib.contextmanager
def entorno_aislado() -> Iterator[None]:
    """Fija el entorno estándar SOLO durante la ejecución en proceso y restaura el anterior."""
    nombres = (*ENTORNO_ESTANDAR, *VARIABLES_RETIRADAS)
    anterior = {n: os.environ.get(n) for n in nombres}
    try:
        for n in VARIABLES_RETIRADAS:
            os.environ.pop(n, None)
        os.environ.update(ENTORNO_ESTANDAR)
        yield
    finally:
        for n, valor in anterior.items():
            if valor is None:
                os.environ.pop(n, None)
            else:
                os.environ[n] = valor


@contextlib.contextmanager
def abrir_cliente(url: str | None = None) -> Iterator[Any]:
    """TestClient en proceso (por defecto, con entorno aislado) o cliente httpx2 contra `url`."""
    if url:
        import httpx2

        with httpx2.Client(base_url=url, timeout=TIEMPO_ESPERA) as cliente:
            yield cliente
        return
    from fastapi.testclient import TestClient

    from servicio.main import app

    with entorno_aislado(), TestClient(app, raise_server_exceptions=False) as cliente:
        yield cliente


def enviar(cliente: Any, peticion: dict[str, Any]) -> tuple[int, Any, str, float]:
    """Envía la petición tal como la define el escenario. Devuelve (http, cuerpo, texto, ms)."""
    kwargs = {"json": peticion["json"]} if "json" in peticion else {}
    inicio = time.perf_counter()
    try:
        r = cliente.request(peticion["metodo"], peticion["ruta"], **kwargs)
    except Exception as exc:  # noqa: BLE001 - cualquier fallo de transporte es de entorno
        raise SinConexion(type(exc).__name__) from None
    ms = (time.perf_counter() - inicio) * 1000
    try:
        cuerpo = r.json()
    except ValueError:
        cuerpo = None
    return r.status_code, cuerpo, r.text, ms


def motor_activo(cliente: Any) -> str:
    """Motor declarado por /salud (Bloque 41); 'desconocido' si no se puede leer."""
    try:
        r = cliente.request("GET", "/salud")
        return str((r.json().get("motor") or {}).get("activo", "desconocido"))
    except Exception:  # noqa: BLE001
        return "desconocido"


# --- Evaluación --------------------------------------------------------------------------------------------

def _igual(observado: Any, esperado: Any) -> bool:
    """Igualdad estricta: 0 no es False ni null, 12 no es '12'."""
    return observado == esperado and type(observado) is type(esperado)


def motivos_de_falla(esperado: dict[str, Any], http: int, cuerpo: Any, texto: str) -> list[str]:
    """Lista de incumplimientos (vacía = PASA). No incluye valores largos ni la pregunta."""
    motivos: list[str] = []
    if http != esperado["estado"]:
        motivos.append(f"HTTP {http}, se esperaba {esperado['estado']}")
    if http >= 500:
        motivos.append(f"error del servidor HTTP {http}")
    datos = cuerpo if isinstance(cuerpo, dict) else None
    if datos is None:
        motivos.append("la respuesta no es un objeto JSON")
        return motivos
    legible = json.dumps(datos, ensure_ascii=False, separators=(",", ":"))

    for fragmento in esperado.get("contiene", []):
        if fragmento not in legible and fragmento not in texto:
            motivos.append(f"falta el texto '{fragmento}'")
    for fragmento in esperado.get("no_contiene", []):
        if fragmento in legible or fragmento in texto:
            motivos.append(f"contiene el texto prohibido '{fragmento}'")

    if "estado_funcional" in esperado and datos.get("estado") != esperado["estado_funcional"]:
        motivos.append(f"estado funcional {datos.get('estado')!r}, se esperaba {esperado['estado_funcional']!r}")

    producto = datos.get("producto")
    if "producto" in esperado:
        if esperado["producto"] is None:
            if producto is not None:
                sku = producto.get("sku") if isinstance(producto, dict) else producto
                motivos.append(f"producto {sku!r}, se esperaba null")
        else:
            sku = producto.get("sku") if isinstance(producto, dict) else None
            if sku != esperado["producto"]:
                motivos.append(f"producto {sku!r}, se esperaba {esperado['producto']!r}")
    if "nombre" in esperado:
        nombre = producto.get("nombre") if isinstance(producto, dict) else None
        if nombre != esperado["nombre"]:
            motivos.append(f"nombre del producto distinto del esperado ({esperado['nombre']!r})")

    if "cantidad" in esperado:
        cantidad = datos.get("cantidad", "ausente")
        if not _igual(cantidad, esperado["cantidad"]):
            extra = ""
            if esperado["cantidad"] is None and isinstance(cantidad, int):
                extra = " (cantidad inventada)"
            elif esperado["cantidad"] == 0 and cantidad is None:
                extra = " (0 convertido en null)"
            motivos.append(f"cantidad {cantidad!r}, se esperaba {esperado['cantidad']!r}{extra}")

    if "fuente" in esperado:
        fuente = datos.get("fuente", "ausente")
        if fuente != esperado["fuente"]:
            motivos.append(f"fuente {fuente!r}, se esperaba {esperado['fuente']!r}")

    for campo, valor in (esperado.get("campos_json") or {}).items():
        if not _igual(datos.get(campo, "ausente"), valor):
            motivos.append(f"{campo} = {datos.get(campo, 'ausente')!r}, se esperaba {valor!r}")

    if "campos_invalidos" in esperado:
        nombres = {c.get("campo") for c in datos.get("campos") or [] if isinstance(c, dict)}
        for campo in esperado["campos_invalidos"]:
            if campo not in nombres:
                motivos.append(f"el error no identifica el campo '{campo}'")

    if esperado.get("trace_id"):
        traza = datos.get("trace_id")
        if not isinstance(traza, str) or not traza.strip():
            motivos.append("trace_id ausente o vacío")

    if esperado.get("sin_cifras_de_unidades"):
        respuesta = datos.get("respuesta")
        if isinstance(respuesta, str) and RE_UNIDADES.search(respuesta):
            motivos.append("la respuesta informa una cantidad ('N unidades') sin haber identificado el producto")
    return motivos


def _hallazgo(resultado: Resultado, hallazgos: dict[str, dict[str, str]]) -> Resultado:
    h = hallazgos.get(resultado.id)
    if h:
        resultado.clasificacion = h.get("clasificacion")
        resultado.estado_hallazgo = h.get("estado")
        resultado.decision = h.get("decision", "")
    return resultado


def ejecutar(matriz: list[dict[str, Any]], cliente: Any,
             hallazgos: dict[str, dict[str, str]] | None = None) -> list[Resultado]:
    """Ejecuta todos los escenarios con un cliente compatible con `.request()`."""
    hallazgos = hallazgos or {}
    resultados = []
    for esc in matriz:
        try:
            http, cuerpo, texto, ms = enviar(cliente, esc["peticion"])
        except SinConexion as exc:
            # Entorno: no hubo ejecución evaluable. Nunca se considera aprobado.
            resultados.append(Resultado(esc["id"], esc["tipo"], FALLA, SIN_CONEXION,
                                        motivos=[f"sin conexión con el servicio ({exc})"], clasificacion="entorno",
                                        estado_hallazgo="abierto",
                                        decision="Resolver el entorno (servicio no disponible) y repetir."))
            continue
        motivos = motivos_de_falla(esc["esperado"], http, cuerpo, texto)
        resultados.append(_hallazgo(Resultado(esc["id"], esc["tipo"], FALLA if motivos else PASA, http,
                                              round(ms, 1), motivos), hallazgos))
    return resultados


def ejecutar_matriz(nombre: str = MATRIZ_POR_DEFECTO, url: str | None = None,
                    fabrica: Callable[[str | None], Any] = abrir_cliente) -> tuple[list[Resultado], str]:
    """Carga la matriz, la ejecuta y devuelve (resultados, motor activo)."""
    matriz, hallazgos = cargar(nombre)
    try:
        with fabrica(url) as cliente:
            motor = motor_activo(cliente)
            return ejecutar(matriz, cliente, hallazgos), motor
    except SinConexion:
        raise
    except Exception as exc:  # noqa: BLE001 - p. ej. el cliente no pudo abrirse
        resultados = ejecutar(matriz, _ClienteCaido(type(exc).__name__), hallazgos)
        return resultados, "desconocido"


class _ClienteCaido:
    def __init__(self, motivo: str):
        self.motivo = motivo

    def request(self, *args, **kwargs):
        raise ConnectionError(self.motivo)


# --- Registro Markdown --------------------------------------------------------------------------------------

def _celda(texto: Any) -> str:
    return str(texto).replace("|", "\\|").replace("\n", " ")


def resumen_peticion(peticion: dict[str, Any], limite: int = 48) -> str:
    """Petición resumida y saneada: método, ruta y la pregunta truncada con su longitud."""
    base = f"{peticion['metodo']} {peticion['ruta']}"
    if "json" not in peticion:
        return base
    cuerpo = peticion["json"]
    if not isinstance(cuerpo, dict):
        return f"{base} · cuerpo {type(cuerpo).__name__}"
    if "pregunta" not in cuerpo:
        return f"{base} · cuerpo sin 'pregunta' (claves: {', '.join(sorted(cuerpo)) or 'ninguna'})"
    pregunta = cuerpo["pregunta"]
    if not isinstance(pregunta, str):
        return f"{base} · pregunta de tipo {type(pregunta).__name__}"
    if not pregunta.strip():
        return f"{base} · pregunta de {len(pregunta)} espacios"
    corta = pregunta if len(pregunta) <= limite else pregunta[:limite] + "…"
    return f"{base} · «{corta}» ({len(pregunta)} car.)"


def resumen_esperado(esperado: dict[str, Any]) -> str:
    partes = [f"HTTP {esperado['estado']}"]
    if "estado_funcional" in esperado:
        partes.append(esperado["estado_funcional"])
    if "campos_json" in esperado:
        partes += [f"{k} {v}" for k, v in esperado["campos_json"].items()]
    if "producto" in esperado:
        partes.append(f"producto {esperado['producto'] or 'null'}")
    if "cantidad" in esperado:
        partes.append(f"cantidad {'null' if esperado['cantidad'] is None else esperado['cantidad']}")
    if "fuente" in esperado:
        partes.append(f"fuente {esperado['fuente'] or 'null'}")
    if "campos_invalidos" in esperado:
        partes.append("campo " + ", ".join(esperado["campos_invalidos"]))
    if esperado.get("sin_cifras_de_unidades"):
        partes.append("sin cantidades inventadas")
    return " · ".join(partes)


ENCABEZADO_TABLA = ["ID", "Tipo", "Escenario", "Petición", "Esperado", "Cubre", "Resultado", "HTTP", "Duración (ms)",
                    "Motivos de falla", "Hallazgo", "Decisión"]

# Criterios de la ficha que una petición HTTP de la matriz no puede demostrar, y su verificador.
FUERA_DE_LA_MATRIZ = {
    "CA-10": "inventario sin cambios tras 20 consultas y OpenAPI sin PUT/PATCH/DELETE: verificar_servicio.py "
             "(ca_10) y tests/test_servicio.py (test_solo_lectura)",
    "CA-14": "tiempo de 10 consultas secuenciales: verificar_servicio.py (ca_14)",
    "CA-15": "20 consultas DEMO-001 a DEMO-020: verificar_servicio.py (ca_15)",
    "CA-16": "logs sin clave ni preguntas: verificar_servicio.py (ca_16) y tests/test_servicio.py (test_logs_sin_pregunta)",
    "CA-17": "instalación limpia cronometrada siguiendo el README: sin verificador automático (comprobación manual pendiente)",
    "CA-18": "20 trace_id distintos: verificar_servicio.py (ca_18) y tests/test_casos_http.py",
}

NOTA_HITOS = ("**Cobertura no es cumplimiento.** Un escenario PASA demuestra que el comportamiento DEMO cumple el "
              "contrato esperado. El requerimiento solo se da por cumplido cuando su hito de la ficha está cerrado: hoy "
              "`verificar_servicio.py` evalúa H1, y H2 a H4 siguen PENDIENTES (fuente persistente, conector y Gemini).")

NOTA_RF03 = ("RF-03 se ejerce con el conector de solo lectura **simulado** (`inventario_simulado`, en memoria). "
             "El conector SQLite descrito en la sección 3 de la ficha no está implementado: la matriz demuestra el "
             "contrato de cantidades y fuente, no el acceso a un origen persistente.")


def registro_de(resultados: list[Resultado], matriz: list[dict[str, Any]], hallazgos: dict[str, dict[str, str]],
                *, fecha: str, modo: str, motor: str, defectos: dict[str, Any] | None = None,
                cumplimiento: dict[str, str] | None = None) -> str:
    """Documento Markdown de la última ejecución (no inventa resultados: solo los recibidos)."""
    por_id = {r.id: r for r in resultados}
    total, aprobados = len(resultados), sum(r.aprobado for r in resultados)
    evaluables = [r for r in resultados if r.http != SIN_CONEXION]
    tipos = {t: sum(e["tipo"] == t for e in matriz) for t in TIPOS}
    h = huella(matriz)
    estado = ("NO EVALUABLE (ningún escenario obtuvo respuesta)" if not evaluables
              else "todos los escenarios PASAN" if aprobados == total else f"{total - aprobados} escenario(s) FALLAN")
    lineas = [
        "# Matriz de pruebas — StockIA (Bloque 42)",
        "",
        "> Registro generado por `ejecutar_matriz.py --escribir` a partir de la última ejecución real. No editar a mano:",
        "> `verificar_matriz.py` compara la huella y los resultados con una nueva ejecución. MODO DEMO, datos ficticios.",
        "",
        f"- Fecha de ejecución: {fecha}",
        f"- Huella de la matriz: {h}",
        f"- Modo: {modo}",
        f"- Motor activo (/salud): {motor}",
        f"- Escenarios: {total} · PASA {aprobados} · FALLA {total - aprobados}",
        f"- Tipos: valido {tipos['valido']} · invalido {tipos['invalido']} · borde {tipos['borde']}",
        f"- Estado: {estado}",
        "",
        "## Escenarios",
        "",
        "| " + " | ".join(ENCABEZADO_TABLA) + " |",
        "|" + "---|" * len(ENCABEZADO_TABLA),
    ]
    for esc in matriz:
        r = por_id.get(esc["id"])
        if r is None:
            continue
        hallazgo = f"{r.clasificacion} ({r.estado_hallazgo or 'sin estado'})" if r.clasificacion else (
            "sin clasificar" if not r.aprobado else "—")
        lineas.append("| " + " | ".join(_celda(c) for c in (
            esc["id"], esc["tipo"], esc["escenario"], resumen_peticion(esc["peticion"]), resumen_esperado(esc["esperado"]),
            ", ".join(esc["cubre"]), r.resultado, r.http, f"{r.duracion_ms:.1f}",
            "; ".join(r.motivos) or "—", hallazgo, r.decision or "—")) + " |")

    lineas += ["", "## Hallazgos", ""]
    if hallazgos:
        lineas += ["| Escenario | Clasificación | Estado | Decisión |", "|---|---|---|---|"]
        for id_, dato in sorted(hallazgos.items()):
            lineas.append(f"| {_celda(id_)} | {_celda(dato.get('clasificacion', ''))} | {_celda(dato.get('estado', ''))} "
                          f"| {_celda(dato.get('decision', ''))} |")
    else:
        lineas.append("Sin hallazgos registrados.")

    lineas += ["", "## Cobertura", ""]
    cobertura: dict[str, list[str]] = {}
    for esc in matriz:
        for ref in esc["cubre"]:
            cobertura.setdefault(ref, []).append(esc["id"])
    cumplimiento = cumplimiento or {}
    lineas += ["| Referencia | Escenarios | PASA | Cumplimiento según hitos de la ficha |", "|---|---|---|---|"]
    for ref in sorted(cobertura, key=_orden_ref):
        ids = cobertura[ref]
        pasan = sum(1 for i in ids if por_id.get(i) and por_id[i].aprobado)
        lineas.append(f"| {ref} | {', '.join(ids)} | {pasan} de {len(ids)} | {cumplimiento.get(ref, '—')} |")
    lineas += ["", NOTA_HITOS, "", NOTA_RF03, "", "Criterios que no se demuestran con una petición de la matriz y su verificador:", ""]
    lineas += [f"- {ca}: {texto}" for ca, texto in FUERA_DE_LA_MATRIZ.items()]

    lineas += ["", "## Defectos intencionales", ""]
    if defectos:
        vigente = defectos.get("huella_matriz") == h
        lineas.append(f"Evidencia `{EVIDENCIA_DEFECTOS.as_posix()}` del {defectos.get('generado', '?')} con la huella "
                      f"{defectos.get('huella_matriz', '?')} ({'vigente' if vigente else 'DESACTUALIZADA: repetir --defectos'}).")
        lineas += ["", "| Defecto | Mutación | Esperado | Resultado | Escenarios que fallan | Original intacto |",
                   "|---|---|---|---|---|---|"]
        for d in defectos.get("defectos", []):
            lineas.append(f"| {_celda(d['id'])} | {_celda(d['descripcion'])} | {_celda(', '.join(d['espera']))} | "
                          f"{_celda(d['resultado'])} | {_celda(', '.join(d.get('fallan', [])) or '—')} | "
                          f"{'sí' if d.get('original_sin_cambios') else 'NO'} |")
    else:
        lineas.append("Sin evidencia de mutaciones: ejecutar `ejecutar_matriz.py --defectos --guardar-defectos`.")
    lineas += ["", "La matriz estándar se ejecuta con `MODELO=simulado` y `PERMITIR_RESPALDO=0`. El 503 deliberado del "
               "Bloque 41 (motor real sin respaldo) se prueba en `tests/parciales/test_respaldo.py` y "
               "`tests/test_respaldo_http.py`, no aquí (MAT-6).", ""]
    return "\n".join(lineas)


def _orden_ref(ref: str) -> tuple[int, int]:
    prefijo, _, numero = ref.partition("-")
    return ({"RF": 0, "RNF": 1, "CA": 2}.get(prefijo, 3), int(numero) if numero.isdigit() else 0)


# --- Defectos intencionales (copias temporales) ---------------------------------------------------------------

DEFECTOS: list[dict[str, Any]] = [
    {"id": "DEF-A", "descripcion": "límite de longitud 500 -> 501", "archivo": "servicio/esquemas.py",
     "original": "MAX_LARGO_PREGUNTA = 500", "reemplazo": "MAX_LARGO_PREGUNTA = 501", "espera": ["MP-06"]},
    {"id": "DEF-B", "descripcion": "sin recorte de espacios en la pregunta", "archivo": "servicio/esquemas.py",
     "original": "strip_whitespace=True", "reemplazo": "strip_whitespace=False", "espera": ["MP-08"]},
    {"id": "DEF-C", "descripcion": "cantidad 0 convertida en null", "archivo": "servicio/logica.py",
     "original": "ProductoRef(p.sku, p.nombre), p.existencias, fuente)",
     "reemplazo": "ProductoRef(p.sku, p.nombre), p.existencias or None, fuente)", "espera": ["MP-02"]},
    {"id": "DEF-D", "descripcion": "fuente de la cantidad cambiada", "archivo": "servicio/logica.py",
     "original": "fuente = self.repositorio.fuente", "reemplazo": 'fuente = "inventario_externo"',
     "espera": ["MP-01", "MP-02"]},
]


def ejecutar_defectos(raiz: Path = RAIZ, defectos: list[dict[str, Any]] | None = None,
                      prueba: str = PRUEBA_MATRIZ) -> list[dict[str, Any]]:
    """Aplica cada defecto en una copia temporal (verificar_defectos.mutar) y comprueba qué escenarios fallan.

    DETECTADO solo si verificar_defectos lo clasifica como DETECTADO (fallas reales, sin errores de
    importación, mismo número de pruebas) Y fallan los escenarios previstos.
    """
    import verificar_defectos as vd

    salida = []
    for d in defectos if defectos is not None else DEFECTOS:
        registro = {k: d[k] for k in ("id", "descripcion", "archivo", "espera")}
        try:
            inf = vd.mutar(raiz, d["archivo"], d["original"], d["reemplazo"], prueba)
        except vd.MutacionRechazada as exc:
            salida.append(registro | {"resultado": vd.INVALIDO, "motivo": f"rechazado: {exc}", "fallan": [],
                                      "original_sin_cambios": True, "sha256_original": ""})
            continue
        fallan = sorted({m for linea in (inf.mutado.detalle_fallos if inf.mutado else [])
                         for m in re.findall(r"MP-\d+", linea)})
        resultado, motivo = inf.resultado, inf.motivo
        if resultado == vd.DETECTADO and not set(d["espera"]) <= set(fallan):
            resultado = vd.NO_DETECTADO
            motivo = f"fallan {', '.join(fallan) or 'ninguno'} pero se esperaba {', '.join(d['espera'])}"
        salida.append(registro | {
            "resultado": resultado, "motivo": motivo, "fallan": fallan,
            "pruebas_base": inf.base.pruebas if inf.base else 0,
            "pruebas_mutado": inf.mutado.pruebas if inf.mutado else 0,
            "original_sin_cambios": inf.original_sin_cambios, "sha256_original": inf.sha256_original})
    return salida


# --- CLI -----------------------------------------------------------------------------------------------------

def imprimir(resultados: list[Resultado], matriz: list[dict[str, Any]], motor: str) -> None:
    print(f"Huella de la matriz: {huella(matriz)} · motor activo: {motor}")
    for r in resultados:
        print(f"  {r.resultado:<5} {r.id} [{r.tipo:<8}] HTTP {r.http} · {r.duracion_ms:.1f} ms"
              + (f" · hallazgo {r.clasificacion} ({r.estado_hallazgo})" if r.clasificacion else ""))
        for m in r.motivos:
            print(f"        - {m}")
    aprobados = sum(r.aprobado for r in resultados)
    print(f"  Resultado: {aprobados} de {len(resultados)} escenarios PASA · {len(resultados) - aprobados} FALLA")


def codigo_salida(resultados: list[Resultado]) -> int:
    if resultados and all(r.http == SIN_CONEXION for r in resultados):
        return 2
    return 0 if all(r.aprobado for r in resultados) else 1


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="Matriz de pruebas de StockIA (Bloque 42).")
    parser.add_argument("--matriz", default=MATRIZ_POR_DEFECTO, help="módulo o archivo .py con MATRIZ")
    parser.add_argument("--url", help="URL base de un servidor StockIA (modo HTTP con httpx2)")
    parser.add_argument("--escribir", action="store_true", help=f"escribe {REGISTRO.as_posix()}")
    parser.add_argument("--registro", type=Path, default=REGISTRO, help="ruta del registro Markdown")
    parser.add_argument("--json", type=Path, help="escribe los resultados en JSON")
    parser.add_argument("--defectos", action="store_true", help="ejecuta los defectos intencionales en copias temporales")
    parser.add_argument("--guardar-defectos", action="store_true", help=f"con --defectos, escribe {EVIDENCIA_DEFECTOS.as_posix()}")
    args = parser.parse_args(argv)

    matriz, hallazgos = cargar(args.matriz)
    if args.defectos:
        print("DEFECTOS INTENCIONALES — matriz de StockIA (Bloque 42) · copias temporales, el original no se modifica\n")
        resultados_d = ejecutar_defectos()
        for d in resultados_d:
            print(f"  [{d['resultado']:<12}] {d['id']} {d['descripcion']} ({d['archivo']}) · espera {', '.join(d['espera'])} · "
                  f"fallan {', '.join(d['fallan']) or 'ninguno'} · original intacto: {'sí' if d['original_sin_cambios'] else 'NO'}")
            print(f"        {d['motivo']}")
        if args.guardar_defectos:
            ruta = RAIZ / EVIDENCIA_DEFECTOS
            ruta.parent.mkdir(parents=True, exist_ok=True)
            documento = {"generado": datetime.now().astimezone().isoformat(timespec="seconds"),
                         "huella_matriz": huella(matriz), "prueba": PRUEBA_MATRIZ, "defectos": resultados_d}
            ruta.write_text(json.dumps(documento, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            print(f"\nEvidencia guardada en {EVIDENCIA_DEFECTOS.as_posix()}")
        detectados = sum(d["resultado"] == "DETECTADO" for d in resultados_d)
        print(f"\nDefectos: {detectados} de {len(resultados_d)} DETECTADOS.")
        return 0 if detectados == len(resultados_d) else 1

    modo = f"HTTP {args.url} (httpx2)" if args.url else (
        "en proceso (TestClient; MODELO=simulado, PERMITIR_RESPALDO=0, sin GEMINI_API_KEY)")
    print(f"MATRIZ DE PRUEBAS — StockIA (Bloque 42) · {modo} · {len(matriz)} escenarios\n")
    resultados, motor = ejecutar_matriz(args.matriz, args.url)
    imprimir(resultados, matriz, motor)
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps({"huella": huella(matriz), "modo": modo, "motor": motor,
                                         "resultados": [asdict(r) for r in resultados]},
                                        ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if args.escribir:
        ruta_def = RAIZ / EVIDENCIA_DEFECTOS
        defectos = json.loads(ruta_def.read_text(encoding="utf-8")) if ruta_def.is_file() else None
        import verificar_matriz as vm  # importación diferida: verificar_matriz importa este módulo

        ruta_ficha = RAIZ / vm.FICHA
        cumplimiento = vm.leer_ficha(ruta_ficha.read_text(encoding="utf-8")).cumplimiento if ruta_ficha.is_file() else {}
        texto = registro_de(resultados, matriz, hallazgos, fecha=datetime.now().astimezone().isoformat(timespec="seconds"),
                            modo=modo, motor=motor, defectos=defectos, cumplimiento=cumplimiento)
        destino = args.registro if args.registro.is_absolute() else RAIZ / args.registro
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text(texto, encoding="utf-8")
        print(f"\nRegistro escrito en {args.registro.as_posix()}")
    return codigo_salida(resultados)


if __name__ == "__main__":
    sys.exit(main())
