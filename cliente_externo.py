"""Cliente HTTP externo de StockIA (Bloque 36).

Ejecuta la tabla CASOS de casos.py contra un servidor Uvicorn real mediante HTTP
(httpx2, la biblioteca que ya fija requirements.txt). No importa ni llama a servicio.logica.

Uso (con el servidor iniciado en otra terminal):
    .\\.venv\\Scripts\\python.exe -m uvicorn servicio.main:app --host 127.0.0.1 --port 8000
    .\\.venv\\Scripts\\python.exe cliente_externo.py [URL_BASE]

Salida: una línea por caso con PASA/FALLA, identificador y estado esperado/obtenido.
Nunca imprime preguntas ni cuerpos de respuesta.

Código de salida: 0 si todos los casos pasan; 1 si alguno falla; 2 si el servidor no está disponible.
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass

import httpx2

from casos import CASOS, ejecutar_caso

URL_POR_DEFECTO = "http://127.0.0.1:8000"
TIEMPO_ESPERA = 10.0
SIN_RESPUESTA = "sin respuesta"


@dataclass
class Resultado:
    id: str
    descripcion: str
    esperado: int
    obtenido: int | str
    ok: bool


class ServidorNoDisponible(RuntimeError):
    pass


def comprobar_servidor(cliente: httpx2.Client) -> dict:
    """Comprueba que hay un servidor StockIA respondiendo antes de ejecutar los casos."""
    try:
        r = cliente.get("/salud")
    except httpx2.TransportError as exc:
        raise ServidorNoDisponible(f"no se pudo conectar ({type(exc).__name__})") from None
    if r.status_code != 200:
        raise ServidorNoDisponible(f"/salud devolvió HTTP {r.status_code}")
    try:
        salud = r.json()
    except ValueError:
        raise ServidorNoDisponible("/salud no devolvió JSON") from None
    if salud.get("servicio") != "StockIA":
        raise ServidorNoDisponible("el servidor no es StockIA")
    return salud


def ejecutar_contra(url_base: str, casos: list[dict] = CASOS) -> tuple[dict, dict, list[Resultado]]:
    """Ejecuta los casos por HTTP real. Devuelve (salud, openapi, resultados).

    Lanza ServidorNoDisponible si el servidor no responde antes de empezar.
    """
    with httpx2.Client(base_url=url_base, timeout=TIEMPO_ESPERA) as cliente:
        salud = comprobar_servidor(cliente)
        openapi = cliente.get("/openapi.json").json()
        resultados = []
        for caso in casos:
            try:
                ok, estado, _ = ejecutar_caso(cliente, caso)
            except httpx2.TransportError:
                ok, estado = False, SIN_RESPUESTA
            resultados.append(Resultado(caso["id"], caso["descripcion"], caso["estado"], estado, ok))
    return salud, openapi, resultados


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="Ejecuta la tabla CASOS contra un servidor StockIA real.")
    parser.add_argument("url", nargs="?", default=URL_POR_DEFECTO, help=f"URL base (por defecto {URL_POR_DEFECTO})")
    args = parser.parse_args(argv)

    print(f"Cliente externo StockIA -> {args.url}")
    try:
        salud, _, resultados = ejecutar_contra(args.url)
    except ServidorNoDisponible as exc:
        print(f"ERROR: servidor no disponible en {args.url}: {exc}")
        return 2
    print(f"Servidor: {salud.get('servicio')} {salud.get('version')} modo {salud.get('modo')}")
    for r in resultados:
        print(f"{'PASA ' if r.ok else 'FALLA'} {r.id}  esperado={r.esperado} obtenido={r.obtenido}  {r.descripcion}")
    fallidos = [r.id for r in resultados if not r.ok]
    print(f"Resumen: {len(resultados) - len(fallidos)} PASA, {len(fallidos)} FALLA de {len(resultados)} casos.")
    if fallidos:
        print(f"RESULTADO: FALLA ({', '.join(fallidos)})")
        return 1
    print("RESULTADO: todos los casos pasan contra el servidor real.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
