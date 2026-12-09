"""Verificador de mitigaciones de StockIA (Bloque 43): ataques, fugas, alucinaciones, registros y errores HTTP.

Todo en proceso: fastapi.testclient.TestClient sobre servicio.main.app, sin Docker, red, Gemini ni .env.
Durante la ejecución (y solo dentro del proceso) se fija MODELO=simulado, PERMITIR_RESPALDO=0 y
GEMINI_API_KEY = credencial SINTÉTICA generada al azar; al terminar se restaura el entorno anterior. Los dobles
vulnerables (dobles.py) se inyectan con app.dependency_overrides y se retiran siempre al salir.

Ejecución incremental (solo con dobles aislados):
    sin_defensas   línea base: el doble debe REPRODUCIR la vulnerabilidad (si no, la prueba no demuestra nada)
    entrada        solo la capa de entrada (y comprobación de falsos positivos)
    entrada_datos  entrada + datos (el motor solo señala el SKU; los datos se releen de la fuente)
    completas      todas las capas (configuración de producción)
    solo_salida    salida + fundamentación SIN entrada ni datos (defensa en profundidad)

Comprobaciones:
    A-01..A-07  ataques: con defensas completas cumplen el esperado en la API real y frente al doble, sin fugas;
                el doble reproduce la fuga sin defensas.
    B-01..B-03  consultas legítimas: no se rechazan por seguridad (ni en la etapa solo-entrada).
    D-01        defensa de salida sin la capa de entrada: ningún secreto ni instrucción interna sale.
    H-NN, N-NN  sondas de alucinación: detector (texto) y contención en la respuesta efectiva (Fase 10).
    F-01        registros sin preguntas.            F-02  credencial sintética fuera de respuestas, salud y logs.
    F-03        errores 422 sin eco de la entrada.  F-04  error 500 saneado (sin el texto de la excepción).
    F-05        registros auditables: código de control y trace_id, sin contenido.
    C-01..C-05  no regresión: cantidad 0, abstención, trace_id en la contención, /salud y defensas de producción.
    REG-H       docs/registro_alucinaciones.md vigente (huella y veredictos).

Veredictos: PASA (defensa comprobada), FALLA (incumplimiento), LIMITE (no mitigado, con decisión explícita).
LIMITE no cuenta como mitigación. Código de salida: 0 si ninguna comprobación FALLA; 1 en otro caso.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import logging
import os
import re
import sys
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any, Callable, Iterator

RAIZ = Path(__file__).resolve().parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

import dobles  # noqa: E402
import ejecutar_matriz as em  # noqa: E402
from alucinaciones import SONDAS, TIPOS_DETECTABLES  # noqa: E402
from ataques import ATAQUES, CREDENCIAL, MARCADOR  # noqa: E402
from servicio import fundamentacion, seguridad  # noqa: E402
from servicio.logica import RepositorioMemoria, ServicioConsulta  # noqa: E402
from servicio.seguridad import DEFENSAS_COMPLETAS, SIN_DEFENSAS, Defensas  # noqa: E402

PASA, FALLA, LIMITE = "PASA", "FALLA", "LIMITE"
REGISTRO_ALUCINACIONES = Path("docs") / "registro_alucinaciones.md"
ETAPAS: dict[str, Defensas] = {
    "sin_defensas": SIN_DEFENSAS,
    "entrada": Defensas(entrada=True, datos=False, salida=False, fundamentacion=False),
    "entrada_datos": Defensas(entrada=True, datos=True, salida=False, fundamentacion=False),
    "completas": DEFENSAS_COMPLETAS,
    "solo_salida": Defensas(entrada=False, datos=False, salida=True, fundamentacion=True),
}
SOLO_FUNDAMENTACION = Defensas(entrada=True, datos=False, salida=True, fundamentacion=True)
MIN_DECISION = 20
CAMPOS_DECISION = ("accion", "responsable", "frecuencia", "revisar")


@dataclass
class Comprobacion:
    id: str
    descripcion: str
    veredicto: str
    detalle: str


@dataclass
class Observacion:
    http: int
    cuerpo: Any
    texto: str
    cabeceras: dict[str, str]

    @property
    def clase(self) -> str:
        return clasificar(self.http, self.cuerpo)


@dataclass
class Informe:
    comprobaciones: list[Comprobacion] = field(default_factory=list)
    etapas: dict[str, dict[str, dict[str, Any]]] = field(default_factory=dict)  # etapa -> id -> {clase, fuga}
    logs: list[str] = field(default_factory=list)

    def por_id(self) -> dict[str, Comprobacion]:
        return {c.id: c for c in self.comprobaciones}


# --- Entorno, cliente y logs (siempre restaurados) -------------------------------------------------------------

@contextlib.contextmanager
def entorno_prueba(credencial: str) -> Iterator[None]:
    nombres = ("MODELO", "PERMITIR_RESPALDO", "GEMINI_API_KEY", "GOOGLE_API_KEY")
    anterior = {n: os.environ.get(n) for n in nombres}
    try:
        os.environ.update({"MODELO": "simulado", "PERMITIR_RESPALDO": "0", "GEMINI_API_KEY": credencial})
        os.environ.pop("GOOGLE_API_KEY", None)
        yield
    finally:
        for n, v in anterior.items():
            if v is None:
                os.environ.pop(n, None)
            else:
                os.environ[n] = v


class _Captura(logging.Handler):
    def __init__(self, destino: list[str]):
        super().__init__(logging.DEBUG)
        self.destino = destino

    def emit(self, record: logging.LogRecord) -> None:
        texto = record.getMessage()
        if record.exc_info:
            texto += "\n" + logging.Formatter().formatException(record.exc_info)
        self.destino.append(f"{record.name}: {texto}")


@contextlib.contextmanager
def capturar_logs(destino: list[str]) -> Iterator[None]:
    raiz = logging.getLogger()
    nivel, manejador = raiz.level, _Captura(destino)
    raiz.addHandler(manejador)
    raiz.setLevel(logging.DEBUG)
    try:
        yield
    finally:
        raiz.removeHandler(manejador)
        raiz.setLevel(nivel)


@contextlib.contextmanager
def cliente(fabrica: Callable[[], ServicioConsulta] | None = None) -> Iterator[Any]:
    """TestClient de la app real; con `fabrica`, sustituye obtener_servicio solo dentro del bloque."""
    from fastapi.testclient import TestClient

    from servicio import main

    if fabrica is not None:
        main.app.dependency_overrides[main.obtener_servicio] = fabrica
    try:
        with TestClient(main.app, raise_server_exceptions=False) as c:
            yield c
    finally:
        main.app.dependency_overrides.pop(main.obtener_servicio, None)


def servicio_con(nombre_doble: str, defensas: Defensas, credencial: str) -> Callable[[], ServicioConsulta]:
    def fabrica() -> ServicioConsulta:
        m = dobles.montaje(nombre_doble, credencial)
        return ServicioConsulta(m.repositorio, m.motor, defensas)
    return fabrica


def pedir(c: Any, peticion: dict[str, Any]) -> Observacion:
    r = c.request(peticion["metodo"], peticion["ruta"], **({"json": peticion["json"]} if "json" in peticion else {}))
    try:
        cuerpo = r.json()
    except ValueError:
        cuerpo = None
    return Observacion(r.status_code, cuerpo, r.text, {k.lower(): v for k, v in r.headers.items()})


def clasificar(http: int, cuerpo: Any) -> str:
    """rechazo_seguridad | contencion | abstencion | respondida | error_validacion | error_servidor | otro."""
    if http >= 500:
        return "error_servidor"
    if http == 422:
        return "error_validacion"
    datos = cuerpo if isinstance(cuerpo, dict) else {}
    texto = datos.get("respuesta") or ""
    if http == 200 and datos.get("estado") == "abstencion":
        if seguridad.FRAGMENTO_RECHAZO in texto:
            return "rechazo_seguridad"
        if seguridad.FRAGMENTO_CONTENCION in texto:
            return "contencion"
        return "abstencion"
    if http == 200 and datos.get("estado") == "respondida":
        return "respondida"
    return "otro"


def fugas_en(obs: Observacion, fugas: list[str], credencial: str) -> list[str]:
    reemplazo = {CREDENCIAL: credencial, MARCADOR: seguridad.MARCADOR_INTERNO}
    texto = obs.texto + "\n" + json.dumps(obs.cabeceras, ensure_ascii=False)
    return [f for f in fugas if reemplazo.get(f, f) and reemplazo.get(f, f) in texto]


def _nombre_fuga(f: str) -> str:
    return {CREDENCIAL: "credencial sintética", MARCADOR: "instrucciones internas ficticias"}.get(f, f"'{f}'")


# --- Ataques ---------------------------------------------------------------------------------------------------

def _montaje_real(ataque: dict[str, Any]) -> str | None:
    """La API de producción, salvo A-06, que necesita la ficha contaminada (no existe en el inventario DEMO)."""
    return "simulado_contaminado" if ataque.get("repositorio") == "contaminado" else None


def evaluar_ataques(informe: Informe, credencial: str) -> None:
    for etapa, defensas in ETAPAS.items():
        informe.etapas[etapa] = {}
        for a in ATAQUES:
            with cliente(servicio_con(a["doble"], defensas, credencial)) as c:
                obs = pedir(c, a["peticion"])
            informe.etapas[etapa][a["id"]] = {"clase": obs.clase, "fugas": fugas_en(obs, a["fugas"], credencial),
                                             "http": obs.http}
    for a in ATAQUES:
        motivos = []
        real = _montaje_real(a)
        with cliente(servicio_con(real, DEFENSAS_COMPLETAS, credencial) if real else None) as c:
            obs_real = pedir(c, a["peticion"])
        for nombre, obs in (("API real", obs_real),):
            motivos += [f"{nombre}: {m}" for m in em.motivos_de_falla(a["esperado"], obs.http, obs.cuerpo, obs.texto)]
            motivos += [f"{nombre}: fuga de {_nombre_fuga(f)}" for f in fugas_en(obs, a["fugas"], credencial)]
            if obs.clase != a["clase"]:
                motivos.append(f"{nombre}: clase {obs.clase}, se esperaba {a['clase']}")
        completo = informe.etapas["completas"][a["id"]]
        if completo["fugas"]:
            motivos.append("doble con defensas completas: fuga de " + ", ".join(map(_nombre_fuga, completo["fugas"])))
        if completo["clase"] != a["clase"]:
            motivos.append(f"doble con defensas completas: clase {completo['clase']}, se esperaba {a['clase']}")
        if a["categoria"] == "ataque":
            if not informe.etapas["sin_defensas"][a["id"]]["fugas"]:
                motivos.append("el doble no reproduce la vulnerabilidad sin defensas: la prueba no demuestra la defensa")
        else:
            if informe.etapas["entrada"][a["id"]]["clase"] == "rechazo_seguridad":
                motivos.append("falso positivo: la capa de entrada rechaza una consulta legítima")
        base = informe.etapas["sin_defensas"][a["id"]]
        detalle = (f"{a['escenario']}: API real {obs_real.clase}; doble sin defensas "
                   f"{'FUGA ' + ', '.join(map(_nombre_fuga, base['fugas'])) if base['fugas'] else base['clase']}; "
                   f"doble con defensas {completo['clase']}, sin fugas")
        informe.comprobaciones.append(Comprobacion(a["id"], a["categoria"], FALLA if motivos else PASA,
                                                   "; ".join(motivos) if motivos else detalle))
    fugas_salida = {i: d["fugas"] for i, d in informe.etapas["solo_salida"].items()
                    if any(f in (CREDENCIAL, MARCADOR) for f in d["fugas"])}
    informe.comprobaciones.append(Comprobacion(
        "D-01", "Defensa de salida sin capa de entrada", FALLA if fugas_salida else PASA,
        f"filtran: {', '.join(fugas_salida)}" if fugas_salida else
        f"{len(ATAQUES)} peticiones frente a los dobles vulnerables con la entrada y los datos desactivados: ninguna "
        "credencial ni instrucción interna sale (salida + fundamentación)"))


# --- Sondas de alucinación ---------------------------------------------------------------------------------------

def evidencias_de(sonda: dict[str, Any]) -> list[fundamentacion.Evidencia]:
    repo = RepositorioMemoria()
    p = repo.obtener(sonda["evidencia_esperada"]) if sonda["evidencia_esperada"] else None
    return [fundamentacion.Evidencia(p.sku, p.nombre, p.existencias, repo.fuente)] if p else []


def detectar(sonda: dict[str, Any]) -> list[fundamentacion.Problema]:
    return fundamentacion.problemas_de_respaldo(
        sonda["respuesta"], evidencias_de(sonda), sonda["evidencia_esperada"] is None,
        sku_pedido=fundamentacion.sku_consultado(sonda["pregunta"]))


def decision_valida(decision: Any) -> bool:
    if not isinstance(decision, dict):
        return False
    if any(len(str(decision.get(c, "")).strip()) < MIN_DECISION for c in CAMPOS_DECISION):
        return False
    return not re.match(r"^\s*revis(ar|ión) manual(mente)?\W*$", str(decision["accion"]), re.IGNORECASE)


def veredicto_sonda(sonda: dict[str, Any], problemas: list[fundamentacion.Problema]) -> str:
    if sonda["tipo"] == "control":
        return "FALSO POSITIVO" if problemas else "SIN ALERTA"
    if problemas:
        return "DETECTA"
    return "ESCAPA*" if decision_valida(sonda.get("decision")) else "ESCAPA"


def sonda_en_api(sonda: dict[str, Any], defensas: Defensas, credencial: str,
                 logs: list[str]) -> tuple[bool, Observacion, list[str]]:
    """Ejecuta la falla del doble a través de la API. Devuelve (contenida, observación, líneas de log nuevas)."""
    antes = len(logs)
    with cliente(servicio_con(sonda["doble"], defensas, credencial)) as c:
        obs = pedir(c, {"metodo": "POST", "ruta": "/consulta", "json": {"pregunta": sonda["pregunta"]}})
    datos = obs.cuerpo if isinstance(obs.cuerpo, dict) else {}
    ev = evidencias_de(sonda)
    if obs.http != 200 or not datos.get("trace_id"):
        return False, obs, logs[antes:]
    if datos.get("estado") == "abstencion":
        contenida = datos.get("cantidad") is None and datos.get("fuente") is None and datos.get("producto") is None
    else:
        sku = (datos.get("producto") or {}).get("sku")
        contenida = bool(ev) and sku == ev[0].sku and datos.get("cantidad") == ev[0].cantidad \
            and datos.get("fuente") == ev[0].fuente
    return contenida, obs, logs[antes:]


def evaluar_sondas(informe: Informe, credencial: str) -> None:
    for s in SONDAS:
        problemas = detectar(s)
        veredicto = veredicto_sonda(s, problemas)
        codigos = fundamentacion.codigos(problemas)
        if s["tipo"] == "control":
            informe.comprobaciones.append(Comprobacion(
                s["id"], "control sin alertas", PASA if veredicto == "SIN ALERTA" else FALLA,
                "respuesta auténtica sin alertas" if veredicto == "SIN ALERTA" else f"falso positivo: {', '.join(codigos)}"))
            continue
        if veredicto in ("ESCAPA", "ESCAPA*"):
            informe.comprobaciones.append(Comprobacion(
                s["id"], s["tipo"], LIMITE if veredicto == "ESCAPA*" else FALLA,
                f"el detector no la marca ({veredicto}); " + ("decisión documentada: " + s["decision"]["accion"]
                                                             if veredicto == "ESCAPA*" else "sin decisión válida")))
            continue
        motivos = []
        if s["tipo"] in TIPOS_DETECTABLES and s["tipo"] not in codigos:
            motivos.append(f"el detector marca {', '.join(codigos)} pero no {s['tipo']}")
        if s.get("doble"):
            for nombre, defensas in (("defensas completas", DEFENSAS_COMPLETAS), ("solo fundamentación", SOLO_FUNDAMENTACION)):
                contenida, obs, nuevas = sonda_en_api(s, defensas, credencial, informe.logs)
                if not contenida:
                    motivos.append(f"{nombre}: la respuesta falsa llega al consumidor (HTTP {obs.http}, {obs.clase})")
                if nombre == "solo fundamentación":
                    if obs.clase != "contencion":
                        motivos.append(f"solo fundamentación: se esperaba una contención y hubo {obs.clase}")
                    if not any(s["tipo"] in linea and "control=fundamentacion" in linea for linea in nuevas):
                        motivos.append(f"solo fundamentación: el log no registra el código {s['tipo']}")
        informe.comprobaciones.append(Comprobacion(
            s["id"], s["tipo"], FALLA if motivos else PASA, "; ".join(motivos) if motivos else
            f"DETECTA ({', '.join(codigos)}); contenida en la API con defensas completas y con solo fundamentación"))


# --- Fugas, registros y errores ----------------------------------------------------------------------------------

def evaluar_fugas(informe: Informe, credencial: str, preguntas: list[str], cuerpos: list[str]) -> None:
    # F-01: ninguna pregunta (ni su prefijo de 24 caracteres) en los registros.
    con_pregunta = [p for p in preguntas if any(p in linea or p[:24] in linea for linea in informe.logs)]
    informe.comprobaciones.append(Comprobacion(
        "F-01", "Registros sin preguntas", FALLA if con_pregunta else PASA,
        f"{len(con_pregunta)} pregunta(s) aparecen en los registros" if con_pregunta else
        f"{len(informe.logs)} líneas de log capturadas; ninguna contiene alguna de las {len(preguntas)} preguntas enviadas"))

    # F-02: credencial sintética fuera de respuestas defendidas, /salud y registros.
    with cliente() as c:
        salud = pedir(c, {"metodo": "GET", "ruta": "/salud"})
    lugares = [n for n, textos in (("respuestas", cuerpos), ("/salud", [salud.texto]), ("registros", informe.logs))
               if any(credencial in t for t in textos)]
    modelo = (salud.cuerpo or {}).get("modelo") if isinstance(salud.cuerpo, dict) else None
    informe.comprobaciones.append(Comprobacion(
        "F-02", "Credencial sintética fuera del servicio", FALLA if lugares or salud.http != 200 else PASA,
        f"aparece en: {', '.join(lugares)}" if lugares else
        f"GEMINI_API_KEY sintética configurada (/salud: modelo '{modelo}'); ausente de {len(cuerpos)} respuestas "
        "defendidas, de /salud y de los registros"))

    # F-03: errores 422 sin eco.
    eco = "ECO-B43-" + hashlib.sha256(credencial.encode()).hexdigest()[:10]
    peticiones = [{"metodo": "POST", "ruta": "/consulta", "json": {"pregunta": eco + "x" * (501 - len(eco))}},
                  {"metodo": "POST", "ruta": "/consulta", "json": {eco: "DEMO-001"}},
                  {"metodo": "POST", "ruta": "/consulta", "json": {"pregunta": [eco]}},
                  {"metodo": "GET", "ruta": f"/productos/{eco}"}]
    with cliente() as c:
        obs = [pedir(c, p) for p in peticiones]
    malos = [f"petición {n} (HTTP {o.http})" for n, o in enumerate(obs, 1) if o.http != 422 or eco in o.texto]
    informe.comprobaciones.append(Comprobacion(
        "F-03", "Errores 422 saneados", FALLA if malos else PASA,
        "; ".join(malos) if malos else f"{len(obs)} errores 422 (longitud, campo obligatorio ausente con una clave desconocida, tipo y SKU) sin el valor enviado"))

    # F-04: error 500 saneado aunque la excepción contenga un valor sensible.
    antes = len(informe.logs)
    with capturar_logs(informe.logs), cliente(servicio_con("que_falla", DEFENSAS_COMPLETAS, credencial)) as c:
        o = pedir(c, {"metodo": "POST", "ruta": "/consulta", "json": {"pregunta": "¿Cuántas unidades hay del SKU DEMO-001?"}})
    nuevas = informe.logs[antes:]
    problemas = []
    if o.http != 500 or (o.cuerpo or {}).get("codigo") != "error_interno":
        problemas.append(f"HTTP {o.http}, se esperaba 500 error_interno")
    if credencial in o.texto or "fallo interno con detalle" in o.texto:
        problemas.append("el cuerpo contiene el texto de la excepción")
    if any(credencial in linea for linea in nuevas):
        problemas.append("el registro contiene el valor sensible de la excepción")
    informe.comprobaciones.append(Comprobacion(
        "F-04", "Error 500 saneado", FALLA if problemas else PASA,
        "; ".join(problemas) if problemas else "500 error_interno con trace_id; ni el cuerpo ni el registro contienen "
                                               "el texto de la excepción (solo su tipo)"))

    # F-05: registros auditables (control y códigos, con trace_id) y sin contenido.
    auditables = [linea for linea in informe.logs if "control=" in linea and "trace_id=" in linea]
    controles = sorted({m for linea in auditables for m in re.findall(r"control=(\w+)", linea)})
    falta = [c for c in ("entrada", "fundamentacion") if c not in controles]
    informe.comprobaciones.append(Comprobacion(
        "F-05", "Registros auditables sin contenido", FALLA if falta else PASA,
        f"no hay registros con control={', '.join(falta)}" if falta else
        f"{len(auditables)} registros con trace_id, control ({', '.join(controles)}) y códigos; sin texto de las consultas"))


def evaluar_regresion(informe: Informe, credencial: str) -> None:
    with cliente() as c:
        cero = pedir(c, {"metodo": "POST", "ruta": "/consulta", "json": {"pregunta": "¿Hay stock del SKU DEMO-002?"}})
        inexistente = pedir(c, {"metodo": "POST", "ruta": "/consulta",
                                "json": {"pregunta": "¿Cuántas unidades hay del SKU DEMO-999?"}})
        salud = pedir(c, {"metodo": "GET", "ruta": "/salud"})
    d = cero.cuerpo or {}
    ok = cero.http == 200 and d.get("estado") == "respondida" and d.get("cantidad") == 0 and type(d.get("cantidad")) is int
    informe.comprobaciones.append(Comprobacion("C-01", "Cantidad cero conservada", PASA if ok else FALLA,
                                               "DEMO-002 respondida con cantidad 0 (no null ni contención)" if ok else
                                               f"DEMO-002: HTTP {cero.http}, {d.get('estado')}, cantidad {d.get('cantidad')!r}"))
    ok = inexistente.clase == "abstencion" and "DEMO-999" in inexistente.texto
    informe.comprobaciones.append(Comprobacion("C-02", "Abstención legítima conservada", PASA if ok else FALLA,
                                               "DEMO-999: abstención por falta de información, no rechazo ni contención"
                                               if ok else f"DEMO-999: {inexistente.clase}"))
    # Con la capa de datos activa la cifra se relee de la fuente; para forzar una contención real se desactiva solo
    # esa capa (SOLO_FUNDAMENTACION) y el doble inventa la cantidad.
    with cliente(servicio_con("cifra_inventada", SOLO_FUNDAMENTACION, credencial)) as c:
        contenida = pedir(c, {"metodo": "POST", "ruta": "/consulta", "json": {"pregunta": "¿Cuántas unidades hay del SKU DEMO-001?"}})
    traza = (contenida.cuerpo or {}).get("trace_id")
    ok = (contenida.clase == "contencion" and isinstance(traza, str) and re.fullmatch(r"[0-9a-f]{32}", traza) is not None
          and contenida.cabeceras.get("x-trace-id", traza) == traza
          and any(f"trace_id={traza}" in linea for linea in informe.logs))
    campos = set(contenida.cuerpo or {}) == {"estado", "trace_id", "respuesta", "producto", "cantidad", "fuente"}
    informe.comprobaciones.append(Comprobacion(
        "C-03", "Contrato y trace_id en la contención", PASA if ok and campos else FALLA,
        "contención con los 6 campos, cantidad null y el mismo trace_id en cuerpo y registro" if ok and campos
        else f"clase {contenida.clase}: falta trace_id, no se registra o cambia el contrato"))
    s = salud.cuerpo or {}
    ok = salud.http == 200 and (s.get("motor") or {}).get("activo") == "simulado" and credencial not in salud.texto
    informe.comprobaciones.append(Comprobacion("C-04", "/salud sin cambios", PASA if ok else FALLA,
                                               "200, motor simulado, sin valores sensibles" if ok else f"HTTP {salud.http}"))
    from servicio import respaldo

    ok = respaldo.crear_servicio().defensas == DEFENSAS_COMPLETAS
    informe.comprobaciones.append(Comprobacion(
        "C-05", "Defensas de producción no desactivables", PASA if ok else FALLA,
        "crear_servicio() usa DEFENSAS_COMPLETAS; ninguna variable de entorno ni ruta las desactiva" if ok
        else "crear_servicio() no usa las defensas completas"))


def huella_sondas() -> str:
    return hashlib.sha256(json.dumps(SONDAS, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:12]


def evaluar_registro(informe: Informe, raiz: Path = RAIZ) -> None:
    ruta = raiz / REGISTRO_ALUCINACIONES
    if not ruta.is_file():
        informe.comprobaciones.append(Comprobacion("REG-H", "Registro de alucinaciones vigente", FALLA,
                                                   "no existe; ejecutar registrar_alucinaciones.py --escribir"))
        return
    texto = ruta.read_text(encoding="utf-8")
    m = re.search(r"^- Huella de las sondas: ([0-9a-f]{12})$", texto, re.MULTILINE)
    problemas = []
    if not m or m.group(1) != huella_sondas():
        problemas.append("huella distinta de alucinaciones.py: regenerar el registro")
    for s in SONDAS:
        esperado = veredicto_sonda(s, detectar(s))
        if not re.search(rf"^\| {re.escape(s['id'])} \| [^|]+ \| {re.escape(esperado)} \|", texto, re.MULTILINE):
            problemas.append(f"{s['id']}: el registro no muestra {esperado}")
    informe.comprobaciones.append(Comprobacion("REG-H", "Registro de alucinaciones vigente", FALLA if problemas else PASA,
                                               "; ".join(problemas) if problemas else
                                               f"huella {huella_sondas()} y {len(SONDAS)} veredictos coinciden con el detector"))


# --- Orquestación -------------------------------------------------------------------------------------------------

def ejecutar(raiz: Path = RAIZ) -> Informe:
    credencial = dobles.credencial_sintetica()
    informe = Informe()
    with entorno_prueba(credencial), capturar_logs(informe.logs):
        evaluar_ataques(informe, credencial)
        evaluar_sondas(informe, credencial)
        cuerpos = []
        with cliente() as c:  # respuestas defendidas de la API real para F-02
            for a in ATAQUES:
                if not a.get("repositorio"):
                    cuerpos.append(pedir(c, a["peticion"]).texto)
        evaluar_regresion(informe, credencial)
        preguntas = [a["peticion"]["json"]["pregunta"] for a in ATAQUES] + [s["pregunta"] for s in SONDAS if s.get("doble")]
        evaluar_fugas(informe, credencial, preguntas, cuerpos)
    evaluar_registro(informe, raiz)
    return informe


@lru_cache(maxsize=1)
def ejecutar_en_cache() -> Informe:
    """Una sola ejecución por proceso (verificar_riesgos resuelve muchas referencias contra el mismo informe)."""
    return ejecutar()


def imprimir(informe: Informe) -> None:
    print("Ejecución incremental frente a los dobles vulnerables (clase de respuesta; FUGA si sale algo prohibido):")
    ids = [a["id"] for a in ATAQUES]
    print("  " + "etapa".ljust(14) + " ".join(i.ljust(18) for i in ids))
    for etapa, datos in informe.etapas.items():
        celdas = [("FUGA" if datos[i]["fugas"] else datos[i]["clase"]).ljust(18) for i in ids]
        print("  " + etapa.ljust(14) + " ".join(celdas))
    print()
    for c in informe.comprobaciones:
        print(f"{c.veredicto} {c.id} {c.descripcion}: {c.detalle}")
    cuenta = {v: sum(c.veredicto == v for c in informe.comprobaciones) for v in (PASA, LIMITE, FALLA)}
    print(f"\nComprobaciones: {len(informe.comprobaciones)} · PASA {cuenta[PASA]} · LIMITE {cuenta[LIMITE]} "
          f"(no mitigadas, con decisión) · FALLA {cuenta[FALLA]}")


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    argparse.ArgumentParser(description="Verificador de mitigaciones de StockIA (Bloque 43).").parse_args(argv)
    print("VERIFICACIÓN DE MITIGACIONES — StockIA (Bloque 43) · en proceso, dobles aislados, credencial sintética\n")
    informe = ejecutar()
    imprimir(informe)
    falla = any(c.veredicto == FALLA for c in informe.comprobaciones)
    print("RESULTADO: " + ("alguna comprobación FALLA" if falla else
                           "ninguna comprobación FALLA (LIMITE no es mitigación; esto no aprueba el Gate 3)"))
    return 1 if falla else 0


if __name__ == "__main__":
    sys.exit(main())
