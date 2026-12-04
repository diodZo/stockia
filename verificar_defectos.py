"""Verificador de defectos intencionales (mutaciones controladas) de StockIA (Bloque 39).

Introduce UN defecto en una COPIA temporal del proyecto y comprueba si el archivo de pruebas
indicado lo detecta. El repositorio original nunca se modifica (se comprueba por hash).

Procedimiento de cada mutación:
  1. Valida rutas: relativas, dentro del repositorio, sin "..", archivo de implementación .py bajo
     servicio/ o interfaz/interfaz_web/, archivo de pruebas tests/**/test_*.py. Ambos deben existir.
  2. El texto original debe aparecer EXACTAMENTE una vez (0 o más de 1 apariciones: rechazado).
  3. Copia a un directorio temporal solo el subconjunto necesario: servicio/, interfaz/interfaz_web/,
     tests/, los .py de la raíz y docs/ficha_diseno_funcional.md. Nunca .env, .git, .venv, cachés,
     registros, imágenes, exportaciones ni credenciales.
  4. Ejecuta las pruebas SIN defecto en la copia (línea base): deben pasar y recolectar al menos una.
  5. Introduce el defecto en la copia, comprueba que el archivo sigue compilando y vuelve a ejecutar.
  6. Clasifica:
       DETECTADO     pytest termina con código 1, con al menos una prueba FALLIDA (failure), ningún
                     error de recolección/importación y el mismo número de pruebas que la línea base.
       NO DETECTADO  todas las pruebas pasan con el defecto.
       INVÁLIDO      la línea base falla, no recolecta pruebas, el defecto no compila, hay errores de
                     importación o recolección, o cambia el número de pruebas. NO cuenta como detección.
  7. Elimina el directorio temporal y confirma que el repositorio original no cambió.

No ejecuta comandos recibidos del usuario: solo reemplaza texto y lanza "python -m pytest" con
argumentos fijos sobre un archivo validado.

Uso:
    .\\.venv\\Scripts\\python.exe verificar_defectos.py --archivo servicio/config.py \\
        --original 'ENTORNO_POR_DEFECTO = "desarrollo"' --reemplazo 'ENTORNO_POR_DEFECTO = "produccion"' \\
        --prueba tests/parciales/test_configuracion.py
    .\\.venv\\Scripts\\python.exe verificar_defectos.py --catalogo [--guardar]

--catalogo ejecuta docs/defectos_parciales.json; --guardar escribe la evidencia en
docs/evidencia_defectos.json.

Código de salida: 0 si DETECTADO (o, con --catalogo, si todos lo son); 1 si alguno NO DETECTADO;
2 si INVÁLIDO o los parámetros se rechazan.
"""

from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import os
import py_compile
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

RAIZ = Path(__file__).resolve().parent
CATALOGO = Path("docs") / "defectos_parciales.json"
EVIDENCIA = Path("docs") / "evidencia_defectos.json"

DETECTADO, NO_DETECTADO, INVALIDO = "DETECTADO", "NO DETECTADO", "INVÁLIDO"
DIRECTORIOS_COPIA = ("servicio", "interfaz/interfaz_web", "tests")
ARCHIVOS_COPIA = ("docs/ficha_diseno_funcional.md",)
PREFIJOS_IMPLEMENTACION = ("servicio/", "interfaz/interfaz_web/")
EXCLUIR = (
    "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".git", ".venv*", "venv",
    "*.pyc", "*.pyo", ".env", ".env.*", "*.log", "*.tmp", "*.bak",
    "*.png", "*.jpg", "*.jpeg", "*.gif", "*.ico", "*.pdf",
    "*.csv", "*.xlsx", "*.xls", "*.sql", "*.sqlite*", "*.db", "*.dump", "*.parquet",
    "*.pem", "*.key", "*.p12", "*.pfx", "*secret*", "*credential*",
)
VARIABLES_EXCLUIDAS = ("GEMINI_API_KEY", "GOOGLE_API_KEY", "ENTORNO", "API_URL", "PYTHONPATH", "STOCKIA_DOCKER_TESTS")
TIEMPO_MAXIMO = 300


class MutacionRechazada(ValueError):
    """Parámetros fuera de los límites permitidos (no se ejecuta nada)."""


@dataclass
class Ejecucion:
    codigo: int
    pruebas: int = 0
    fallidas: int = 0
    errores: int = 0
    omitidas: int = 0
    detalle_fallos: list[str] = field(default_factory=list)

    @property
    def aprobadas(self) -> int:
        return self.pruebas - self.fallidas - self.errores - self.omitidas


@dataclass
class Informe:
    archivo: str
    prueba: str
    resultado: str
    motivo: str
    base: Ejecucion | None = None
    mutado: Ejecucion | None = None
    original_sin_cambios: bool = True
    sha256_original: str = ""


# --- Límites de rutas y del texto ------------------------------------------------------------------

def _excluida(rel: PurePosixPath) -> bool:
    return any(fnmatch.fnmatch(parte, patron) for parte in rel.parts for patron in EXCLUIR)


def validar_ruta(raiz: Path, ruta: str, tipo: str) -> str:
    """Devuelve la ruta relativa normalizada (con /) o lanza MutacionRechazada."""
    texto = (ruta or "").replace("\\", "/").strip()
    rel = PurePosixPath(texto)
    if not texto or rel.is_absolute() or Path(texto).is_absolute() or ":" in texto:
        raise MutacionRechazada(f"{tipo}: la ruta debe ser relativa al repositorio ('{ruta}')")
    if ".." in rel.parts:
        raise MutacionRechazada(f"{tipo}: la ruta sale del repositorio ('{ruta}')")
    completa = (raiz / texto).resolve()
    try:
        completa.relative_to(raiz.resolve())
    except ValueError:
        raise MutacionRechazada(f"{tipo}: la ruta sale del repositorio ('{ruta}')") from None
    normal = rel.as_posix()
    if _excluida(rel) or rel.suffix != ".py":
        raise MutacionRechazada(f"{tipo}: solo se admiten archivos .py del código o de las pruebas ('{normal}')")
    if tipo == "archivo" and not normal.startswith(PREFIJOS_IMPLEMENTACION):
        raise MutacionRechazada(f"archivo: solo se muta código de {' o '.join(PREFIJOS_IMPLEMENTACION)} ('{normal}')")
    if tipo == "prueba" and not (normal.startswith("tests/") and rel.name.startswith("test_")):
        raise MutacionRechazada(f"prueba: debe ser tests/**/test_*.py ('{normal}')")
    if not completa.is_file():
        raise MutacionRechazada(f"{tipo}: no existe '{normal}'")
    return normal


def validar_texto(contenido: str, original: str, reemplazo: str) -> None:
    if not original:
        raise MutacionRechazada("el texto original está vacío")
    if original == reemplazo:
        raise MutacionRechazada("el reemplazo es idéntico al original: no introduce ningún defecto")
    apariciones = contenido.count(original)
    if apariciones == 0:
        raise MutacionRechazada("el texto original no aparece en el archivo")
    if apariciones > 1:
        raise MutacionRechazada(f"reemplazo ambiguo: el texto original aparece {apariciones} veces (debe ser exactamente 1)")


# --- Copia y huellas ---------------------------------------------------------------------------------

def subconjunto(raiz: Path) -> list[str]:
    archivos: set[str] = set()
    for directorio in DIRECTORIOS_COPIA:
        base = raiz / directorio
        if base.is_dir():
            for p in base.rglob("*"):
                rel = PurePosixPath(p.relative_to(raiz).as_posix())
                if p.is_file() and not _excluida(rel):
                    archivos.add(rel.as_posix())
    for p in raiz.glob("*.py"):
        if p.is_file():
            archivos.add(p.name)
    for rel in ARCHIVOS_COPIA:
        if (raiz / rel).is_file():
            archivos.add(rel)
    return sorted(archivos)


def huellas(raiz: Path, archivos: list[str]) -> dict[str, str]:
    return {rel: hashlib.sha256((raiz / rel).read_bytes()).hexdigest() for rel in archivos if (raiz / rel).is_file()}


def copiar(raiz: Path, destino: Path, archivos: list[str]) -> None:
    for rel in archivos:
        objetivo = destino / rel
        objetivo.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(raiz / rel, objetivo)


# --- Ejecución de pytest ----------------------------------------------------------------------------------

def entorno_pruebas() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k not in VARIABLES_EXCLUIDAS}
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


def ejecutar_pytest(proyecto: Path, prueba: str, informe_xml: Path) -> Ejecucion:
    comando = [sys.executable, "-m", "pytest", prueba, "-q", "-p", "no:cacheprovider", "-o", "junit_family=xunit2",
               f"--junitxml={informe_xml}"]
    try:
        r = subprocess.run(comando, cwd=proyecto, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=TIEMPO_MAXIMO, env=entorno_pruebas())
    except subprocess.TimeoutExpired:
        return Ejecucion(codigo=-1, detalle_fallos=["tiempo agotado"])
    ejecucion = Ejecucion(codigo=r.returncode)
    if informe_xml.is_file():
        raiz_xml = ET.parse(informe_xml).getroot()
        suites = [raiz_xml] if raiz_xml.tag == "testsuite" else raiz_xml.findall("testsuite")
        for s in suites:
            ejecucion.pruebas += int(s.get("tests", 0))
            ejecucion.fallidas += int(s.get("failures", 0))
            ejecucion.errores += int(s.get("errors", 0))
            ejecucion.omitidas += int(s.get("skipped", 0))
            for caso in s.iter("testcase"):
                for tipo in ("failure", "error"):
                    nodo = caso.find(tipo)
                    if nodo is not None:
                        mensaje = (nodo.get("message") or "").strip().splitlines()
                        primera = mensaje[0][:160] if mensaje else ""
                        ejecucion.detalle_fallos.append(f"{tipo}: {caso.get('name')}: {primera}")
        informe_xml.unlink()
    elif r.returncode != 0:
        ultima = next((x for x in reversed((r.stdout + r.stderr).splitlines()) if x.strip()), "")
        ejecucion.detalle_fallos.append(f"sin informe de pytest: {ultima[:160]}")
    return ejecucion


def clasificar(base: Ejecucion, mutado: Ejecucion) -> tuple[str, str]:
    if base.codigo != 0 or base.pruebas == 0 or base.fallidas or base.errores:
        if base.pruebas == 0:
            return INVALIDO, "la línea base no recolectó pruebas (una suite vacía no es una aprobación)"
        return INVALIDO, f"las pruebas fallan SIN el defecto (código {base.codigo}): prueba rota o copia incompleta"
    if mutado.codigo == 0 and mutado.fallidas == 0 and mutado.errores == 0:
        return NO_DETECTADO, f"las {mutado.aprobadas} pruebas pasan con el defecto"
    if mutado.codigo != 1:
        return INVALIDO, (f"pytest terminó con código {mutado.codigo} (interrupción, error de importación o de "
                          "recolección): no es una detección válida")
    if mutado.errores:
        return INVALIDO, f"{mutado.errores} error(es) de preparación o importación: no es una detección válida"
    if mutado.pruebas != base.pruebas:
        return INVALIDO, f"se recolectaron {mutado.pruebas} pruebas frente a {base.pruebas} sin el defecto"
    return DETECTADO, f"{mutado.fallidas} de {mutado.pruebas} pruebas fallan por el defecto"


def mutar(raiz: Path, archivo: str, original: str, reemplazo: str, prueba: str) -> Informe:
    raiz = raiz.resolve()
    archivo = validar_ruta(raiz, archivo, "archivo")
    prueba = validar_ruta(raiz, prueba, "prueba")
    contenido = (raiz / archivo).read_bytes().decode("utf-8")
    validar_texto(contenido, original, reemplazo)

    archivos = subconjunto(raiz)
    antes = huellas(raiz, archivos)
    informe = Informe(archivo, prueba, INVALIDO, "", sha256_original=antes.get(archivo, ""))
    with tempfile.TemporaryDirectory(prefix="stockia-mutacion-") as tmp:
        proyecto = Path(tmp) / "proyecto"
        copiar(raiz, proyecto, archivos)
        xml = Path(tmp) / "informe.xml"
        informe.base = ejecutar_pytest(proyecto, prueba, xml)
        destino = proyecto / archivo
        destino.write_bytes(contenido.replace(original, reemplazo, 1).encode("utf-8"))
        try:
            py_compile.compile(str(destino), cfile=str(Path(tmp) / "compilado.pyc"), doraise=True)
        except py_compile.PyCompileError:
            informe.resultado, informe.motivo = INVALIDO, "el archivo con el defecto no compila (error de sintaxis)"
        else:
            informe.mutado = ejecutar_pytest(proyecto, prueba, xml)
            informe.resultado, informe.motivo = clasificar(informe.base, informe.mutado)
    despues = huellas(raiz, archivos)
    informe.original_sin_cambios = antes == despues
    if not informe.original_sin_cambios:  # no debería ocurrir nunca: se informa como fallo grave
        informe.resultado, informe.motivo = INVALIDO, "¡el repositorio original cambió durante la mutación!"
    return informe


# --- Catálogo ---------------------------------------------------------------------------------------------

def leer_catalogo(raiz: Path, ruta: Path = CATALOGO) -> list[dict]:
    datos = json.loads((raiz / ruta).read_text(encoding="utf-8"))
    obligatorios = {"id", "componente", "archivo", "original", "reemplazo", "prueba", "descripcion"}
    for d in datos:
        faltan = obligatorios - set(d)
        if faltan:
            raise MutacionRechazada(f"defecto {d.get('id', '?')}: faltan {', '.join(sorted(faltan))}")
    return datos


def ejecutar_catalogo(raiz: Path, defectos: list[dict]) -> list[dict]:
    salida = []
    for d in defectos:
        try:
            inf = mutar(raiz, d["archivo"], d["original"], d["reemplazo"], d["prueba"])
            registro = {"resultado": inf.resultado, "motivo": inf.motivo,
                        "base": asdict(inf.base) if inf.base else None,
                        "mutado": asdict(inf.mutado) if inf.mutado else None,
                        "original_sin_cambios": inf.original_sin_cambios, "sha256_original": inf.sha256_original}
        except MutacionRechazada as exc:
            registro = {"resultado": INVALIDO, "motivo": f"rechazado: {exc}", "base": None, "mutado": None,
                        "original_sin_cambios": True, "sha256_original": ""}
        salida.append({k: d[k] for k in ("id", "componente", "archivo", "prueba", "descripcion")} | registro)
    return salida


def imprimir(inf: Informe, titulo: str = "") -> None:
    print(f"{titulo}{inf.archivo}  ·  pruebas: {inf.prueba}")
    if inf.base:
        print(f"    sin defecto: código {inf.base.codigo}, {inf.base.aprobadas} aprobadas de {inf.base.pruebas}")
    if inf.mutado:
        m = inf.mutado
        print(f"    con defecto: código {m.codigo}, {m.fallidas} fallidas, {m.errores} errores, {m.aprobadas} aprobadas")
        for linea in m.detalle_fallos[:5]:
            print(f"      - {linea}")
    print(f"    original sin cambios: {'sí' if inf.original_sin_cambios else 'NO'} (sha256 {inf.sha256_original[:12]})")
    print(f"    RESULTADO: {inf.resultado} — {inf.motivo}")


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="Mutación controlada en una copia temporal de StockIA.")
    parser.add_argument("--archivo")
    parser.add_argument("--original")
    parser.add_argument("--reemplazo")
    parser.add_argument("--prueba")
    parser.add_argument("--catalogo", nargs="?", const=str(CATALOGO), help="ejecuta un catálogo JSON de defectos")
    parser.add_argument("--guardar", action="store_true", help=f"con --catalogo, escribe {EVIDENCIA.as_posix()}")
    args = parser.parse_args(argv)
    print("VERIFICADOR DE DEFECTOS — StockIA (Bloque 39) · copia temporal, el original no se modifica\n")

    if args.catalogo:
        try:
            defectos = leer_catalogo(RAIZ, Path(args.catalogo))
        except (OSError, ValueError) as exc:
            print(f"ERROR: catálogo inválido: {exc}")
            return 2
        resultados = ejecutar_catalogo(RAIZ, defectos)
        for r in resultados:
            fallo = (r["mutado"] or {}).get("detalle_fallos", [])[:1]
            print(f"  [{r['resultado']:<12}] {r['id']} {r['componente']}: {r['descripcion']}")
            print(f"      {r['archivo']} -> {r['prueba']} · {r['motivo']}" + (f" · {fallo[0]}" if fallo else ""))
        if args.guardar:
            documento = {"generado": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                         "python": sys.version.split()[0], "defectos": resultados}
            (RAIZ / EVIDENCIA).write_text(json.dumps(documento, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            print(f"\nEvidencia guardada en {EVIDENCIA.as_posix()}")
        detectados = sum(r["resultado"] == DETECTADO for r in resultados)
        print(f"\nDefectos: {detectados} de {len(resultados)} DETECTADOS.")
        if any(r["resultado"] == INVALIDO for r in resultados):
            return 2
        return 0 if detectados == len(resultados) else 1

    if not all((args.archivo, args.original is not None, args.reemplazo is not None, args.prueba)):
        parser.error("indica --archivo, --original, --reemplazo y --prueba, o bien --catalogo")
    try:
        inf = mutar(RAIZ, args.archivo, args.original, args.reemplazo, args.prueba)
    except MutacionRechazada as exc:
        print(f"RECHAZADO: {exc}")
        return 2
    imprimir(inf)
    return {DETECTADO: 0, NO_DETECTADO: 1}.get(inf.resultado, 2)


if __name__ == "__main__":
    sys.exit(main())
