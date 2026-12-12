"""Ejecuta en Windows PowerShell 5.1 los comandos de docs/api.md contra un Uvicorn temporal (Bloque 45).

    .\\.venv\\Scripts\\python.exe docs/evidencias_b45/comandos_powershell.py [--guardar RUTA.json]

Arranca StockIA en un puerto libre de 127.0.0.1 (uno por configuración: simulado y MODELO=real sin respaldo),
ejecuta cada comando generado por generar_api_md.comando_powershell con powershell.exe (sin shell intermedio) y
comprueba el código HTTP y los valores esperados de cada ejemplo. Solo termina los procesos que inició. Sin claves.
"""

from __future__ import annotations

import argparse
import json
import os
import socket
import subprocess
import sys
import time
import urllib.request
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ))

import ejemplos_api as ea  # noqa: E402
import generar_api_md as g  # noqa: E402


def puerto_libre() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    puerto = s.getsockname()[1]
    s.close()
    return puerto


def arrancar(entorno: dict[str, str]) -> tuple[subprocess.Popen, int]:
    puerto = puerto_libre()
    env = {k: v for k, v in os.environ.items() if k not in g.VARIABLES_AISLADAS}
    env.update({**g.ENTORNO_BASE, **entorno})
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "servicio.main:app", "--host", "127.0.0.1", "--port",
                             str(puerto)], cwd=RAIZ, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
    for _ in range(150):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{puerto}/openapi.json", timeout=1)
            return proc, puerto
        except OSError:
            time.sleep(0.2)
    detener(proc)
    raise RuntimeError("Uvicorn no respondió")


def detener(proc: subprocess.Popen) -> None:
    subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True)
    proc.wait(timeout=30)


def comprobar(e: ea.Ejemplo, puerto: int) -> dict:
    cmd = g.comando_powershell(e, f"http://127.0.0.1:{puerto}")
    if e.lleva_cuerpo and e.estado < 400:  # mostrar el objeto como JSON para poder comprobar los valores
        cmd = cmd.replace("Invoke-RestMethod", "$r = Invoke-RestMethod") + "\n$r | ConvertTo-Json -Depth 5 -Compress"
    r = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
                        "[Console]::OutputEncoding = [Text.Encoding]::UTF8\n" + cmd],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=90)
    salida = r.stdout.replace('": ', '":')
    if not e.lleva_cuerpo:
        estado_ok = f"HTTP/1.1 {e.estado}" in salida
    elif e.estado >= 400:
        estado_ok = f"HTTP {e.estado}" in salida
    else:
        estado_ok = r.returncode == 0 and not r.stderr.strip()
    faltan = [c for c, v in e.comprobaciones if isinstance(v, (str, int)) and not isinstance(v, bool)
              and (v if isinstance(v, str) else json.dumps(v)) not in salida]
    return {"id": e.id, "codigo_powershell": r.returncode, "estado_http_ok": estado_ok, "valores_ausentes": faltan,
            "error": r.stderr.strip()[:200], "resultado": "PASA" if estado_ok and not faltan else "FALLA"}


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    a = argparse.ArgumentParser()
    a.add_argument("--guardar")
    args = a.parse_args(argv)
    version = subprocess.run(["powershell.exe", "-NoProfile", "-Command", "$PSVersionTable.PSVersion.ToString()"],
                             capture_output=True, text=True, timeout=60).stdout.strip()
    grupos: dict[tuple, list[ea.Ejemplo]] = {}
    for e in ea.EJEMPLOS:
        grupos.setdefault(e.entorno, []).append(e)
    resultados = []
    for entorno, ejemplos in grupos.items():
        proc, puerto = arrancar(dict(entorno))
        try:
            resultados += [comprobar(e, puerto) for e in ejemplos]
        finally:
            detener(proc)
    resultados.sort(key=lambda x: x["id"])
    for x in resultados:
        print(f"{x['resultado']}  {x['id']}  {x['valores_ausentes'] or ''} {x['error']}")
    ok = sum(x["resultado"] == "PASA" for x in resultados)
    print(f"Windows PowerShell {version}: {ok} de {len(resultados)} comandos de docs/api.md correctos")
    if args.guardar:
        Path(args.guardar).write_text(json.dumps({
            "fecha": datetime.now().astimezone().isoformat(timespec="seconds"), "powershell": version,
            "nota": "Servidor Uvicorn temporal en 127.0.0.1 con puerto libre; MODO DEMO, sin claves.",
            "resultados": resultados}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return 0 if ok == len(resultados) else 1


if __name__ == "__main__":
    sys.exit(main())
