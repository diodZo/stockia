"""Ejecutor end-to-end de los escenarios de StockIA (Bloque 40).

Recorrido por defecto (destino "interfaz"):
    cliente httpx2 -> http://127.0.0.1:8080/api/consulta (interfaz) -> proxy -> http://api:8000/consulta
    (API FastAPI) -> lógica DEMO -> respuesta reenviada por la interfaz.

Destino "api" (solo diagnóstico): http://127.0.0.1:8099/consulta directamente.

Contrato real respetado: POST con cuerpo JSON {"pregunta": ...}. La interfaz NO envuelve la respuesta:
devuelve el código HTTP y el JSON de la API y añade la cabecera X-StockIA-Origen: api. Sus errores propios
llevan {"origen": "interfaz", ...}. Este script NO usa TestClient ni importa servicio.logica: solo HTTP real.

Comprobaciones por escenario (sin detenerse al primer fallo): estado HTTP, fragmentos obligatorios y
prohibidos, fuente, valores JSON esperados (estado de negocio, sku, cantidad, codigo), esquema
(ContratoResultadoConsulta en 200, ErrorConsulta en 422) y, por la interfaz, que la respuesta provenga de
la API. Se mide la duración de cada petición.

--dos-veces repite el conjunto y compara la firma semántica (id, HTTP, estado de negocio, producto,
cantidad, fuente, origen y resultado de las comprobaciones); nunca la duración ni el trace_id.

No imprime cuerpos completos ni preguntas largas.

Uso:
    .\\.venv\\Scripts\\python.exe ejecutar_escenarios.py [--destino interfaz|api] [--dos-veces]
                                                         [--base-url URL] [--json RUTA]

Código de salida: 0 si todos los escenarios pasan (y, con --dos-veces, ambas corridas coinciden);
1 si alguno falla o hay diferencias; 2 si el destino no responde en absoluto.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable

RAIZ = Path(__file__).resolve().parent
sys.path.insert(0, str(RAIZ))

from escenarios import ESCENARIOS  # noqa: E402
from servicio.contratos import errores_de, ContratoResultadoConsulta  # noqa: E402
from servicio.esquemas import ErrorConsulta  # noqa: E402

DESTINOS = {
    "interfaz": {"base": "http://127.0.0.1:8080", "ruta": "/api/consulta", "salud": "/salud"},
    "api": {"base": "http://127.0.0.1:8099", "ruta": "/consulta", "salud": "/salud"},
}
CABECERA_ORIGEN = "X-StockIA-Origen"
TIEMPO_ESPERA = 10.0


@dataclass
class Resultado:
    id: str
    categoria: str
    ok: bool
    http: int | str
    estado: str | None = None
    sku: str | None = None
    cantidad: Any = None
    fuente: str | None = None
    origen: str | None = None
    duracion_ms: float = 0.0
    trace_id: str | None = None
    problemas: list[str] = field(default_factory=list)

    def firma(self) -> tuple:
        """Comparación semántica entre corridas: sin duración ni trace_id."""
        return (self.id, self.http, self.estado, self.sku, self.cantidad, self.fuente, self.origen, self.ok,
                tuple(self.problemas))


# --- Cliente HTTP --------------------------------------------------------------------------------------

def crear_cliente(base_url: str):
    import httpx2

    return httpx2.Client(base_url=base_url, timeout=TIEMPO_ESPERA)


class SinConexion(Exception):
    pass


def enviar(cliente, ruta: str, pregunta: Any) -> tuple[int, Any, dict[str, str], str, float]:
    """POST real. Devuelve (estado, cuerpo, cabeceras, texto, ms). SinConexion si no hay respuesta."""
    inicio = time.perf_counter()
    try:
        r = cliente.post(ruta, json={"pregunta": pregunta})
    except Exception as exc:  # noqa: BLE001 - cualquier error de transporte es una falla de conexión controlada
        raise SinConexion(type(exc).__name__) from None
    ms = (time.perf_counter() - inicio) * 1000
    try:
        cuerpo = r.json()
    except ValueError:
        cuerpo = None
    return r.status_code, cuerpo, {k.lower(): v for k, v in r.headers.items()}, r.text, ms


# --- Evaluación -----------------------------------------------------------------------------------------

def evaluar(escenario: dict, http: int, cuerpo: Any, cabeceras: dict[str, str], texto: str,
            destino: str) -> tuple[list[str], dict[str, Any]]:
    """Devuelve (problemas, valores observados). Lista vacía = el escenario pasa."""
    problemas: list[str] = []
    datos = cuerpo if isinstance(cuerpo, dict) else {}
    producto = datos.get("producto") if isinstance(datos.get("producto"), dict) else None
    observado = {"estado": datos.get("estado"), "sku": producto.get("sku") if producto else None,
                 "cantidad": datos.get("cantidad"), "fuente": datos.get("fuente"),
                 "trace_id": datos.get("trace_id"), "origen": None}

    if destino == "interfaz":
        if cabeceras.get(CABECERA_ORIGEN.lower()) == "api":
            observado["origen"] = "api"
        elif datos.get("origen") == "interfaz":
            observado["origen"] = "interfaz"
        else:
            problemas.append("la respuesta no indica haber pasado por la API (sin cabecera X-StockIA-Origen)")
    else:
        observado["origen"] = "api"

    if http != escenario["estado"]:
        problemas.append(f"HTTP {http}, se esperaba {escenario['estado']}"
                         + (" (rechazo propio de la interfaz)" if observado["origen"] == "interfaz" else ""))
    if not isinstance(cuerpo, dict):
        problemas.append("la respuesta no es un objeto JSON")
        return problemas, observado

    legible = json.dumps(cuerpo, ensure_ascii=False)
    for fragmento in escenario.get("contiene", []):
        if fragmento not in legible and fragmento not in texto:
            problemas.append(f"falta '{fragmento}'")
    for fragmento in escenario.get("no_contiene", []):
        if fragmento in legible or fragmento in texto:
            problemas.append(f"contiene el fragmento prohibido '{fragmento}'")
    if "fuentes" in escenario:
        fuentes = escenario["fuentes"]
        if fuentes and observado["fuente"] not in fuentes:
            problemas.append(f"fuente '{observado['fuente']}' no es una de {fuentes}")
        if not fuentes and observado["fuente"] is not None:
            problemas.append("declara una fuente cuando no debe informar cantidad")

    esperado = escenario.get("esperado", {})
    for clave in ("estado", "sku", "codigo"):
        if clave in esperado and (datos.get(clave) if clave in ("estado", "codigo") else observado[clave]) != esperado[clave]:
            valor = datos.get(clave) if clave in ("estado", "codigo") else observado[clave]
            problemas.append(f"{clave} = {valor!r}, se esperaba {esperado[clave]!r}")
    if "cantidad" in esperado:
        cantidad = datos.get("cantidad", "ausente")
        if cantidad != esperado["cantidad"] or type(cantidad) is not type(esperado["cantidad"]):
            inventada = esperado["cantidad"] is None and cantidad not in (None, "ausente")
            problemas.append(f"cantidad = {cantidad!r}, se esperaba {esperado['cantidad']!r}"
                             + (" (cantidad inventada)" if inventada else ""))

    if http == 200:
        problemas += [f"contrato: {e}" for e in errores_de(ContratoResultadoConsulta, cuerpo)]
    elif http == 422 and observado["origen"] == "api":
        problemas += [f"contrato de error: {e}" for e in errores_de(ErrorConsulta, cuerpo)]
    return problemas, observado


def ejecutar(destino: str = "interfaz", base_url: str | None = None, escenarios: list[dict] | None = None,
             fabrica: Callable[[str], Any] = crear_cliente) -> list[Resultado]:
    config = DESTINOS[destino]
    resultados = []
    with fabrica(base_url or config["base"]) as cliente:
        for esc in escenarios if escenarios is not None else ESCENARIOS:
            try:
                http, cuerpo, cabeceras, texto, ms = enviar(cliente, config["ruta"], esc["pregunta"])
            except SinConexion as exc:
                resultados.append(Resultado(esc["id"], esc["categoria"], False, "sin conexión",
                                            problemas=[f"sin conexión con {destino} ({exc})"]))
                continue
            problemas, obs = evaluar(esc, http, cuerpo, cabeceras, texto, destino)
            resultados.append(Resultado(esc["id"], esc["categoria"], not problemas, http, obs["estado"], obs["sku"],
                                        obs["cantidad"], obs["fuente"], obs["origen"], round(ms, 1),
                                        obs["trace_id"], problemas))
    return resultados


def diferencias(a: list[Resultado], b: list[Resultado]) -> list[str]:
    firmas_b = {r.id: r.firma() for r in b}
    salida = [f"{r.id}: resultado distinto entre corridas" for r in a if firmas_b.get(r.id) != r.firma()]
    if len(a) != len(b):
        salida.append(f"número de escenarios distinto ({len(a)} frente a {len(b)})")
    return salida


def comprobar_salud(destino: str, base_url: str | None = None, fabrica: Callable[[str], Any] = crear_cliente) -> str | None:
    """None si el destino responde /salud con 200; si no, el motivo."""
    config = DESTINOS[destino]
    try:
        with fabrica(base_url or config["base"]) as cliente:
            r = cliente.get(config["salud"])
    except Exception as exc:  # noqa: BLE001
        return f"{destino} no responde ({type(exc).__name__})"
    return None if r.status_code == 200 else f"{destino} /salud devolvió HTTP {r.status_code}"


# --- Salida ------------------------------------------------------------------------------------------------

def imprimir(resultados: list[Resultado], titulo: str) -> None:
    print(titulo)
    for r in resultados:
        valor = f"{r.estado or '-'} {r.sku or ''} cantidad={r.cantidad}".strip()
        print(f"  {'PASA ' if r.ok else 'FALLA'} {r.id:<6} [{r.categoria}] HTTP {r.http} · {valor} · "
              f"origen {r.origen or '-'} · {r.duracion_ms:.1f} ms")
        for p in r.problemas:
            print(f"        - {p}")
    aprobados = sum(r.ok for r in resultados)
    total_ms = sum(r.duracion_ms for r in resultados)
    print(f"  Resultado: {aprobados} de {len(resultados)} escenarios aprobados · {len(resultados) - aprobados} fallidos · "
          f"duración total de las peticiones {total_ms:.0f} ms")


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="Escenarios E2E de StockIA por HTTP real.")
    parser.add_argument("--destino", choices=sorted(DESTINOS), default="interfaz")
    parser.add_argument("--dos-veces", action="store_true", help="repite el conjunto y compara resultados semánticos")
    parser.add_argument("--base-url", help="URL base alternativa del destino")
    parser.add_argument("--json", type=Path, help="escribe los resultados en JSON (sin preguntas ni cuerpos)")
    args = parser.parse_args(argv)

    destino = DESTINOS[args.destino]
    print(f"ESCENARIOS E2E — StockIA (Bloque 40) · destino {args.destino}: "
          f"{args.base_url or destino['base']}{destino['ruta']} · {len(ESCENARIOS)} escenarios\n")
    motivo = comprobar_salud(args.destino, args.base_url)
    if motivo:
        print(f"SERVICIO NO DISPONIBLE: {motivo}. Arranca la composición: docker compose up -d --build --wait")
    corridas = [ejecutar(args.destino, args.base_url)]
    imprimir(corridas[0], "Corrida 1:")
    if args.dos_veces:
        corridas.append(ejecutar(args.destino, args.base_url))
        imprimir(corridas[1], "\nCorrida 2:")
    difs = diferencias(corridas[0], corridas[1]) if len(corridas) == 2 else []
    if args.dos_veces:
        print(f"\nRepetibilidad: {'idéntica en la comparación semántica' if not difs else '; '.join(difs)} "
              "(trace_id y duración excluidos)")
    if args.json:
        args.json.write_text(json.dumps({"destino": args.destino, "corridas": [[asdict(r) | {"trace_id": None}
                                         for r in c] for c in corridas]}, ensure_ascii=False, indent=2),
                             encoding="utf-8")
    if motivo and all(r.http == "sin conexión" for r in corridas[0]):
        return 2
    return 0 if all(r.ok for c in corridas for r in c) and not difs else 1


if __name__ == "__main__":
    sys.exit(main())
