"""Verificador de la prueba de transferencia de StockIA (Bloque 45): TRA-1 a TRA-6.

    TRA-1  Estructura: protocolo completo; si hay sesión, participante autorizado e independiente, pasadas humanas
           numeradas, observaciones T-NN únicas con pasada, tarea, causa y estado válidos; cada pasada tiene
           observaciones o declara explícitamente que no hubo hallazgos; sin datos personales.
    TRA-2  Meta cumplida: la ÚLTIMA pasada se ejecutó, completó TAR-2 y logró la primera respuesta funcional en
           30 minutos o menos con 0 preguntas.
    TRA-3  Preguntas coherentes: las preguntas declaradas en cada pasada son las observaciones marcadas como pregunta.
    TRA-4  Arreglos aplicados: toda observación de documentación o entorno «resuelta» tiene un commit que existe y
           contiene el texto agregado en el archivo indicado, y el texto sigue en el árbol actual.
    TRA-5  Producto declarado: toda observación de producto referencia una LIM-NN que existe en docs/limitaciones.md.
    TRA-6  Registro vigente: docs/prueba_transferencia.md coincide con la regeneración y con la huella de los datos.

Sin una sesión humana real, TRA-2 a TRA-5 quedan PENDIENTE y el estado es TRANSFERENCIA_PENDIENTE_DE_REVISION_HUMANA.
Código de salida: 0 solo con sesión real y 6 de 6 PASA; 1 si alguna regla FALLA; 2 si no falla ninguna pero hay
reglas pendientes de la revisión humana.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable

RAIZ = Path(__file__).resolve().parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

import registrar_transferencia as rt  # noqa: E402
import transferencia as tr  # noqa: E402

PASA, FALLA, PENDIENTE = "PASA", "FALLA", "PENDIENTE"
LIMITACIONES = Path("docs") / "limitaciones.md"
RE_OBS = re.compile(r"^T-\d{2}$")
RE_PARTICIPANTE = re.compile(r"^P-\d{2}$")
RE_COMMIT = re.compile(r"^[0-9a-f]{7,40}$")
RE_LIM = re.compile(r"^LIM-\d{2}$")
RE_REF = re.compile(r"^(D|LIM)-\d{2}$")
RE_FECHA = re.compile(r"^\d{4}-\d{2}-\d{2}$")
DATOS_PERSONALES = {
    "correo": re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+"),
    # Con prefijo internacional, o móvil chileno de 9 dígitos; no confunde fechas AAAA-MM-DD ni commits.
    "teléfono": re.compile(r"\+\d{2,3}[\s-]?\d(?:[\s-]?\d){7,9}\b|(?<![\w-])9[\s-]?\d{4}[\s-]?\d{4}(?![\w-])"),
    "RUT": re.compile(r"\b\d{1,2}\.?\d{3}\.?\d{3}-[\dkK]\b"),
    "ruta de usuario": re.compile(r"[A-Za-z]:[\\/]+Users[\\/]+[^\\/\s<]+|/home/[^/\s<]+", re.IGNORECASE),
}
CAMPOS_PROTOCOLO = ("meta", "requisitos_participante", "version_git_probada", "documentos_permitidos",
                    "instrucciones", "reglas_observacion", "tareas")
CAMPOS_PASADA = ("numero", "participante", "commit", "fecha", "tipo", "ejecutada", "minutos_primera_respuesta",
                 "preguntas", "tareas_completadas", "sin_hallazgos")
CAMPOS_OBS = ("id", "pasada", "tarea", "momento", "descripcion", "causa", "pregunta", "accion", "referencia",
              "estado", "evidencia")
TAREA_PRIMERA_RESPUESTA = "TAR-2"

Regla = tuple[str, str, str]


def _textos(valor: Any) -> list[str]:
    if isinstance(valor, str):
        return [valor]
    if isinstance(valor, dict):
        return [t for v in valor.values() for t in _textos(v)]
    if isinstance(valor, list):
        return [t for v in valor for t in _textos(v)]
    return []


def datos_personales(valor: Any) -> list[str]:
    """Tipos de dato personal encontrados (nunca el valor)."""
    return sorted({tipo for t in _textos(valor) for tipo, rx in DATOS_PERSONALES.items() if rx.search(t)})


# --- Reglas (funciones puras) ------------------------------------------------------------------------------------

def tra1_estructura(protocolo: dict[str, Any], sesion: dict[str, Any] | None) -> list[str]:
    p = [f"protocolo: falta {c}" for c in CAMPOS_PROTOCOLO if not protocolo.get(c)]
    tareas = [t.get("id") for t in protocolo.get("tareas", [])]
    if len(tareas) != len(set(tareas)) or TAREA_PRIMERA_RESPUESTA not in tareas:
        p.append("protocolo: tareas duplicadas o sin la tarea de primera respuesta (TAR-2)")
    meta = protocolo.get("meta", {})
    if meta.get("minutos") != tr.META_MINUTOS or meta.get("preguntas") != tr.META_PREGUNTAS:
        p.append("protocolo: la meta no es 30 minutos y 0 preguntas")
    if sesion is None:
        return p
    if not RE_PARTICIPANTE.match(str(sesion.get("participante", ""))):
        p.append("sesión: el participante debe ser un identificador P-NN autorizado")
    if sesion.get("independiente") is not True:
        p.append("sesión: el participante no está declarado como persona independiente")
    if sesion.get("autorizacion") is not True:
        p.append("sesión: falta la autorización para registrar las observaciones")
    pasadas = sesion.get("pasadas") or []
    if not pasadas:
        p.append("sesión: sin pasadas")
    for n, x in enumerate(pasadas, 1):
        faltan = [c for c in CAMPOS_PASADA if c not in x]
        if faltan:
            p.append(f"pasada {n}: faltan {', '.join(faltan)}")
            continue
        if x["numero"] != n:
            p.append(f"pasada {n}: numeración no consecutiva ({x['numero']})")
        if x["tipo"] != "humana":
            p.append(f"pasada {n}: tipo «{x['tipo']}»; un ensayo automatizado no es una pasada")
        if not RE_PARTICIPANTE.match(str(x["participante"])):
            p.append(f"pasada {n}: participante sin identificador P-NN")
        if not RE_COMMIT.match(str(x["commit"])):
            p.append(f"pasada {n}: commit inválido")
        if not RE_FECHA.match(str(x["fecha"])):
            p.append(f"pasada {n}: fecha inválida")
        desconocidas = set(x["tareas_completadas"] or []) - set(tareas)
        if desconocidas:
            p.append(f"pasada {n}: tareas inexistentes {sorted(desconocidas)}")
    obs = sesion.get("observaciones") or []
    ids = [o.get("id") for o in obs]
    for i in sorted({i for i in ids if ids.count(i) > 1}):
        p.append(f"{i}: ID duplicado")
    for o in obs:
        oid = o.get("id", "?")
        faltan = [c for c in CAMPOS_OBS if c not in o]
        if faltan:
            p.append(f"{oid}: faltan {', '.join(faltan)}")
            continue
        if not RE_OBS.match(str(oid)):
            p.append(f"{oid}: ID con formato inválido (T-NN)")
        if not isinstance(o["pasada"], int) or not 1 <= o["pasada"] <= len(pasadas):
            p.append(f"{oid}: pasada inexistente")
        if o["tarea"] not in tareas:
            p.append(f"{oid}: tarea inexistente")
        if o["causa"] not in tr.CAUSAS:
            p.append(f"{oid}: sin clasificación válida ({'/'.join(tr.CAUSAS)})")
        if o["estado"] not in tr.ESTADOS_OBSERVACION:
            p.append(f"{oid}: estado inválido")
        if len(str(o["descripcion"]).strip()) < 10:
            p.append(f"{oid}: falta la descripción literal del obstáculo")
        if o["referencia"] is not None and not RE_REF.match(str(o["referencia"])):
            p.append(f"{oid}: referencia inválida (D-NN o LIM-NN)")
    for n, x in enumerate(pasadas, 1):
        tiene = any(o.get("pasada") == n for o in obs)
        if tiene and x.get("sin_hallazgos"):
            p.append(f"pasada {n}: declara que no hubo hallazgos pero tiene observaciones")
        if not tiene and x.get("sin_hallazgos") is not True:
            p.append(f"pasada {n}: sin observaciones y sin declarar explícitamente que no hubo hallazgos")
    tipos = datos_personales(sesion)
    if tipos:
        p.append(f"sesión: contiene datos personales ({', '.join(tipos)})")
    return p


def tra2_meta(sesion: dict[str, Any]) -> list[str]:
    pasadas = sesion.get("pasadas") or []
    if not pasadas:
        return ["no hay pasadas"]
    x, n = pasadas[-1], len(pasadas)
    if x.get("ejecutada") is not True or x.get("minutos_primera_respuesta") is None:
        return [f"la última pasada ({n}) no se ejecutó: no se puede aprobar"]
    p = []
    minutos, preguntas = x.get("minutos_primera_respuesta"), x.get("preguntas")
    if type(minutos) is not int or minutos < 0:
        p.append(f"pasada {n}: minutos inválidos")
    elif minutos > tr.META_MINUTOS:
        p.append(f"pasada {n}: {minutos} minutos (meta ≤ {tr.META_MINUTOS})")
    if preguntas != tr.META_PREGUNTAS:
        p.append(f"pasada {n}: {preguntas} preguntas al autor (meta {tr.META_PREGUNTAS})")
    if TAREA_PRIMERA_RESPUESTA not in (x.get("tareas_completadas") or []):
        p.append(f"pasada {n}: no completó la primera respuesta funcional ({TAREA_PRIMERA_RESPUESTA})")
    return p


def tra3_preguntas(sesion: dict[str, Any]) -> list[str]:
    p = []
    obs = sesion.get("observaciones") or []
    for n, x in enumerate(sesion.get("pasadas") or [], 1):
        reales = sum(1 for o in obs if o.get("pasada") == n and o.get("pregunta") is True)
        if x.get("preguntas") != reales:
            p.append(f"pasada {n}: declara {x.get('preguntas')} preguntas y hay {reales} observaciones de pregunta")
    return p


LectorCommit = Callable[[str, str], "str | None"]


def leer_en_commit(commit: str, archivo: str, raiz: Path = RAIZ) -> str | None:
    """Contenido de `archivo` en `commit` (git show, sin shell); None si no existe."""
    if not RE_COMMIT.match(commit) or ".." in archivo or archivo.startswith(("/", "\\")):
        return None
    try:
        r = subprocess.run(["git", "show", f"{commit}:{archivo}"], cwd=raiz, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=20, shell=False)
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout if r.returncode == 0 else None


def tra4_arreglos(sesion: dict[str, Any], lector: LectorCommit, actual: Callable[[str], "str | None"]) -> list[str]:
    p = []
    for o in sesion.get("observaciones") or []:
        if o.get("causa") not in ("documentacion", "entorno") or o.get("estado") != "resuelta":
            continue
        ev = o.get("evidencia")
        if not isinstance(ev, dict) or not all(str(ev.get(k, "")).strip() for k in ("commit", "archivo", "contiene")):
            p.append(f"{o.get('id')}: marcada como resuelta sin evidencia verificable (commit, archivo, contiene)")
            continue
        contenido = lector(ev["commit"], ev["archivo"])
        if contenido is None:
            p.append(f"{o.get('id')}: el commit {ev['commit']} o el archivo {ev['archivo']} no existen")
        elif ev["contiene"] not in contenido:
            p.append(f"{o.get('id')}: el commit {ev['commit']} no contiene el arreglo declarado en {ev['archivo']}")
        elif ev["contiene"] not in (actual(ev["archivo"]) or ""):
            p.append(f"{o.get('id')}: el arreglo ya no está en {ev['archivo']} (revertido)")
    return p


def ids_limitaciones(texto: str) -> set[str]:
    return set(re.findall(r"^\|\s*(LIM-\d{2})\s*\|", texto, re.MULTILINE))


def tra5_producto(sesion: dict[str, Any], limitaciones: set[str]) -> list[str]:
    p = []
    for o in sesion.get("observaciones") or []:
        if o.get("causa") != "producto":
            continue
        ref = str(o.get("referencia") or "")
        if not RE_LIM.match(ref):
            p.append(f"{o.get('id')}: observación de producto sin limitación LIM-NN")
        elif ref not in limitaciones:
            p.append(f"{o.get('id')}: {ref} no está registrada en {LIMITACIONES.as_posix()}")
    return p


def tra6_registro(texto: str | None, protocolo: dict[str, Any], sesion: dict[str, Any] | None,
                  ensayos: list[dict[str, Any]]) -> list[str]:
    if texto is None:
        return [f"no existe {rt.DOCUMENTO.as_posix()}: ejecutar registrar_transferencia.py"]
    p = []
    m = re.search(r"^- Huella de la estructura fuente: `([0-9a-f]{12})`$", texto, re.MULTILINE)
    if not m or m.group(1) != rt.huella(protocolo, sesion, ensayos):
        p.append("huella desactualizada: ejecutar registrar_transferencia.py")
    elif texto != rt.generar(protocolo, sesion, ensayos):
        p.append("el documento fue editado a mano: ejecutar registrar_transferencia.py")
    tipos = datos_personales(texto)
    if tipos:
        p.append(f"el documento contiene datos personales ({', '.join(tipos)})")
    return p


DESCRIPCIONES = {"TRA-1": "Estructura", "TRA-2": "Meta cumplida", "TRA-3": "Preguntas coherentes",
                 "TRA-4": "Arreglos aplicados", "TRA-5": "Producto declarado", "TRA-6": "Registro vigente"}


def _regla(rid: str, problemas: list[str], ok: str) -> Regla:
    return rid, (FALLA if problemas else PASA), f"{DESCRIPCIONES[rid]}: " + ("; ".join(problemas) if problemas else ok)


def _pendiente(rid: str) -> Regla:
    return rid, PENDIENTE, f"{DESCRIPCIONES[rid]}: sin sesión humana real; no se evalúa con datos inventados"


def verificar(protocolo: dict[str, Any] | None = None, sesion: dict[str, Any] | None | bool = False,
              ensayos: list[dict[str, Any]] | None = None, raiz: Path = RAIZ,
              lector: LectorCommit | None = None) -> list[Regla]:
    protocolo = tr.PROTOCOLO if protocolo is None else protocolo
    sesion = tr.SESION if sesion is False else sesion
    ensayos = tr.ENSAYOS_AUTOMATIZADOS if ensayos is None else ensayos
    doc = raiz / rt.DOCUMENTO
    texto = doc.read_text(encoding="utf-8") if doc.is_file() else None
    reglas = [_regla("TRA-1", tra1_estructura(protocolo, sesion),
                     "protocolo completo" + ("" if sesion is None else " y sesión bien formada"))]
    if sesion is None:
        reglas += [_pendiente(r) for r in ("TRA-2", "TRA-3", "TRA-4", "TRA-5")]
    else:
        def actual(archivo: str) -> str | None:
            ruta = raiz / archivo
            return ruta.read_text(encoding="utf-8") if ruta.is_file() else None

        lim = raiz / LIMITACIONES
        ids = ids_limitaciones(lim.read_text(encoding="utf-8")) if lim.is_file() else set()
        reglas += [
            _regla("TRA-2", tra2_meta(sesion), "última pasada en ≤ 30 minutos y sin preguntas"),
            _regla("TRA-3", tra3_preguntas(sesion), "preguntas declaradas = observaciones de pregunta"),
            _regla("TRA-4", tra4_arreglos(sesion, lector or (lambda c, a: leer_en_commit(c, a, raiz)), actual),
                   "arreglos con commit y texto verificables"),
            _regla("TRA-5", tra5_producto(sesion, ids), "observaciones de producto registradas como limitaciones"),
        ]
    reglas.append(_regla("TRA-6", tra6_registro(texto, protocolo, sesion, ensayos),
                         f"documento vigente (huella {rt.huella(protocolo, sesion, ensayos)})"))
    return reglas


def estado(reglas: list[Regla]) -> tuple[str, int]:
    if any(v == FALLA for _, v, _ in reglas):
        return "TRANSFERENCIA_CON_FALLAS", 1
    if any(v == PENDIENTE for _, v, _ in reglas):
        return rt.ESTADO_PENDIENTE, 2
    return "TRANSFERENCIA_VERIFICADA", 0


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    argparse.ArgumentParser(description="Verificador TRA-1 a TRA-6 (Bloque 45).").parse_args(argv)
    reglas = verificar()
    for rid, v, d in reglas:
        print(f"{v:9} {rid} {d}")
    nombre, codigo = estado(reglas)
    print(f"{sum(v == PASA for _, v, _ in reglas)} de 6 reglas PASAN · ESTADO: {nombre}")
    if codigo == 2:
        print("La transferencia exige una persona real: ver docs/prueba_transferencia.md. No es una aprobación.")
    return codigo


if __name__ == "__main__":
    sys.exit(main())
