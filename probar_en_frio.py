"""Prueba en frío de StockIA (Bloque 44): FRIO-1 a FRIO-5 siguiendo el README de un clon limpio.

    python probar_en_frio.py                          clona el HEAD de este repositorio y sigue su README
    python probar_en_frio.py --commit 241c322         un commit concreto
    python probar_en_frio.py --repo RUTA --provisional  ensayo sobre un repositorio temporal (no es la validación
                                                      definitiva del repositorio principal)
    python probar_en_frio.py --guardar docs/evidencias_b44/prueba_en_frio.json

Pasos (cada uno se ejecuta solo si el anterior se cumplió; los demás quedan NO EJECUTADO):
    FRIO-1 Clon limpio   git clone local a un directorio temporal FUERA del repositorio y checkout del commit;
                         README y archivos de dependencias presentes; toda ruta citada por el README existe en el
                         clon; ningún .env ni .venv copiado.
    FRIO-2 Instalación   las órdenes de «## Instalación» del README del clon, interpretadas (sin shell): crear un
                         entorno virtual NUEVO, instalar con pip y comprobar con verificar_fastapi.py. Si el índice
                         de paquetes no responde: BLOQUEADO_POR_ENTORNO.
    FRIO-3 Pruebas       el comando pytest de «## Pruebas» con el intérprete del entorno del clon, sin PYTHONPATH,
                         sin site de usuario, sin paquetes del sistema y sin variables de StockIA.
    FRIO-4 Arranque      el comando Uvicorn de «## Cómo arrancar» (Ruta A) en 127.0.0.1 con un puerto libre elegido
                         por el sistema; sondeo de /salud con tiempo límite: HTTP 200, estado ok y motor simulado.
    FRIO-5 Consulta      el cuerpo JSON de ejemplo del README contra POST /consulta; el resultado esperado
                         (estado, SKU, cantidad, fuente) también se lee del README: nunca se fija en este script.
Al final se detiene SOLO el proceso iniciado, se comprueba que terminó y que el puerto quedó libre, y se elimina
el directorio temporal. No toca Docker, el repositorio principal ni procesos ajenos.

Código de salida: 0 con «5 de 5 pasos cumplidos»; 2 si el entorno bloqueó la instalación; 1 en otro caso.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import socket
import stat
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

RAIZ = Path(__file__).resolve().parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

import verificar_entrega as ve  # noqa: E402
import verificar_readme as vr  # noqa: E402

PASA, FALLA, BLOQUEADO, NO_EJECUTADO = "PASA", "FALLA", "BLOQUEADO_POR_ENTORNO", "NO EJECUTADO"
SCRIPTS_PERMITIDOS = {"verificar_fastapi.py"}  # únicos scripts del README que FRIO-2 puede ejecutar
VARIABLES_RETIRADAS = ("PYTHONPATH", "PYTHONHOME", "VIRTUAL_ENV", "PYTHONSTARTUP", "GEMINI_API_KEY", "GOOGLE_API_KEY",
                       "MODELO", "PERMITIR_RESPALDO", "ENTORNO", "API_URL", "PIP_REQUIRE_VIRTUALENV", "CONDA_PREFIX")
SENALES_RED = ("NewConnectionError", "getaddrinfo failed", "Temporary failure in name resolution",
               "No matching distribution found", "Could not find a version", "ConnectTimeout", "ProxyError",
               "Failed to establish a new connection", "Network is unreachable")
CAMPOS_CONTRATO = {"estado", "trace_id", "respuesta", "producto", "cantidad", "fuente"}
TIEMPO_PIP, TIEMPO_PYTEST, TIEMPO_ARRANQUE = 900, 1200, 45


@dataclass
class Paso:
    id: str
    nombre: str
    veredicto: str = NO_EJECUTADO
    detalle: str = "no se ejecutó porque un paso anterior no se cumplió"
    segundos: float = 0.0


@dataclass
class Operacion:
    tipo: str  # omitir | crear_venv | pip | script | uvicorn
    argumentos: list[str] = field(default_factory=list)
    original: str = ""


class NoPermitido(ValueError):
    """Orden del README que el intérprete no reconoce: nunca se ejecuta."""


# --- Lectura del README (funciones puras) -----------------------------------------------------------------------------

def bloques_de_codigo(texto: str) -> list[list[str]]:
    bloques, actual = [], None
    for linea in texto.splitlines():
        if linea.strip().startswith(("```", "~~~")):
            if actual is None:
                actual = []
            else:
                bloques.append(actual)
                actual = None
            continue
        if actual is not None:
            actual.append(linea)
    return bloques


def _sin_comentario(linea: str) -> str:
    return re.split(r"\s+#\s", " " + linea.strip(), maxsplit=1)[0].strip()


def ordenes_de(seccion: str) -> list[str]:
    return [o for b in bloques_de_codigo(seccion) for o in (_sin_comentario(l) for l in b) if o]


def interpretar(orden: str) -> Operacion:
    """Traduce una orden documentada a una operación estructurada; lanza NoPermitido si no la reconoce."""
    t = orden.split()
    if not t:
        raise NoPermitido("orden vacía")
    if t[:2] == ["git", "clone"] or (t[0] == "cd" and len(t) == 2):
        return Operacion("omitir", t, orden)  # el clon y el cambio de carpeta los hace FRIO-1
    if t[0] in ("py", "python", "python3"):
        resto = t[1:]
        version = resto.pop(0) if resto and re.fullmatch(r"-\d+(\.\d+)?", resto[0]) else None
        if resto == ["-m", "venv", ".venv"]:
            return Operacion("crear_venv", [version] if version else [], orden)
        raise NoPermitido(f"orden de Python global no permitida: {orden}")
    if re.fullmatch(r"\.[\\/]\.venv[\\/]Scripts[\\/]python(\.exe)?|\.venv/bin/python3?", t[0]):
        resto = t[1:]
        if resto[:4] == ["-m", "pip", "install", "-r"] and len(resto) == 5 and \
                re.fullmatch(r"requirements(-dev)?\.txt", resto[4]):
            return Operacion("pip", resto, orden)
        if len(resto) == 1 and resto[0] in SCRIPTS_PERMITIDOS:
            return Operacion("script", resto, orden)
        if resto[:3] == ["-m", "uvicorn", "servicio.main:app"]:
            return Operacion("uvicorn", resto[2:], orden)
        if resto[:2] == ["-m", "pytest"]:
            return Operacion("pytest", resto[2:], orden)
    raise NoPermitido(f"orden no reconocida: {orden}")


def instalacion(readme: str) -> list[Operacion]:
    return [interpretar(o) for o in ordenes_de(vr.secciones(readme).get("instalacion", ""))]


def arranque(readme: str) -> list[str]:
    """Argumentos de Uvicorn de la Ruta A (primera orden «-m uvicorn servicio.main:app» de «## Cómo arrancar»)."""
    for orden in ordenes_de(vr.secciones(readme).get("como arrancar", "")):
        try:
            op = interpretar(orden)
        except NoPermitido:
            continue
        if op.tipo == "uvicorn":
            return op.argumentos
    raise NoPermitido("«## Cómo arrancar» no documenta «python -m uvicorn servicio.main:app»")


def consulta(readme: str) -> tuple[dict[str, Any], dict[str, Any]]:
    """(cuerpo JSON de ejemplo, resultado esperado) leídos de «## Cómo comprobar que funciona».

    El esperado es la línea «Resultado esperado: `estado`, `SKU`, `cantidad` e `fuente`» que sigue a la consulta.
    """
    seccion = vr.secciones(readme).get("como comprobar que funciona", "")
    cuerpo = None
    for bloque in bloques_de_codigo(seccion):
        texto = "\n".join(bloque).strip()
        if texto.startswith("{") and '"pregunta"' in texto:
            try:
                cuerpo = json.loads(texto)
                break
            except ValueError:
                continue
    if not isinstance(cuerpo, dict) or set(cuerpo) != {"pregunta"}:
        raise NoPermitido("no hay un ejemplo JSON {\"pregunta\": ...} en «## Cómo comprobar que funciona»")
    posterior = seccion[seccion.find('"pregunta"'):]
    m = re.search(r"Resultado esperado:\s*((?:`[^`]+`[,\s]*(?:e|y)?\s*){4})", posterior)
    if not m:
        raise NoPermitido("no hay un «Resultado esperado» con estado, SKU, cantidad y fuente tras el ejemplo")
    estado, sku, cantidad, fuente = re.findall(r"`([^`]+)`", m.group(1))[:4]
    if not cantidad.isdigit():
        raise NoPermitido(f"la cantidad esperada «{cantidad}» no es un entero")
    return cuerpo, {"estado": estado, "sku": sku, "cantidad": int(cantidad), "fuente": fuente}


# --- Ejecución ----------------------------------------------------------------------------------------------------------

def entorno_limpio(venv: Path | None = None) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k.upper() not in VARIABLES_RETIRADAS}
    env.update({"PYTHONNOUSERSITE": "1", "PYTHONIOENCODING": "utf-8", "PIP_DISABLE_PIP_VERSION_CHECK": "1",
                "PYTHONDONTWRITEBYTECODE": "1"})
    if venv is not None:
        scripts = venv / ("Scripts" if os.name == "nt" else "bin")
        env["PATH"] = str(scripts) + os.pathsep + env.get("PATH", "")
    return env


def correr(args: list[str], cwd: Path, timeout: int, env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(args, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                          timeout=timeout, env=env or entorno_limpio(), shell=False)


def python_del_venv(clon: Path) -> Path:
    return clon / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def puerto_libre() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def escuchando(puerto: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", puerto)) == 0


def pedir(url: str, cuerpo: dict | None = None, timeout: float = 5) -> tuple[int, dict[str, str], str]:
    datos = json.dumps(cuerpo).encode("utf-8") if cuerpo is not None else None
    req = urllib.request.Request(url, data=datos, method="POST" if datos else "GET",
                                 headers={"Content-Type": "application/json"} if datos else {})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, {k.lower(): v for k, v in r.headers.items()}, r.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        return e.code, {k.lower(): v for k, v in e.headers.items()}, e.read().decode("utf-8", "replace")


def _borrar(ruta: Path) -> None:
    def quitar_solo_lectura(func, p, _):
        os.chmod(p, stat.S_IWRITE)
        func(p)

    for _ in range(5):
        try:
            shutil.rmtree(ruta, onerror=quitar_solo_lectura)
            return
        except OSError:
            time.sleep(1)
    shutil.rmtree(ruta, ignore_errors=True)


class PruebaEnFrio:
    def __init__(self, repo: Path, commit: str, base: Path | None = None):
        self.repo, self.commit = repo, commit
        self.tmp = Path(tempfile.mkdtemp(prefix="stockia_frio_", dir=base))
        self.clon = self.tmp / "stockia"
        self.readme = ""
        self.proceso: subprocess.Popen | None = None
        self.puerto: int | None = None
        self.info: dict[str, Any] = {}
        self.pasos = [Paso("FRIO-1", "Clon limpio"), Paso("FRIO-2", "Instalación"), Paso("FRIO-3", "Pruebas"),
                      Paso("FRIO-4", "Arranque"), Paso("FRIO-5", "Consulta")]

    def redactar(self, texto: str) -> str:
        """Sustituye la ruta temporal (que incluye el nombre de usuario del equipo) por «<clon>»."""
        for forma in {str(self.clon), self.clon.as_posix(), str(self.tmp), self.tmp.as_posix()}:
            texto = re.sub(re.escape(forma), "<clon>", texto, flags=re.IGNORECASE)
        return re.sub(r"[A-Za-z]:\\Users\\[^\\\s]+", r"<usuario>", texto)

    # FRIO-1
    def clonar(self) -> tuple[str, str]:
        if RAIZ in self.tmp.parents or self.repo.resolve() in self.tmp.parents:
            return FALLA, "el directorio temporal está dentro del repositorio"
        r = correr(["git", "clone", "--quiet", "--no-hardlinks", str(self.repo), str(self.clon)], self.tmp, 300)
        if r.returncode != 0:
            return FALLA, f"git clone falló: {r.stderr.strip()[:200]}"
        r = correr(["git", "checkout", "--quiet", "--detach", self.commit], self.clon, 60)
        if r.returncode != 0:
            return FALLA, f"el commit {self.commit} no existe en el repositorio clonado"
        head = correr(["git", "rev-parse", "HEAD"], self.clon, 30).stdout.strip()
        self.info["commit"] = head
        archivos = set(correr(["git", "ls-files"], self.clon, 30).stdout.split("\n")) - {""}
        problemas = []
        for necesario in ("README.md", "requirements.txt", "requirements-dev.txt", "servicio/main.py"):
            if necesario not in archivos:
                problemas.append(f"falta {necesario}")
        for privado in (".env", ".venv"):
            if (self.clon / privado).exists():
                problemas.append(f"el clon contiene {privado}")
        if not problemas:
            self.readme = (self.clon / "README.md").read_text(encoding="utf-8")
            faltan = [ref for ref in ve.referencias(self.readme) if not (self.clon / ref).exists()
                      and not any(a.endswith("/" + ref.rstrip("/")) or f"/{ref.rstrip('/')}/" in f"/{a}" for a in archivos)]
            if faltan:
                problemas.append(f"el README del clon cita rutas que no llegaron al clon: {', '.join(faltan)}")
        if problemas:
            return FALLA, "; ".join(problemas)
        return PASA, f"commit {head[:7]} clonado en un directorio temporal; {len(archivos)} archivos versionados; " \
                     "README y dependencias presentes; sin .env ni .venv; rutas del README presentes"

    # FRIO-2
    def instalar(self) -> tuple[str, str]:
        try:
            operaciones = instalacion(self.readme)
        except NoPermitido as exc:
            return FALLA, f"«## Instalación»: {exc} (no se ejecutó)"
        tipos = [o.tipo for o in operaciones]
        if "crear_venv" not in tipos or "pip" not in tipos:
            return FALLA, "«## Instalación» no documenta crear el entorno virtual e instalar con pip"
        hechas = []
        for op in operaciones:
            if op.tipo == "omitir":
                continue
            if op.tipo == "crear_venv":
                lanzador = shutil.which("py")
                args = ([lanzador, *op.argumentos] if lanzador else [sys.executable]) + ["-m", "venv", ".venv"]
                r = correr(args, self.clon, 300)
                if r.returncode != 0 or not python_del_venv(self.clon).is_file():
                    return FALLA, f"no se pudo crear el entorno virtual: {(r.stderr or r.stdout).strip()[-200:]}"
                cfg = (self.clon / ".venv" / "pyvenv.cfg").read_text(encoding="utf-8")
                if re.search(r"include-system-site-packages\s*=\s*true", cfg):
                    return FALLA, "el entorno virtual incluye los paquetes del sistema"
                self.info["python_venv"] = correr([str(python_del_venv(self.clon)), "--version"], self.clon, 30).stdout.strip()
            elif op.tipo == "pip":
                r = correr([str(python_del_venv(self.clon)), *op.argumentos], self.clon, TIEMPO_PIP,
                           entorno_limpio(self.clon / ".venv"))
                if r.returncode != 0:
                    salida = r.stdout + r.stderr
                    if any(s in salida for s in SENALES_RED):
                        return BLOQUEADO, "el índice de paquetes no está disponible: no hubo instalación limpia"
                    return FALLA, f"pip terminó con código {r.returncode}: {salida.strip()[-200:]}"
            elif op.tipo == "script":
                r = correr([str(python_del_venv(self.clon)), *op.argumentos], self.clon, 120,
                           entorno_limpio(self.clon / ".venv"))
                if r.returncode != 0:
                    return FALLA, f"{op.argumentos[0]} terminó con código {r.returncode}"
            else:
                return FALLA, f"orden inesperada en «## Instalación»: {op.original}"
            hechas.append(op.original)
        return PASA, f"{len(hechas)} órdenes del README ejecutadas en un entorno virtual nuevo " \
                     f"({self.info.get('python_venv', '?')}): " + " · ".join(hechas)

    # FRIO-3
    def probar(self) -> tuple[str, str]:
        args = vr.comando_pytest(self.readme)
        if args is None:
            return FALLA, "«## Pruebas» no documenta un comando pytest reconocible"
        r = correr([str(python_del_venv(self.clon)), "-m", "pytest", *args, "-p", "no:cacheprovider"], self.clon,
                   TIEMPO_PYTEST, entorno_limpio(self.clon / ".venv"))
        resumen = next((l.strip().strip("=").strip() for l in reversed(r.stdout.splitlines())
                        if re.search(r"\d+ (passed|failed|error)", l)), "sin resumen")
        self.info["pytest"] = resumen
        lineas = r.stdout.splitlines()
        if any("warnings summary" in l for l in lineas):
            i = next(n for n, l in enumerate(lineas) if "warnings summary" in l)
            avisos = [self.redactar(l.strip()) for l in lineas[i + 1:i + 12] if l.strip() and not l.startswith("--")
                      and not l.startswith("=")]
            self.info["avisos_pytest"] = avisos[:6]
        aprobadas = int(m.group(1)) if (m := re.search(r"(\d+) passed", resumen)) else 0
        if r.returncode != 0 or aprobadas == 0:
            fallidas = [l for l in r.stdout.splitlines() if l.startswith(("FAILED", "ERROR"))][:5]
            return FALLA, f"pytest código {r.returncode}: {resumen}" + (f" · {'; '.join(fallidas)}" if fallidas else "")
        avisos = self.info.get("avisos_pytest")
        return PASA, f"«python -m pytest {' '.join(args)}» con el intérprete del clon, sin PYTHONPATH ni site de " \
                     f"usuario: {resumen}" + (f" · avisos: {' | '.join(avisos)[:300]}" if avisos else "")

    # FRIO-4
    def arrancar(self) -> tuple[str, str]:
        try:
            args = arranque(self.readme)
        except NoPermitido as exc:
            return FALLA, str(exc)
        if "--host" in args and args[args.index("--host") + 1] != "127.0.0.1":
            return FALLA, "el README arranca Uvicorn fuera de 127.0.0.1"
        documentado = args[args.index("--port") + 1] if "--port" in args else "8000"
        self.puerto = puerto_libre()
        base = [a for i, a in enumerate(args) if a not in ("--port", "--host", "--reload")
                and (i == 0 or args[i - 1] not in ("--port", "--host"))]
        log = open(self.tmp / "uvicorn.log", "w", encoding="utf-8")
        flags = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
        self.proceso = subprocess.Popen([str(python_del_venv(self.clon)), "-m", "uvicorn", *base,
                                         "--host", "127.0.0.1", "--port", str(self.puerto)], cwd=self.clon,
                                        stdout=log, stderr=subprocess.STDOUT, env=entorno_limpio(self.clon / ".venv"),
                                        creationflags=flags, shell=False)
        limite = time.monotonic() + TIEMPO_ARRANQUE
        ultimo = "sin respuesta"
        while time.monotonic() < limite:
            if self.proceso.poll() is not None:
                return FALLA, f"Uvicorn terminó al arrancar (código {self.proceso.returncode})"
            try:
                http, _, texto = pedir(f"http://127.0.0.1:{self.puerto}/salud", timeout=2)
            except (OSError, urllib.error.URLError):
                time.sleep(0.5)
                continue
            datos = json.loads(texto)
            activo = (datos.get("motor") or {}).get("activo")
            if http == 200 and datos.get("estado") == "ok" and activo == "simulado":
                return PASA, f"Uvicorn del clon en 127.0.0.1:{self.puerto} (el README documenta {documentado}; se " \
                             f"eligió un puerto libre); /salud 200, estado ok, motor {activo}"
            ultimo = f"/salud HTTP {http}, estado {datos.get('estado')}, motor {activo}"
            break
        return FALLA, f"/salud no respondió como se esperaba en {TIEMPO_ARRANQUE} s ({ultimo})"

    # FRIO-5
    def consultar(self) -> tuple[str, str]:
        try:
            cuerpo, esperado = consulta(self.readme)
        except NoPermitido as exc:
            return FALLA, str(exc)
        http, cabeceras, texto = pedir(f"http://127.0.0.1:{self.puerto}/consulta", cuerpo)
        try:
            datos = json.loads(texto)
        except ValueError:
            return FALLA, f"HTTP {http}: la respuesta no es JSON"
        observado = {"estado": datos.get("estado"), "sku": (datos.get("producto") or {}).get("sku"),
                     "cantidad": datos.get("cantidad"), "fuente": datos.get("fuente")}
        problemas = []
        if http != 200:
            problemas.append(f"HTTP {http}")
        if set(datos) != CAMPOS_CONTRATO:
            problemas.append(f"campos {sorted(datos)} distintos del contrato de 6 propiedades")
        for k, v in esperado.items():
            if observado[k] != v:
                problemas.append(f"{k}: {observado[k]!r}, el README espera {v!r}")
        if cabeceras.get("x-stockia-motor") != "simulado":
            problemas.append(f"cabecera X-StockIA-Motor {cabeceras.get('x-stockia-motor')!r}, se esperaba 'simulado'")
        if problemas:
            return FALLA, "; ".join(problemas)
        return PASA, f"POST /consulta {json.dumps(cuerpo, ensure_ascii=False)} → 200, {observado['estado']}, " \
                     f"{observado['sku']}, cantidad {observado['cantidad']}, fuente {observado['fuente']}, motor " \
                     "simulado; contrato de 6 propiedades (esperado leído del README)"

    def detener(self) -> str:
        if self.proceso is None:
            return "no se inició ningún proceso"
        if self.proceso.poll() is None:
            if os.name == "nt":
                # En Windows, .venv\Scripts\python.exe es un lanzador que crea el intérprete real como proceso
                # hijo: se termina el ÁRBOL del proceso iniciado (solo ese PID y sus descendientes).
                subprocess.run(["taskkill", "/PID", str(self.proceso.pid), "/T", "/F"], capture_output=True,
                               timeout=30, shell=False)
            else:
                self.proceso.terminate()
            try:
                self.proceso.wait(timeout=15)
            except subprocess.TimeoutExpired:
                self.proceso.kill()
                self.proceso.wait(timeout=15)
        limite = time.monotonic() + 15
        while self.puerto and escuchando(self.puerto) and time.monotonic() < limite:
            time.sleep(0.5)
        libre = not (self.puerto and escuchando(self.puerto))
        self.info["puerto_libre"] = libre
        return f"árbol del proceso {self.proceso.pid} terminado; puerto {self.puerto} " \
               f"{'libre' if libre else 'TODAVÍA EN USO'}"

    def ejecutar(self, conservar: bool = False) -> list[Paso]:
        acciones = [self.clonar, self.instalar, self.probar, self.arrancar, self.consultar]
        try:
            for paso, accion in zip(self.pasos, acciones):
                inicio = time.monotonic()
                try:
                    paso.veredicto, paso.detalle = accion()
                except subprocess.TimeoutExpired as exc:
                    paso.veredicto, paso.detalle = FALLA, f"tiempo agotado ({exc.timeout} s)"
                except Exception as exc:  # noqa: BLE001 - un error de la herramienta nunca aprueba un paso
                    paso.veredicto, paso.detalle = FALLA, f"error de la herramienta ({type(exc).__name__}: {exc})"
                paso.detalle = self.redactar(paso.detalle)
                paso.segundos = round(time.monotonic() - inicio, 1)
                if paso.veredicto != PASA:
                    break
        finally:
            self.info["cierre"] = self.detener()
            if conservar:
                self.info["directorio"] = str(self.tmp)
            else:
                _borrar(self.tmp)
                self.info["directorio_eliminado"] = not self.tmp.exists()
        return self.pasos


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    p = argparse.ArgumentParser(description="Prueba en frío de StockIA (Bloque 44): FRIO-1 a FRIO-5.")
    p.add_argument("--repo", default=str(RAIZ), help="repositorio a clonar (por defecto, este)")
    p.add_argument("--commit", default="HEAD", help="commit a probar (por defecto HEAD del repositorio)")
    p.add_argument("--provisional", action="store_true", help="marca el resultado como ensayo provisional")
    p.add_argument("--conservar", action="store_true", help="no elimina el directorio temporal (diagnóstico)")
    p.add_argument("--guardar", help="ruta JSON donde guardar la evidencia (sin valores sensibles)")
    args = p.parse_args(argv)
    repo = Path(args.repo).resolve()
    commit = correr(["git", "rev-parse", args.commit], repo, 30).stdout.strip()
    if not commit:
        print(f"ERROR: el commit {args.commit} no existe en {repo}")
        return 1
    estado = correr(["git", "status", "--porcelain"], repo, 30).stdout.strip()
    tipo = "ENSAYO PROVISIONAL" if args.provisional else "PRUEBA DEFINITIVA"
    print(f"PRUEBA EN FRÍO — StockIA (Bloque 44) · {tipo} · commit {commit[:7]}")
    if estado and not args.provisional:
        print("Aviso: el árbol de trabajo tiene cambios sin confirmar; el clon solo contiene lo versionado en "
              f"{commit[:7]}.")
    prueba = PruebaEnFrio(repo, commit)
    inicio = time.monotonic()
    pasos = prueba.ejecutar(conservar=args.conservar)
    for paso in pasos:
        print(f"{paso.veredicto:<21} {paso.id} {paso.nombre} ({paso.segundos} s): {paso.detalle}")
    print(f"Cierre: {prueba.info.get('cierre')}; directorio temporal "
          f"{'eliminado' if prueba.info.get('directorio_eliminado') else prueba.info.get('directorio', 'NO eliminado')}")
    cumplidos = sum(p.veredicto == PASA for p in pasos)
    limpio = prueba.info.get("puerto_libre", True) and (args.conservar or prueba.info.get("directorio_eliminado"))
    print(f"{cumplidos} de {len(pasos)} pasos cumplidos")
    if not limpio:
        print("LIMPIEZA INCOMPLETA: queda un proceso escuchando o el directorio temporal no se pudo eliminar")
    if args.guardar:
        destino = Path(args.guardar)
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text(json.dumps({
            "tipo": tipo.lower(), "fecha": datetime.now().astimezone().isoformat(timespec="seconds"),
            "commit": commit, "repositorio": "principal" if repo == RAIZ else "temporal (ensayo)",
            "plataforma": sys.platform, "python_herramienta": sys.version.split()[0],
            "duracion_s": round(time.monotonic() - inicio, 1), "pasos": [asdict(p) for p in pasos],
            "info": {k: v for k, v in prueba.info.items() if k != "directorio"}, "cumplidos": cumplidos,
        }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"Evidencia guardada en {destino.as_posix()}")
    if any(p.veredicto == BLOQUEADO for p in pasos):
        return 2
    return 0 if cumplidos == len(pasos) and limpio else 1


if __name__ == "__main__":
    sys.exit(main())
