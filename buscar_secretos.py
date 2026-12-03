"""Detector de secretos de StockIA (Bloque 38).

Cinco verificaciones:

    SEC-1  Archivos versionables sin secretos incrustados.
    SEC-2  .env ignorado por Git.
    SEC-3  .env (ni ningún .env.*, salvo .env.example) versionado.
    SEC-4  .env.example sin valores secretos.
    SEC-5  Imagen(es) Docker sin secretos almacenados: variables de entorno y etiquetas de la
           configuración, historial de construcción (ENV/ARG/RUN con --build-arg) y archivos de /app.

Privacidad de la salida: NUNCA se imprime un valor encontrado, ni completo ni parcial. Solo se
informan archivo, línea, nombre de la variable, regla y número de hallazgos.

Estados: PASA, FALLA o NO EJECUTADA. SEC-5 es NO EJECUTADA (no PASA) si no se indica ninguna
imagen o si Docker no está disponible. SEC-2 y SEC-3 son NO EJECUTADA si la carpeta no es un
repositorio Git.

Qué se considera secreto (SEC-1, SEC-4, SEC-5):
- Valores con formato de clave conocido (Google/Gemini "AIza...", "sk-...", tokens de GitHub,
  claves de acceso AWS, bloques "BEGIN ... PRIVATE KEY").
- Asignaciones literales no vacías a variables con nombre de credencial (API_KEY, SECRET,
  TOKEN, PASSWORD, PRIVATE_KEY, CLAVE_API, ...). Se excluyen referencias (${VAR}, $VAR),
  marcadores (<...>), nombres de variable en mayúsculas y, en .py, valores sin comillas.
- En Dockerfile: cualquier ENV o ARG con nombre de credencial, aunque no tenga valor
  (un ARG se registra en el historial con el valor de --build-arg).
- En compose: un "build.args" con nombre de credencial.

Límite: es una búsqueda por patrones. No demuestra la ausencia absoluta de secretos (un secreto
con un nombre inocente y un formato desconocido no se detecta).

Uso:
    .\\.venv\\Scripts\\python.exe buscar_secretos.py [IMAGEN ...] [--raiz RUTA]

Código de salida: 0 solo si las cinco verificaciones PASAN; 1 si alguna FALLA;
2 si ninguna falla pero alguna quedó NO EJECUTADA.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

RAIZ = Path(__file__).resolve().parent
sys.path.insert(0, str(RAIZ))

from verificar_dockerfile import NOMBRE_SECRETO, VALOR_SECRETO, _variables, leer_instrucciones  # noqa: E402

PASA, FALLA, NO_EJECUTADA = "PASA", "FALLA", "NO EJECUTADA"

# Nombres de variable que indican una credencial (para asignaciones literales en texto).
NOMBRE_CREDENCIAL = re.compile(
    r"(api[_-]?key|apikey|secret[_-]?key|client[_-]?secret|_secret$|^secret$|access[_-]?token|auth[_-]?token"
    r"|_token$|^token$|passw(or)?d|contrase(n|ñ)a|private[_-]?key|access[_-]?key|clave[_-]?api)",
    re.I,
)
ASIGNACION = re.compile(
    r"""(?P<nombre>[A-Za-z_][A-Za-z0-9_.-]*)["']?\s*(?::=|=|:)\s*"""
    r"""(?P<valor>"[^"\n]*"|'[^'\n]*'|[^\s#"',;]+)"""
)
MIN_LARGO_VALOR = 8
MAX_TAMANO = 1_000_000
EXCEPTUADOS_ENV = {".env.example"}

Ejecutor = Callable[..., subprocess.CompletedProcess]


@dataclass
class Hallazgo:
    ubicacion: str  # archivo:línea, o imagen:origen
    variable: str
    regla: str

    def __str__(self) -> str:
        return f"{self.ubicacion} {self.variable}: {self.regla}"


@dataclass
class Resultado:
    id: str
    descripcion: str
    estado: str
    detalle: str
    hallazgos: list[Hallazgo] = field(default_factory=list)


def ejecutar(*args: str, cwd: Path | None = None, timeout: float = 120) -> subprocess.CompletedProcess:
    return subprocess.run(list(args), cwd=cwd, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=timeout)


# Ejecutor de los comandos docker de SEC-5 (sustituible en las pruebas).
ejecutar_docker = ejecutar


# --- Análisis de texto ---------------------------------------------------------------------

def _es_literal_sensible(valor_crudo: str, exigir_comillas: bool) -> bool:
    entre_comillas = len(valor_crudo) >= 2 and valor_crudo[0] == valor_crudo[-1] and valor_crudo[0] in "\"'"
    if exigir_comillas and not entre_comillas:
        return False
    valor = valor_crudo[1:-1] if entre_comillas else valor_crudo
    valor = valor.strip()
    if len(valor) < MIN_LARGO_VALOR:
        return False
    if valor.startswith(("$", "<", "{", "[", "%")):
        return False  # referencia a otra variable o marcador
    if re.fullmatch(r"[A-Z][A-Z0-9_]*", valor):
        return False  # nombre de otra variable (p. ej. VARIABLE = "GEMINI_API_KEY")
    if valor.lower() in {"none", "null", "true", "false"} or "(" in valor:
        return False
    return True


def buscar_en_texto(nombre: str, texto: str) -> list[Hallazgo]:
    """Hallazgos de SEC-1 en un archivo de texto. No devuelve valores."""
    hallazgos: list[Hallazgo] = []
    ruta = Path(nombre)
    es_python = ruta.suffix == ".py"
    for n, linea in enumerate(texto.splitlines(), start=1):
        if VALOR_SECRETO.search(linea):
            m = ASIGNACION.search(linea)
            hallazgos.append(Hallazgo(f"{nombre}:{n}", m.group("nombre") if m else "-", "valor con formato de clave"))
            continue
        for m in ASIGNACION.finditer(linea):
            if NOMBRE_CREDENCIAL.search(m.group("nombre")) and _es_literal_sensible(m.group("valor"), es_python):
                hallazgos.append(Hallazgo(f"{nombre}:{n}", m.group("nombre"),
                                          "asignación literal a una variable de credencial"))
    if ruta.name.lower().startswith("dockerfile") or ruta.suffix.lower() == ".dockerfile":
        hallazgos += _buscar_en_dockerfile(nombre, texto, hallazgos)
    if ruta.name.lower() in {"compose.yaml", "compose.yml", "docker-compose.yaml", "docker-compose.yml"}:
        hallazgos += _buscar_build_args(nombre, texto)
    return hallazgos


def _buscar_en_dockerfile(nombre: str, texto: str, previos: list[Hallazgo]) -> list[Hallazgo]:
    ya = {h.ubicacion for h in previos}
    nuevos = []
    for ins in leer_instrucciones(texto):
        if ins.nombre in ("ENV", "ARG"):
            for variable, _ in _variables(ins):
                ubicacion = f"{nombre}:{ins.linea}"
                if NOMBRE_SECRETO.search(variable) and ubicacion not in ya:
                    nuevos.append(Hallazgo(ubicacion, variable,
                                           f"{ins.nombre} con nombre de credencial (queda en la imagen o su historial)"))
    return nuevos


def _buscar_build_args(nombre: str, texto: str) -> list[Hallazgo]:
    hallazgos, sangria_args = [], None
    for n, linea in enumerate(texto.splitlines(), start=1):
        if not linea.strip() or linea.lstrip().startswith("#"):
            continue
        sangria = len(linea) - len(linea.lstrip())
        if sangria_args is not None and sangria <= sangria_args:
            sangria_args = None
        if re.match(r"\s*args\s*:", linea):
            sangria_args = sangria
            continue
        if sangria_args is not None:
            m = re.match(r"\s*-?\s*([A-Za-z_][A-Za-z0-9_]*)", linea)
            if m and NOMBRE_SECRETO.search(m.group(1)):
                hallazgos.append(Hallazgo(f"{nombre}:{n}", m.group(1),
                                          "build.args con nombre de credencial (queda en el historial de la imagen)"))
    return hallazgos


# --- Archivos versionables -----------------------------------------------------------------

def es_repositorio(raiz: Path, correr: Ejecutor = ejecutar) -> bool:
    try:
        r = correr("git", "rev-parse", "--is-inside-work-tree", cwd=raiz)
    except FileNotFoundError:
        return False
    return r.returncode == 0 and r.stdout.strip() == "true"


def archivos_versionables(raiz: Path, correr: Ejecutor = ejecutar) -> list[str]:
    """Archivos versionados + no versionados que Git NO ignora (lo que un 'git add .' incluiría)."""
    if es_repositorio(raiz, correr):
        r = correr("git", "ls-files", "-z", "--cached", "--others", "--exclude-standard", cwd=raiz)
        return sorted({p for p in r.stdout.split("\0") if p and (raiz / p).is_file()})
    excluir = {".git", ".venv", "__pycache__", ".pytest_cache", "node_modules"}
    return sorted(str(p.relative_to(raiz)).replace("\\", "/") for p in raiz.rglob("*")
                  if p.is_file() and not excluir & set(p.relative_to(raiz).parts))


def sec1(raiz: Path, correr: Ejecutor = ejecutar) -> Resultado:
    desc = "Archivos versionables sin secretos incrustados"
    archivos = archivos_versionables(raiz, correr)
    hallazgos, revisados = [], 0
    for rel in archivos:
        ruta = raiz / rel
        if ruta.stat().st_size > MAX_TAMANO:
            continue
        datos = ruta.read_bytes()
        if b"\0" in datos[:4096]:
            continue  # binario
        revisados += 1
        hallazgos += buscar_en_texto(rel, datos.decode("utf-8", errors="replace"))
    if hallazgos:
        return Resultado("SEC-1", desc, FALLA, f"{len(hallazgos)} hallazgo(s) en {len({h.ubicacion.rsplit(':', 1)[0] for h in hallazgos})} archivo(s)", hallazgos)
    return Resultado("SEC-1", desc, PASA, f"{revisados} archivos de texto versionables revisados, 0 hallazgos")


def sec2(raiz: Path, correr: Ejecutor = ejecutar) -> Resultado:
    desc = ".env ignorado por Git"
    if not es_repositorio(raiz, correr):
        return Resultado("SEC-2", desc, NO_EJECUTADA, "la carpeta no es un repositorio Git")
    r = correr("git", "check-ignore", "-q", "--no-index", ".env", cwd=raiz)
    if r.returncode != 0:
        return Resultado("SEC-2", desc, FALLA, ".env no está cubierto por .gitignore",
                         [Hallazgo(".gitignore", ".env", "falta la regla de exclusión")])
    ejemplo = correr("git", "check-ignore", "-q", "--no-index", ".env.example", cwd=raiz)
    extra = "; .env.example sigue siendo versionable" if ejemplo.returncode != 0 else "; AVISO: .env.example también se ignora"
    return Resultado("SEC-2", desc, PASA, "git check-ignore confirma que .env se ignora" + extra)


def sec3(raiz: Path, correr: Ejecutor = ejecutar) -> Resultado:
    desc = ".env no versionado"
    if not es_repositorio(raiz, correr):
        return Resultado("SEC-3", desc, NO_EJECUTADA, "la carpeta no es un repositorio Git")
    r = correr("git", "ls-files", "-z", "--cached", cwd=raiz)
    versionados = [p for p in r.stdout.split("\0") if p]
    envs = [p for p in versionados
            if (n := Path(p).name) == ".env" or (n.startswith(".env.") and n not in EXCEPTUADOS_ENV)]
    if envs:
        return Resultado("SEC-3", desc, FALLA, f"{len(envs)} archivo(s) de entorno en el índice de Git",
                         [Hallazgo(p, "-", "archivo de entorno versionado (git rm --cached)") for p in envs])
    return Resultado("SEC-3", desc, PASA, f"{len(versionados)} archivos en el índice; ningún .env ni .env.* (salvo .env.example)")


def sec4(raiz: Path) -> Resultado:
    desc = ".env.example sin valores secretos"
    ruta = raiz / ".env.example"
    if not ruta.is_file():
        return Resultado("SEC-4", desc, FALLA, "no existe .env.example (la configuración no está documentada)")
    hallazgos, variables = [], []
    for n, cruda in enumerate(ruta.read_text(encoding="utf-8").splitlines(), start=1):
        linea = cruda.strip()
        if not linea or linea.startswith("#"):
            continue
        nombre, igual, valor = linea.removeprefix("export ").partition("=")
        nombre, valor = nombre.strip(), valor.split(" #", 1)[0].strip().strip("\"'")
        if not igual:
            continue
        variables.append(nombre)
        if VALOR_SECRETO.search(valor):
            hallazgos.append(Hallazgo(f".env.example:{n}", nombre, "valor con formato de clave"))
        elif NOMBRE_SECRETO.search(nombre) and valor:
            hallazgos.append(Hallazgo(f".env.example:{n}", nombre, "variable de credencial con valor (debe quedar vacía)"))
    if hallazgos:
        return Resultado("SEC-4", desc, FALLA, f"{len(hallazgos)} variable(s) con valor sensible", hallazgos)
    return Resultado("SEC-4", desc, PASA, f"{len(variables)} variables ({', '.join(variables)}); credenciales vacías")


# --- Imagen Docker ---------------------------------------------------------------------------

LISTAR_APP = r"""
import os, re, sys
patron = re.compile(sys.argv[1])
for d, ds, fs in os.walk('/app'):
    ds[:] = [x for x in ds if x not in ('__pycache__',)]
    for n in fs:
        ruta = os.path.join(d, n)
        rel = os.path.relpath(ruta, '/app')
        if n == '.env' or n.startswith('.env.') or n.endswith(('.pem', '.key', '.p12', '.pfx')):
            print('ARCHIVO\t' + rel)
            continue
        try:
            with open(ruta, 'rb') as f:
                datos = f.read(1_000_000)
        except OSError:
            continue
        if patron.search(datos.decode('utf-8', 'replace')):
            print('CONTENIDO\t' + rel)
"""


def _hallazgos_variables(imagen: str, origen: str, pares: list[tuple[str, str]]) -> list[Hallazgo]:
    hallazgos = []
    for nombre, valor in pares:
        if VALOR_SECRETO.search(valor):
            hallazgos.append(Hallazgo(f"{imagen}:{origen}", nombre or "-", "valor con formato de clave"))
        elif NOMBRE_SECRETO.search(nombre) and valor.strip():
            hallazgos.append(Hallazgo(f"{imagen}:{origen}", nombre, "variable de credencial con valor almacenado"))
    return hallazgos


def _pares(texto: str) -> list[tuple[str, str]]:
    return [(m.group(1), m.group(2)) for m in re.finditer(r"([A-Za-z_][A-Za-z0-9_]*)=(\S*)", texto)]


def inspeccionar_imagen(imagen: str, docker: Ejecutor) -> tuple[list[Hallazgo], str]:
    """Devuelve (hallazgos, resumen). Lanza RuntimeError si la imagen no se puede inspeccionar."""
    r = docker("docker", "image", "inspect", "--format", "{{json .Config}}", imagen)
    if r.returncode != 0:
        raise RuntimeError(f"no existe la imagen {imagen} o no se pudo inspeccionar")
    configuracion = json.loads(r.stdout or "{}") or {}
    entorno = configuracion.get("Env") or []
    hallazgos = _hallazgos_variables(imagen, "Config.Env",
                                     [tuple(e.split("=", 1)) if "=" in e else (e, "") for e in entorno])
    etiquetas = configuracion.get("Labels") or {}
    hallazgos += _hallazgos_variables(imagen, "Config.Labels", list(etiquetas.items()))

    h = docker("docker", "history", "--no-trunc", "--format", "{{.CreatedBy}}", imagen)
    if h.returncode != 0:
        raise RuntimeError(f"no se pudo leer el historial de {imagen}")
    capas = [c for c in h.stdout.splitlines() if c.strip()]
    for k, creada in enumerate(capas):
        origen = f"historial[{k}]"
        texto = creada.replace("/bin/sh -c #(nop) ", "").strip()
        if VALOR_SECRETO.search(texto):
            hallazgos.append(Hallazgo(f"{imagen}:{origen}", "-", "valor con formato de clave en el historial"))
            continue
        palabras = texto.split()
        instruccion = palabras[0].upper() if palabras else ""
        if instruccion == "ARG" and len(palabras) > 1:
            for nombre, valor in [p.partition("=")[::2] for p in palabras[1:]]:
                if NOMBRE_SECRETO.search(nombre):
                    hallazgos.append(Hallazgo(f"{imagen}:{origen}", nombre,
                                              "ARG con nombre de credencial" + (" y valor por defecto" if valor else "")))
        elif instruccion == "ENV":
            hallazgos += _hallazgos_variables(imagen, origen, _pares(texto))
        else:
            # RUN con argumentos de construcción: Docker registra "|N NOMBRE=valor ... /bin/sh -c ..."
            m = re.match(r"(?:RUN\s+)?\|\d+\s+(.*?)(?:/bin/sh|$)", texto)
            if m:
                hallazgos += _hallazgos_variables(imagen, origen, _pares(m.group(1)))

    archivos = "archivos de /app no inspeccionados (la imagen no tiene python)"
    f = docker("docker", "run", "--rm", "--network", "none", "--entrypoint", "python", imagen,
               "-c", LISTAR_APP, VALOR_SECRETO.pattern, timeout=120)
    if f.returncode == 0:
        lineas = [x.split("\t", 1) for x in f.stdout.splitlines() if "\t" in x]
        for tipo, rel in lineas:
            regla = "archivo de credenciales en /app" if tipo == "ARCHIVO" else "valor con formato de clave en un archivo"
            hallazgos.append(Hallazgo(f"{imagen}:/app/{rel}", "-", regla))
        archivos = "archivos de /app revisados"
    resumen = f"{imagen}: {len(entorno)} variables ENV, {len(etiquetas)} etiquetas, {len(capas)} capas de historial, {archivos}"
    return hallazgos, resumen


def docker_disponible(docker: Ejecutor) -> str | None:
    """None si el motor responde; si no, el motivo."""
    try:
        r = docker("docker", "info", "--format", "{{.ServerVersion}}", timeout=30)
    except FileNotFoundError:
        return "Docker no está instalado"
    except subprocess.TimeoutExpired:
        return "el motor Docker no respondió a tiempo"
    return None if r.returncode == 0 else "el motor Docker está detenido o no responde"


def sec5(imagenes: list[str], docker: Ejecutor = ejecutar) -> Resultado:
    desc = "Imagen Docker sin secretos almacenados"
    if not imagenes:
        return Resultado("SEC-5", desc, NO_EJECUTADA, "no se indicó ninguna imagen (uso: buscar_secretos.py IMAGEN ...)")
    motivo = docker_disponible(docker)
    if motivo:
        return Resultado("SEC-5", desc, NO_EJECUTADA, motivo)
    hallazgos, resumenes = [], []
    for imagen in imagenes:
        try:
            nuevos, resumen = inspeccionar_imagen(imagen, docker)
        except RuntimeError as exc:
            return Resultado("SEC-5", desc, NO_EJECUTADA, str(exc))
        hallazgos += nuevos
        resumenes.append(resumen)
    if hallazgos:
        return Resultado("SEC-5", desc, FALLA, f"{len(hallazgos)} hallazgo(s)", hallazgos)
    return Resultado("SEC-5", desc, PASA, "; ".join(resumenes) + "; 0 hallazgos")


# --- Ejecución -------------------------------------------------------------------------------

def verificar(raiz: Path, imagenes: list[str], correr: Ejecutor = ejecutar, docker: Ejecutor = ejecutar) -> list[Resultado]:
    return [sec1(raiz, correr), sec2(raiz, correr), sec3(raiz, correr), sec4(raiz), sec5(imagenes, docker)]


def codigo_salida(resultados: list[Resultado]) -> int:
    if any(r.estado == FALLA for r in resultados):
        return 1
    if any(r.estado == NO_EJECUTADA for r in resultados):
        return 2
    return 0


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="Detector de secretos de StockIA (SEC-1 a SEC-5).")
    parser.add_argument("imagenes", nargs="*", help="imágenes Docker para SEC-5 (p. ej. stockia/api:0.2)")
    parser.add_argument("--raiz", type=Path, default=RAIZ, help="carpeta del repositorio (por defecto, la de este script)")
    args = parser.parse_args(argv)

    print("DETECTOR DE SECRETOS — StockIA (Bloque 38)")
    print(f"Repositorio: {args.raiz.name} · imágenes: {', '.join(args.imagenes) or '(ninguna)'}\n")
    resultados = verificar(args.raiz.resolve(), args.imagenes, docker=ejecutar_docker)
    for r in resultados:
        print(f"  [{r.estado:<12}] {r.id} {r.descripcion}: {r.detalle}")
        for h in r.hallazgos[:20]:
            print(f"      - {h}")
        if len(r.hallazgos) > 20:
            print(f"      ... y {len(r.hallazgos) - 20} más")
    pasan = sum(r.estado == PASA for r in resultados)
    print(f"\nVerificaciones: {pasan} de {len(resultados)} PASA.")
    print("Nota: búsqueda por patrones; no demuestra la ausencia absoluta de secretos. Nunca se imprimen valores.")
    codigo = codigo_salida(resultados)
    if codigo == 0:
        print("RESULTADO: SEC-1 a SEC-5 PASA.")
    elif codigo == 1:
        print(f"RESULTADO: FALLA ({', '.join(r.id for r in resultados if r.estado == FALLA)})")
    else:
        print(f"RESULTADO: incompleto; NO EJECUTADA: {', '.join(r.id for r in resultados if r.estado == NO_EJECUTADA)}")
    return codigo


if __name__ == "__main__":
    sys.exit(main())
