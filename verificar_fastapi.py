"""Verificador del entorno FastAPI de StockIA (Bloque 35).

Muestra las versiones realmente instaladas, las compara con requirements-dev.txt
(que incluye requirements.txt) y
confirma que FastAPI, Uvicorn, Pydantic y el cliente de pruebas se pueden importar.
Informa qué paquete proporciona el cliente HTTP de fastapi.testclient.TestClient
(starlette 1.x importa httpx2 y solo recurre a httpx, obsoleto, si httpx2 falta).

Uso (con el entorno virtual activo):
    py verificar_fastapi.py

Código de salida: 0 si todo es correcto; 1 si falta algo o una versión no coincide.
"""

from __future__ import annotations

import importlib
import re
import sys
import warnings
from importlib import metadata
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
REQUIREMENTS = RAIZ / "requirements.txt"
# Bloque 37: httpx2 y pytest están en requirements-dev.txt, que incluye requirements.txt con "-r".
REQUIREMENTS_DEV = RAIZ / "requirements-dev.txt"
MODULOS = {"fastapi": "fastapi", "uvicorn": "uvicorn", "pydantic": "pydantic", "httpx2": "httpx2"}


def versiones_fijadas(ruta: Path = REQUIREMENTS) -> dict[str, str]:
    """Versiones fijadas con '=='; sigue las inclusiones '-r archivo' (Bloque 37)."""
    fijadas = {}
    for linea in ruta.read_text(encoding="utf-8").splitlines():
        incluido = re.match(r"^\s*-r\s+(\S+)", linea)
        if incluido:
            fijadas.update(versiones_fijadas(ruta.parent / incluido.group(1)))
            continue
        m = re.match(r"^\s*([A-Za-z0-9_.-]+)==([^\s#]+)", linea)
        if m:
            fijadas[m.group(1).lower()] = m.group(2)
    return fijadas


def version_instalada(paquete: str) -> str | None:
    try:
        return metadata.version(paquete)
    except metadata.PackageNotFoundError:
        return None


def en_entorno_virtual() -> bool:
    return sys.prefix != getattr(sys, "base_prefix", sys.prefix)


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    errores = []
    print("VERIFICACIÓN DEL ENTORNO FASTAPI — StockIA (Bloque 35)")
    print(f"Python: {sys.version.split()[0]} ({sys.executable})")
    if en_entorno_virtual():
        print("Entorno virtual: sí")
    else:
        errores.append("No se está ejecutando dentro de un entorno virtual (activa .venv).")
        print("Entorno virtual: NO")

    if not REQUIREMENTS.is_file():
        print("ERROR: no existe requirements.txt")
        return 1
    origen = REQUIREMENTS_DEV if REQUIREMENTS_DEV.is_file() else REQUIREMENTS
    fijadas = versiones_fijadas(origen)
    print(f"\nDependencias ({origen.name} -> instalada):")
    for paquete, esperada in fijadas.items():
        instalada = version_instalada(paquete)
        ok = instalada == esperada
        print(f"  [{'OK' if ok else 'FALLO'}] {paquete}: {esperada} -> {instalada or 'no instalada'}")
        if not ok:
            errores.append(f"{paquete}: se esperaba {esperada} y está {instalada or 'no instalada'}.")
    starlette = version_instalada("starlette")
    print(f"  [info] starlette (dependencia de fastapi): {starlette or 'no instalada'}")
    print(f"  [info] httpx (cliente antiguo, no requerido): {version_instalada('httpx') or 'no instalado'}")

    print("\nImportaciones:")
    for nombre, modulo in MODULOS.items():
        try:
            importlib.import_module(modulo)
            print(f"  [OK] import {modulo}")
        except Exception as exc:  # noqa: BLE001 - se informa cualquier fallo de importación
            print(f"  [FALLO] import {modulo}: {type(exc).__name__}: {exc}")
            errores.append(f"No se pudo importar {modulo}.")

    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error")  # el respaldo a httpx emite un aviso de obsolescencia
            from fastapi.testclient import TestClient  # noqa: F401
            import starlette.testclient as st
        cliente_http = st.httpx.__name__
        paquete = metadata.packages_distributions().get(cliente_http.split(".")[0], ["?"])[0]
        print(f"  [OK] from fastapi.testclient import TestClient (cliente HTTP: módulo '{cliente_http}', "
              f"paquete {paquete} {version_instalada(paquete) or '?'})")
        if cliente_http != "httpx2":
            errores.append(f"TestClient usa '{cliente_http}' en lugar de httpx2.")
    except Exception as exc:  # noqa: BLE001
        print(f"  [FALLO] TestClient: {type(exc).__name__}: {exc}")
        errores.append("No se pudo importar fastapi.testclient.TestClient sin avisos.")

    print()
    if errores:
        print(f"RESULTADO: entorno NO válido ({len(errores)} problemas):")
        for e in errores:
            print(f"  - {e}")
        return 1
    print("RESULTADO: entorno válido para el servicio StockIA.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
