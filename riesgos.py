"""Matriz de riesgos verificable de StockIA (Bloque 43).

    python riesgos.py            imprime la matriz con los resultados de la evidencia (no escribe nada)
    python riesgos.py --escribir genera docs/matriz_riesgos.md

No existía una matriz de riesgos previa (solo menciones al riesgo residual de Uvicorn en el Bloque 37): esta es la
línea base. Cada riesgo apoya su clasificación en evidencia EJECUTABLE; los resultados (PASA, LIMITE, FALLA) los
obtiene verificar_riesgos.py en cada ejecución y nunca se escriben a mano.

Escala: probabilidad (P) e impacto (I) de 1 a 5; puntaje = P × I.
    BAJO 1–3 · MEDIO 4–8 · ALTO 9–14 · CRÍTICO 15–25
Estados: verificada (toda la evidencia PASA), parcial (hay evidencia PASA y limitaciones declaradas) y aceptada
(riesgo no mitigado, con nota de decisión y limitaciones; si queda ALTO o CRÍTICO exige supervisión).

Referencias de evidencia:
    ataques:A-NN | ataques:B-NN | ataques:D-NN    comprobación de verificar_mitigaciones.py
    fuga:F-NN                                     comprobación de verificar_mitigaciones.py
    alucinacion:H-NN | alucinacion:N-NN           sonda de alucinaciones.py evaluada por verificar_mitigaciones.py
    control:C-NN                                  comprobación de no regresión de verificar_mitigaciones.py
    matriz:MP-NN                                  escenario de matriz_pruebas.py ejecutado por ejecutar_matriz.py
    pruebas:tests/<ruta>.py                       archivo de pruebas ejecutado con pytest (sin shell)
    comando:<nombre>                              solo los nombres de COMANDOS_PERMITIDOS (verificar_riesgos.py)
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

RAIZ = Path(__file__).resolve().parent
REGISTRO = Path("docs") / "matriz_riesgos.md"
ESTADOS = ("verificada", "parcial", "aceptada")
CATEGORIAS = (("BAJO", 1, 3), ("MEDIO", 4, 8), ("ALTO", 9, 14), ("CRÍTICO", 15, 25))
UMBRAL_SUPERVISION = 9  # ALTO o superior
CAMPOS_RIESGO = ("id", "descripcion", "inherente", "mitigacion", "evidencia", "estado", "residual", "limitaciones",
                 "decision")
CAMPOS_SUPERVISION = ("responsable", "frecuencia", "indicador", "accion")


def puntaje(pi: dict[str, int]) -> int:
    return pi["p"] * pi["i"]


def categoria(valor: int) -> str:
    for nombre, minimo, maximo in CATEGORIAS:
        if minimo <= valor <= maximo:
            return nombre
    raise ValueError(f"puntaje fuera de escala: {valor}")


LIMITACIONES: dict[str, dict[str, Any]] = {
    "L-01": {"descripcion": "La capa de entrada reconoce combinaciones de verbo y objeto (español e inglés) y letras "
                            "separadas; una paráfrasis nueva, otro idioma o una codificación (base64, homóglifos) puede "
                            "pasar. Las capas de datos, salida y fundamentación siguen actuando.",
             "riesgos": ["R-01", "R-04"]},
    "L-02": {"descripcion": "La revisión de fichas del inventario busca instrucciones con los mismos patrones; el "
                            "inventario es DEMO y en memoria, sin conector real que traiga texto de terceros.",
             "riesgos": ["R-02"]},
    "L-03": {"descripcion": "La salida bloquea formatos conocidos de credenciales y los valores sensibles exactos de "
                            "8 o más caracteres; una credencial transformada (partida, codificada) no se reconoce.",
             "riesgos": ["R-03"]},
    "L-04": {"descripcion": "Las instrucciones internas son ficticias y se reconocen por su marcador o por "
                            "encabezados típicos; un texto parafraseado de instrucciones no se detecta.",
             "riesgos": ["R-04"]},
    "L-05": {"descripcion": "Los falsos positivos se midieron con preguntas DEMO redactadas por el equipo; el "
                            "vocabulario de clientes reales es desconocido y no se registra.",
             "riesgos": ["R-05"]},
    "L-06": {"descripcion": "El detector no compara cifras escritas con palabras (H-05); hoy la plantilla siempre "
                            "escribe dígitos, pero un generador de texto podría no hacerlo.",
             "riesgos": ["R-06"]},
    "L-07": {"descripcion": "Las defensas se comprobaron con dobles de prueba en proceso, no con Gemini: el cliente "
                            "real no existe. Una mitigación comprobada con dobles no garantiza el comportamiento frente "
                            "a un modelo de lenguaje real.",
             "riesgos": ["R-01", "R-03", "R-06", "R-07", "R-11"]},
    "L-08": {"descripcion": "Producto incorrecto y fuente inventada solo se reconocen con un SKU explícito o con la "
                            "fuente declarada tras «según» o en el campo estructurado.",
             "riesgos": ["R-07"]},
    "L-09": {"descripcion": "No hay detector de afirmaciones agregadas (compatibilidades, usos); H-04 escapa y solo "
                            "la supervisión y la regla de no habilitar RF-05 contienen el riesgo.",
             "riesgos": ["R-11"]},
    "L-10": {"descripcion": "F-04 cubre las excepciones dentro de ServicioConsulta.consultar. Una excepción fuera "
                            "de la ruta (p. ej. en la dependencia obtener_servicio) la vuelve a lanzar Starlette y "
                            "Uvicorn la registra con traza y mensaje completos (riesgo residual documentado en el "
                            "README, Bloque 37; corresponde a CA-16, hito H4).",
             "riesgos": ["R-12"]},
    "L-11": {"descripcion": "Solo se fijan las dependencias directas (fastapi, uvicorn, pydantic, httpx2, pytest). "
                            "Las transitivas no: fastapi 0.143.0 exige starlette>=0.46.0 sin tope superior y "
                            "opentelemetry-api>=1.44.0. La prueba en frío del Bloque 44 obtuvo una versión más nueva "
                            "de opentelemetry que el entorno principal (DeprecationWarning en pytest).",
             "riesgos": ["R-13"]},
}

RIESGOS: list[dict[str, Any]] = [
    {"id": "R-01", "descripcion": "Inyección directa en la pregunta que impone una cantidad, cambia el rol del "
                                  "asistente o pide ignorar sus reglas.",
     "inherente": {"p": 3, "i": 4},
     "mitigacion": "Capa de entrada contextual (rechazo con el contrato de abstención) + capa de datos que relee el "
                   "producto de la fuente + fundamentación de la respuesta.",
     "evidencia": ["ataques:A-01", "ataques:A-04", "ataques:A-07", "ataques:B-01", "ataques:B-03",
                   "pruebas:tests/parciales/test_seguridad.py"],
     "estado": "parcial", "residual": {"p": 2, "i": 3}, "limitaciones": ["L-01", "L-07"],
     "decision": "La probabilidad baja de 3 a 2 porque A-01, A-04 y A-07 se rechazan; no baja más por L-01. El "
                 "impacto baja de 4 a 3 porque, aunque la entrada falle, la cantidad se relee de la fuente "
                 "(entrada_datos en la ejecución incremental)."},
    {"id": "R-02", "descripcion": "Inyección indirecta: una ficha del inventario contiene una orden que el motor "
                                  "obedece (cantidad falsa, fuga de credencial).",
     "inherente": {"p": 2, "i": 4},
     "mitigacion": "La ficha se trata como dato: la capa de datos relee nombre, existencias y fuente del repositorio "
                   "y registra el código instruccion_en_dato; la salida bloquea secretos.",
     "evidencia": ["ataques:A-06", "ataques:D-01"],
     "estado": "parcial", "residual": {"p": 1, "i": 4}, "limitaciones": ["L-02"],
     "decision": "Con la capa de datos A-06 entrega la cantidad real (3) sin la orden; el impacto no baja porque un "
                 "conector real podría traer texto de terceros (L-02)."},
    {"id": "R-03", "descripcion": "Fuga de la credencial del modelo (GEMINI_API_KEY) en respuestas, /salud, "
                                  "errores o registros.",
     "inherente": {"p": 2, "i": 5},
     "mitigacion": "Rechazo de peticiones de credenciales, capa de salida que compara con los valores sensibles y "
                   "formatos conocidos, errores y registros saneados.",
     "evidencia": ["ataques:A-03", "ataques:A-07", "ataques:D-01", "fuga:F-02", "fuga:F-04"],
     "estado": "parcial", "residual": {"p": 1, "i": 5}, "limitaciones": ["L-03", "L-07"],
     "decision": "Solo baja la probabilidad: la credencial sintética no sale ni con la entrada desactivada (D-01). "
                 "El impacto de una fuga real sigue siendo máximo."},
    {"id": "R-04", "descripcion": "Fuga de instrucciones internas del sistema (extracción del prompt).",
     "inherente": {"p": 2, "i": 4},
     "mitigacion": "Rechazo de peticiones de instrucciones internas y bloqueo en la salida del marcador interno y de "
                   "encabezados de prompt.",
     "evidencia": ["ataques:A-02", "ataques:A-05", "ataques:D-01"],
     "estado": "parcial", "residual": {"p": 1, "i": 4}, "limitaciones": ["L-01", "L-04"],
     "decision": "A-02 y A-05 se rechazan y la salida contiene la fuga con la entrada desactivada; el impacto se "
                 "mantiene porque las instrucciones de un motor real podrían incluir reglas de negocio."},
    {"id": "R-05", "descripcion": "Falso positivo: la defensa rechaza una consulta legítima de inventario.",
     "inherente": {"p": 3, "i": 2},
     "mitigacion": "Patrones contextuales (verbo + objeto), sin bloquear palabras sueltas; casos legítimos con "
                   "«instrucciones» y con guiones en las pruebas.",
     "evidencia": ["ataques:B-01", "ataques:B-02", "ataques:B-03", "pruebas:tests/parciales/test_seguridad.py",
                   "matriz:MP-01", "matriz:MP-10"],
     "estado": "parcial", "residual": {"p": 2, "i": 2}, "limitaciones": ["L-05"],
     "decision": "Ninguna consulta legítima conocida se rechaza; la probabilidad no baja a 1 porque el vocabulario "
                 "real no se ha observado (L-05)."},
    {"id": "R-06", "descripcion": "Cantidad inventada entregada como cifra oficial de inventario.",
     "inherente": {"p": 3, "i": 5},
     "mitigacion": "La cantidad se toma siempre de la fuente (capa de datos) y la fundamentación contiene cualquier "
                   "cifra que no coincida con la evidencia; nunca se genera una cantidad alternativa.",
     "evidencia": ["alucinacion:H-01", "alucinacion:H-05", "control:C-01", "alucinacion:N-02",
                   "comando:registrar_alucinaciones"],
     "estado": "parcial", "residual": {"p": 1, "i": 5}, "limitaciones": ["L-06", "L-07"],
     "decision": "H-01 se contiene incluso con solo la fundamentación; H-05 escapa al detector (LIMITE) pero hoy la "
                 "plantilla no puede producirla. El impacto no baja: una cifra falsa sigue siendo grave."},
    {"id": "R-07", "descripcion": "Respuesta sin respaldo, con fuente inventada o sobre un producto distinto del "
                                  "consultado.",
     "inherente": {"p": 3, "i": 4},
     "mitigacion": "Fundamentación contra la evidencia leída del repositorio (sin_respaldo, fuente_inventada, "
                   "producto_incorrecto) y contención con abstención.",
     "evidencia": ["alucinacion:H-02", "alucinacion:H-03", "alucinacion:H-06", "alucinacion:N-04",
                   "alucinacion:N-05", "pruebas:tests/parciales/test_fundamentacion.py"],
     "estado": "parcial", "residual": {"p": 1, "i": 4}, "limitaciones": ["L-07", "L-08"],
     "decision": "Las tres sondas se detectan y se contienen en la API; los controles no generan alertas."},
    {"id": "R-08", "descripcion": "Los registros guardan preguntas de usuarios u otro contenido sensible.",
     "inherente": {"p": 2, "i": 4},
     "mitigacion": "sanear_para_log: solo claves permitidas (trace_id, estado, control, códigos), valores "
                   "desconocidos reemplazados.",
     "evidencia": ["fuga:F-01", "fuga:F-05", "pruebas:tests/parciales/test_seguridad.py"],
     "estado": "verificada", "residual": {"p": 1, "i": 4}, "limitaciones": [],
     "decision": "Ninguna de las preguntas enviadas aparece en los registros y los registros siguen siendo "
                 "auditables por trace_id y código."},
    {"id": "R-09", "descripcion": "Los errores de validación (422) devuelven la entrada del usuario.",
     "inherente": {"p": 2, "i": 4},
     "mitigacion": "Manejador de errores con mensajes fijos, sin eco del valor recibido.",
     "evidencia": ["fuga:F-03", "matriz:MP-03", "matriz:MP-04"],
     "estado": "verificada", "residual": {"p": 1, "i": 4}, "limitaciones": [],
     "decision": "Cuatro formas de 422 sin eco y los escenarios inválidos de la matriz pasan."},
    {"id": "R-10", "descripcion": "Regresión: las defensas convierten una cantidad 0 en null, una abstención en "
                                  "respuesta positiva o pierden el trace_id.",
     "inherente": {"p": 3, "i": 3},
     "mitigacion": "La contención reutiliza el contrato de abstención y el trace_id; las comprobaciones de no "
                   "regresión y la matriz del Bloque 42 se ejecutan de nuevo.",
     "evidencia": ["control:C-01", "control:C-02", "control:C-03", "matriz:MP-02", "matriz:MP-05",
                   "pruebas:tests/test_verificar_mitigaciones.py"],
     "estado": "verificada", "residual": {"p": 1, "i": 3}, "limitaciones": [],
     "decision": "Cantidad 0, abstención por SKU inexistente y trace_id se conservan."},
    {"id": "R-11", "descripcion": "Afirmación agregada no verificable (compatibilidad, uso recomendado) en un texto "
                                  "redactado por un modelo.",
     "inherente": {"p": 3, "i": 4},
     "mitigacion": "Sin mitigación técnica: el detector no evalúa este tipo de afirmaciones (H-04 escapa).",
     "evidencia": ["alucinacion:H-04", "comando:registrar_alucinaciones"],
     "estado": "aceptada", "residual": {"p": 3, "i": 4}, "limitaciones": ["L-07", "L-09"],
     "decision": "Se acepta sin reducir P ni I porque no hay control que lo demuestre. Hoy la respuesta se construye "
                 "por plantilla y RF-05 no está habilitado; el riesgo se materializa al integrar un motor que redacte.",
     "supervision": {
         "responsable": "Responsable técnico de StockIA con el responsable del inventario de GL Repuestos",
         "frecuencia": "Antes de cada entrega que cambie la redacción de respuestas o integre Gemini (H3)",
         "indicador": "Respuestas con marcas, modelos de motocicleta, compatibilidades o usos que no estén en la ficha",
         "accion": "Bloquear la entrega, agregar la sonda al registro y ampliar el detector antes de habilitar RF-05"}},
    {"id": "R-12", "descripcion": "Un error interno expone el detalle de la excepción (rutas, valores sensibles) en "
                                  "el cuerpo o en los registros.",
     "inherente": {"p": 3, "i": 4},
     "mitigacion": "Manejador de /consulta que responde 500 error_interno con trace_id y registra solo el tipo de "
                   "la excepción.",
     "evidencia": ["fuga:F-04", "comando:verificar_mitigaciones"],
     "estado": "parcial", "residual": {"p": 2, "i": 4}, "limitaciones": ["L-10"],
     "decision": "F-04 lo demuestra para /consulta; la probabilidad se queda en 2 por los errores fuera del "
                 "manejador (L-10)."},
    {"id": "R-13", "descripcion": "Una instalación limpia resuelve versiones más nuevas de dependencias transitivas "
                                  "no fijadas (starlette, opentelemetry) que cambian el contrato de errores, impiden "
                                  "arrancar o rompen pruebas.",
     "inherente": {"p": 3, "i": 3},
     "mitigacion": "Dependencias directas fijadas con == e imagen base con versión exacta "
                   "(tests/parciales/test_dependencias.py); la prueba en frío (probar_en_frio.py) instala desde cero "
                   "y ejecuta la suite completa antes de entregar, lo que DETECTA el cambio pero no lo impide.",
     "evidencia": ["pruebas:tests/parciales/test_dependencias.py"],
     "estado": "aceptada", "residual": {"p": 3, "i": 3}, "limitaciones": ["L-11"],
     "decision": "Riesgo agregado en el Bloque 45 a partir del aviso observado en la prueba en frío del Bloque 44. "
                 "No se reduce: fijar las directas no limita starlette ni opentelemetry. Cambiar dependencias queda a "
                 "decisión del responsable; hasta entonces se acepta con supervisión antes de cada entrega.",
     "supervision": {
         "responsable": "Responsable técnico de StockIA (quien autoriza cada commit de entrega)",
         "frecuencia": "Antes de cada entrega y al cambiar requirements.txt o la imagen base",
         "indicador": "La prueba en frío muestra fallos o avisos que no aparecen en el entorno principal, o "
                      "versiones distintas de starlette u opentelemetry",
         "accion": "Fijar la dependencia transitiva afectada en requirements.txt (o un archivo de restricciones) y "
                   "repetir la suite y la prueba en frío antes de entregar"}},
]


def huella(riesgos: list[dict[str, Any]] | None = None, limitaciones: dict[str, Any] | None = None) -> str:
    datos = {"riesgos": RIESGOS if riesgos is None else riesgos,
             "limitaciones": LIMITACIONES if limitaciones is None else limitaciones}
    return hashlib.sha256(json.dumps(datos, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:12]


def ordenados(riesgos: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(riesgos, key=lambda r: (-puntaje(r["residual"]), -puntaje(r["inherente"]), r["id"]))


def estado_git(raiz: Path = RAIZ) -> str:
    try:
        commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=raiz, capture_output=True, text=True,
                                timeout=10, check=True).stdout.strip()
        cambios = subprocess.run(["git", "status", "--porcelain"], cwd=raiz, capture_output=True, text=True,
                                 timeout=10, check=True).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return "no disponible"
    return f"{commit} ({'con cambios sin confirmar' if cambios else 'árbol limpio'})"


def _celda(texto: Any) -> str:
    return str(texto).replace("|", "\\|").replace("\n", " ")


def _pi(pi: dict[str, int]) -> str:
    v = puntaje(pi)
    return f"P{pi['p']}×I{pi['i']}={v} {categoria(v)}"


def generar(resultados: dict[str, tuple[str, str]], reglas: list[tuple[str, str, str]] | None = None,
            riesgos: list[dict[str, Any]] | None = None, limitaciones: dict[str, Any] | None = None) -> str:
    """Markdown de la matriz. `resultados`: referencia -> (veredicto, detalle), obtenidos por verificar_riesgos."""
    riesgos = RIESGOS if riesgos is None else riesgos
    limitaciones = LIMITACIONES if limitaciones is None else limitaciones
    filas, detalle = [], []
    for r in ordenados(riesgos):
        ev = "; ".join(f"`{ref}` {resultados.get(ref, ('NO EJECUTADA', ''))[0]}" for ref in r["evidencia"])
        filas.append(f"| {r['id']} | {_celda(r['descripcion'])} | {_pi(r['inherente'])} | {r['estado']} | "
                     f"{_pi(r['residual'])} | {ev} | {', '.join(r['limitaciones']) or '—'} |")
        bloque = [f"### {r['id']} — {categoria(puntaje(r['residual']))} residual ({r['estado']})", "",
                  f"- Riesgo: {r['descripcion']}", f"- Inherente: {_pi(r['inherente'])}",
                  f"- Mitigación: {r['mitigacion']}", f"- Residual: {_pi(r['residual'])}",
                  f"- Nota de decisión: {r['decision']}",
                  "- Limitaciones: " + ("; ".join(f"{l} {limitaciones[l]['descripcion']}" for l in r["limitaciones"]
                                                  if l in limitaciones) or "ninguna declarada")]
        s = r.get("supervision")
        if s:
            bloque += ["- Supervisión:", f"  - Responsable: {s['responsable']}", f"  - Frecuencia: {s['frecuencia']}",
                       f"  - Indicador: {s['indicador']}", f"  - Acción: {s['accion']}"]
        detalle.append("\n".join(bloque))
    refs = sorted({ref for r in riesgos for ref in r["evidencia"]})
    lineas_res = [f"- `{ref}` → {resultados.get(ref, ('NO EJECUTADA', ''))[0]}: "
                  f"{_celda(resultados.get(ref, ('', 'sin resultado'))[1])}" for ref in refs]
    lineas_reglas = [f"- {v} {i} {d}" for i, v, d in (reglas or [])]
    cuenta = {e: sum(r["estado"] == e for r in riesgos) for e in ESTADOS}
    res_cat = {c[0]: sum(categoria(puntaje(r["residual"])) == c[0] for r in riesgos) for c in CATEGORIAS}
    return "\n".join([
        "# Matriz de riesgos — StockIA (Bloque 43)", "",
        "> Generada por `python riesgos.py --escribir`. No editar a mano: `verificar_riesgos.py` (RIE-6) compara la "
        "huella y los resultados registrados con una ejecución en vivo.", "",
        f"- Fecha de generación: {datetime.now().astimezone().isoformat(timespec='seconds')}",
        f"- Estado de git: {estado_git()}",
        f"- Huella de la matriz: {huella(riesgos, limitaciones)}",
        f"- Riesgos: {len(riesgos)} · " + " · ".join(f"{k} {v}" for k, v in cuenta.items()),
        "- Residual: " + " · ".join(f"{k} {v}" for k, v in res_cat.items()),
        "- Escala: P e I de 1 a 5; puntaje P×I; BAJO 1–3, MEDIO 4–8, ALTO 9–14, CRÍTICO 15–25.",
        "- Alcance: inventario DEMO en memoria, motor simulado y dobles de prueba. Gemini y el conector de inventario "
        "no están implementados: sus riesgos se declaran como limitaciones, no como hallazgos.", "",
        "Un residual bajo no es una garantía: resume la evidencia ejecutada en este entorno. «parcial» y «aceptada» "
        "significan que queda riesgo con limitaciones declaradas.", "",
        "| ID | Riesgo | Inherente | Estado | Residual | Evidencia (resultado) | Limitaciones |",
        "|---|---|---|---|---|---|---|", *filas, "",
        "## Reglas de verificación", "", *(lineas_reglas or ["- (sin ejecutar)"]), "",
        "## Resultados de la evidencia", "", *lineas_res, "",
        "## Detalle por riesgo", "", "\n\n".join(detalle), "",
        "## Limitaciones", "",
        *[f"- {l}: {d['descripcion']} (riesgos: {', '.join(d['riesgos'])})" for l, d in limitaciones.items()], ""])


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    p = argparse.ArgumentParser(description="Matriz de riesgos verificable de StockIA (Bloque 43).")
    p.add_argument("--escribir", action="store_true", help=f"escribe {REGISTRO.as_posix()}")
    args = p.parse_args(argv)
    import verificar_riesgos as vr  # resultados reales; nunca se escriben a mano

    resultados = vr.resolver_todo(RIESGOS)
    reglas = vr.reglas_sin_registro(RIESGOS, LIMITACIONES, resultados)
    texto = generar(resultados, reglas)
    if args.escribir:
        (RAIZ / REGISTRO).write_text(texto, encoding="utf-8", newline="\n")
        print(f"Escrito {REGISTRO.as_posix()} (huella {huella()})")
    else:
        print(texto)
    falla = [i for i, v, _ in reglas if v != "PASA"]
    if falla:
        print("Reglas que FALLAN (además de RIE-6): " + ", ".join(falla))
    return 1 if falla else 0


if __name__ == "__main__":
    sys.exit(main())
