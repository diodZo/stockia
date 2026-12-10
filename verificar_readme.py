"""Verificador del README de StockIA (Bloque 44): README-1 a README-8.

    python verificar_readme.py                  las ocho reglas (README-8 ejecuta la suite pytest documentada)
    python verificar_readme.py --sin-pytest     README-1 a README-7; README-8 queda NO EJECUTADA (nunca PASA)

Cada regla devuelve (cumple: bool, evidencia: str). Una línea por regla y el resumen «N de 8 comprobaciones
cumplidas»; código 0 solo si se cumplen las ocho.

    README-1 Secciones     las diez secciones académicas como títulos de nivel 2 con contenido (normalizados sin
                           tildes ni mayúsculas; la descripción bajo el título principal cuenta como Descripción),
                           más «Cómo detener» y «Problemas frecuentes» (ENT-2).
    README-2 Variables     toda variable de .env.example, compose.yaml, servicio/config.py y os.environ en servicio/
                           e interfaz/ figura en «## Configuración» con su nombre exacto y su tipo (secreto o
                           configuración). Nunca se lee .env.
    README-3 Comandos      cada intérprete Python documentado invoca un script versionable existente o un módulo
                           importable; los objetivos de Uvicorn existen y definen `app`; los -r existen. No se ejecuta
                           ningún comando del README.
    README-4 Rutas         enlaces internos y rutas de archivo citadas existen, no están ignoradas por Git y las
                           carpetas contienen archivos versionables. URL, rutas HTTP y JSON no cuentan. Sin
                           referencias verificables, FALLA.
    README-5 Puertos       cada puerto publicado en compose.yaml (servicio, 127.0.0.1:anfitrión → contenedor) está
                           documentado, y ninguna correspondencia documentada contradice a compose.yaml. Las URL
                           internas (http://api:8000) no se comparan con las públicas.
    README-6 Secretos      buscar_secretos.buscar_en_texto sobre el README: sin valores con formato de clave ni
                           asignaciones sensibles. Nunca se imprime lo detectado.
    README-7 Python        la versión menor de la imagen (Dockerfile) aparece en «## Requisitos»; un parche
                           citado coincide; ningún rango declarado la excluye.
    README-8 Pruebas       «## Pruebas» documenta `-m pytest`; se ejecuta ese comando con el intérprete actual
                           (sin shell, sin reinstalar) y PASA solo con código 0 y al menos una prueba aprobada.
"""

from __future__ import annotations

import argparse
import importlib.util
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Callable

RAIZ = Path(__file__).resolve().parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

import buscar_secretos  # noqa: E402
import contar_friccion as cf  # noqa: E402
import verificar_entrega as ve  # noqa: E402

Resultado = tuple[bool, str]
MIN_CONTENIDO = 40
TIEMPO_PYTEST = 900
ENTORNO_RETIRADO = ("GEMINI_API_KEY", "GOOGLE_API_KEY", "PYTHONPATH", "API_URL", "MODELO", "PERMITIR_RESPALDO")
RE_INTERPRETE = re.compile(r"(?:(?<=\s)|^|(?<=[`(]))(?:\.\\\.venv\\Scripts\\python\.exe|\.venv/Scripts/python(?:\.exe)?|"
                           r"\.\./?\.venv[\\/]Scripts[\\/]python\.exe|\.\.\\\.venv\\Scripts\\python\.exe|py|python3?)"
                           r"((?:[ \t]+[^\s`|;#]+)*)")
RE_TIPO_SECRETO = re.compile(r"\bsecreto\b")
RE_TIPO_CONFIG = re.compile(r"\bconfiguracion\b")


# --- Utilidades ---------------------------------------------------------------------------------------------------

def secciones(readme: str) -> dict[str, str]:
    """{título normalizado de nivel 2: contenido}; la descripción bajo el título principal se agrega como 'descripcion'."""
    resultado: dict[str, list[str]] = {}
    actual, en_codigo, inicial = None, False, []
    for linea in readme.splitlines():
        if linea.strip().startswith(("```", "~~~")):
            en_codigo = not en_codigo
        m = None if en_codigo else re.match(r"^##\s+(.+?)\s*#*\s*$", linea)
        if m:
            actual = cf.normalizar(m.group(1))
            resultado.setdefault(actual, [])
            continue
        if actual is None:
            if not linea.startswith("# "):
                inicial.append(linea)
        else:
            resultado[actual].append(linea)
    contenido = {k: "\n".join(v) for k, v in resultado.items()}
    if "descripcion" not in contenido and "descripcion" in cf.secciones_readme(readme):
        contenido["descripcion"] = "\n".join(inicial)
    return contenido


def git_versionados(raiz: Path) -> set[str] | None:
    try:
        r = subprocess.run(["git", "ls-files", "-z"], cwd=raiz, capture_output=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    if r.returncode != 0:
        return None
    return {p for p in r.stdout.decode("utf-8", "replace").split("\0") if p}


def git_ignorado(raiz: Path, rel: str) -> bool:
    try:
        r = subprocess.run(["git", "check-ignore", "-q", "--no-index", rel], cwd=raiz, capture_output=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return False
    return r.returncode == 0


def puertos_compose(texto: str) -> list[tuple[str, str, int, int]]:
    """[(servicio, anfitrión, puerto_anfitrión, puerto_contenedor)] de la sección services de compose.yaml."""
    resultado, en_servicios, servicio, en_puertos = [], False, None, False
    for linea in texto.splitlines():
        if not linea.strip() or linea.lstrip().startswith("#"):
            continue
        sangria = len(linea) - len(linea.lstrip())
        if sangria == 0:
            en_servicios = linea.startswith("services:")
            servicio, en_puertos = None, False
            continue
        if not en_servicios:
            continue
        if sangria == 2 and re.match(r"^\s{2}[\w.-]+:\s*$", linea):
            servicio, en_puertos = linea.strip()[:-1], False
            continue
        if sangria == 4:
            en_puertos = linea.strip() == "ports:"
            continue
        if en_puertos and servicio:
            m = re.match(r"""^\s*-\s*["']?(?:(?P<h>[\d.]+):)?(?P<hp>\d+):(?P<cp>\d+)(?:/\w+)?["']?\s*$""", linea)
            if m:
                resultado.append((servicio, m.group("h") or "0.0.0.0", int(m.group("hp")), int(m.group("cp"))))
    return resultado


def variables_requeridas(raiz: Path) -> dict[str, str]:
    """{variable: origen} de .env.example, compose.yaml, servicio/config.py y os.environ en el código del servicio."""
    vistas: dict[str, str] = {}

    def agregar(nombre: str, origen: str) -> None:
        vistas.setdefault(nombre, origen)

    ejemplo = raiz / ".env.example"
    if ejemplo.is_file():
        for v in ve.variables_env_example(ejemplo.read_text(encoding="utf-8")):
            agregar(v, ".env.example")
    compose = raiz / "compose.yaml"
    if compose.is_file():
        texto = compose.read_text(encoding="utf-8")
        for v in re.findall(r"\$\{([A-Za-z_][A-Za-z0-9_]*)", texto):
            agregar(v, "compose.yaml")
        en_env = False
        for linea in texto.splitlines():
            if re.match(r"^\s{4}environment:\s*$", linea):
                en_env = True
                continue
            if en_env:
                m = re.match(r"^\s{6}([A-Z_][A-Z0-9_]*):", linea)
                if m:
                    agregar(m.group(1), "compose.yaml")
                elif linea.strip() and not linea.lstrip().startswith("#") and not linea.startswith(" " * 6):
                    en_env = False
    config = raiz / "servicio" / "config.py"
    if config.is_file():
        texto = config.read_text(encoding="utf-8")
        for v in re.findall(r'^VARIABLE_\w+\s*=\s*"([A-Z_][A-Z0-9_]*)"', texto, re.M):
            agregar(v, "servicio/config.py")
        for tupla in re.findall(r"^VARIABLES_\w+\s*=\s*\(([^)]*)\)", texto, re.M):
            for v in re.findall(r'"([A-Z_][A-Z0-9_]*)"', tupla):
                agregar(v, "servicio/config.py")
    for carpeta in ("servicio", "interfaz"):
        for archivo in sorted((raiz / carpeta).rglob("*.py")) if (raiz / carpeta).is_dir() else []:
            if "__pycache__" in archivo.parts:
                continue
            for v in re.findall(r"""(?:environ\.get|getenv|environ\[)\(?\s*["']([A-Z_][A-Z0-9_]*)["']""",
                                archivo.read_text(encoding="utf-8", errors="replace")):
                agregar(v, archivo.relative_to(raiz).as_posix())
    return vistas


# --- Reglas ---------------------------------------------------------------------------------------------------------

def readme1_secciones(readme: str) -> Resultado:
    partes = secciones(readme)
    faltan = [s for s in cf.SECCIONES_REQUERIDAS if cf.normalizar(s) not in partes]
    vacias = [s for s in cf.SECCIONES_REQUERIDAS if cf.normalizar(s) in partes
              and len(partes[cf.normalizar(s)].strip()) < MIN_CONTENIDO]
    if faltan or vacias:
        detalle = ([f"faltan: {', '.join(faltan)}"] if faltan else []) + ([f"sin contenido: {', '.join(vacias)}"] if vacias else [])
        return False, "; ".join(detalle)
    return True, (f"{len(cf.SECCIONES_ACADEMICAS)} secciones académicas y {len(cf.SECCIONES_ENTREGA)} de entrega "
                  "como títulos de nivel 2 con contenido")


def readme2_variables(readme: str, raiz: Path = RAIZ) -> Resultado:
    requeridas = variables_requeridas(raiz)
    if not requeridas:
        return False, "no se encontró ninguna variable en .env.example, compose.yaml ni el código"
    config = secciones(readme).get("configuracion", "")
    filas = [l for l in config.splitlines() if l.strip().startswith("|")]
    sin_documentar, sin_tipo = [], []
    for v in requeridas:
        fila = next((l for l in filas if re.search(rf"`{re.escape(v)}`", l.split("|")[1] if l.count("|") > 2 else "")),
                    None)
        if fila is None:
            sin_documentar.append(f"{v} ({requeridas[v]})")
            continue
        celdas = [cf.normalizar(c) for c in fila.split("|")[2:]]
        if not any(RE_TIPO_SECRETO.search(c) or RE_TIPO_CONFIG.search(c) for c in celdas[:1]):
            sin_tipo.append(v)
    if sin_documentar or sin_tipo:
        detalle = ([f"no documentadas en '## Configuración': {', '.join(sin_documentar)}"] if sin_documentar else []) + \
                  ([f"sin tipo (secreto o configuración): {', '.join(sin_tipo)}"] if sin_tipo else [])
        return False, "; ".join(detalle)
    secretos = [v for v in requeridas if RE_TIPO_SECRETO.search(cf.normalizar(
        next(l for l in filas if f"`{v}`" in l.split("|")[1]).split("|")[2]))]
    return True, (f"{len(requeridas)} variables documentadas con su tipo ({', '.join(requeridas)}); "
                  f"secretos: {', '.join(secretos) or 'ninguno'}")


def comandos(readme: str) -> list[list[str]]:
    """Argumentos tras cada intérprete Python citado en bloques de código o en código en línea."""
    fragmentos = []
    en_codigo = False
    for linea in readme.splitlines():
        if linea.strip().startswith(("```", "~~~")):
            en_codigo = not en_codigo
            continue
        if en_codigo:
            fragmentos.append(linea.split(" #", 1)[0])
        else:
            fragmentos += re.findall(r"`([^`]+)`", linea)
    resultado = []
    for f in fragmentos:
        for m in RE_INTERPRETE.finditer(f.strip()):
            argumentos = m.group(1).split()
            if argumentos:
                resultado.append(argumentos)
    return resultado


def _modulo_existe(modulo: str, raiz: Path) -> bool:
    if (raiz / Path(*modulo.split("."))).with_suffix(".py").is_file() or (raiz / Path(*modulo.split("."))).is_dir():
        return True
    try:
        return importlib.util.find_spec(modulo.split(".")[0]) is not None
    except (ImportError, ValueError):
        return False


def _objetivo_uvicorn(objetivo: str, raiz: Path, app_dir: str | None) -> str | None:
    modulo, _, atributo = objetivo.partition(":")
    base = raiz / app_dir if app_dir else raiz
    archivo = (base / Path(*modulo.split("."))).with_suffix(".py")
    if not archivo.is_file():
        return f"objetivo de Uvicorn inexistente: {objetivo}"
    if atributo and not re.search(rf"^{re.escape(atributo)}\s*=", archivo.read_text(encoding="utf-8"), re.M):
        return f"{archivo.relative_to(raiz).as_posix()} no define '{atributo}'"
    return None


def readme3_comandos(readme: str, raiz: Path = RAIZ, versionados: set[str] | None = None,
                     modulo_existe: Callable[[str, Path], bool] = _modulo_existe) -> Resultado:
    lista = comandos(readme)
    if not lista:
        return False, "el README no documenta ningún comando de Python"
    problemas, scripts, modulos = [], set(), set()
    for args in lista:
        i = 0
        while i < len(args) and re.fullmatch(r"-\d(\.\d+)?|-0p?|-[IuBE]", args[i]):
            i += 1
        if i >= len(args):
            continue
        if args[i] == "-c":
            continue
        if args[i] == "-m":
            if i + 1 >= len(args):
                problemas.append("'-m' sin módulo")
                continue
            modulo = args[i + 1]
            if not modulo_existe(modulo, raiz):
                problemas.append(f"módulo inexistente: {modulo}")
                continue
            modulos.add(modulo)
            resto = args[i + 2:]
            if modulo == "uvicorn":
                app_dir = resto[resto.index("--app-dir") + 1] if "--app-dir" in resto[:-1] else None
                objetivos = [a for a in resto if ":" in a and not a.startswith(("-", "http"))]
                for objetivo in objetivos:
                    if (e := _objetivo_uvicorn(objetivo, raiz, app_dir)):
                        problemas.append(e)
            if modulo == "pip" and "-r" in resto[:-1]:
                req = resto[resto.index("-r") + 1]
                if not (raiz / req).is_file():
                    problemas.append(f"archivo de dependencias inexistente: {req}")
            continue
        script = args[i].replace("\\", "/")
        if script.endswith(".py"):
            if not (raiz / script).is_file():
                problemas.append(f"script inexistente: {script}")
            elif versionados is not None and script not in versionados and git_ignorado(raiz, script):
                problemas.append(f"script ignorado por Git: {script}")
            else:
                scripts.add(script)
    problemas = list(dict.fromkeys(problemas))
    if problemas:
        return False, "; ".join(problemas)
    return True, f"{len(lista)} invocaciones de Python: {len(scripts)} scripts existentes y módulos {', '.join(sorted(modulos))}"


def readme4_rutas(readme: str, raiz: Path = RAIZ, versionados: set[str] | None = None,
                  ignorado: Callable[[Path, str], bool] = git_ignorado) -> Resultado:
    refs = ve.referencias(readme)
    if not refs:
        return False, "el README no contiene referencias verificables a archivos o carpetas"
    faltan, ignorados, vacias, pendientes = [], [], [], []
    excluidas = {".git", ".venv", "__pycache__", ".pytest_cache"}
    en_disco = {p.relative_to(raiz).as_posix() for p in raiz.rglob("*")
                if p.is_file() and not excluidas & set(p.relative_to(raiz).parts)}

    def coincide(sufijo: str, conjunto: set[str]) -> list[str]:
        return [v for v in conjunto if v.endswith("/" + sufijo) or f"/{sufijo}/" in f"/{v}"]

    for ref in refs:
        ruta = raiz / ref
        if not ruta.exists():
            # Ruta relativa a una subcarpeta (p. ej. interfaz_web/ dentro de interfaz/ o test_x.py en tests/).
            sufijo = ref.rstrip("/")
            if versionados is not None and coincide(sufijo, versionados):
                continue
            locales = [v for v in coincide(sufijo, en_disco) if not ignorado(raiz, v)]
            if locales:
                if versionados is not None:
                    pendientes.append(ref)
                continue
            faltan.append(ref)
            continue
        if ruta.is_file():
            if ignorado(raiz, ref):
                ignorados.append(ref)
            elif versionados is not None and ref not in versionados:
                pendientes.append(ref)
        elif ruta.is_dir() and versionados is not None:
            prefijo = ref.rstrip("/") + "/"
            if not any(v.startswith(prefijo) for v in versionados):
                if any(not ignorado(raiz, p.relative_to(raiz).as_posix()) for p in ruta.rglob("*") if p.is_file()):
                    pendientes.append(ref)
                else:
                    vacias.append(ref)
    if faltan or ignorados or vacias:
        detalle = ([f"no existen: {', '.join(faltan)}"] if faltan else []) + \
                  ([f"ignorados por Git (no llegarían a un clon): {', '.join(ignorados)}"] if ignorados else []) + \
                  ([f"carpetas sin archivos versionables: {', '.join(vacias)}"] if vacias else [])
        return False, "; ".join(detalle)
    nota = f"; pendientes de commit (versionables, aún no confirmados): {', '.join(pendientes)}" if pendientes else ""
    return True, f"{len(refs)} referencias existentes y no ignoradas por Git{nota}"


def mapeos_documentados(readme: str, servicios: set[str]) -> list[tuple[str | None, int, int]]:
    """Correspondencias anfitrión→contenedor que afirma el README: «127.0.0.1:H->C» y filas de tabla con un
    servicio de Compose entre comillas invertidas, «127.0.0.1:H» y un puerto de contenedor `C`."""
    resultado = []
    for h, c in re.findall(r"127\.0\.0\.1:(\d+)->(\d+)", readme):
        resultado.append((None, int(h), int(c)))
    for linea in readme.splitlines():
        if not linea.strip().startswith("|"):
            continue
        nombres = [s for s in servicios if f"`{s}`" in linea]
        anfitrion = re.findall(r"127\.0\.0\.1:(\d+)", linea)
        contenedor = [int(n) for n in re.findall(r"`(\d{2,5})`", linea)]
        if len(nombres) == 1 and len(anfitrion) == 1 and len(contenedor) == 1:
            resultado.append((nombres[0], int(anfitrion[0]), contenedor[0]))
    return resultado


def readme5_puertos(readme: str, raiz: Path = RAIZ) -> Resultado:
    compose = raiz / "compose.yaml"
    if not compose.is_file():
        return False, "no existe compose.yaml"
    publicados = puertos_compose(compose.read_text(encoding="utf-8"))
    if not publicados:
        return False, "compose.yaml no publica puertos"
    servicios = {s for s, _, _, _ in publicados}
    documentados = mapeos_documentados(readme, servicios)
    problemas = []
    for servicio, host, hp, cp in publicados:
        if host != "127.0.0.1":
            problemas.append(f"{servicio} publica en {host}:{hp}, no solo en 127.0.0.1")
        if f"127.0.0.1:{hp}" not in readme and f"http://127.0.0.1:{hp}" not in readme:
            problemas.append(f"{servicio}: 127.0.0.1:{hp} no aparece en el README")
        elif not any((s in (None, servicio)) and h == hp and c == cp for s, h, c in documentados):
            problemas.append(f"{servicio}: falta la correspondencia 127.0.0.1:{hp} → contenedor {cp}")
    reales = {(s, hp, cp) for s, _, hp, cp in publicados}
    for s, h, c in documentados:
        if not any((s in (None, rs)) and h == rh and c == rc for rs, rh, rc in reales):
            problemas.append(f"el README afirma {s + ': ' if s else ''}127.0.0.1:{h} → {c}, que compose.yaml no publica")
    if problemas:
        return False, "; ".join(dict.fromkeys(problemas))
    return True, "; ".join(f"{s} 127.0.0.1:{hp} → contenedor {cp}" for s, _, hp, cp in publicados) + \
        f" (documentados {len(documentados)} veces; URL internas como http://api:8000 no se comparan)"


def readme6_secretos(readme: str) -> Resultado:
    hallazgos = buscar_secretos.buscar_en_texto("README.md", readme)
    if hallazgos:
        return False, f"{len(hallazgos)} hallazgo(s) sin mostrar valores: " + \
            ", ".join(f"{h.ubicacion} ({h.regla})" for h in hallazgos)
    return True, "sin valores con formato de clave ni asignaciones sensibles (búsqueda por patrones de buscar_secretos.py)"


def readme7_python(readme: str, raiz: Path = RAIZ) -> Resultado:
    dockerfile = raiz / "Dockerfile"
    m = re.search(r"^FROM\s+python:(\d+)\.(\d+)(?:\.(\d+))?", dockerfile.read_text(encoding="utf-8"), re.M) \
        if dockerfile.is_file() else None
    if not m:
        return False, "no se pudo leer la versión de Python de la imagen en el Dockerfile"
    mayor, menor, parche = int(m.group(1)), int(m.group(2)), m.group(3)
    requisitos = secciones(readme).get("requisitos", "")
    texto = requisitos + "\n" + secciones(readme).get("instalacion", "")
    problemas = []
    if not re.search(rf"(?<![\d.]){mayor}\.{menor}(?![\d])", requisitos):
        problemas.append(f"'## Requisitos' no menciona Python {mayor}.{menor} (versión de la imagen)")
    for p in re.findall(rf"(?<![\d.]){mayor}\.{menor}\.(\d+)", texto):
        if parche and p != parche:
            problemas.append(f"parche {mayor}.{menor}.{p} distinto del Dockerfile ({mayor}.{menor}.{parche})")
    for a, b in re.findall(r"(?<![\d.])3\.(\d+)\s*(?:a|-|–|hasta)\s*3\.(\d+)", texto):
        if not int(a) <= menor <= int(b):
            problemas.append(f"el rango 3.{a} a 3.{b} excluye la versión de la imagen 3.{menor}")
    for a in re.findall(r"(?<![\d.])3\.(\d+)\s*(?:o superior|\+|or later)", texto):
        if int(a) > menor:
            problemas.append(f"«3.{a} o superior» excluye la versión de la imagen 3.{menor}")
    if problemas:
        return False, "; ".join(dict.fromkeys(problemas))
    actual = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    return True, f"imagen python:{mayor}.{menor}{'.' + parche if parche else ''}; documentada en '## Requisitos' sin " \
                 f"contradicciones (intérprete de esta verificación: {actual})"


def comando_pytest(readme: str) -> list[str] | None:
    """Argumentos de pytest del comando documentado en «## Pruebas» (solo opciones y rutas, nunca otra cosa)."""
    pruebas = secciones(readme).get("pruebas", "")
    for args in comandos(pruebas):
        if args[:2] == ["-m", "pytest"]:
            extra = args[2:]
            if all(re.fullmatch(r"-q|-v|-x|-rs|--tb=\w+|tests(/[\w./-]+)?", a) for a in extra):
                return extra
    return None


def ejecutar_pytest(args: list[str], raiz: Path) -> tuple[int, str]:
    entorno = {k: v for k, v in os.environ.items() if k not in ENTORNO_RETIRADO}
    entorno["PYTHONIOENCODING"] = "utf-8"
    r = subprocess.run([sys.executable, "-m", "pytest", *args, "-p", "no:cacheprovider"], cwd=raiz,
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=TIEMPO_PYTEST,
                       env=entorno, shell=False)
    return r.returncode, r.stdout


def readme8_pruebas(readme: str, raiz: Path = RAIZ,
                    ejecutor: Callable[[list[str], Path], tuple[int, str]] = ejecutar_pytest,
                    ejecutar: bool = True) -> Resultado:
    args = comando_pytest(readme)
    if args is None:
        return False, "'## Pruebas' no documenta un comando «python -m pytest» ejecutable"
    if not ejecutar:
        return False, "NO EJECUTADA (--sin-pytest): no cuenta como cumplida"
    try:
        codigo, salida = ejecutor(args, raiz)
    except (OSError, subprocess.SubprocessError) as exc:
        return False, f"pytest no se pudo ejecutar ({type(exc).__name__})"
    resumen = next((l.strip().strip("=").strip() for l in reversed(salida.splitlines())
                    if re.search(r"\d+ (passed|failed|error)", l)), "")
    aprobadas = int(m.group(1)) if (m := re.search(r"(\d+) passed", resumen)) else 0
    omitidas = int(m.group(1)) if (m := re.search(r"(\d+) skipped", resumen)) else 0
    if codigo != 0 or aprobadas == 0:
        return False, f"pytest terminó con código {codigo}: {resumen or 'sin resumen'}"
    return True, f"«python -m pytest {' '.join(args)}» código 0: {resumen}" + (f" ({omitidas} omitidas, no son fallas)"
                                                                               if omitidas else "")


# --- Orquestación ---------------------------------------------------------------------------------------------------

def verificar(raiz: Path = RAIZ, ejecutar_pruebas: bool = True,
              ejecutor: Callable[[list[str], Path], tuple[int, str]] = ejecutar_pytest) -> list[tuple[str, bool, str]]:
    ruta = raiz / "README.md"
    if not ruta.is_file():
        return [(f"README-{n}", False, "no existe README.md") for n in range(1, 9)]
    readme = ruta.read_text(encoding="utf-8")
    versionados = git_versionados(raiz)
    reglas = [
        ("README-1", *readme1_secciones(readme)),
        ("README-2", *readme2_variables(readme, raiz)),
        ("README-3", *readme3_comandos(readme, raiz, versionados)),
        ("README-4", *readme4_rutas(readme, raiz, versionados)),
        ("README-5", *readme5_puertos(readme, raiz)),
        ("README-6", *readme6_secretos(readme)),
        ("README-7", *readme7_python(readme, raiz)),
        ("README-8", *readme8_pruebas(readme, raiz, ejecutor, ejecutar_pruebas)),
    ]
    return reglas


NOMBRES = {"README-1": "Secciones", "README-2": "Variables", "README-3": "Comandos", "README-4": "Rutas",
           "README-5": "Puertos", "README-6": "Secretos", "README-7": "Versión de Python", "README-8": "Pruebas"}


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    p = argparse.ArgumentParser(description="Verificador del README de StockIA (Bloque 44).")
    p.add_argument("--sin-pytest", action="store_true", help="no ejecuta la suite (README-8 queda sin cumplir)")
    args = p.parse_args(argv)
    reglas = verificar(ejecutar_pruebas=not args.sin_pytest)
    for rid, cumple, evidencia in reglas:
        print(f"{'PASA ' if cumple else 'FALLA'} {rid} {NOMBRES[rid]}: {evidencia}")
    cumplidas = sum(c for _, c, _ in reglas)
    print(f"{cumplidas} de {len(reglas)} comprobaciones cumplidas")
    return 0 if cumplidas == len(reglas) else 1


if __name__ == "__main__":
    sys.exit(main())
