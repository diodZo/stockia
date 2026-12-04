"""Verificador de las pruebas parciales de StockIA (Bloque 39).

Cinco controles:

    PAR-1  Plan completo: docs/pruebas_parciales.md existe y tiene la tabla de 7 columnas
           (Componente | Entrada | Salida | Doble de prueba | Archivo | Defecto introducido | Detectado)
           con al menos 4 componentes; cada fila cita su archivo tests/parciales/test_<componente>.py
           y el archivo existe.
    PAR-2  Pruebas suficientes: cada archivo del plan tiene al menos 3 pruebas, al menos una
           test_contrato..., y está vinculado a su componente (nombre test_<componente>.py e importación
           de código real de StockIA: servicio o interfaz_web).
    PAR-3  Aislamiento (análisis estático de tests/parciales/): sin importaciones de red, HTTP, procesos,
           Docker, Uvicorn, TestClient ni Gemini; sin acceso directo a os.environ/getenv (solo monkeypatch);
           sin valores con formato de clave real; conftest.py con un fixture autouse que borra las variables
           y bloquea red y procesos.
    PAR-4  Ejecución: pytest sobre cada archivo de tests/parciales/ por separado; código 0, al menos una
           prueba recolectada y ninguna fallida. Informa el número real de pruebas aprobadas.
    PAR-5  Defectos detectados: cada componente del plan tiene al menos un defecto en
           docs/defectos_parciales.json; se EJECUTAN de nuevo todos en copias temporales
           (verificar_defectos.py) y cada uno debe quedar DETECTADO por el archivo de su componente;
           docs/evidencia_defectos.json debe existir y coincidir, y la columna "Detectado" del plan debe
           decir "sí" solo cuando la ejecución lo confirma.

Uso:
    .\\.venv\\Scripts\\python.exe verificar_parciales.py [--sin-mutaciones]

--sin-mutaciones omite PAR-5 (más rápido): PAR-5 queda NO EJECUTADO y el código de salida no es 0.

Código de salida: 0 solo si PAR-1 a PAR-5 PASAN; 1 si alguno FALLA; 2 si ninguno falla pero alguno
quedó NO EJECUTADO.
"""

from __future__ import annotations

import argparse
import ast
import json
import re
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
sys.path.insert(0, str(RAIZ))

import verificar_defectos as vd  # noqa: E402
from verificar_dockerfile import VALOR_SECRETO  # noqa: E402

PASA, FALLA, NO_EJECUTADO = "PASA", "FALLA", "NO EJECUTADO"
PLAN = Path("docs") / "pruebas_parciales.md"
CARPETA = Path("tests") / "parciales"
COLUMNAS = ["Componente", "Entrada", "Salida", "Doble de prueba", "Archivo", "Defecto introducido", "Detectado"]
MIN_COMPONENTES = 4
MIN_PRUEBAS = 3
MODULOS_PROPIOS = ("servicio", "interfaz_web")
IMPORTS_PROHIBIDOS = ("socket", "http.client", "http.server", "urllib.request", "urllib3", "requests", "httpx",
                      "httpx2", "aiohttp", "subprocess", "multiprocessing", "docker", "uvicorn", "fastapi.testclient",
                      "starlette.testclient", "google", "paramiko", "ftplib", "smtplib")
NOMBRES_PROHIBIDOS = {"TestClient"}
ACCESO_ENTORNO = {"environ", "getenv", "putenv", "unsetenv", "environb"}
TEXTOS_PROHIBIDOS = ("generativelanguage.googleapis.com", "docker run", "docker compose", "uvicorn.run")


@dataclass
class Resultado:
    id: str
    descripcion: str
    estado: str
    detalle: str


@dataclass
class Componente:
    nombre: str
    archivos: list[str]
    defectos_doc: str
    detectado_doc: str


@dataclass
class Contexto:
    raiz: Path
    componentes: list[Componente] = field(default_factory=list)


# --- PAR-1 ----------------------------------------------------------------------------------------------

def _celdas(linea: str) -> list[str]:
    """Celdas de una fila Markdown; una barra escapada (\\|) forma parte del contenido."""
    interior = linea.strip()
    interior = interior[1:] if interior.startswith("|") else interior
    interior = interior[:-1] if interior.endswith("|") and not interior.endswith("\\|") else interior
    return [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", interior)]


def leer_tabla(texto: str) -> tuple[list[str] | None, list[list[str]]]:
    """Busca la tabla cuyo encabezado contiene 'Componente' y 'Detectado'. Devuelve (encabezado, filas)."""
    lineas = texto.splitlines()
    for k, linea in enumerate(lineas):
        if linea.strip().startswith("|") and "Componente" in linea and "Detectado" in linea:
            encabezado = _celdas(linea)
            filas = []
            for siguiente in lineas[k + 2:]:
                if not siguiente.strip().startswith("|"):
                    break
                filas.append(_celdas(siguiente))
            return encabezado, filas
    return None, []


def par1(ctx: Contexto) -> Resultado:
    desc = "Plan completo"
    ruta = ctx.raiz / PLAN
    if not ruta.is_file():
        return Resultado("PAR-1", desc, FALLA, f"no existe {PLAN.as_posix()}")
    encabezado, filas = leer_tabla(ruta.read_text(encoding="utf-8"))
    if encabezado is None:
        return Resultado("PAR-1", desc, FALLA, "no hay una tabla con las columnas Componente ... Detectado")
    if encabezado != COLUMNAS:
        return Resultado("PAR-1", desc, FALLA,
                         f"la tabla tiene {len(encabezado)} columnas ({', '.join(encabezado)}); se exigen 7: {', '.join(COLUMNAS)}")
    problemas = []
    for fila in filas:
        if len(fila) != len(COLUMNAS):
            problemas.append(f"fila con {len(fila)} celdas: '{fila[0][:30]}'")
            continue
        nombre = re.search(r"`([a-z0-9_]+)`", fila[0])
        archivos = re.findall(r"tests/parciales/test_[a-z0-9_]+\.py", fila[4])
        if not nombre:
            problemas.append(f"componente sin nombre entre comillas invertidas: '{fila[0][:30]}'")
            continue
        if not archivos:
            problemas.append(f"{nombre.group(1)}: no cita su archivo tests/parciales/test_<componente>.py")
        faltan = [a for a in archivos if not (ctx.raiz / a).is_file()]
        if faltan:
            problemas.append(f"{nombre.group(1)}: no existe {', '.join(faltan)}")
        ctx.componentes.append(Componente(nombre.group(1), archivos, fila[5], fila[6]))
    if len(ctx.componentes) < MIN_COMPONENTES:
        problemas.append(f"{len(ctx.componentes)} componentes; se exigen al menos {MIN_COMPONENTES}")
    if problemas:
        return Resultado("PAR-1", desc, FALLA, "; ".join(problemas))
    return Resultado("PAR-1", desc, PASA, f"tabla de 7 columnas con {len(ctx.componentes)} componentes; "
                                          f"{sum(len(c.archivos) for c in ctx.componentes)} archivos existentes")


# --- PAR-2 ----------------------------------------------------------------------------------------------

def pruebas_de(arbol: ast.Module) -> list[str]:
    nombres = []
    for nodo in arbol.body:
        if isinstance(nodo, (ast.FunctionDef, ast.AsyncFunctionDef)) and nodo.name.startswith("test"):
            nombres.append(nodo.name)
        elif isinstance(nodo, ast.ClassDef) and nodo.name.startswith("Test"):
            nombres += [m.name for m in nodo.body
                        if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef)) and m.name.startswith("test")]
    return nombres


def importa_codigo_propio(arbol: ast.Module) -> bool:
    for nodo in ast.walk(arbol):
        if isinstance(nodo, ast.ImportFrom) and nodo.module and nodo.module.split(".")[0] in MODULOS_PROPIOS:
            return True
        if isinstance(nodo, ast.Import) and any(a.name.split(".")[0] in MODULOS_PROPIOS for a in nodo.names):
            return True
    return False


def par2(ctx: Contexto) -> Resultado:
    desc = "Pruebas suficientes"
    if not ctx.componentes:
        return Resultado("PAR-2", desc, FALLA, "no hay componentes en el plan (PAR-1)")
    problemas, resumen = [], []
    for comp in ctx.componentes:
        esperado = f"tests/parciales/test_{comp.nombre}.py"
        if esperado not in comp.archivos:
            problemas.append(f"{comp.nombre}: su archivo debería ser {esperado}")
        for archivo in comp.archivos:
            ruta = ctx.raiz / archivo
            if not ruta.is_file():
                continue
            try:
                arbol = ast.parse(ruta.read_text(encoding="utf-8"))
            except SyntaxError:
                problemas.append(f"{archivo}: error de sintaxis")
                continue
            pruebas = pruebas_de(arbol)
            contrato = [p for p in pruebas if p.startswith("test_contrato")]
            if len(pruebas) < MIN_PRUEBAS:
                problemas.append(f"{archivo}: {len(pruebas)} pruebas (mínimo {MIN_PRUEBAS})")
            if not contrato:
                problemas.append(f"{archivo}: sin prueba test_contrato...")
            if not importa_codigo_propio(arbol):
                problemas.append(f"{archivo}: no importa código de StockIA ({' ni '.join(MODULOS_PROPIOS)})")
            resumen.append(f"{comp.nombre} {len(pruebas)} ({len(contrato)} de contrato)")
    if problemas:
        return Resultado("PAR-2", desc, FALLA, "; ".join(problemas))
    return Resultado("PAR-2", desc, PASA, "funciones de prueba por componente: " + ", ".join(resumen))


# --- PAR-3 ----------------------------------------------------------------------------------------------

def problemas_aislamiento(nombre: str, texto: str, es_conftest: bool) -> list[str]:
    problemas = []
    arbol = ast.parse(texto)
    for nodo in ast.walk(arbol):
        modulos = []
        if isinstance(nodo, ast.Import):
            modulos = [a.name for a in nodo.names]
        elif isinstance(nodo, ast.ImportFrom) and nodo.module:
            modulos = [nodo.module] + [f"{nodo.module}.{a.name}" for a in nodo.names]
        for m in modulos:
            if any(m == p or m.startswith(p + ".") for p in IMPORTS_PROHIBIDOS) and not es_conftest:
                problemas.append(f"{nombre}:{nodo.lineno} importa {m}")
        if isinstance(nodo, ast.Name) and nodo.id in NOMBRES_PROHIBIDOS:
            problemas.append(f"{nombre}:{nodo.lineno} usa {nodo.id}")
        if isinstance(nodo, ast.Attribute) and nodo.attr in ACCESO_ENTORNO:
            problemas.append(f"{nombre}:{nodo.lineno} accede al entorno real ({nodo.attr}); usa monkeypatch")
        if isinstance(nodo, ast.Call) and isinstance(nodo.func, ast.Attribute) and nodo.func.attr in ("setenv", "delenv"):
            dueño = nodo.func.value
            if not (isinstance(dueño, ast.Name) and dueño.id == "monkeypatch"):
                problemas.append(f"{nombre}:{nodo.lineno} modifica el entorno sin monkeypatch")
    problemas = list(dict.fromkeys(problemas))
    for n, linea in enumerate(texto.splitlines(), start=1):
        if VALOR_SECRETO.search(linea):
            problemas.append(f"{nombre}:{n} contiene un valor con formato de clave real")
        for prohibido in TEXTOS_PROHIBIDOS:
            if prohibido in linea.lower():
                problemas.append(f"{nombre}:{n} menciona '{prohibido}'")
    return problemas


def par3(ctx: Contexto) -> Resultado:
    desc = "Aislamiento"
    carpeta = ctx.raiz / CARPETA
    archivos = sorted(carpeta.glob("*.py")) if carpeta.is_dir() else []
    if not archivos:
        return Resultado("PAR-3", desc, FALLA, f"no hay archivos en {CARPETA.as_posix()}")
    problemas = []
    conftest = carpeta / "conftest.py"
    if not conftest.is_file():
        problemas.append("falta tests/parciales/conftest.py con el aislamiento automático")
    else:
        texto = conftest.read_text(encoding="utf-8")
        for requisito, descripcion in (("autouse=True", "fixture autouse"), ("delenv", "borrado de variables"),
                                       ("GEMINI_API_KEY", "control de GEMINI_API_KEY"),
                                       ("create_connection", "bloqueo de red"), ("Popen", "bloqueo de procesos")):
            if requisito not in texto:
                problemas.append(f"conftest.py sin {descripcion}")
    for ruta in archivos:
        try:
            problemas += problemas_aislamiento(ruta.name, ruta.read_text(encoding="utf-8"), ruta.name == "conftest.py")
        except SyntaxError:
            problemas.append(f"{ruta.name}: error de sintaxis")
    if problemas:
        return Resultado("PAR-3", desc, FALLA, "; ".join(problemas[:10]) + (f" (+{len(problemas) - 10})" if len(problemas) > 10 else ""))
    return Resultado("PAR-3", desc, PASA,
                     f"{len(archivos)} archivos sin red, HTTP, procesos, Docker, TestClient ni Gemini; entorno solo "
                     "con monkeypatch; conftest autouse borra variables y bloquea red y procesos")


# --- PAR-4 ----------------------------------------------------------------------------------------------

def par4(ctx: Contexto) -> Resultado:
    desc = "Ejecución"
    carpeta = ctx.raiz / CARPETA
    archivos = sorted({a for c in ctx.componentes for a in c.archivos} |
                      {p.relative_to(ctx.raiz).as_posix() for p in carpeta.glob("test_*.py")} if carpeta.is_dir() else set())
    if not archivos:
        return Resultado("PAR-4", desc, FALLA, "no hay archivos de prueba que ejecutar")
    problemas, resumen, total = [], [], 0
    with tempfile.TemporaryDirectory(prefix="stockia-par4-") as tmp:
        for archivo in archivos:
            if not (ctx.raiz / archivo).is_file():
                problemas.append(f"{archivo}: no existe")
                continue
            e = vd.ejecutar_pytest(ctx.raiz, archivo, Path(tmp) / "informe.xml")
            if e.codigo != 0 or e.pruebas == 0 or e.fallidas or e.errores:
                motivo = "0 pruebas recolectadas" if e.pruebas == 0 else f"{e.fallidas} fallidas, {e.errores} errores"
                problemas.append(f"{Path(archivo).name}: código {e.codigo}, {motivo}"
                                 + (f" ({e.detalle_fallos[0][:80]})" if e.detalle_fallos else ""))
            else:
                total += e.aprobadas
                resumen.append(f"{Path(archivo).stem.removeprefix('test_')} {e.aprobadas}")
    if problemas:
        return Resultado("PAR-4", desc, FALLA, "; ".join(problemas))
    return Resultado("PAR-4", desc, PASA, f"{total} pruebas aprobadas en {len(archivos)} archivos: " + ", ".join(resumen))


# --- PAR-5 ----------------------------------------------------------------------------------------------

def par5(ctx: Contexto, ejecutar: bool = True) -> Resultado:
    desc = "Defectos detectados"
    if not ejecutar:
        return Resultado("PAR-5", desc, NO_EJECUTADO, "omitido con --sin-mutaciones: no se puede afirmar la detección")
    if not ctx.componentes:
        return Resultado("PAR-5", desc, FALLA, "no hay componentes en el plan (PAR-1)")
    try:
        catalogo = vd.leer_catalogo(ctx.raiz)
    except (OSError, ValueError) as exc:
        return Resultado("PAR-5", desc, FALLA, f"catálogo de defectos inválido o ausente ({exc})")
    evidencia_ruta = ctx.raiz / vd.EVIDENCIA
    try:
        evidencia = {d["id"]: d for d in json.loads(evidencia_ruta.read_text(encoding="utf-8"))["defectos"]}
    except (OSError, ValueError, KeyError):
        evidencia = None
    vivos = {r["id"]: r for r in vd.ejecutar_catalogo(ctx.raiz, catalogo)}
    problemas, resumen = [], []
    for comp in ctx.componentes:
        propios = [d for d in catalogo if d["componente"] == comp.nombre]
        if not propios:
            problemas.append(f"{comp.nombre}: sin defecto en el catálogo")
            continue
        todos = True
        for d in propios:
            r = vivos[d["id"]]
            if d["prueba"] not in comp.archivos:
                problemas.append(f"{d['id']}: lo debe detectar {' o '.join(comp.archivos)}, no {d['prueba']}")
                todos = False
            if r["resultado"] != vd.DETECTADO:
                problemas.append(f"{d['id']}: {r['resultado']} ({r['motivo']})")
                todos = False
            if not r["original_sin_cambios"]:
                problemas.append(f"{d['id']}: el repositorio original cambió")
                todos = False
            if d["id"] not in comp.defectos_doc:
                problemas.append(f"{comp.nombre}: el plan no documenta {d['id']}")
            if evidencia is not None and (evidencia.get(d["id"], {}).get("resultado") != r["resultado"]):
                problemas.append(f"{d['id']}: la evidencia guardada no coincide con la ejecución actual")
        doc_si = comp.detectado_doc.lower().startswith(("sí", "si"))
        if doc_si != todos:
            problemas.append(f"{comp.nombre}: el plan dice '{comp.detectado_doc[:20]}' y la ejecución dice "
                             f"{'detectado' if todos else 'NO detectado'}")
        resumen.append(f"{comp.nombre} {sum(vivos[d['id']]['resultado'] == vd.DETECTADO for d in propios)}/{len(propios)}")
    if evidencia is None:
        problemas.append(f"no existe evidencia guardada válida ({vd.EVIDENCIA.as_posix()}; usa verificar_defectos.py --catalogo --guardar)")
    if problemas:
        return Resultado("PAR-5", desc, FALLA, "; ".join(problemas))
    return Resultado("PAR-5", desc, PASA, f"{len(vivos)} defectos ejecutados de nuevo en copias temporales, todos "
                                          "DETECTADOS por el archivo de su componente; original intacto: " + ", ".join(resumen))


# --- Ejecución ------------------------------------------------------------------------------------------

def verificar(raiz: Path, mutaciones: bool = True) -> list[Resultado]:
    ctx = Contexto(raiz.resolve())
    return [par1(ctx), par2(ctx), par3(ctx), par4(ctx), par5(ctx, mutaciones)]


def codigo_salida(resultados: list[Resultado]) -> int:
    if any(r.estado == FALLA for r in resultados):
        return 1
    if any(r.estado == NO_EJECUTADO for r in resultados):
        return 2
    return 0


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="Verificador de pruebas parciales de StockIA (PAR-1 a PAR-5).")
    parser.add_argument("--sin-mutaciones", action="store_true", help="omite PAR-5 (queda NO EJECUTADO)")
    args = parser.parse_args(argv)
    print("VERIFICACIÓN DE PRUEBAS PARCIALES — StockIA (Bloque 39)\n")
    resultados = verificar(RAIZ, mutaciones=not args.sin_mutaciones)
    for r in resultados:
        print(f"  [{r.estado:<12}] {r.id} {r.descripcion}: {r.detalle}")
    pasan = sum(r.estado == PASA for r in resultados)
    print(f"\nControles: {pasan} de {len(resultados)} PASA.")
    codigo = codigo_salida(resultados)
    if codigo == 0:
        print("RESULTADO: PAR-1 a PAR-5 PASA. (Esto no aprueba el Gate 3.)")
    elif codigo == 2:
        print("RESULTADO: incompleto; algún control quedó NO EJECUTADO.")
    else:
        print(f"RESULTADO: FALLA ({', '.join(r.id for r in resultados if r.estado == FALLA)})")
    return codigo


if __name__ == "__main__":
    sys.exit(main())
