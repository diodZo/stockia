"""Fallos intencionales de docs/api.md sobre COPIAS temporales del repositorio (Bloque 45).

    .\\.venv\\Scripts\\python.exe docs/evidencias_b45/fallos_api.py [--guardar docs/evidencias_b45/fallos_api.json]

Cada caso copia los archivos versionables (git ls-files, incluidos los nuevos no ignorados) a un directorio temporal,
aplica UNA alteración en la copia y ejecuta `generar_api_md.py --comprobar` allí (sin shell). El repositorio
principal no se modifica. Un caso cuenta como detectado solo si el código de salida es 1 y la salida dice FALLA; un
error de importación no cuenta como detección.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
ENTORNO_RETIRADO = ("GEMINI_API_KEY", "GOOGLE_API_KEY", "API_URL", "MODELO", "PERMITIR_RESPALDO", "ENTORNO",
                    "PYTHONPATH")


def reemplazar(archivo: str, viejo: str, nuevo: str):
    def aplicar(copia: Path) -> None:
        ruta = copia / archivo
        texto = ruta.read_text(encoding="utf-8")
        if viejo not in texto:
            raise RuntimeError(f"la alteración no se pudo aplicar en {archivo}")
        ruta.write_text(texto.replace(viejo, nuevo, 1), encoding="utf-8", newline="\n")
    return aplicar


def agregar(archivo: str, texto: str):
    def aplicar(copia: Path) -> None:
        with (copia / archivo).open("a", encoding="utf-8", newline="\n") as f:
            f.write(texto)
    return aplicar


CASOS = [
    ("CONTROL", "Copia sin alterar (debe PASAR)", None, 0),
    ("F-API-1", "Cambio del servicio sin regenerar: nuevo texto del 404 de /productos",
     reemplazar("servicio/errores.py", 'MENSAJE_SKU_NO_ENCONTRADO = "No existe ese SKU en el inventario de demostración."',
                'MENSAJE_SKU_NO_ENCONTRADO = "Ese SKU no existe en el inventario DEMO."'), 1),
    ("F-API-2", "Endpoint agregado sin ejemplo: GET /pedidos",
     agregar("servicio/main.py", '\n\n@app.get("/pedidos", summary="Pedidos (alteración de prueba)")\n'
                                 'def pedidos() -> dict:\n    return {}\n'), 1),
    ("F-API-3", "Edición manual del documento: cantidad 12 cambiada a 15",
     reemplazar("docs/api.md", '"cantidad": 12', '"cantidad": 15'), 1),
    ("F-API-4", "Cambio de una cantidad del inventario DEMO (DEMO-001 de 12 a 11) sin tocar los ejemplos",
     reemplazar("servicio/logica.py", "motor de 150 cc\", 12)", "motor de 150 cc\", 11)"), 1),
]


def archivos_versionables() -> list[str]:
    salida = subprocess.run(["git", "ls-files", "-c", "-o", "--exclude-standard"], cwd=RAIZ, capture_output=True,
                            text=True, encoding="utf-8", check=True).stdout
    return [l for l in salida.splitlines() if l and (RAIZ / l).is_file()]


def ejecutar_caso(aplicar, archivos: list[str]) -> dict:
    with tempfile.TemporaryDirectory(prefix="stockia_b45_api_") as tmp:
        copia = Path(tmp)
        for rel in archivos:
            destino = copia / rel
            destino.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(RAIZ / rel, destino)
        if aplicar:
            aplicar(copia)
        import os
        env = {k: v for k, v in os.environ.items() if k not in ENTORNO_RETIRADO}
        env["PYTHONIOENCODING"] = "utf-8"
        r = subprocess.run([sys.executable, "generar_api_md.py", "--comprobar"], cwd=copia, capture_output=True,
                           text=True, encoding="utf-8", errors="replace", env=env, timeout=300, shell=False)
        lineas = [l for l in r.stdout.splitlines() if l.startswith(("FALLA", "PASA", "BLOQUEADO"))]
        error_importacion = "Traceback" in r.stderr or "BLOQUEADO" in r.stdout
        return {"codigo": r.returncode, "salida": lineas[:4], "error_importacion": error_importacion}


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    a = argparse.ArgumentParser()
    a.add_argument("--guardar")
    args = a.parse_args(argv)
    archivos = archivos_versionables()
    resultados = []
    for id_, descripcion, aplicar, esperado in CASOS:
        r = ejecutar_caso(aplicar, archivos)
        detectado = (r["codigo"] == esperado and not r["error_importacion"]
                     and (esperado == 0 or any(l.startswith("FALLA") for l in r["salida"])))
        resultados.append({"id": id_, "descripcion": descripcion, "codigo_esperado": esperado, **r,
                           "resultado": "CORRECTO" if detectado else "NO DETECTADO"})
        print(f"{resultados[-1]['resultado']:12} {id_} código {r['codigo']}: {descripcion}")
        for l in r["salida"][:2]:
            print(f"             {l[:150]}")
    ok = all(x["resultado"] == "CORRECTO" for x in resultados)
    print(f"{sum(x['resultado'] == 'CORRECTO' for x in resultados)} de {len(resultados)} casos con el resultado esperado")
    if args.guardar:
        Path(args.guardar).write_text(json.dumps({
            "fecha": datetime.now().astimezone().isoformat(timespec="seconds"),
            "nota": "Alteraciones aplicadas en copias temporales; el repositorio principal no se modificó.",
            "casos": resultados}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
