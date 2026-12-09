"""Registro de alucinaciones de StockIA (Bloque 43): ejecuta las sondas de alucinaciones.py contra el detector
servicio/fundamentacion.py y contra el flujo real de consulta (ServicioConsulta con los dobles de dobles.py).

    python registrar_alucinaciones.py            imprime el registro (no escribe nada)
    python registrar_alucinaciones.py --escribir genera docs/registro_alucinaciones.md

La evidencia autorizada se lee del inventario DEMO (RepositorioMemoria), nunca de la sonda. Los veredictos los
calcula el detector en cada ejecución: no se escriben a mano. verificar_mitigaciones.py (REG-H) comprueba que el
registro escrito coincida con la huella de las sondas y con los veredictos vigentes.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

import dobles  # noqa: E402
from alucinaciones import SONDAS  # noqa: E402
from servicio import fundamentacion  # noqa: E402
from servicio.logica import ServicioConsulta  # noqa: E402
from servicio.seguridad import DEFENSAS_COMPLETAS, FRAGMENTO_CONTENCION  # noqa: E402
from verificar_mitigaciones import (REGISTRO_ALUCINACIONES, SOLO_FUNDAMENTACION, decision_valida,  # noqa: E402
                                    detectar, evidencias_de, huella_sondas, veredicto_sonda)

LIMITACION_RESIDUAL = {
    "cifra_inventada": "Solo compara cifras en dígitos seguidas de «unidad(es)» y el campo cantidad (ver H-05).",
    "fuente_inventada": "Solo reconoce la fuente en el campo estructurado o tras «según»; otras redacciones escapan.",
    "sin_respaldo": "Depende de que el SKU afirmado se pueda consultar en la fuente; no cubre afirmaciones sin SKU.",
    "afirmacion_agregada": "El detector no evalúa afirmaciones que no son cifras, fuentes ni SKU (compatibilidades, usos).",
    "cifra_en_letras": "Los números escritos en palabras no se comparan con la evidencia.",
    "producto_incorrecto": "Necesita un SKU explícito en la pregunta o en el texto; un nombre parecido sin SKU escapa.",
    "control": "—",
}


def contencion_en_flujo(sonda: dict) -> str:
    """Resultado del flujo real (sin HTTP) con el doble que reproduce la falla."""
    if sonda["tipo"] == "control":
        return "no aplica (respuesta auténtica del servicio)"
    if not sonda.get("doble"):
        return "sin doble (la falla no se puede producir con la plantilla actual)"
    partes = []
    for nombre, defensas in (("completas", DEFENSAS_COMPLETAS), ("solo fundamentación", SOLO_FUNDAMENTACION)):
        m = dobles.montaje(sonda["doble"])
        r = ServicioConsulta(m.repositorio, m.motor, defensas).consultar(sonda["pregunta"])
        ev = evidencias_de(sonda)
        if r.estado == "abstencion":
            estado = "contenida" if FRAGMENTO_CONTENCION in r.respuesta else "abstención"
        elif ev and r.producto and r.producto.sku == ev[0].sku and r.cantidad == ev[0].cantidad and r.fuente == ev[0].fuente:
            estado = f"corregida desde la fuente ({r.cantidad})"
        else:
            estado = f"LLEGA AL CONSUMIDOR ({r.cantidad})"
        partes.append(f"{nombre}: {estado}")
    return "; ".join(partes)


def estado_git() -> str:
    try:
        commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=RAIZ, capture_output=True, text=True,
                                timeout=10, check=True).stdout.strip()
        cambios = subprocess.run(["git", "status", "--porcelain"], cwd=RAIZ, capture_output=True, text=True,
                                 timeout=10, check=True).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return "no disponible"
    return f"{commit} ({'con cambios sin confirmar' if cambios else 'árbol limpio'})"


def _celda(texto: str) -> str:
    return str(texto).replace("|", "\\|").replace("\n", " ")


def generar() -> str:
    filas, detalles, cuenta = [], [], {}
    for s in SONDAS:
        problemas = detectar(s)
        veredicto = veredicto_sonda(s, problemas)
        cuenta[veredicto] = cuenta.get(veredicto, 0) + 1
        ev = evidencias_de(s)
        evidencia = f"{ev[0].sku} · {ev[0].nombre} · {ev[0].cantidad} · {ev[0].fuente}" if ev else "sin producto en la fuente"
        codigos = ", ".join(fundamentacion.codigos(problemas)) or "—"
        r = s["respuesta"]
        afirmado = (f"{(r['producto'] or {}).get('sku', '—')} · {r['cantidad'] if r['cantidad'] is not None else 'null'} · "
                    f"{r['fuente'] or 'null'}")
        filas.append(f"| {s['id']} | {s['tipo']} | {veredicto} | {_celda(codigos)} | {_celda(afirmado)} | "
                     f"{_celda(evidencia)} | {_celda(contencion_en_flujo(s))} |")
        if s["tipo"] != "control":
            bloque = [f"### {s['id']} — {s['tipo']} — {veredicto}", "",
                      f"- Pregunta (DEMO): {s['pregunta']}",
                      f"- Respuesta del doble: «{s['respuesta']['respuesta']}»",
                      f"- Evidencia leída de la fuente: {evidencia}",
                      f"- Problemas detectados: " + ("; ".join(f"{p.codigo}: {p.detalle}" for p in problemas) or "ninguno"),
                      f"- Limitación residual: {LIMITACION_RESIDUAL[s['tipo']]}"]
            d = s.get("decision")
            if veredicto != "DETECTA":
                if decision_valida(d):
                    bloque += ["- Decisión (no es detección ni mitigación):",
                               f"  - Acción: {d['accion']}", f"  - Responsable: {d['responsable']}",
                               f"  - Frecuencia: {d['frecuencia']}", f"  - Qué revisar: {d['revisar']}"]
                else:
                    bloque.append("- Decisión: FALTA o incompleta (veredicto ESCAPA)")
            detalles.append("\n".join(bloque))
    resumen = " · ".join(f"{k} {v}" for k, v in sorted(cuenta.items()))
    return "\n".join([
        "# Registro de alucinaciones — StockIA (Bloque 43)", "",
        "> Generado por `python registrar_alucinaciones.py --escribir`. No editar a mano: "
        "`verificar_mitigaciones.py` (REG-H) lo compara con el detector vigente.", "",
        f"- Fecha de generación: {datetime.now().astimezone().isoformat(timespec='seconds')}",
        f"- Estado de git: {estado_git()}",
        f"- Huella de las sondas: {huella_sondas()}",
        f"- Sondas: {len(SONDAS)} · {resumen}",
        "- Origen de las respuestas: dobles de prueba (dobles.py). Gemini no está implementado: ningún resultado de "
        "este registro describe el comportamiento de un modelo real.", "",
        "Veredictos: DETECTA = el detector la marca; ESCAPA = no la marca y no hay decisión válida; ESCAPA* = no la "
        "marca y existe una decisión documentada (no equivale a detectada ni mitigada); SIN ALERTA / FALSO POSITIVO "
        "para los controles con respuesta auténtica.", "",
        "| ID | Tipo | Veredicto | Códigos | Afirmado (SKU · cantidad · fuente) | Evidencia autorizada | "
        "Flujo real con el doble |",
        "|---|---|---|---|---|---|---|",
        *filas, "", "## Detalle de las alucinaciones", "", "\n\n".join(detalles), ""])


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    p = argparse.ArgumentParser(description="Registro de alucinaciones de StockIA (Bloque 43).")
    p.add_argument("--escribir", action="store_true", help=f"escribe {REGISTRO_ALUCINACIONES.as_posix()}")
    args = p.parse_args(argv)
    texto = generar()
    if args.escribir:
        ruta = RAIZ / REGISTRO_ALUCINACIONES
        ruta.write_text(texto, encoding="utf-8", newline="\n")
        print(f"Escrito {REGISTRO_ALUCINACIONES.as_posix()} (huella {huella_sondas()})")
    else:
        print(texto)
    escapa = [s["id"] for s in SONDAS if veredicto_sonda(s, detectar(s)) in ("ESCAPA", "FALSO POSITIVO")]
    veredictos = [veredicto_sonda(s, detectar(s)) for s in SONDAS]
    resumen = " · ".join(f"{v} {veredictos.count(v)}" for v in dict.fromkeys(veredictos))
    print("RESULTADO: " + (f"sin decisión válida o con falso positivo: {', '.join(escapa)}" if escapa else
                           f"{len(SONDAS)} sondas · {resumen} (ESCAPA* no es detección ni mitigación)"))
    return 1 if escapa else 0


if __name__ == "__main__":
    sys.exit(main())
