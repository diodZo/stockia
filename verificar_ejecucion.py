"""Verificador de la ejecución end-to-end de StockIA (Bloque 40).

    EJE-1  Escenarios completos: >= 10, >= 4 categorías, ids únicos, presencia de "fuera de alcance",
           "error esperado" y "control", claves obligatorias y expectativas válidas frente a la ficha aprobada
           (cantidades de la tabla de datos, 422 para errores, sin cantidad ni fuente en abstenciones, controles
           DEMO-001 / DEMO-002 / DEMO-999).
    EJE-2  Bitácora (docs/bitacora_ajustes.md): tabla de 7 columnas, >= 2 iteraciones completas, "N de M",
           decisiones conservar/descartar, >= 1 mejora conservada que no consista en cambiar expectativas,
           "Antes" encadenado con el estado vigente y cada iteración respaldada por su evidencia ejecutada
           (docs/evidencias_b40/iteracion_<n>.json con el mismo resultado que "Después").
    EJE-3  Servicios disponibles por HTTP real: /salud de la API y de la interfaz, y la página de la interfaz.
    EJE-4  Escenarios cumplidos: todos los escenarios por la INTERFAZ (httpx2 -> proxy -> API); el ejecutor no
           usa TestClient ni la lógica en proceso, y cada respuesta debe indicar que provino de la API.
    EJE-5  Repetibilidad y coherencia: segunda corrida idéntica en lo semántico (sin tiempos ni trace_id),
           mismos datos por la interfaz y por la API, y la última iteración conservada de la bitácora coincide
           con el resultado real sobre el conjunto actual.

Uso:
    .\\.venv\\Scripts\\python.exe verificar_ejecucion.py          (requiere la composición en marcha)

Código de salida: 0 solo si EJE-1 a EJE-5 PASAN; 1 en cualquier otro caso.
"""

from __future__ import annotations

import ast
import importlib.util
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

RAIZ = Path(__file__).resolve().parent
sys.path.insert(0, str(RAIZ))

import ejecutar_escenarios as ee  # noqa: E402
from verificar_parciales import _celdas  # noqa: E402

PASA, FALLA = "PASA", "FALLA"
BITACORA = Path("docs") / "bitacora_ajustes.md"
EVIDENCIAS = Path("docs") / "evidencias_b40"
COLUMNAS = ["Iteración", "Qué falló", "Palanca", "Cambio", "Antes", "Después", "Decisión"]
CATEGORIAS = ("frecuente", "variante", "compuesta", "fuera de alcance", "sin mezcla", "error esperado", "control")
OBLIGATORIAS = ("fuera de alcance", "error esperado", "control")
CLAVES = ("id", "categoria", "descripcion", "pregunta", "estado", "contiene")
RE_NDEM = re.compile(r"^(\d+) de (\d+)$")
RE_CANTIDAD_TEXTO = re.compile(r"(\d+) unidad")
PALABRAS_EXPECTATIVA = ("expectativa", "escenario")
PROHIBIDO_EN_EJECUTOR = ("servicio.logica", "servicio.main", "fastapi.testclient", "starlette.testclient")


@dataclass
class Resultado:
    id: str
    descripcion: str
    estado: str
    detalle: str


# --- EJE-1 --------------------------------------------------------------------------------------------------

def productos_ficha() -> dict[str, int]:
    import ficha_datos

    return {p.sku: p.existencias for p in ficha_datos.leer_ficha().productos}


def problemas_escenarios(escenarios: list[dict], ficha: dict[str, int]) -> list[str]:
    p: list[str] = []
    if len(escenarios) < 10:
        p.append(f"{len(escenarios)} escenarios (mínimo 10)")
    ids = [e.get("id") for e in escenarios]
    duplicados = sorted({i for i in ids if ids.count(i) > 1})
    if duplicados:
        p.append(f"identificadores repetidos: {', '.join(map(str, duplicados))}")
    categorias = {e.get("categoria") for e in escenarios}
    if len(categorias) < 4:
        p.append(f"{len(categorias)} categorías (mínimo 4)")
    for c in OBLIGATORIAS:
        if c not in categorias:
            p.append(f"falta la categoría '{c}'")
    controles = [e for e in escenarios if e.get("categoria") == "control"]
    for e in escenarios:
        eid = e.get("id", "?")
        faltan = [k for k in CLAVES if k not in e]
        if faltan:
            p.append(f"{eid}: faltan claves {', '.join(faltan)}")
            continue
        if e["categoria"] not in CATEGORIAS:
            p.append(f"{eid}: categoría desconocida '{e['categoria']}'")
        if not isinstance(e["contiene"], list) or not e["contiene"] or not all(isinstance(x, str) for x in e["contiene"]):
            p.append(f"{eid}: 'contiene' debe ser una lista no vacía de textos")
        for opcional in ("fuentes", "no_contiene"):
            if opcional in e and not isinstance(e[opcional], list):
                p.append(f"{eid}: '{opcional}' debe ser una lista")
        error = e["categoria"] == "error esperado"
        if error and e["estado"] != 422:
            p.append(f"{eid}: un error de entrada debe esperar HTTP 422 (contrato aprobado), no {e['estado']}")
        if not error and e["estado"] != 200:
            p.append(f"{eid}: POST /consulta responde 200 (respondida o abstención), no {e['estado']}")
        esp = e.get("esperado", {})
        estado = esp.get("estado")
        if estado == "respondida":
            if ficha.get(esp.get("sku")) != esp.get("cantidad") or esp.get("sku") not in ficha:
                p.append(f"{eid}: {esp.get('sku')} con cantidad {esp.get('cantidad')} no coincide con la ficha")
            if not e.get("fuentes"):
                p.append(f"{eid}: una respuesta con cantidad debe declarar su fuente esperada")
        elif estado in ("abstencion", "error_validacion"):
            if esp.get("cantidad") is not None or esp.get("sku") is not None:
                p.append(f"{eid}: una {estado} no puede esperar producto ni cantidad")
            if e.get("fuentes"):
                p.append(f"{eid}: una {estado} no puede esperar fuente")
        else:
            p.append(f"{eid}: 'esperado.estado' inválido ({estado!r})")
        for fragmento in e["contiene"]:
            m = RE_CANTIDAD_TEXTO.search(fragmento)
            if m and int(m.group(1)) != esp.get("cantidad"):
                p.append(f"{eid}: el fragmento '{fragmento}' no coincide con la cantidad esperada")
    cubiertos = {(c.get("esperado", {}).get("sku"), c.get("esperado", {}).get("cantidad")) for c in controles}
    if ("DEMO-001", ficha.get("DEMO-001")) not in cubiertos:
        p.append("los controles no incluyen DEMO-001 con su cantidad de la ficha")
    if ("DEMO-002", 0) not in cubiertos:
        p.append("los controles no incluyen el producto agotado DEMO-002 (respondida con 0)")
    if not any("DEMO-999" in str(c.get("pregunta")) and c.get("esperado", {}).get("estado") == "abstencion"
               for c in controles):
        p.append("los controles no incluyen el SKU inexistente DEMO-999 con abstención")
    return p


def eje1(escenarios: list[dict], ficha: dict[str, int]) -> Resultado:
    desc = "Escenarios completos"
    problemas = problemas_escenarios(escenarios, ficha)
    if problemas:
        return Resultado("EJE-1", desc, FALLA, "; ".join(problemas[:8]) + (f" (+{len(problemas) - 8})" if len(problemas) > 8 else ""))
    categorias = sorted({e["categoria"] for e in escenarios})
    return Resultado("EJE-1", desc, PASA, f"{len(escenarios)} escenarios, {len(categorias)} categorías "
                                          f"({', '.join(categorias)}); expectativas coherentes con la ficha")


# --- EJE-2 --------------------------------------------------------------------------------------------------

@dataclass
class Iteracion:
    numero: str
    celdas: list[str]

    @property
    def antes(self) -> tuple[int, int] | None:
        m = RE_NDEM.match(self.celdas[4])
        return (int(m.group(1)), int(m.group(2))) if m else None

    @property
    def despues(self) -> tuple[int, int] | None:
        m = RE_NDEM.match(self.celdas[5])
        return (int(m.group(1)), int(m.group(2))) if m else None

    @property
    def decision(self) -> str:
        return self.celdas[6].strip().lower()


def leer_bitacora(texto: str) -> tuple[list[str] | None, list[Iteracion]]:
    lineas = texto.splitlines()
    for k, linea in enumerate(lineas):
        if linea.strip().startswith("|") and "Iteración" in linea and "Decisión" in linea:
            filas = []
            for siguiente in lineas[k + 2:]:
                if not siguiente.strip().startswith("|"):
                    break
                celdas = _celdas(siguiente)
                filas.append(Iteracion(celdas[0] if celdas else "", celdas))
            return _celdas(linea), filas
    return None, []


def aprobados_en_evidencia(ruta: Path) -> tuple[int, int] | None:
    try:
        corrida = json.loads(ruta.read_text(encoding="utf-8"))["corridas"][0]
    except (OSError, ValueError, KeyError, IndexError):
        return None
    return sum(1 for r in corrida if r.get("ok")), len(corrida)


def eje2(raiz: Path) -> tuple[Resultado, list[Iteracion]]:
    desc = "Bitácora de ajustes"
    ruta = raiz / BITACORA
    if not ruta.is_file():
        return Resultado("EJE-2", desc, FALLA, f"no existe {BITACORA.as_posix()}"), []
    encabezado, filas = leer_bitacora(ruta.read_text(encoding="utf-8"))
    if encabezado != COLUMNAS:
        return Resultado("EJE-2", desc, FALLA, f"la tabla debe tener exactamente las 7 columnas {', '.join(COLUMNAS)}"
                                               f" (tiene {', '.join(encabezado or ['ninguna'])})"), []
    p: list[str] = []
    if len(filas) < 2:
        p.append(f"{len(filas)} iteraciones (mínimo 2)")
    vigente = None
    linea_base = aprobados_en_evidencia(raiz / EVIDENCIAS / "linea_base_interfaz.json")
    if linea_base is None:
        p.append("falta la evidencia de la línea base (docs/evidencias_b40/linea_base_interfaz.json)")
    vigente = linea_base
    for it in filas:
        n = it.numero or "?"
        if len(it.celdas) != 7 or any(not c.strip() or "PENDIENTE" in c for c in it.celdas):
            p.append(f"iteración {n}: celdas vacías, incompletas o PENDIENTE")
            continue
        if it.antes is None or it.despues is None:
            p.append(f"iteración {n}: Antes/Después deben tener el formato 'N de M'")
            continue
        if it.antes[0] > it.antes[1] or it.despues[0] > it.despues[1]:
            p.append(f"iteración {n}: N mayor que M")
        if it.decision not in ("conservar", "descartar"):
            p.append(f"iteración {n}: decisión '{it.celdas[6]}' no es conservar ni descartar")
        if vigente is not None and it.antes != vigente:
            p.append(f"iteración {n}: Antes {it.celdas[4]} no coincide con el estado vigente {vigente[0]} de {vigente[1]}")
        evidencia = aprobados_en_evidencia(raiz / EVIDENCIAS / f"iteracion_{n}.json")
        if evidencia is None:
            p.append(f"iteración {n}: sin evidencia ejecutada (docs/evidencias_b40/iteracion_{n}.json)")
        elif evidencia != it.despues:
            p.append(f"iteración {n}: Después {it.celdas[5]} no coincide con su evidencia ({evidencia[0]} de {evidencia[1]})")
        if it.decision == "conservar":
            if it.despues[0] < it.antes[0]:
                p.append(f"iteración {n}: se conserva un cambio que empeora el resultado")
            vigente = it.despues
        else:
            vigente = it.antes
    mejoras = [it for it in filas if len(it.celdas) == 7 and it.decision == "conservar" and it.antes and it.despues
               and it.despues[0] > it.antes[0] and it.antes[1] == it.despues[1]]
    reales = [it for it in mejoras if not any(w in (it.celdas[2] + " " + it.celdas[3]).lower() for w in PALABRAS_EXPECTATIVA)]
    if not mejoras:
        p.append("ninguna iteración conservada mejora el resultado sobre el mismo conjunto")
    elif not reales:
        p.append("las mejoras conservadas solo cambian expectativas o escenarios, no el producto")
    if p:
        return Resultado("EJE-2", desc, FALLA, "; ".join(p)), filas
    descartadas = sum(it.decision == "descartar" for it in filas)
    return Resultado("EJE-2", desc, PASA, f"{len(filas)} iteraciones ({len(reales)} mejoras conservadas, {descartadas} "
                                          f"descartadas), encadenadas desde la línea base {linea_base[0]} de {linea_base[1]} "
                                          "y respaldadas por evidencia"), filas


# --- EJE-3 --------------------------------------------------------------------------------------------------

def consultar_http(url: str) -> tuple[int, Any]:
    import httpx2

    r = httpx2.get(url, timeout=5.0)
    try:
        return r.status_code, r.json()
    except ValueError:
        return r.status_code, r.text


def eje3(http: Callable[[str], tuple[int, Any]]) -> Resultado:
    desc = "Servicios disponibles"
    comprobaciones = [
        ("API", f"{ee.DESTINOS['api']['base']}/salud", lambda c: isinstance(c, dict) and c.get("servicio") == "StockIA"
         and c.get("estado") == "ok"),
        ("interfaz", f"{ee.DESTINOS['interfaz']['base']}/salud",
         lambda c: isinstance(c, dict) and c.get("servicio") == "StockIA-interfaz" and c.get("estado") == "ok"),
        ("página", f"{ee.DESTINOS['interfaz']['base']}/", lambda c: 'id="formulario"' in str(c)),
    ]
    p, ok = [], []
    for nombre, url, valido in comprobaciones:
        try:
            estado, cuerpo = http(url)
        except Exception as exc:  # noqa: BLE001
            p.append(f"{nombre} no responde en {url} ({type(exc).__name__})")
            continue
        if estado != 200 or not valido(cuerpo):
            p.append(f"{nombre}: {url} -> HTTP {estado} con contenido no válido")
        else:
            ok.append(f"{nombre} 200")
    if p:
        return Resultado("EJE-3", desc, FALLA, "; ".join(p))
    return Resultado("EJE-3", desc, PASA, "HTTP real: " + ", ".join(ok))


# --- EJE-4 --------------------------------------------------------------------------------------------------

def problemas_ejecutor(texto: str) -> list[str]:
    """El ejecutor E2E no puede sustituir HTTP real por la lógica en proceso ni por TestClient."""
    p = []
    arbol = ast.parse(texto)
    for nodo in ast.walk(arbol):
        modulos = []
        if isinstance(nodo, ast.Import):
            modulos = [a.name for a in nodo.names]
        elif isinstance(nodo, ast.ImportFrom) and nodo.module:
            modulos = [nodo.module]
        for m in modulos:
            if any(m == x or m.startswith(x + ".") for x in PROHIBIDO_EN_EJECUTOR):
                p.append(f"importa {m}: no es una prueba end-to-end")
        if isinstance(nodo, ast.Name) and nodo.id == "TestClient":
            p.append("usa TestClient: no es una prueba end-to-end")
    if "httpx2" not in texto:
        p.append("no usa el cliente HTTP httpx2")
    return p


def eje4(resultados: list[ee.Resultado], texto_ejecutor: str) -> Resultado:
    desc = "Escenarios cumplidos"
    p = problemas_ejecutor(texto_ejecutor)
    fallidos = [r.id for r in resultados if not r.ok]
    sin_api = [r.id for r in resultados if r.origen != "api"]
    aprobados = len(resultados) - len(fallidos)
    if fallidos:
        p.append(f"{aprobados} de {len(resultados)} aprobados; fallan {', '.join(fallidos)}")
    if sin_api:
        p.append(f"respuestas que no provienen de la API a través de la interfaz: {', '.join(sin_api)}")
    if not resultados:
        p.append("no se ejecutó ningún escenario")
    if p:
        return Resultado("EJE-4", desc, FALLA, "; ".join(p))
    ms = sum(r.duracion_ms for r in resultados)
    return Resultado("EJE-4", desc, PASA, f"{aprobados} de {len(resultados)} escenarios por la interfaz "
                                          f"(httpx2 -> proxy -> API), 0 fallidos, {ms:.0f} ms de peticiones")


# --- EJE-5 --------------------------------------------------------------------------------------------------

def semantica(r: ee.Resultado) -> tuple:
    return (r.http, r.estado, r.sku, r.cantidad, r.fuente)


def eje5(primera: list[ee.Resultado], segunda: list[ee.Resultado], api: list[ee.Resultado],
         iteraciones: list[Iteracion], total_escenarios: int) -> Resultado:
    desc = "Repetibilidad y coherencia"
    p = [f"no determinista: {d}" for d in ee.diferencias(primera, segunda)]
    por_api = {r.id: r for r in api}
    distintos = [r.id for r in primera if r.origen == "api" and r.id in por_api and semantica(r) != semantica(por_api[r.id])]
    if distintos:
        p.append(f"la interfaz y la API devuelven datos distintos en {', '.join(distintos)}")
    if len(api) != len(primera):
        p.append("no se ejecutó el mismo conjunto por la API")
    conservadas = [it for it in iteraciones if len(it.celdas) == 7 and it.decision == "conservar" and it.despues]
    real = (sum(r.ok for r in primera), len(primera))
    if not conservadas:
        p.append("no hay iteración conservada con la que comparar el estado final")
    else:
        final = conservadas[-1].despues
        if final[1] != total_escenarios:
            p.append(f"la bitácora mide {final[1]} escenarios y el conjunto actual tiene {total_escenarios}: "
                     "falta una nueva línea base o reevaluación documentada")
        elif final != real:
            p.append(f"la última iteración conservada dice {final[0]} de {final[1]} y la ejecución real da "
                     f"{real[0]} de {real[1]}")
    if p:
        return Resultado("EJE-5", desc, FALLA, "; ".join(p))
    return Resultado("EJE-5", desc, PASA, f"2 corridas idénticas (sin tiempos ni trace_id); interfaz = API en "
                                          f"{len(primera)} escenarios; bitácora final {real[0]} de {real[1]} = ejecución real")


# --- Ejecución ----------------------------------------------------------------------------------------------

def cargar_escenarios(raiz: Path) -> list[dict]:
    spec = importlib.util.spec_from_file_location("escenarios_verificados", raiz / "escenarios.py")
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return list(modulo.ESCENARIOS)


def verificar(raiz: Path = RAIZ, *, escenarios: list[dict] | None = None, ficha: dict[str, int] | None = None,
              ejecutar: Callable[[str], list[ee.Resultado]] | None = None,
              http: Callable[[str], tuple[int, Any]] = consultar_http) -> list[Resultado]:
    escenarios = cargar_escenarios(raiz) if escenarios is None else escenarios
    ficha = productos_ficha() if ficha is None else ficha
    ejecutar = ejecutar or (lambda destino: ee.ejecutar(destino, escenarios=escenarios))
    r1 = eje1(escenarios, ficha)
    r2, iteraciones = eje2(raiz)
    r3 = eje3(http)
    primera = ejecutar("interfaz")
    texto_ejecutor = (raiz / "ejecutar_escenarios.py").read_text(encoding="utf-8")
    r4 = eje4(primera, texto_ejecutor)
    segunda = ejecutar("interfaz")
    api = ejecutar("api")
    r5 = eje5(primera, segunda, api, iteraciones, len(escenarios))
    return [r1, r2, r3, r4, r5]


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    print("VERIFICACIÓN DE LA EJECUCIÓN END-TO-END — StockIA (Bloque 40)\n")
    resultados = verificar()
    for r in resultados:
        print(f"  [{r.estado}] {r.id} {r.descripcion}: {r.detalle}")
    pasan = sum(r.estado == PASA for r in resultados)
    print(f"\nControles: {pasan} de {len(resultados)} PASA.")
    if pasan == len(resultados):
        print("RESULTADO: EJE-1 a EJE-5 PASA. (Esto no aprueba el Gate 3.)")
        return 0
    print(f"RESULTADO: FALLA ({', '.join(r.id for r in resultados if r.estado != PASA)})")
    return 1


if __name__ == "__main__":
    sys.exit(main())
