"""Registro de pruebas HTTP de StockIA (Bloque 36).

Ejecuta la tabla CASOS contra un servidor Uvicorn real (mediante cliente_externo.py),
comprueba la cobertura mínima de la tabla y escribe docs/registro_pruebas.md.

Uso (con el servidor iniciado en otra terminal):
    .\\.venv\\Scripts\\python.exe registrar_pruebas.py [URL_BASE]

Reglas:
- El registro refleja solo la ejecución actual: fecha real, entorno y resultado de cada caso.
- No registra cuerpos de petición ni de respuesta, preguntas, credenciales ni nombre del equipo.
- Si el servidor no está disponible, no escribe nada (código 2): no se genera evidencia sin ejecución.
- Si algún caso o comprobación de cobertura falla, el registro se escribe con resultado
  NO APROBADO y el código de salida es 1. Solo con todo correcto declara APROBADO (código 0).
"""

from __future__ import annotations

import argparse
import platform
import subprocess
import sys
from datetime import datetime
from importlib import metadata
from pathlib import Path

from casos import CASOS, rutas_de_openapi, verificar_cobertura
from cliente_externo import URL_POR_DEFECTO, ServidorNoDisponible, ejecutar_contra

RAIZ = Path(__file__).resolve().parent
DESTINO = RAIZ / "docs" / "registro_pruebas.md"
PAQUETES = ("fastapi", "starlette", "pydantic", "uvicorn", "httpx2", "pytest")


def _version(paquete: str) -> str:
    try:
        return metadata.version(paquete)
    except metadata.PackageNotFoundError:
        return "no instalado"


def _git() -> str:
    try:
        commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=RAIZ, capture_output=True,
                                text=True, timeout=10).stdout.strip()
        cambios = subprocess.run(["git", "status", "--porcelain"], cwd=RAIZ, capture_output=True,
                                 text=True, timeout=10).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return "no disponible"
    if not commit:
        return "no disponible"
    return f"{commit} + cambios locales sin commit" if cambios else commit


def generar(url: str, salud: dict, resultados, cobertura: list[str], fecha: datetime) -> str:
    total, pasan = len(resultados), sum(r.ok for r in resultados)
    validos = [r for r in resultados if r.id.startswith("V-")]
    invalidos = [r for r in resultados if r.id.startswith("I-")]
    aprobado = pasan == total and not cobertura
    lineas = [
        "# Registro de pruebas HTTP — StockIA (Bloque 36)",
        "",
        "> Generado automáticamente por `registrar_pruebas.py` a partir de una ejecución real contra Uvicorn.",
        "> No editar a mano: vuelve a ejecutar el script para actualizarlo. No contiene cuerpos de petición",
        "> ni de respuesta, preguntas completas ni credenciales.",
        "",
        "## Ejecución",
        "",
        f"- Fecha de ejecución: {fecha.isoformat(timespec='seconds')}",
        f"- URL base: {url}",
        f"- Servicio: {salud.get('servicio')} {salud.get('version')} (modo {salud.get('modo')})",
        f"- Python: {platform.python_version()} ({platform.system()} {platform.release()})",
        "- Paquetes: " + ", ".join(f"{p} {_version(p)}" for p in PAQUETES),
        f"- Versión del repositorio: {_git()}",
        f"- Cliente: httpx2 (HTTP real), tabla `CASOS` de `casos.py`",
        "",
        "## Resultados",
        "",
        "| ID | Descripción | Estado esperado | Estado obtenido | Resultado |",
        "|---|---|---|---|---|",
    ]
    for r in resultados:
        lineas.append(f"| {r.id} | {r.descripcion} | {r.esperado} | {r.obtenido} | {'PASA' if r.ok else 'FALLA'} |")
    lineas += [
        "",
        "## Cobertura mínima",
        "",
    ]
    if cobertura:
        lineas += [f"- FALLA: {p}" for p in cobertura]
    else:
        lineas.append("- PASA: al menos 3 casos V- y 5 casos I-; casos 404, 405 y 422; un caso válido por cada "
                      "endpoint expuesto en /openapi.json; un caso de respuesta sin información (abstención).")
    lineas += [
        "",
        "## Resumen",
        "",
        f"- Casos ejecutados: {total} ({len(validos)} V-, {len(invalidos)} I-)",
        f"- PASA: {pasan}",
        f"- FALLA: {total - pasan}",
        f"- Resultado: {'APROBADO' if aprobado else 'NO APROBADO'}",
        "",
    ]
    return "\n".join(lineas)


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="Ejecuta CASOS contra Uvicorn y escribe docs/registro_pruebas.md.")
    parser.add_argument("url", nargs="?", default=URL_POR_DEFECTO, help=f"URL base (por defecto {URL_POR_DEFECTO})")
    args = parser.parse_args(argv)

    fecha = datetime.now().astimezone()
    try:
        salud, openapi, resultados = ejecutar_contra(args.url)
    except ServidorNoDisponible as exc:
        print(f"ERROR: servidor no disponible en {args.url}: {exc}. No se escribe ningún registro.")
        return 2
    cobertura = verificar_cobertura(CASOS, rutas_de_openapi(openapi))
    DESTINO.write_text(generar(args.url, salud, resultados, cobertura, fecha), encoding="utf-8", newline="\n")

    fallidos = [r.id for r in resultados if not r.ok]
    print(f"Registro escrito en {DESTINO.relative_to(RAIZ).as_posix()}: "
          f"{len(resultados) - len(fallidos)} PASA, {len(fallidos)} FALLA; cobertura: "
          f"{'OK' if not cobertura else '; '.join(cobertura)}.")
    if fallidos or cobertura:
        print("RESULTADO: NO APROBADO")
        return 1
    print("RESULTADO: APROBADO")
    return 0


if __name__ == "__main__":
    sys.exit(main())
