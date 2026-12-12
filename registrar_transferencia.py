"""Genera docs/prueba_transferencia.md desde transferencia.py (Bloque 45).

    .\\.venv\\Scripts\\python.exe registrar_transferencia.py

El documento se deriva por completo de los datos estructurados y lleva su huella; verificar_transferencia.py (TRA-6)
lo regenera y compara. Sin una sesión humana real, el documento lo dice explícitamente y no muestra resultados.
No incluye fechas de generación (sería distinto en cada ejecución); las fechas son las de cada pasada.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from typing import Any

RAIZ = Path(__file__).resolve().parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

import transferencia as tr  # noqa: E402

DOCUMENTO = Path("docs") / "prueba_transferencia.md"
ESTADO_PENDIENTE = "TRANSFERENCIA_PENDIENTE_DE_REVISION_HUMANA"


def huella(protocolo: dict[str, Any] | None = None, sesion: dict[str, Any] | None | bool = False,
           ensayos: list[dict[str, Any]] | None = None) -> str:
    datos = {"protocolo": tr.PROTOCOLO if protocolo is None else protocolo,
             "sesion": tr.SESION if sesion is False else sesion,
             "ensayos": tr.ENSAYOS_AUTOMATIZADOS if ensayos is None else ensayos}
    return hashlib.sha256(json.dumps(datos, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:12]


def _celda(valor: Any) -> str:
    if valor is None or valor == "" or valor == []:
        return "—"
    if isinstance(valor, list):
        valor = ", ".join(map(str, valor))
    if isinstance(valor, dict):
        valor = json.dumps(valor, ensure_ascii=False)
    return str(valor).replace("|", "\\|").replace("\n", " ")


def generar(protocolo: dict[str, Any] | None = None, sesion: dict[str, Any] | None | bool = False,
            ensayos: list[dict[str, Any]] | None = None) -> str:
    p = tr.PROTOCOLO if protocolo is None else protocolo
    s = tr.SESION if sesion is False else sesion
    e = tr.ENSAYOS_AUTOMATIZADOS if ensayos is None else ensayos
    L = ["# Prueba de transferencia — StockIA (Bloque 45)", "",
         "> Generado por `registrar_transferencia.py` desde `transferencia.py`. No editar a mano: "
         "`verificar_transferencia.py` (TRA-6) regenera este documento y compara su huella.", "",
         f"- Huella de la estructura fuente: `{huella(p, s, e)}`"]
    if s is None:
        L += [f"- Estado: **{ESTADO_PENDIENTE}**", "",
              "**No se ha realizado ninguna sesión con una persona independiente.** Este documento contiene solo la "
              "preparación de la sesión. No hay participante, duración, preguntas, observaciones ni aprobación "
              "registradas, y no se deben inferir de los ensayos automatizados."]
    else:
        L += [f"- Participante: {_celda(s.get('participante'))} (identificador autorizado; sin datos personales)",
              f"- Persona independiente: {'sí' if s.get('independiente') else 'no'} · autorización de registro: "
              f"{'sí' if s.get('autorizacion') else 'no'}",
              f"- Condiciones: {_celda(s.get('condiciones'))}"]
    meta = p["meta"]
    L += ["", "## Meta", "", f"{meta['descripcion']} Primera respuesta funcional: {meta['primera_respuesta_funcional']}",
          "", "## Requisitos del participante", "", *[f"- {x}" for x in p["requisitos_participante"]],
          f"- Versión de Git probada: {p['version_git_probada']}.",
          "", "## Instrucciones que recibe el participante", "",
          f"Documentos permitidos: {', '.join('`' + d + '`' for d in p['documentos_permitidos'])}.", "",
          *[f"{n}. {x}" for n, x in enumerate(p["instrucciones"], 1)],
          "", "## Reglas de observación", "", *[f"- {x}" for x in p["reglas_observacion"]],
          "", "## Tareas", "", "| ID | Tarea | Criterio de cumplimiento |", "|---|---|---|",
          *[f"| {t['id']} | {_celda(t['descripcion'])} | {_celda(t['criterio'])} |" for t in p["tareas"]],
          "", p["no_exige"], "", "## Pasadas", ""]
    pasadas = (s or {}).get("pasadas") or []
    if not pasadas:
        L.append("Ninguna pasada humana registrada.")
    else:
        L += ["| Pasada | Participante | Commit | Fecha | Ejecutada | Minutos hasta la primera respuesta | "
              "Preguntas | Tareas completadas | Hallazgos |", "|---|---|---|---|---|---|---|---|---|"]
        for x in pasadas:
            L.append(f"| {x.get('numero')} | {_celda(x.get('participante'))} | `{_celda(x.get('commit'))}` | "
                     f"{_celda(x.get('fecha'))} | {'sí' if x.get('ejecutada') else 'no'} | "
                     f"{_celda(x.get('minutos_primera_respuesta'))} | {_celda(x.get('preguntas'))} | "
                     f"{_celda(x.get('tareas_completadas'))} | "
                     f"{'no hubo hallazgos' if x.get('sin_hallazgos') else 'ver observaciones'} |")
    L += ["", "## Observaciones clasificadas", ""]
    obs = (s or {}).get("observaciones") or []
    if not obs:
        L.append("Ninguna observación registrada." if s is None else "Ninguna observación en las pasadas registradas.")
    else:
        L += ["| ID | Pasada | Tarea | Momento | Obstáculo (literal) | Causa | ¿Pregunta? | Acción | Referencia | "
              "Estado | Evidencia |", "|---|---|---|---|---|---|---|---|---|---|---|"]
        for o in obs:
            L.append(f"| {_celda(o.get('id'))} | {_celda(o.get('pasada'))} | {_celda(o.get('tarea'))} | "
                     f"{_celda(o.get('momento'))} | {_celda(o.get('descripcion'))} | {_celda(o.get('causa'))} | "
                     f"{'sí' if o.get('pregunta') else 'no'} | {_celda(o.get('accion'))} | "
                     f"{_celda(o.get('referencia'))} | {_celda(o.get('estado'))} | {_celda(o.get('evidencia'))} |")
    arreglos = [o for o in obs if o.get("causa") in ("documentacion", "entorno") and o.get("estado") == "resuelta"]
    producto = [o for o in obs if o.get("causa") == "producto"]
    L += ["", "## Arreglos aplicados", ""]
    L += [f"- {o['id']}: {_celda(o.get('accion'))} (commit `{(o.get('evidencia') or {}).get('commit', '—')}`, "
          f"`{(o.get('evidencia') or {}).get('archivo', '—')}`)" for o in arreglos] or ["Ninguno."]
    L += ["", "## Limitaciones del producto observadas", ""]
    L += [f"- {o['id']} → {_celda(o.get('referencia'))}: {_celda(o.get('descripcion'))}" for o in producto] or \
         ["Ninguna."]
    L += ["", "## Ensayos automatizados preparatorios (no son revisión humana)", "",
          "Pruebas técnicas para reducir fricciones antes de convocar a una persona. No cuentan como pasadas, no "
          "miden la meta de 30 minutos y no sustituyen la revisión cruzada.", "",
          "| ID | Herramienta | Alcance | Commit | Resultado | Evidencia | Nota |", "|---|---|---|---|---|---|---|",
          *[f"| {x['id']} | `{_celda(x['herramienta'])}` | {_celda(x['alcance'])} | `{_celda(x['commit'])}` | "
            f"{_celda(x['resultado'])} | {_celda(x['evidencia'])} | {_celda(x.get('nota'))} |" for x in e],
          "", "## Plantilla para registrar una sesión real", "",
          "Completar `SESION` en `transferencia.py` con los datos de la sesión (nunca datos de ejemplo), ejecutar "
          "`registrar_transferencia.py` y después `verificar_transferencia.py`.", "", "```python",
          "SESION = " + json.dumps(tr.PLANTILLA_SESION, ensure_ascii=False, indent=4)
          .replace("null", "None").replace("false", "False").replace("true", "True"), "```", ""]
    return "\n".join(L)


def main(argv: list[str] | None = None, raiz: Path = RAIZ) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    (raiz / DOCUMENTO).write_text(generar(), encoding="utf-8", newline="\n")
    estado = ESTADO_PENDIENTE if tr.SESION is None else "sesión registrada (verificar con verificar_transferencia.py)"
    print(f"Escrito {DOCUMENTO.as_posix()} (huella {huella()}): {estado}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
