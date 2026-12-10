"""Fallos intencionales del Bloque 44 sobre copias temporales (nunca sobre el repositorio principal).

Uso: python fallos_b44.py REPO_ENSAYO PYTHON_HERRAMIENTA SALIDA_JSON
Cada caso: clon temporal del repositorio de ensayo, un cambio, el verificador real como subproceso (sin shell),
comprobación de la causa esperada en la salida y destrucción del clon.
"""

import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

REPO, PY, SALIDA = Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3])
ENV = {k: v for k, v in os.environ.items() if k not in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "PYTHONPATH")}
ENV["PYTHONIOENCODING"] = "utf-8"


def run(args, cwd, timeout=1500):
    return subprocess.run(args, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                          timeout=timeout, env=ENV, shell=False)


def borrar(p):
    shutil.rmtree(p, onerror=lambda f, x, _: (os.chmod(x, stat.S_IWRITE), f(x)))


def editar(raiz, rel, viejo, nuevo):
    ruta = raiz / rel
    texto = ruta.read_text(encoding="utf-8")
    assert viejo in texto, (rel, viejo)
    ruta.write_text(texto.replace(viejo, nuevo), encoding="utf-8")


def git(raiz, *a):
    return run(["git", "-c", "user.name=ensayo", "-c", "user.email=ensayo@localhost", *a], raiz, 120)


SINTETICO = "AI" + "za" + "Sy" + "Q" * 33

CASOS = [
    {"id": "N-1", "caso": "Variable de entorno no documentada", "regla": "README-2",
     "cambio": "servicio/config.py lee os.environ.get(\"VARIABLE_NUEVA_B44\")",
     "aplicar": lambda r: (r / "servicio/config.py").open("a", encoding="utf-8").write(
         '\n\ndef variable_nueva():\n    return os.environ.get("VARIABLE_NUEVA_B44", "")\n'),
     "comando": ["verificar_readme.py", "--sin-pytest"], "esperado": ["FALLA README-2", "VARIABLE_NUEVA_B44"]},
    {"id": "N-2", "caso": "Script mencionado pero inexistente", "regla": "README-3",
     "cambio": "README cita «.\\.venv\\Scripts\\python.exe verificar_inexistente_b44.py»",
     "aplicar": lambda r: editar(r, "README.md", "## Pruebas\n",
                                 "## Pruebas\n\n```powershell\n.\\.venv\\Scripts\\python.exe verificar_inexistente_b44.py\n```\n"),
     "comando": ["verificar_readme.py", "--sin-pytest"], "esperado": ["FALLA README-3", "verificar_inexistente_b44.py"]},
    {"id": "N-3", "caso": "Puerto del README distinto del Compose", "regla": "README-5",
     "cambio": "compose.yaml publica la API en 127.0.0.1:8097 (el README sigue diciendo 8099)",
     "aplicar": lambda r: editar(r, "compose.yaml", '"127.0.0.1:8099:8000"', '"127.0.0.1:8097:8000"'),
     "comando": ["verificar_readme.py", "--sin-pytest"], "esperado": ["FALLA README-5", "8097"]},
    {"id": "N-4", "caso": "Secreto sintético incluido", "regla": "README-6",
     "cambio": "README con una asignación GEMINI_API_KEY=<valor sintético con formato de clave>",
     "aplicar": lambda r: editar(r, "README.md", "## Configuración\n", f"## Configuración\n\nGEMINI_API_KEY={SINTETICO}\n"),
     "comando": ["verificar_readme.py", "--sin-pytest"], "esperado": ["FALLA README-6"], "no_contiene": [SINTETICO]},
    {"id": "N-5", "caso": "Python 3.11 cambiado por una versión incoherente", "regla": "README-7",
     "cambio": "en el README, «3.11» → «3.9» (la imagen sigue en python:3.11.18)",
     "aplicar": lambda r: editar(r, "README.md", "3.11", "3.9"),
     "comando": ["verificar_readme.py", "--sin-pytest"], "esperado": ["FALLA README-7"]},
    {"id": "N-6", "caso": "Prueba rota", "regla": "README-8",
     "cambio": "tests/test_roto_b44.py con una aserción falsa",
     "aplicar": lambda r: (r / "tests/test_roto_b44.py").write_text(
         "def test_roto_intencional():\n    assert 1 == 2\n", encoding="utf-8"),
     "comando": ["verificar_readme.py"], "esperado": ["FALLA README-8", "1 failed"]},
    {"id": "N-7", "caso": "Archivo en el equipo pero no en Git", "regla": "FRIO-1",
     "cambio": "README confirmado que enlaza docs/local_b44.md; el archivo existe en el árbol pero no se confirma",
     "aplicar": "local_no_versionado",
     "comando": ["probar_en_frio.py", "--repo", ".", "--provisional"],
     "esperado": ["FALLA", "FRIO-1", "docs/local_b44.md", "0 de 5 pasos cumplidos"]},
    {"id": "N-8", "caso": "README actualizado localmente pero no versionado", "regla": "FRIO-2",
     "cambio": "se confirma un README con «pip install -r requirements.txt»; la corrección queda sin confirmar",
     "aplicar": "readme_local",
     "comando": ["probar_en_frio.py", "--repo", ".", "--provisional"],
     "esperado": ["FALLA", "FRIO-2", "orden no reconocida", "1 de 5 pasos cumplidos"]},
]


def preparar(raiz, caso):
    if caso["aplicar"] == "local_no_versionado":
        editar(raiz, "README.md", "## Cómo detener\n", "## Cómo detener\n\nVer también [notas locales](docs/local_b44.md).\n")
        git(raiz, "commit", "-qam", "ensayo N-7: README cita un archivo no confirmado")
        (raiz / "docs/local_b44.md").write_text("notas que solo existen en este equipo\n", encoding="utf-8")
    elif caso["aplicar"] == "readme_local":
        bueno = (raiz / "README.md").read_text(encoding="utf-8")
        editar(raiz, "README.md", ".\\.venv\\Scripts\\python.exe -m pip install -r requirements-dev.txt",
               "pip install -r requirements-dev.txt")
        git(raiz, "commit", "-qam", "ensayo N-8: README confirmado con una orden incompleta")
        (raiz / "README.md").write_text(bueno, encoding="utf-8")  # corrección solo local, sin confirmar
    else:
        caso["aplicar"](raiz)


resultados = []
for caso in CASOS:
    tmp = Path(tempfile.mkdtemp(prefix="stockia_fallo_"))
    raiz = tmp / "repo"
    try:
        run(["git", "clone", "-q", str(REPO), str(raiz)], tmp, 300)
        preparar(raiz, caso)
        r = run([PY, *caso["comando"]], raiz)
        salida = r.stdout + r.stderr
        herramienta_ok = ("comprobaciones cumplidas" in salida) or ("pasos cumplidos" in salida)
        causa = all(e in salida for e in caso["esperado"]) and not any(n in salida for n in caso.get("no_contiene", []))
        lineas = [l for l in salida.splitlines() if any(e.split()[0] in l for e in caso["esperado"][:2])
                  and ("FALLA" in l or "pasos cumplidos" in l)]
        resultados.append({
            "id": caso["id"], "caso": caso["caso"], "cambio": caso["cambio"], "regla_esperada": caso["regla"],
            "comando": "python " + " ".join(caso["comando"]), "codigo_salida": r.returncode,
            "herramienta_ejecutada": herramienta_ok, "causa_esperada": causa,
            "detectado": herramienta_ok and causa and r.returncode != 0,
            "evidencia": [l[:300] for l in lineas][:3],
        })
        print(caso["id"], r.returncode, herramienta_ok and causa)
    finally:
        borrar(tmp)
        resultados[-1]["clon_eliminado"] = not tmp.exists() if resultados and resultados[-1]["id"] == caso["id"] else None

SALIDA.write_text(json.dumps(resultados, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
