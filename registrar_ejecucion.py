"""Registro reproducible de una ejecución end-to-end de StockIA (Bloque 41).

Genera docs/registro_ejecucion.md (y su evidencia JSON docs/evidencias_b41/ejecucion.json) a partir de una
ejecución REAL contra la composición de Docker en marcha:

    1. Identidad del código: commit (hash completo y corto) y estado Git, separando cambios de CÓDIGO de los
       archivos de EVIDENCIA que este script regenera.
    2. Entorno: Python, Docker y Compose.
    3. Servicios: `docker compose ps` (imagen, estado, salud) y, para cada contenedor, que ejecute la imagen
       vigente de su etiqueta y que el código DENTRO de la imagen coincida con el del commit (sha256 de los
       archivos copiados, normalizando finales de línea). Leer el hash de Git no basta si Docker ejecuta una
       imagen antigua.
    4. Modo activo: GET /salud de la API en ejecución (no las variables locales) antes y después del ensayo.
    5. Ensayo: los escenarios reales de escenarios.py por la interfaz (ejecutar_escenarios.ejecutar), dos veces.
    6. Pytest completo (-rs): aprobadas, omitidas (con motivo), fallidas y errores. Sin resumen = no ejecutado.
    7. Bitácora: iteraciones y ajustes conservados de docs/bitacora_ajustes.md.

Solo se reescribe la zona entre <!-- AUTO:INICIO --> y <!-- AUTO:FIN -->. Las secciones manuales
("Qué se observó", "Qué no se probó", "Siguiente paso") se conservan literalmente; si el archivo no existe,
se crean como plantillas [COMPLETAR]. Este script nunca escribe conclusiones humanas.

Estado del registro:
    DEFINITIVO   todo pasa, sin cambios de código pendientes y las imágenes contienen el código del commit.
    PRELIMINAR   todo pasa, pero hay cambios de código sin confirmar (no puede superar REG-3).
    NO APROBADO  la interfaz o la API no responden, falla un escenario o pytest, no se determina el commit,
                 Docker no informa su estado o una imagen no corresponde al código.
Si el texto generado contiene un secreto reconocido por buscar_secretos.py no se escribe nada.

Uso:
    .\\.venv\\Scripts\\python.exe registrar_ejecucion.py [--registro RUTA] [--evidencia RUTA] [--sin-pytest]

Código de salida: 0 DEFINITIVO; 3 PRELIMINAR; 1 NO APROBADO o error (marcas dañadas, secreto detectado).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import re
import subprocess
import sys
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

RAIZ = Path(__file__).resolve().parent
sys.path.insert(0, str(RAIZ))

PRESENTE = "docs/registro_ejecucion.md"
REGISTRO = Path(PRESENTE)
EVIDENCIA = Path("docs") / "evidencias_b41" / "ejecucion.json"
# Rutas que este bloque regenera como evidencia: nunca cuentan como cambios de código.
PREFIJOS_EVIDENCIA = (PRESENTE, "docs/evidencias_b41/")

INICIO, FIN = "<!-- AUTO:INICIO -->", "<!-- AUTO:FIN -->"
SECCIONES = ("Qué se observó", "Qué no se probó", "Siguiente paso")
MARCA_PENDIENTE = "[COMPLETAR]"
DEFINITIVO, PRELIMINAR, NO_APROBADO = "DEFINITIVO", "PRELIMINAR", "NO APROBADO"
COMANDO = (r"docker compose up -d --build --wait --wait-timeout 120 ; "
           r".\.venv\Scripts\python.exe registrar_ejecucion.py")
API, INTERFAZ = "http://127.0.0.1:8099", "http://127.0.0.1:8080"

# Archivos que cada imagen copia del repositorio (Dockerfile y interfaz/Dockerfile): ruta en Git -> ruta en /app.
CODIGO_IMAGENES = {
    "api": {"requirements.txt": "requirements.txt", "servicio/": "servicio/"},
    "interfaz": {"interfaz/requirements.txt": "requirements.txt", "interfaz/interfaz_web/": "interfaz_web/"},
}

PLANTILLA = f"""# Registro de ejecución — StockIA (Bloque 41)

Generado por `registrar_ejecucion.py`. Solo la zona entre las marcas AUTO se regenera; las tres secciones
manuales las escribe y revisa el responsable del proyecto (el script nunca las modifica).

{INICIO}
{FIN}

## Qué se observó

{MARCA_PENDIENTE} Observaciones del responsable sobre esta ejecución (pendiente de revisión humana).

## Qué no se probó

{MARCA_PENDIENTE} Piezas reales no ejercitadas, respaldos usados y límites de la evidencia (pendiente).

## Siguiente paso

{MARCA_PENDIENTE} Acción concreta siguiente acordada por el responsable (pendiente).
"""

Correr = Callable[..., subprocess.CompletedProcess]
Http = Callable[[str], tuple[int, Any]]


class RegistroInvalido(Exception):
    """El archivo existente no permite sustituir solo la zona automática."""


def correr(*args: str, cwd: Path | None = None, timeout: float = 120) -> subprocess.CompletedProcess:
    return subprocess.run(list(args), cwd=cwd, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=timeout)


def http_get(url: str) -> tuple[int, Any]:
    """GET real (urllib). Devuelve (estado, JSON o texto); un 503 es una respuesta, no una excepción."""
    import urllib.error
    import urllib.request

    try:
        with urllib.request.urlopen(url, timeout=5) as r:
            estado, cuerpo = r.status, r.read()
    except urllib.error.HTTPError as exc:
        estado, cuerpo = exc.code, exc.read()
    texto = cuerpo.decode("utf-8", errors="replace")
    try:
        return estado, json.loads(texto)
    except ValueError:
        return estado, texto


# --- Git ------------------------------------------------------------------------------------------------

def es_evidencia(ruta: str) -> bool:
    ruta = ruta.replace("\\", "/")
    return any(ruta == p or (p.endswith("/") and ruta.startswith(p)) for p in PREFIJOS_EVIDENCIA)


def cambios_git(raiz: Path, c: Correr = correr) -> list[str]:
    """Rutas con cambios (incluye no versionadas no ignoradas). Lanza RuntimeError si Git falla."""
    r = c("git", "status", "--porcelain=v1", "-z", "--untracked-files=all", cwd=raiz)
    if r.returncode != 0:
        raise RuntimeError("git status falló")
    partes, rutas, k = r.stdout.split("\0"), [], 0
    while k < len(partes):
        entrada = partes[k]
        if len(entrada) > 3:
            rutas.append(entrada[3:])
            if entrada[0] in "RC":  # renombrado/copiado: la ruta original viene a continuación
                k += 1
        k += 1
    return rutas


def estado_git(raiz: Path, c: Correr = correr) -> dict[str, Any]:
    datos: dict[str, Any] = {"commit": None, "corto": None, "codigo_pendiente": [], "evidencia_pendiente": [],
                             "error": None}
    try:
        r = c("git", "rev-parse", "HEAD", cwd=raiz)
        if r.returncode != 0 or not re.fullmatch(r"[0-9a-f]{40}", r.stdout.strip()):
            datos["error"] = "no se pudo determinar el commit (git rev-parse HEAD)"
            return datos
        datos["commit"] = r.stdout.strip()
        datos["corto"] = datos["commit"][:7]
        for ruta in cambios_git(raiz, c):
            datos["evidencia_pendiente" if es_evidencia(ruta) else "codigo_pendiente"].append(ruta)
    except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
        datos["error"] = f"Git no disponible ({type(exc).__name__})"
    return datos


# --- Identidad del código en las imágenes -------------------------------------------------------------

def _huella(archivos: dict[str, bytes]) -> str:
    h = hashlib.sha256()
    for ruta in sorted(archivos):
        h.update(ruta.encode() + b"\0" + archivos[ruta].replace(b"\r\n", b"\n") + b"\0")
    return h.hexdigest()


def huella_commit(raiz: Path, commit: str, servicio: str) -> str | None:
    """sha256 de los archivos que la imagen copia, tomados del COMMIT (no del árbol de trabajo)."""
    archivos: dict[str, bytes] = {}
    try:
        for origen, destino in CODIGO_IMAGENES[servicio].items():
            r = subprocess.run(["git", "ls-tree", "-r", "-z", "--name-only", commit, "--", origen], cwd=raiz,
                               capture_output=True, timeout=60)
            if r.returncode != 0:
                return None
            for ruta in filter(None, r.stdout.decode("utf-8").split("\0")):
                if "__pycache__" in ruta or ruta.endswith(".pyc"):
                    continue
                contenido = subprocess.run(["git", "show", f"{commit}:{ruta}"], cwd=raiz, capture_output=True,
                                           timeout=60)
                if contenido.returncode != 0:
                    return None
                archivos[destino + ruta[len(origen):] if origen.endswith("/") else destino] = contenido.stdout
    except (OSError, subprocess.SubprocessError):
        return None
    return _huella(archivos) if archivos else None


def huella_arbol(raiz: Path, servicio: str) -> str | None:
    """sha256 de los mismos archivos en el árbol de trabajo (para distinguir imagen nueva sin commit)."""
    archivos: dict[str, bytes] = {}
    for origen, destino in CODIGO_IMAGENES[servicio].items():
        base = raiz / origen
        if origen.endswith("/"):
            for p in sorted(base.rglob("*")) if base.is_dir() else []:
                if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc":
                    archivos[destino + p.relative_to(base).as_posix()] = p.read_bytes()
        elif base.is_file():
            archivos[destino] = base.read_bytes()
    return _huella(archivos) if archivos else None


HUELLA_CONTENEDOR = r"""
import hashlib, os, sys
destinos = sys.argv[1:]
h, archivos = hashlib.sha256(), {}
for d in destinos:
    ruta = os.path.join('/app', d)
    if os.path.isfile(ruta):
        archivos[d] = open(ruta, 'rb').read()
    for base, dirs, nombres in os.walk(ruta):
        dirs[:] = [x for x in dirs if x != '__pycache__']
        for n in nombres:
            if not n.endswith('.pyc'):
                p = os.path.join(base, n)
                archivos[d + os.path.relpath(p, ruta).replace(os.sep, '/')] = open(p, 'rb').read()
for r in sorted(archivos):
    h.update(r.encode() + b'\0' + archivos[r].replace(b'\r\n', b'\n') + b'\0')
print(h.hexdigest())
"""


def huella_contenedor(contenedor: str, servicio: str, c: Correr = correr) -> str | None:
    r = c("docker", "exec", contenedor, "python", "-c", HUELLA_CONTENEDOR, *CODIGO_IMAGENES[servicio].values())
    salida = r.stdout.strip() if r.returncode == 0 else ""
    return salida if re.fullmatch(r"[0-9a-f]{64}", salida) else None


# --- Docker ---------------------------------------------------------------------------------------------

def _json_lineas(texto: str) -> list[dict]:
    texto = texto.strip()
    if not texto:
        return []
    if texto.startswith("["):
        return json.loads(texto)
    return [json.loads(linea) for linea in texto.splitlines() if linea.strip()]


def estado_docker(raiz: Path, commit: str | None, c: Correr = correr) -> dict[str, Any]:
    """Versiones, servicios e identidad del código en cada contenedor. Nunca lanza: informa 'error'."""
    datos: dict[str, Any] = {"docker": None, "compose": None, "servicios": [], "error": None}
    try:
        v = c("docker", "version", "--format", "{{.Server.Version}}")
        datos["docker"] = v.stdout.strip() if v.returncode == 0 and v.stdout.strip() else None
        cv = c("docker", "compose", "version", "--short")
        datos["compose"] = cv.stdout.strip() if cv.returncode == 0 and cv.stdout.strip() else None
        ps = c("docker", "compose", "ps", "-a", "--format", "json", cwd=raiz)
        if ps.returncode != 0:
            datos["error"] = "docker compose ps falló (¿motor Docker detenido?)"
            return datos
        filas = _json_lineas(ps.stdout)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        datos["error"] = f"no se pudo leer el estado de Docker ({type(exc).__name__})"
        return datos
    for fila in filas:
        servicio, nombre, etiqueta = fila.get("Service"), fila.get("Name"), fila.get("Image")
        s = {"servicio": servicio, "contenedor": nombre, "imagen": etiqueta, "estado": fila.get("State"),
             "salud": fila.get("Health") or "-", "id_imagen": None, "imagen_vigente": False,
             "codigo": "no verificado"}
        ic = c("docker", "inspect", "--format", "{{.Image}}", nombre)
        ie = c("docker", "image", "inspect", "--format", "{{.Id}}", etiqueta)
        if ic.returncode == 0 and ie.returncode == 0:
            s["id_imagen"] = ic.stdout.strip()
            s["imagen_vigente"] = ic.stdout.strip() == ie.stdout.strip()
        if servicio in CODIGO_IMAGENES and s["estado"] == "running":
            en_imagen = huella_contenedor(nombre, servicio, c)
            en_commit = huella_commit(raiz, commit, servicio) if commit else None
            en_arbol = huella_arbol(raiz, servicio)
            if en_imagen is None:
                s["codigo"] = "no verificado"
            elif en_imagen == en_commit:
                s["codigo"] = "coincide con el commit"
            elif en_imagen == en_arbol:
                s["codigo"] = "coincide con el árbol de trabajo (sin confirmar)"
            else:
                s["codigo"] = "NO coincide (imagen antigua)"
        datos["servicios"].append(s)
    if not datos["servicios"]:
        datos["error"] = "la composición no tiene servicios (docker compose up no se ejecutó)"
    return datos


# --- Servicios, pytest, escenarios y bitácora ------------------------------------------------------------

def salud(http: Http) -> dict[str, Any]:
    datos: dict[str, Any] = {}
    for clave, url in (("api", f"{API}/salud"), ("interfaz", f"{INTERFAZ}/salud"), ("pagina", f"{INTERFAZ}/")):
        try:
            estado, cuerpo = http(url)
        except Exception as exc:  # noqa: BLE001 - un servicio caído es un dato del registro
            datos[clave] = {"http": None, "error": f"no responde ({type(exc).__name__})"}
            continue
        datos[clave] = {"http": estado, "cuerpo": cuerpo if clave != "pagina" else None}
    cuerpo_api = datos.get("api", {}).get("cuerpo")
    datos["motor"] = cuerpo_api.get("motor") if isinstance(cuerpo_api, dict) else None
    return datos


RE_RESUMEN = re.compile(r"=+ (?P<texto>.*\b(passed|failed|error|errors|skipped|no tests ran)\b.*) in [\d.]+s")


def interpretar_pytest(codigo: int, salida: str) -> dict[str, Any]:
    datos = {"ejecutado": False, "codigo": codigo, "aprobadas": 0, "fallidas": 0, "omitidas": 0, "errores": 0,
             "omisiones": [], "omisiones_modelo_real": 0, "resumen": None}
    lineas = [l for l in salida.splitlines() if l.strip()]
    for linea in lineas:
        m = re.match(r"SKIPPED \[(\d+)\] (.+?): (.*)$", linea.strip())
        if m:
            for _ in range(int(m.group(1))):
                datos["omisiones"].append({"ubicacion": m.group(2), "motivo": m.group(3)})
    final = next((l for l in reversed(lineas) if re.search(r"\b(passed|failed|errors?|skipped|no tests ran)\b", l)
                  and re.search(r"in [\d.]+s", l)), None)
    if final is None:
        return datos
    datos["resumen"] = final.strip("= ").strip()
    for numero, clave in re.findall(r"(\d+) (passed|failed|skipped|errors?)\b", final):
        datos[{"passed": "aprobadas", "failed": "fallidas", "skipped": "omitidas"}.get(clave, "errores")] += int(numero)
    datos["ejecutado"] = True
    datos["omisiones_modelo_real"] = sum("modelo real" in o["motivo"].lower() for o in datos["omisiones"])
    return datos


def ejecutar_pytest(raiz: Path, c: Correr = correr) -> dict[str, Any]:
    try:
        r = c(sys.executable, "-m", "pytest", "-q", "-rs", "-p", "no:cacheprovider", cwd=raiz, timeout=1800)
    except (OSError, subprocess.SubprocessError) as exc:
        return interpretar_pytest(-1, f"pytest no se pudo ejecutar ({type(exc).__name__})")
    return interpretar_pytest(r.returncode, r.stdout + "\n" + r.stderr)


def ejecutar_escenarios() -> dict[str, Any]:
    import ejecutar_escenarios as ee

    corridas = [ee.ejecutar("interfaz"), ee.ejecutar("interfaz")]
    return {"total_definidos": len(ee.ESCENARIOS),
            "corridas": [[asdict(r) | {"trace_id": None, "duracion_ms": None} for r in c] for c in corridas],
            "diferencias": ee.diferencias(corridas[0], corridas[1])}


def contar_bitacora(raiz: Path) -> dict[str, Any]:
    from verificar_ejecucion import BITACORA, leer_bitacora

    ruta = raiz / BITACORA
    if not ruta.is_file():
        return {"iteraciones": None, "conservadas": None}
    _, filas = leer_bitacora(ruta.read_text(encoding="utf-8"))
    return {"iteraciones": len(filas), "conservadas": sum(f.decision.startswith("conservar") for f in filas)}


# --- Veredicto ------------------------------------------------------------------------------------------

def veredicto(d: dict[str, Any]) -> tuple[str, list[str]]:
    motivos: list[str] = []
    git, docker, s, py, esc = d["git"], d["docker"], d["salud"], d["pytest"], d["escenarios"]
    if not git.get("commit"):
        motivos.append(git.get("error") or "no se pudo determinar el commit")
    if docker.get("error"):
        motivos.append(docker["error"])
    for srv in docker.get("servicios", []):
        if srv["estado"] != "running" or srv["salud"] != "healthy":
            motivos.append(f"servicio {srv['servicio']}: {srv['estado']} / {srv['salud']}")
        if not srv["imagen_vigente"]:
            motivos.append(f"servicio {srv['servicio']}: el contenedor no ejecuta la imagen vigente de {srv['imagen']}")
        if srv["codigo"] not in ("coincide con el commit", "coincide con el árbol de trabajo (sin confirmar)"):
            motivos.append(f"servicio {srv['servicio']}: código de la imagen {srv['codigo']}")
    for clave, nombre in (("api", "la API"), ("interfaz", "la interfaz"), ("pagina", "la página de la interfaz")):
        if s.get(clave, {}).get("http") != 200:
            motivos.append(f"{nombre} no responde con 200 ({s.get(clave, {}).get('http') or s.get(clave, {}).get('error')})")
    if not s.get("motor") or s["motor"].get("activo") not in ("simulado", "respaldo", "real"):
        motivos.append("no se pudo leer el motor activo desde /salud de la API")
    if d.get("motor_despues") != s.get("motor"):
        motivos.append("el motor activo cambió durante el ensayo")
    if not esc["corridas"] or not esc["corridas"][0]:
        motivos.append("no se ejecutó ningún escenario")
    else:
        for n, corrida in enumerate(esc["corridas"], start=1):
            if len(corrida) != esc["total_definidos"]:
                motivos.append(f"corrida {n}: {len(corrida)} escenarios de {esc['total_definidos']}")
            fallidos = [r["id"] for r in corrida if not r["ok"]]
            if fallidos:
                motivos.append(f"corrida {n}: fallan {', '.join(fallidos)}")
        if esc["diferencias"]:
            motivos.append("las dos corridas difieren: " + "; ".join(esc["diferencias"]))
    if not py["ejecutado"]:
        motivos.append("pytest no se ejecutó o no produjo resumen (ausencia de pruebas no es aprobación)")
    elif py["codigo"] != 0 or py["fallidas"] or py["errores"] or py["aprobadas"] == 0:
        motivos.append(f"pytest no aprobado: {py['resumen']} (código {py['codigo']})")
    if motivos:
        return NO_APROBADO, motivos
    if git["codigo_pendiente"]:
        return PRELIMINAR, [f"{len(git['codigo_pendiente'])} archivo(s) de código sin confirmar: el registro no "
                            "identifica una versión reproducible (no puede pasar REG-3)"]
    if any(srv["codigo"] != "coincide con el commit" for srv in docker["servicios"]):
        return NO_APROBADO, ["alguna imagen no contiene el código del commit registrado"]
    return DEFINITIVO, []


# --- Markdown ------------------------------------------------------------------------------------------

def _celda(valor: Any) -> str:
    return "-" if valor is None else str(valor).replace("|", "\\|").replace("\n", " ")


def formato_pytest(py: dict[str, Any]) -> str:
    if not py["ejecutado"]:
        return "NO EJECUTADO"
    return (f"{py['aprobadas']} aprobadas, {py['omitidas']} omitidas, {py['fallidas']} fallidas, "
            f"{py['errores']} errores (código {py['codigo']})")


def componentes(d: dict[str, Any]) -> list[list[str]]:
    s, esc = d["salud"], d["escenarios"]
    motor = s.get("motor") or {}
    activo = motor.get("activo", "desconocido")
    corrida = esc["corridas"][0] if esc["corridas"] else []
    por_api = sum(r["origen"] == "api" for r in corrida)
    errores_422 = sum(r["http"] == 422 for r in corrida)
    fuentes = sorted({r["fuente"] for r in corrida if r["fuente"]})
    servicios = {srv["servicio"]: srv for srv in d["docker"].get("servicios", [])}
    sanos = sum(srv["salud"] == "healthy" for srv in servicios.values())
    impl_motor = {"simulado": "MotorSimulado (reglas DEMO de servicio/logica.py)",
                  "respaldo": "MotorRespaldo (reglas DEMO que sustituyen al modelo real por autorización explícita)",
                  "real": "MotorReal"}.get(activo, "sin motor activo")
    gemini = (f"/salud: solicitado={motor.get('solicitado')}, integracion_disponible="
              f"{str(motor.get('integracion_disponible')).lower()}" if motor.get("solicitado") == "real"
              else "no solicitado (MODELO=simulado); MotorReal.disponible() es falso")
    return [
        ["Interfaz web", "interfaz/interfaz_web (FastAPI + estáticos), contenedor interfaz", "real", "ninguna",
         "-", f"/salud HTTP {s.get('interfaz', {}).get('http')}; página HTTP {s.get('pagina', {}).get('http')}"],
        ["Proxy HTTP interno", "POST /api/consulta -> http://api:8000/consulta", "real", "red interna de Compose",
         "-", f"{por_api} de {len(corrida)} respuestas con X-StockIA-Origen: api"],
        ["FastAPI", "servicio/main.py, contenedor api", "real", "ninguna", "-",
         f"/salud HTTP {s.get('api', {}).get('http')}"],
        ["Validación Pydantic", "servicio/esquemas.py (PeticionConsulta, ErrorConsulta)", "real", "ninguna", "-",
         f"{errores_422} escenarios de error esperado con HTTP 422"],
        ["Motor de interpretación", impl_motor, activo, "ninguna (sin red)", "reglas deterministas",
         f"/salud motor.activo={activo}, respaldo_en_uso={str(motor.get('respaldo_en_uso')).lower()}"],
        ["Inventario DEMO", "RepositorioMemoria, 20 productos ficticios", "simulado", "ninguna",
         ", ".join(fuentes) or "-", "fuente informada en las respuestas"],
        ["Conector empresarial (GL Repuestos)", "no implementado (hito H2)", "incompleto", "PHP/BD empresarial (futuro)",
         "-", "ninguna ruta lo usa"],
        ["Modelo Gemini", "MotorReal sin cliente (hito H3)", "incompleto", "API de Gemini (futuro, no llamada)", "-",
         gemini],
        ["Docker Compose", "compose.yaml: api + interfaz", "real", "motor Docker", "-",
         f"{sanos} de {len(servicios)} servicios healthy"],
    ]


def _tabla(encabezado: list[str], filas: list[list[Any]]) -> list[str]:
    salida = ["| " + " | ".join(encabezado) + " |", "|" + "---|" * len(encabezado)]
    salida += ["| " + " | ".join(_celda(v) for v in fila) + " |" for fila in filas]
    return salida


def zona_automatica(d: dict[str, Any], estado: str, motivos: list[str], evidencia: str, huella: str) -> str:
    git, py, esc, bit = d["git"], d["pytest"], d["escenarios"], d["bitacora"]
    corridas = esc["corridas"]
    aprobados = [sum(r["ok"] for r in c) for c in corridas]
    motor = d["salud"].get("motor") or {}
    if git["codigo_pendiente"]:
        estado_git = f"{len(git['codigo_pendiente'])} cambio(s) de código sin confirmar: " + ", ".join(git["codigo_pendiente"])
    else:
        estado_git = "sin cambios de código"
    if git["evidencia_pendiente"]:
        estado_git += f"; evidencia regenerada: {', '.join(git['evidencia_pendiente'])}"
    lineas = [f"**Estado del registro: {estado}**", ""]
    lineas += [f"- {m}" for m in motivos] + ([""] if motivos else [])
    lineas += ["### Datos de la ejecución", ""]
    lineas += _tabla(["Dato", "Valor"], [
        ["Fecha (UTC)", d["fecha_utc"]],
        ["Commit", f"`{git['commit']}` (`{git['corto']}`)" if git["commit"] else "NO DETERMINADO"],
        ["Estado Git", estado_git],
        ["Python", d["python"]],
        ["Docker", d["docker"].get("docker") or "no accesible"],
        ["Compose", d["docker"].get("compose") or "no accesible"],
        ["Motor activo (API /salud)", f"{motor.get('activo')} (solicitado {motor.get('solicitado')}, respaldo "
                                      f"permitido {str(motor.get('respaldo_permitido')).lower()})" if motor else "desconocido"],
        ["Escenarios aprobados", f"{aprobados[0]} de {len(corridas[0])}" if corridas else "0 de 0"],
        ["Segunda corrida", (f"{aprobados[1]} de {len(corridas[1])}; " if len(corridas) > 1 else "")
         + ("idéntica en la comparación semántica" if not esc["diferencias"] else "DIFIERE")],
        ["Total de escenarios en escenarios.py", esc["total_definidos"]],
        ["Pytest", formato_pytest(py)],
        ["Omisiones del modelo real", f"{py['omisiones_modelo_real']} (contadas como omitidas, no aprobadas)"],
        ["Iteraciones en la bitácora", bit["iteraciones"]],
        ["Ajustes conservados", bit["conservadas"]],
        ["Evidencia JSON", f"`{evidencia}` (sha256 `{huella}`)"],
        ["Comando reproducible", f"`{COMANDO}`"],
    ])
    lineas += ["", "### Servicios", ""]
    lineas += _tabla(["Servicio", "Imagen", "ID de imagen", "Estado", "Salud", "Imagen vigente", "Código en la imagen"],
                     [[s["servicio"], s["imagen"], (s["id_imagen"] or "-")[:19], s["estado"], s["salud"],
                       "sí" if s["imagen_vigente"] else "no", s["codigo"]] for s in d["docker"].get("servicios", [])])
    lineas += ["", "### Componentes", ""]
    lineas += _tabla(["Componente", "Implementación", "Estado", "Dependencia externa", "Fuente de datos", "Evidencia"],
                     componentes(d))
    if py["omisiones"]:
        lineas += ["", "### Pruebas omitidas", ""]
        lineas += _tabla(["Ubicación", "Motivo"], [[o["ubicacion"], o["motivo"]] for o in py["omisiones"]])
    lineas += ["", "### Resultados por escenario (corrida 1, por la interfaz)", ""]
    lineas += _tabla(["Escenario", "Categoría", "HTTP", "Estado", "SKU", "Cantidad", "Fuente", "Origen", "Resultado"],
                     [[r["id"], r["categoria"], r["http"], r["estado"], r["sku"], r["cantidad"], r["fuente"], r["origen"],
                       "PASA" if r["ok"] else "FALLA"] for r in (corridas[0] if corridas else [])])
    return "\n".join(lineas)


def fusionar(existente: str | None, auto: str) -> str:
    """Sustituye SOLO la zona entre las marcas. Lanza RegistroInvalido si las marcas no son exactamente un par."""
    texto = PLANTILLA if existente is None else existente
    if texto.count(INICIO) != 1 or texto.count(FIN) != 1 or texto.index(INICIO) > texto.index(FIN):
        raise RegistroInvalido("el registro existente no tiene exactamente un par de marcas AUTO en orden; "
                               "no se sobrescribe para no perder contenido manual")
    antes, resto = texto.split(INICIO, 1)
    _, despues = resto.split(FIN, 1)
    return f"{antes}{INICIO}\n{auto}\n{FIN}{despues}"


def secretos_en(nombre: str, texto: str) -> list[str]:
    from buscar_secretos import buscar_en_texto

    return [str(h) for h in buscar_en_texto(nombre, texto)]


# --- Programa ------------------------------------------------------------------------------------------

@dataclass
class Dependencias:
    correr: Correr = correr
    http: Http = http_get
    escenarios: Callable[[], dict[str, Any]] = ejecutar_escenarios
    pytest: Callable[[Path], dict[str, Any]] | None = None
    ahora: Callable[[], datetime] = field(default=lambda: datetime.now(timezone.utc))


def recolectar(raiz: Path, dep: Dependencias, con_pytest: bool = True) -> dict[str, Any]:
    git = estado_git(raiz, dep.correr)
    d: dict[str, Any] = {"fecha_utc": dep.ahora().strftime("%Y-%m-%d %H:%M:%S"),
                         "python": platform.python_version(), "git": git,
                         "docker": estado_docker(raiz, git["commit"], dep.correr)}
    d["salud"] = salud(dep.http)
    d["escenarios"] = dep.escenarios()
    d["motor_despues"] = salud(dep.http).get("motor")
    if con_pytest:
        d["pytest"] = (dep.pytest or (lambda r: ejecutar_pytest(r, dep.correr)))(raiz)
    else:
        d["pytest"] = interpretar_pytest(-1, "omitido con --sin-pytest")
    d["bitacora"] = contar_bitacora(raiz)
    return d


def registrar(raiz: Path, registro: Path, evidencia: Path, dep: Dependencias,
              con_pytest: bool = True) -> tuple[int, str, list[str]]:
    ruta_md, ruta_json = raiz / registro, raiz / evidencia
    existente = ruta_md.read_text(encoding="utf-8") if ruta_md.is_file() else None
    fusionar(existente, "")  # valida las marcas ANTES de ejecutar nada
    datos = recolectar(raiz, dep, con_pytest)
    estado, motivos = veredicto(datos)
    datos["estado_registro"], datos["motivos"] = estado, motivos
    texto_json = json.dumps(datos, ensure_ascii=False, indent=2, default=str) + "\n"
    huella = hashlib.sha256(texto_json.encode("utf-8")).hexdigest()
    texto_md = fusionar(existente, zona_automatica(datos, estado, motivos, evidencia.as_posix(), huella))
    hallazgos = secretos_en(registro.name, texto_md) + secretos_en(evidencia.name, texto_json)
    if hallazgos:
        return 1, "SECRETO DETECTADO: no se escribió el registro", hallazgos
    ruta_json.parent.mkdir(parents=True, exist_ok=True)
    ruta_md.parent.mkdir(parents=True, exist_ok=True)
    ruta_json.write_bytes(texto_json.encode("utf-8"))
    ruta_md.write_bytes(texto_md.encode("utf-8"))
    return {DEFINITIVO: 0, PRELIMINAR: 3}.get(estado, 1), estado, motivos


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="Registro reproducible de la ejecución E2E de StockIA.")
    parser.add_argument("--registro", type=Path, default=REGISTRO)
    parser.add_argument("--evidencia", type=Path, default=EVIDENCIA)
    parser.add_argument("--sin-pytest", action="store_true", help="no ejecuta pytest (el registro queda NO APROBADO)")
    args = parser.parse_args(argv)
    print("REGISTRO DE EJECUCIÓN — StockIA (Bloque 41)")
    try:
        codigo, estado, motivos = registrar(RAIZ, args.registro, args.evidencia, Dependencias(), not args.sin_pytest)
    except RegistroInvalido as exc:
        print(f"ERROR: {exc}")
        return 1
    print(f"Estado del registro: {estado}")
    for m in motivos:
        print(f"  - {m}")
    if codigo != 1 or estado == NO_APROBADO:
        print(f"Escrito: {args.registro.as_posix()} y {args.evidencia.as_posix()}")
    return codigo


if __name__ == "__main__":
    sys.exit(main())
