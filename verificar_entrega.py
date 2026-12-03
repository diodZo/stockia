"""Verificador final de entrega de StockIA (Bloque 38).

Siete controles:

    ENT-1  compose.yaml con al menos dos servicios y dependencia (reglas de verificar_stack.validar_compose),
           imágenes con versión explícita (nunca "latest") y Dockerfiles con imagen base fijada (DF-1).
    ENT-2  README con las seis secciones obligatorias, con contenido:
           Requisitos · Configuración · Cómo arrancar · Cómo comprobar que funciona · Cómo detener ·
           Problemas frecuentes.
    ENT-3  Variables de .env.example documentadas en "## Configuración" del README, y toda variable
           ${...} de compose.yaml declarada en .env.example.
    ENT-4  Archivos mencionados en el README existentes y versionables (no ignorados por Git).
    ENT-5  Puertos publicados por la composición documentados en el README (127.0.0.1:PUERTO).
    ENT-6  Verificación cruzada registrada en docs/verificacion_cruzada.md: sin marcas PENDIENTE, con
           revisor, tipo, repositorio, commit, fechas reales, declaración de haber seguido solo el
           README, VC-1 a VC-6 con PASA/FALLA y evidencia, hallazgos asociados a su criterio con
           decisión, y decisión justificada del responsable.
    ENT-7  buscar_secretos.py: SEC-1 a SEC-5 PASA sobre el repositorio y las imágenes de compose.yaml.

ENT-6 es una comprobación ESTÁTICA del formato del registro: no puede demostrar que la revisión
humana ocurrió ni que fue auténtica. Esa responsabilidad es de quien la firma. Mientras el registro
esté PENDIENTE, ENT-6 se informa como PENDIENTE y el código de salida es distinto de cero.

Uso:
    .\\.venv\\Scripts\\python.exe verificar_entrega.py

Código de salida: 0 solo si ENT-1 a ENT-7 PASAN; 1 si alguno FALLA; 2 si ninguno falla pero ENT-6
está PENDIENTE (falta la verificación cruzada humana).
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
sys.path.insert(0, str(RAIZ))

import buscar_secretos as bs  # noqa: E402
import verificar_stack as vst  # noqa: E402
from verificar_dockerfile import df1_imagen_base, leer_instrucciones  # noqa: E402

PASA, FALLA, PENDIENTE = "PASA", "FALLA", "PENDIENTE"
SECCIONES = ("Requisitos", "Configuración", "Cómo arrancar", "Cómo comprobar que funciona", "Cómo detener",
             "Problemas frecuentes")
REGISTRO = Path("docs") / "verificacion_cruzada.md"
REPOSITORIO = "github.com/diodzo/stockia"
CRITERIOS = tuple(f"VC-{n}" for n in range(1, 7))
TIPOS = ("revisión cruzada", "autorrevisión diferida")
DECISIONES_FINALES = ("entregar", "corregir y repetir la verificación")
EXTENSIONES = "py|md|yaml|yml|txt|example|json|png|html|js|css|toml|ini|cfg"
RE_ARCHIVO = re.compile(
    rf"(?<![\w/.:\\-])(\.?[\w-]+(?:/[\w.-]+)*\.(?:{EXTENSIONES})|(?:[\w.-]+/)*Dockerfile)(?![\w.-]*[/:])"
)
RE_ENLACE = re.compile(r"\]\(([^)\s]+)\)")


@dataclass
class Resultado:
    id: str
    descripcion: str
    estado: str
    detalle: str


# --- Utilidades -----------------------------------------------------------------------------------

def secciones(readme: str) -> dict[str, str]:
    """{título de nivel 2: contenido hasta el siguiente título de nivel 2}. Ignora bloques de código."""
    resultado: dict[str, list[str]] = {}
    actual, en_codigo = None, False
    for linea in readme.splitlines():
        if linea.startswith("```"):
            en_codigo = not en_codigo
        if not en_codigo and linea.startswith("## "):
            actual = linea[3:].strip()
            resultado.setdefault(actual, [])
            continue
        if actual is not None:
            resultado[actual].append(linea)
    return {k: "\n".join(v) for k, v in resultado.items()}


def cargar_compose(raiz: Path) -> dict:
    """Configuración resultante de Compose con un entorno AISLADO (no lee el .env del usuario)."""
    with tempfile.TemporaryDirectory(prefix="stockia-entrega-") as tmp:
        archivo = Path(tmp) / "aislado.env"
        archivo.write_text(vst.ENTORNO_AISLADO, encoding="utf-8")
        r = subprocess.run(["docker", "compose", "-f", str(raiz / "compose.yaml"), "--env-file", str(archivo),
                            "config", "--format", "json"], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=120, cwd=raiz, env=vst.entorno_proceso())
    if r.returncode != 0:
        raise RuntimeError("docker compose config falla: " + (r.stderr or "").strip()[:200])
    return json.loads(r.stdout)


# --- Controles ------------------------------------------------------------------------------------

def ent1(config: dict | None, raiz: Path, error: str = "") -> Resultado:
    desc = "Composición con dos servicios y dependencia, sin latest"
    if config is None:
        return Resultado("ENT-1", desc, FALLA, error or "no se pudo leer compose.yaml")
    problemas = vst.validar_compose(config)
    for nombre, servicio in (config.get("services") or {}).items():
        build = servicio.get("build") or {}
        contexto = Path(build.get("context") or raiz)
        dockerfile = contexto / (build.get("dockerfile") or "Dockerfile")
        if not dockerfile.is_file():
            problemas.append(f"{nombre}: no existe {dockerfile.name} en su contexto de construcción")
            continue
        base = df1_imagen_base(leer_instrucciones(dockerfile.read_text(encoding="utf-8")))
        if not base.ok:
            problemas.append(f"{nombre}: imagen base sin versión fija ({base.detalle})")
    if problemas:
        return Resultado("ENT-1", desc, FALLA, "; ".join(problemas))
    servicios = config["services"]
    return Resultado("ENT-1", desc, PASA,
                     f"{len(servicios)} servicios ({', '.join(f'{n}={s['image']}' for n, s in servicios.items())}); "
                     "interfaz depends_on api (service_healthy); ninguna imagen latest; bases fijadas")


def ent2(readme: str) -> Resultado:
    desc = "README con las seis secciones obligatorias"
    partes = secciones(readme)
    faltan = [s for s in SECCIONES if s not in partes]
    vacias = [s for s in SECCIONES if s in partes and len(partes[s].strip()) < 40]
    if faltan or vacias:
        detalle = []
        if faltan:
            detalle.append("faltan '## " + "', '## ".join(faltan) + "'")
        if vacias:
            detalle.append("sin contenido: " + ", ".join(vacias))
        return Resultado("ENT-2", desc, FALLA, "; ".join(detalle))
    return Resultado("ENT-2", desc, PASA, "6 de 6 títulos exactos con contenido: " + ", ".join(SECCIONES))


def variables_env_example(texto: str) -> list[str]:
    nombres = []
    for linea in texto.splitlines():
        linea = linea.strip()
        if linea and not linea.startswith("#") and "=" in linea:
            nombres.append(linea.removeprefix("export ").split("=", 1)[0].strip())
    return nombres


def ent3(readme: str, env_example: str | None, compose_texto: str) -> Resultado:
    desc = "Variables de .env.example documentadas"
    if env_example is None:
        return Resultado("ENT-3", desc, FALLA, "no existe .env.example")
    variables = variables_env_example(env_example)
    configuracion = secciones(readme).get("Configuración", "")
    sin_documentar = [v for v in variables if v not in configuracion]
    usadas = sorted(set(re.findall(r"\$\{([A-Za-z_][A-Za-z0-9_]*)", compose_texto)))
    sin_declarar = [v for v in usadas if v not in variables]
    problemas = []
    if not variables:
        problemas.append(".env.example no declara variables")
    if sin_documentar:
        problemas.append(f"no se explican en '## Configuración': {', '.join(sin_documentar)}")
    if sin_declarar:
        problemas.append(f"compose.yaml usa variables ausentes de .env.example: {', '.join(sin_declarar)}")
    if problemas:
        return Resultado("ENT-3", desc, FALLA, "; ".join(problemas))
    return Resultado("ENT-3", desc, PASA, f"{', '.join(variables)} explicadas en '## Configuración'; "
                                          f"compose.yaml usa {', '.join(usadas) or 'ninguna'}")


def referencias(readme: str) -> list[str]:
    encontrados = set(RE_ARCHIVO.findall(readme))
    for destino in RE_ENLACE.findall(readme):
        if not destino.startswith(("http://", "https://", "#", "mailto:")):
            encontrados.add(destino.split("#", 1)[0])
    return sorted(r for r in encontrados if r and "<" not in r)


def ent4(readme: str, raiz: Path, versionables: list[str], ignorado) -> Resultado:
    desc = "Archivos mencionados en el README existentes"
    refs = referencias(readme)
    faltan, ignorados = [], []
    for ref in refs:
        ruta = raiz / ref
        if ruta.exists():
            if ruta.is_file() and ignorado(ref):
                ignorados.append(ref)
            continue
        # Referencia relativa a una subcarpeta (p. ej. "interfaz_web/" dentro de interfaz/).
        sufijo = ref.rstrip("/")
        if not any(v == sufijo or v.endswith("/" + sufijo) or f"/{sufijo}/" in f"/{v}" for v in versionables):
            faltan.append(ref)
    if faltan or ignorados:
        detalle = []
        if faltan:
            detalle.append(f"no existen: {', '.join(faltan)}")
        if ignorados:
            detalle.append(f"ignorados por Git (no llegarían a un clon): {', '.join(ignorados)}")
        return Resultado("ENT-4", desc, FALLA, "; ".join(detalle))
    return Resultado("ENT-4", desc, PASA, f"{len(refs)} referencias a archivos y carpetas; todas existen y son versionables")


def ent5(readme: str, config: dict | None) -> Resultado:
    desc = "Puertos publicados documentados"
    if config is None:
        return Resultado("ENT-5", desc, FALLA, "no se pudo leer compose.yaml")
    publicados = []
    for servicio in (config.get("services") or {}).values():
        for host, publicado, _ in vst._puertos(servicio):
            publicados.append(f"{host or '0.0.0.0'}:{publicado}")
    faltan = [p for p in publicados if p not in readme]
    if not publicados:
        return Resultado("ENT-5", desc, FALLA, "la composición no publica ningún puerto")
    if faltan:
        return Resultado("ENT-5", desc, FALLA, f"no documentados en el README: {', '.join(faltan)}")
    return Resultado("ENT-5", desc, PASA, f"{', '.join(publicados)} documentados en el README")


def _campo(texto: str, nombre: str) -> str:
    m = re.search(rf"^- {re.escape(nombre)}:[ \t]*(.*)$", texto, re.M)
    return m.group(1).strip() if m else ""


def _fecha(valor: str) -> date | None:
    try:
        return date.fromisoformat(valor)
    except ValueError:
        return None


def ent6(texto: str | None, hoy: date | None = None) -> Resultado:
    desc = "Verificación cruzada registrada"
    hoy = hoy or date.today()
    if texto is None:
        return Resultado("ENT-6", desc, FALLA, f"no existe {REGISTRO.as_posix()}")
    marcas = len(re.findall(r"PENDIENTE", texto))
    if marcas:
        return Resultado("ENT-6", desc, PENDIENTE,
                         f"{REGISTRO.as_posix()} tiene {marcas} marcas PENDIENTE: la verificación cruzada humana no "
                         "se ha realizado (no se aprueba automáticamente)")
    problemas = []
    revisor = _campo(texto, "Revisor")
    if len(revisor) < 3 or revisor.startswith("["):
        problemas.append("falta el revisor real")
    tipo = _campo(texto, "Tipo de revisión").lower()
    if tipo not in TIPOS:
        problemas.append(f"tipo de revisión '{tipo}' no es uno de: {', '.join(TIPOS)}")
    if REPOSITORIO not in _campo(texto, "Repositorio revisado").lower():
        problemas.append("falta el repositorio revisado")
    if not re.fullmatch(r"[0-9a-f]{7,40}", _campo(texto, "Commit revisado").lower()):
        problemas.append("falta el commit revisado (hash hexadecimal)")
    fecha = _fecha(_campo(texto, "Fecha de revisión"))
    cambio = _fecha(_campo(texto, "Fecha del último cambio revisado"))
    if fecha is None or fecha > hoy:
        problemas.append("la fecha de revisión no es una fecha real (AAAA-MM-DD, no futura)")
    if cambio is None:
        problemas.append("falta la fecha del último cambio revisado")
    elif fecha and cambio > fecha:
        problemas.append("la revisión es anterior al último cambio revisado")
    if tipo == "autorrevisión diferida":
        if fecha and cambio and fecha < cambio + timedelta(days=1):
            problemas.append("una autorrevisión diferida exige al menos un día desde el último cambio")
        if "no reemplaza" not in texto.lower():
            problemas.append("la autorrevisión no declara que no reemplaza la mirada de otra persona")
    if len(_campo(texto, "Entorno del revisor")) < 5:
        problemas.append("falta el entorno del revisor")
    declaracion = _campo(texto, "Declaración").lower()
    if "readme" not in declaracion or not re.search(r"únicamente|solo|sólo|exclusivamente", declaracion):
        problemas.append("falta la declaración de haber seguido únicamente el README")

    resultados = {}
    for criterio in CRITERIOS:
        m = re.search(rf"^\|\s*{criterio}\s*\|[^|]*\|\s*([^|]*?)\s*\|\s*([^|]*?)\s*\|\s*$", texto, re.M)
        if not m:
            problemas.append(f"falta la fila de {criterio}")
            continue
        resultado, evidencia = m.group(1).upper(), m.group(2)
        if resultado not in (PASA, FALLA):
            problemas.append(f"{criterio}: resultado '{resultado}' (debe ser PASA o FALLA)")
        if len(evidencia) < 10:
            problemas.append(f"{criterio}: sin evidencia reproducible")
        resultados[criterio] = resultado

    hallazgos_txt = re.search(r"^## Hallazgos\s*$(.*?)(?=^## |\Z)", texto, re.M | re.S)
    cuerpo = hallazgos_txt.group(1) if hallazgos_txt else ""
    lineas = cuerpo.splitlines()
    hallazgos = [k for k, linea in enumerate(lineas) if linea.startswith("- Hallazgo")]
    if not hallazgos and "sin hallazgos" not in cuerpo.lower():
        problemas.append("la sección Hallazgos no tiene hallazgos ni declara 'Sin hallazgos'")
    for k in hallazgos:
        if not re.match(r"- Hallazgo \d+ \(VC-[1-6]\): \S", lineas[k]):
            problemas.append(f"hallazgo sin criterio VC asociado: '{lineas[k][:40]}'")
        siguiente = lineas[k + 1] if k + 1 < len(lineas) else ""
        m = re.match(r"  Decisión: (aceptado|rechazado|aplazado)\. (Cambio|Justificación): \S", siguiente)
        if not m or (m.group(1) == "aceptado") != (m.group(2) == "Cambio"):
            problemas.append(f"hallazgo sin decisión válida: '{lineas[k][:40]}'")

    final = re.search(r"^## Decisión del responsable\s*$(.*?)(?=^## |\Z)", texto, re.M | re.S)
    final_txt = final.group(1) if final else ""
    decision = _campo(final_txt, "Decisión").lower()
    if decision not in DECISIONES_FINALES:
        problemas.append("falta la decisión del responsable")
    if len(_campo(final_txt, "Justificación")) < 10:
        problemas.append("falta la justificación del responsable")
    fallidos = [c for c, r in resultados.items() if r == FALLA]
    if fallidos and decision == "entregar":
        problemas.append(f"se decide entregar con criterios en FALLA: {', '.join(fallidos)}")
    if problemas:
        return Resultado("ENT-6", desc, FALLA, "; ".join(problemas))
    if fallidos:
        return Resultado("ENT-6", desc, FALLA,
                         f"registro completo, pero {', '.join(fallidos)} en FALLA: corregir y repetir la verificación")
    return Resultado("ENT-6", desc, PASA,
                     f"registro completo ({tipo}, {fecha}); VC-1 a VC-6 PASA; {len(hallazgos)} hallazgo(s) con decisión "
                     "(comprobación de formato: la autenticidad la garantiza quien firma)")


def ent7(resultados: list[bs.Resultado]) -> Resultado:
    desc = "Comprobaciones de secretos satisfactorias"
    no_pasan = [f"{r.id} {r.estado}" for r in resultados if r.estado != bs.PASA]
    if no_pasan:
        return Resultado("ENT-7", desc, FALLA, "buscar_secretos.py: " + ", ".join(no_pasan))
    return Resultado("ENT-7", desc, PASA, "SEC-1 a SEC-5 PASA (" + "; ".join(r.detalle for r in resultados[-1:]) + ")")


# --- Ejecución -------------------------------------------------------------------------------------

def leer(ruta: Path) -> str | None:
    return ruta.read_text(encoding="utf-8") if ruta.is_file() else None


def codigo_salida(resultados: list[Resultado]) -> int:
    if any(r.estado == FALLA for r in resultados):
        return 1
    if any(r.estado == PENDIENTE for r in resultados):
        return 2
    return 0


def verificar(raiz: Path) -> list[Resultado]:
    readme = leer(raiz / "README.md") or ""
    compose_texto = leer(raiz / "compose.yaml") or ""
    try:
        config, error = cargar_compose(raiz), ""
    except (RuntimeError, FileNotFoundError, ValueError, subprocess.TimeoutExpired) as exc:
        config, error = None, str(exc)
    versionables = bs.archivos_versionables(raiz)

    def ignorado(rel: str) -> bool:
        r = subprocess.run(["git", "check-ignore", "-q", "--no-index", rel], cwd=raiz, capture_output=True)
        return r.returncode == 0

    imagenes = [s["image"] for s in (config or {}).get("services", {}).values() if s.get("image")]
    return [
        ent1(config, raiz, error),
        ent2(readme),
        ent3(readme, leer(raiz / ".env.example"), compose_texto),
        ent4(readme, raiz, versionables, ignorado),
        ent5(readme, config),
        ent6(leer(raiz / REGISTRO)),
        ent7(bs.verificar(raiz, imagenes)),
    ]


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    print("VERIFICACIÓN FINAL DE ENTREGA — StockIA (Bloque 38)\n")
    resultados = verificar(RAIZ)
    for r in resultados:
        print(f"  [{r.estado:<9}] {r.id} {r.descripcion}: {r.detalle}")
    pasan = sum(r.estado == PASA for r in resultados)
    print(f"\nControles: {pasan} de {len(resultados)} PASA.")
    print("Nota: ENT-6 comprueba el formato del registro de verificación cruzada; no sustituye ni demuestra la "
          "revisión humana.")
    codigo = codigo_salida(resultados)
    if codigo == 0:
        print("RESULTADO: ENT-1 a ENT-7 PASA. (Esto no aprueba el Gate 3.)")
    elif codigo == 2:
        print("RESULTADO: técnicamente completo; verificación cruzada PENDIENTE. Bloque 38 no entregable.")
    else:
        print(f"RESULTADO: FALLA ({', '.join(r.id for r in resultados if r.estado == FALLA)})")
    return codigo


if __name__ == "__main__":
    sys.exit(main())
