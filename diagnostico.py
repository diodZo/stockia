"""Diagnóstico de integración de StockIA (Bloque 39).

Ejecuta el flujo de consulta EN PROCESO, componente a componente, comprueba el contrato de salida de
cada uno y señala el PRIMERO que lo incumple:

    0. síntoma      qué pregunta se diagnostica y qué se esperaba
    1. entrada      PeticionConsulta (esquemas)              ¿la entrada es válida?
    2. inventario   RepositorioMemoria                       ContratoProducto, tupla, fuente
    3. búsqueda     identificar                              ContratoIdentificacion + coherencia con el inventario
    4. respuestas   ServicioConsulta.consultar               ContratoResultadoConsulta + coherencia con la búsqueda
    5. adaptador    servicio.main.consultar (función de ruta) RespuestaConsulta con los 6 campos, mismos valores
    6. configuración servicio.main.salud                     ContratoConfiguracionPublica, sin el valor de la clave

Modo normal: sin red, sin Docker, sin servidor y sin claves. No imprime la pregunta de un usuario
(solo su longitud), ni valores de variables de entorno, ni los valores que incumplen un contrato.

Modo HTTP (opcional y explícito): --http URL además consulta un servidor StockIA real y compara su
respuesta con el contrato y con el resultado en proceso. No forma parte de las pruebas parciales.

Ejemplos (--ejemplo NOMBRE):
    producto_encontrado   DEMO-001, 12 unidades                         -> sin incumplimientos
    producto_inexistente  DEMO-999, abstención                          -> sin incumplimientos
    cantidad_cero         DEMO-002, 0 unidades (no abstención)          -> sin incumplimientos
    esquema_incompatible  DOBLE de respuestas que entrega la cantidad como texto -> responsable: respuestas
    campo_renombrado      DOBLE de adaptador que renombra "cantidad"    -> responsable: adaptador HTTP
Los dos últimos usan DOBLES DE DIAGNÓSTICO definidos aquí para demostrar el método; no son código de StockIA.

Uso:
    .\\.venv\\Scripts\\python.exe diagnostico.py --ejemplo producto_encontrado
    .\\.venv\\Scripts\\python.exe diagnostico.py "¿Cuántas unidades tenemos de DEMO-004?"
    .\\.venv\\Scripts\\python.exe diagnostico.py --todos
    .\\.venv\\Scripts\\python.exe diagnostico.py --ejemplo producto_encontrado --http http://127.0.0.1:8099
    .\\.venv\\Scripts\\python.exe diagnostico.py --matriz MP-06      (Bloque 42: un escenario de la matriz)

Código de salida: 0 si ningún componente incumple su contrato; 1 si alguno lo incumple; 2 si la entrada
no es válida (el síntoma está en la petición, no en un componente) o el modo HTTP no pudo ejecutarse.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from pydantic import ValidationError

RAIZ = Path(__file__).resolve().parent
sys.path.insert(0, str(RAIZ))

from servicio import config, main  # noqa: E402
from servicio.contratos import (  # noqa: E402
    ContratoConfiguracionPublica,
    ContratoIdentificacion,
    ContratoProducto,
    ContratoResultadoConsulta,
    errores_de,
)
from servicio.esquemas import PeticionConsulta, RespuestaConsulta  # noqa: E402
from servicio.logica import RepositorioMemoria, ServicioConsulta, identificar  # noqa: E402

CAMPOS = {"estado", "trace_id", "respuesta", "producto", "cantidad", "fuente"}
PASA, FALLA, OMITIDO = "PASA", "FALLA", "NO EJECUTADO"


@dataclass
class Paso:
    numero: int
    componente: str
    estado: str
    detalle: str


@dataclass
class Diagnostico:
    sintoma: str
    pasos: list[Paso] = field(default_factory=list)

    @property
    def responsable(self) -> str | None:
        return next((p.componente for p in self.pasos if p.estado == FALLA), None)


# --- Dobles de diagnóstico (solo para los ejemplos defectuosos) ---------------------------------------

class RespuestasCantidadTexto(ServicioConsulta):
    """DOBLE: respuestas que entregan la cantidad como texto (defecto de contrato)."""

    def consultar(self, pregunta: str, trace_id: str | None = None):
        r = super().consultar(pregunta, trace_id)
        return dataclasses.replace(r, cantidad=None if r.cantidad is None else str(r.cantidad))


def adaptador_campo_renombrado(peticion: PeticionConsulta, servicio: ServicioConsulta) -> Any:
    """DOBLE: adaptador que renombra "cantidad" a "existencias" (error de nombre de campo)."""
    datos = main.consultar(peticion, servicio).model_dump()
    datos["existencias"] = datos.pop("cantidad")
    return datos


EJEMPLOS: dict[str, dict[str, Any]] = {
    "producto_encontrado": {"pregunta": "¿Cuántas unidades tenemos de DEMO-001?", "espera": "respondida, 12 unidades"},
    "producto_inexistente": {"pregunta": "¿Cuántas unidades hay del SKU DEMO-999?", "espera": "abstención"},
    "cantidad_cero": {"pregunta": "¿Hay stock del SKU DEMO-002?", "espera": "respondida, 0 unidades"},
    "esquema_incompatible": {"pregunta": "¿Cuántas unidades tenemos de DEMO-001?", "espera": "respondida, 12 unidades",
                             "servicio": RespuestasCantidadTexto},
    "campo_renombrado": {"pregunta": "¿Cuántas unidades tenemos de DEMO-001?", "espera": "respondida, 12 unidades",
                         "adaptador": adaptador_campo_renombrado},
}


# --- Pasos ---------------------------------------------------------------------------------------------

def _resumen(errores: list[str]) -> str:
    return "; ".join(errores[:4]) + (f" (+{len(errores) - 4})" if len(errores) > 4 else "")


def diagnosticar(pregunta: Any, *, repositorio: RepositorioMemoria | None = None,
                 servicio_cls: type[ServicioConsulta] = ServicioConsulta,
                 adaptador: Callable[[PeticionConsulta, ServicioConsulta], Any] = main.consultar,
                 sintoma: str = "") -> Diagnostico:
    diag = Diagnostico(sintoma or "verificación del flujo de consulta")
    nombres = ["entrada", "inventario", "búsqueda", "respuestas", "adaptador HTTP", "configuración (salud)"]

    def registrar(estado: str, detalle: str) -> bool:
        diag.pasos.append(Paso(len(diag.pasos) + 1, nombres[len(diag.pasos)], estado, detalle))
        return estado == PASA

    # 1. Entrada
    try:
        peticion = PeticionConsulta.model_validate({"pregunta": pregunta})
    except ValidationError as exc:
        tipos = ", ".join(sorted({e["type"] for e in exc.errors(include_input=False)}))
        registrar(FALLA, f"la petición no cumple PeticionConsulta ({tipos}); el problema está en la entrada")
        return _completar(diag, nombres)
    registrar(PASA, f"PeticionConsulta válida ({len(peticion.pregunta)} caracteres tras quitar espacios)")

    # 2. Inventario
    repo = repositorio if repositorio is not None else RepositorioMemoria()
    listado = repo.listar()
    problemas = [] if isinstance(listado, tuple) else [f"listar() devuelve {type(listado).__name__}, se espera tuple"]
    for p in listado:
        problemas += [f"{getattr(p, 'sku', '?')}: {e}" for e in errores_de(ContratoProducto, p)]
    if not isinstance(getattr(repo, "fuente", None), str) or not repo.fuente:
        problemas.append("fuente ausente o vacía")
    if problemas:
        registrar(FALLA, _resumen(problemas))
        return _completar(diag, nombres)
    registrar(PASA, f"{len(listado)} productos cumplen ContratoProducto; fuente '{repo.fuente}'")

    # 3. Búsqueda
    ident = identificar(peticion.pregunta, repo)
    problemas = errores_de(ContratoIdentificacion, ident)
    if not problemas and ident.tipo == "producto" and repo.obtener(ident.producto.sku) != ident.producto:
        problemas.append("el producto identificado no coincide con el inventario")
    if problemas:
        registrar(FALLA, _resumen(problemas))
        return _completar(diag, nombres)
    sku = f" {ident.producto.sku}" if ident.producto else (f" ({ident.sku_buscado})" if ident.sku_buscado else "")
    registrar(PASA, f"ContratoIdentificacion: tipo '{ident.tipo}'{sku}, {len(ident.candidatos)} candidatos")

    # 4. Respuestas
    servicio = servicio_cls(repo)
    resultado = servicio.consultar(peticion.pregunta)
    problemas = errores_de(ContratoResultadoConsulta, resultado)
    if not problemas:
        if (resultado.estado == "respondida") != (ident.tipo == "producto"):
            problemas.append(f"estado '{resultado.estado}' incoherente con la búsqueda '{ident.tipo}'")
        elif ident.tipo == "producto" and resultado.cantidad != ident.producto.existencias:
            problemas.append("la cantidad no coincide con las existencias del inventario")
        elif resultado.estado == "respondida" and resultado.fuente != repo.fuente:
            problemas.append("la fuente no es la del inventario")
    if problemas:
        registrar(FALLA, _resumen(problemas))
        return _completar(diag, nombres)
    registrar(PASA, f"ContratoResultadoConsulta: estado '{resultado.estado}', cantidad {resultado.cantidad}")

    # 5. Adaptador HTTP
    salida = adaptador(peticion, servicio)
    if isinstance(salida, RespuestaConsulta):
        datos = salida.model_dump()
    elif isinstance(salida, dict):
        datos = salida
    else:
        datos = None
    problemas = []
    if type(salida) is not RespuestaConsulta:
        problemas.append(f"entrega {type(salida).__name__}, se espera RespuestaConsulta")
    if datos is not None:
        faltan, sobran = CAMPOS - set(datos), set(datos) - CAMPOS
        if faltan:
            problemas.append(f"faltan campos: {', '.join(sorted(faltan))}")
        if sobran:
            problemas.append(f"campos no previstos: {', '.join(sorted(sobran))}")
        if not faltan and not sobran:
            problemas += errores_de(ContratoResultadoConsulta, datos)
            esperado = {k: v for k, v in dataclasses.asdict(resultado).items() if k != "trace_id"}
            if {k: v for k, v in datos.items() if k != "trace_id"} != esperado:
                problemas.append("los valores entregados difieren del resultado de la lógica")
    if problemas:
        registrar(FALLA, _resumen(problemas))
        return _completar(diag, nombres)
    registrar(PASA, "RespuestaConsulta con los 6 campos y los mismos valores que la lógica")

    # 6. Configuración (salud)
    salud = main.salud()
    publica = {"entorno": salud.entorno, "modelo": salud.modelo}
    problemas = errores_de(ContratoConfiguracionPublica, publica)
    clave = os.environ.get(config.VARIABLE_CLAVE, "").strip()
    if clave and clave in salud.model_dump_json():
        problemas.append("la respuesta de salud contiene el valor de la clave")
    if problemas:
        registrar(FALLA, _resumen(problemas))
        return _completar(diag, nombres)
    registrar(PASA, f"entorno '{salud.entorno}', modelo '{salud.modelo}' (sin valores secretos)")
    return diag


def _completar(diag: Diagnostico, nombres: list[str]) -> Diagnostico:
    for nombre in nombres[len(diag.pasos):]:
        diag.pasos.append(Paso(len(diag.pasos) + 1, nombre, OMITIDO, "no se ejecuta: falló un paso anterior"))
    return diag


# --- Modo HTTP (opcional) ------------------------------------------------------------------------------

def comprobar_http(url: str, pregunta: str) -> list[str]:
    """Compara un servidor real con el contrato y con el resultado en proceso. Devuelve problemas."""
    import urllib.error
    import urllib.request

    peticion = urllib.request.Request(f"{url.rstrip('/')}/consulta", method="POST",
                                      data=json.dumps({"pregunta": pregunta}).encode("utf-8"),
                                      headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(peticion, timeout=5) as r:  # noqa: S310 - URL indicada por quien ejecuta
            datos = json.loads(r.read().decode("utf-8"))
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise ConnectionError(type(exc).__name__) from None
    problemas = errores_de(ContratoResultadoConsulta, datos)
    local = ServicioConsulta(RepositorioMemoria()).consultar(pregunta)
    for campo in ("estado", "cantidad", "fuente"):
        if datos.get(campo) != getattr(local, campo):
            problemas.append(f"'{campo}' del servidor difiere del resultado en proceso")
    return problemas


# --- Salida --------------------------------------------------------------------------------------------

def imprimir(diag: Diagnostico) -> None:
    print(f"Síntoma: {diag.sintoma}")
    for p in diag.pasos:
        print(f"  {p.numero}. [{p.estado:<12}] {p.componente}: {p.detalle}")
    if diag.responsable == "entrada":
        print("Diagnóstico: la entrada no es válida; ningún componente llegó a ejecutarse.")
    elif diag.responsable:
        print(f"Diagnóstico: primer componente que incumple su contrato -> {diag.responsable}")
    else:
        print("Diagnóstico: ningún componente incumple su contrato.")


def codigo(diag: Diagnostico) -> int:
    if diag.responsable == "entrada":
        return 2
    return 1 if diag.responsable else 0


def ejecutar_ejemplo(nombre: str) -> Diagnostico:
    e = EJEMPLOS[nombre]
    return diagnosticar(e["pregunta"], servicio_cls=e.get("servicio", ServicioConsulta),
                        adaptador=e.get("adaptador", main.consultar),
                        sintoma=f"ejemplo '{nombre}': «{e['pregunta']}»; se espera {e['espera']}")


# --- Escenario de la matriz (Bloque 42) -----------------------------------------------------------------

def diagnosticar_escenario(id_escenario: str, nombre_matriz: str = "matriz_pruebas") -> int:
    """Reproduce UN escenario de la matriz en proceso (equivalente al `mirar.py` del material) y, si es una
    consulta con pregunta de texto, ejecuta además el diagnóstico por componentes.

    Salida saneada: petición resumida (pregunta truncada), estado HTTP, estado funcional, SKU, cantidad, fuente,
    código y NOMBRES de los campos inválidos. Nunca imprime el cuerpo completo ni valores de entorno.
    Código: 0 si el escenario PASA, 1 si FALLA, 2 si el id no existe o no hubo respuesta.
    """
    import ejecutar_matriz as em

    matriz, hallazgos = em.cargar(nombre_matriz)
    esc = next((e for e in matriz if e.get("id") == id_escenario), None)
    if esc is None:
        print(f"No existe el escenario {id_escenario} en {nombre_matriz} ({', '.join(e['id'] for e in matriz)}).")
        return 2
    print(f"Escenario {esc['id']} [{esc['tipo']}]: {esc['escenario']}")
    print(f"  Petición: {em.resumen_peticion(esc['peticion'])}")
    print(f"  Esperado: {em.resumen_esperado(esc['esperado'])}")
    try:
        with em.abrir_cliente() as cliente:
            http, cuerpo, texto, ms = em.enviar(cliente, esc["peticion"])
    except em.SinConexion as exc:
        print(f"  [NO EJECUTADO] sin respuesta ({exc}): problema de entorno")
        return 2
    datos = cuerpo if isinstance(cuerpo, dict) else {}
    producto = datos.get("producto") if isinstance(datos.get("producto"), dict) else None
    campos = ", ".join(sorted({c.get("campo", "?") for c in datos.get("campos") or [] if isinstance(c, dict)})) or "—"
    print(f"  Observado: HTTP {http} · estado {datos.get('estado', '—')} · producto {producto.get('sku') if producto else None} · "
          f"cantidad {datos.get('cantidad', '—')!r} · fuente {datos.get('fuente', '—')} · codigo {datos.get('codigo', '—')} · "
          f"campos {campos} · {ms:.1f} ms")
    motivos = em.motivos_de_falla(esc["esperado"], http, cuerpo, texto)
    print(f"  Resultado: {'PASA' if not motivos else 'FALLA'}")
    for m in motivos:
        print(f"    - {m}")
    if esc["id"] in hallazgos:
        h = hallazgos[esc["id"]]
        print(f"  Hallazgo registrado: {h.get('clasificacion')} ({h.get('estado')}) — {h.get('decision', '')}")
    pregunta = (esc["peticion"].get("json") or {}).get("pregunta") if isinstance(esc["peticion"].get("json"), dict) else None
    if esc["peticion"]["ruta"] == "/consulta" and isinstance(pregunta, str):
        print()
        with em.entorno_aislado():
            diag = diagnosticar(pregunta, sintoma=f"escenario {esc['id']} ({len(pregunta)} caracteres; no se muestra)")
        imprimir(diag)
    return 0 if not motivos else 1


def main_cli(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="Diagnóstico de integración de StockIA por contratos.")
    grupo = parser.add_mutually_exclusive_group(required=True)
    grupo.add_argument("pregunta", nargs="?", help="pregunta a diagnosticar (no se imprime)")
    grupo.add_argument("--ejemplo", choices=sorted(EJEMPLOS))
    grupo.add_argument("--todos", action="store_true", help="ejecuta los cinco ejemplos")
    grupo.add_argument("--matriz", metavar="MP-NN", help="reproduce un escenario de matriz_pruebas.py (Bloque 42)")
    parser.add_argument("--http", metavar="URL", help="modo HTTP opcional: compara también un servidor real")
    args = parser.parse_args(argv)
    if args.matriz:
        print("DIAGNÓSTICO DE UN ESCENARIO DE LA MATRIZ — StockIA (Bloque 42) · en proceso, sin red, Docker ni claves\n")
        return diagnosticar_escenario(args.matriz)

    print("DIAGNÓSTICO DE INTEGRACIÓN — StockIA (Bloque 39) · en proceso, sin red, Docker ni claves\n")
    if args.todos:
        resultados = []
        for nombre in EJEMPLOS:
            diag = ejecutar_ejemplo(nombre)
            imprimir(diag)
            print()
            resultados.append((nombre, diag.responsable))
        print("Resumen: " + "; ".join(f"{n} -> {r or 'sin incumplimientos'}" for n, r in resultados))
        esperados = {"esquema_incompatible": "respuestas", "campo_renombrado": "adaptador HTTP"}
        return 0 if all(r == esperados.get(n) for n, r in resultados) else 1

    if args.ejemplo:
        diag, pregunta = ejecutar_ejemplo(args.ejemplo), EJEMPLOS[args.ejemplo]["pregunta"]
    else:
        pregunta = args.pregunta
        diag = diagnosticar(pregunta, sintoma=f"pregunta del usuario ({len(pregunta)} caracteres; no se muestra)")
    imprimir(diag)
    resultado = codigo(diag)
    if args.http:
        print(f"\nModo HTTP explícito: {args.http}")
        try:
            problemas = comprobar_http(args.http, pregunta)
        except ConnectionError as exc:
            print(f"  [NO EJECUTADO] el servidor no respondió ({exc})")
            return max(resultado, 2)
        print(f"  [{'PASA ' if not problemas else 'FALLA'}] servidor real: "
              f"{'cumple el contrato y coincide con el resultado en proceso' if not problemas else _resumen(problemas)}")
        if problemas:
            return 1
    return resultado


if __name__ == "__main__":
    sys.exit(main_cli())
