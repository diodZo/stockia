"""Verificador de la matriz de pruebas de StockIA (Bloque 42): MAT-1 a MAT-6.

    MAT-1  Estructura: al menos 4 escenarios, los 3 tipos (valido, invalido, borde), ids únicos, campos
           obligatorios (id, tipo, escenario, peticion, esperado, cubre) y peticiones bien formadas.
    MAT-2  Esperados verificables: estado HTTP más al menos una comprobación adicional reconocida; una
           clave desconocida en `esperado` es FALLA (un error tipográfico desactivaría la comprobación).
    MAT-3  Trazabilidad: cada RF, RNF o CA citado existe en docs/ficha_diseno_funcional.md; cada escenario
           cita al menos uno; ningún escenario cita un RF deseable o fuera de alcance (no implementado);
           cada RF imprescindible tiene cobertura PLANIFICADA y cobertura con EVIDENCIA (al menos un
           escenario PASA en el registro). Una fila que lo menciona no basta.
    MAT-4  Registro vigente: docs/matriz_pruebas.md existe, su huella coincide con la de la matriz actual,
           tiene los mismos escenarios en el mismo orden y (salvo --sin-ejecutar) sus resultados coinciden
           con una ejecución nueva en proceso.
    MAT-5  Fallas clasificadas: toda FALLA tiene hallazgo; un defecto o una expectativa todavía fallando
           impiden aprobar; un problema de entorno debe resolverse y repetirse; una limitación se acepta
           solo con una decisión de al menos 20 caracteres y sigue visible como FALLA. Las clasificaciones del
           registro coinciden con HALLAZGOS y ningún hallazgo apunta a un escenario eliminado.
    MAT-6  Sin errores 5xx: ningún escenario del registro (ni de la ejecución nueva) devuelve 5xx y la matriz
           se ejecutó con el motor estándar 'simulado'. El 503 deliberado del Bloque 41 se prueba en su suite
           propia (tests/parciales/test_respaldo.py, tests/test_respaldo_http.py), no en esta matriz.

Uso:
    .\\.venv\\Scripts\\python.exe verificar_matriz.py [--matriz matriz_pruebas] [--registro RUTA] [--raiz RUTA]
                                                      [--sin-ejecutar]

Código de salida: 0 solo si MAT-1 a MAT-6 PASAN; 1 en otro caso.
"""

from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

RAIZ = Path(__file__).resolve().parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

import ejecutar_matriz as em  # noqa: E402
import ficha_datos as fd  # noqa: E402
from verificar_servicio import HITOS_EVALUADOS  # noqa: E402

FICHA = Path("docs") / "ficha_diseno_funcional.md"
PASA, FALLA = "PASA", "FALLA"
MIN_ESCENARIOS = 4
MIN_DECISION = 20
CAMPOS_OBLIGATORIOS = ("id", "tipo", "escenario", "peticion", "esperado", "cubre")
METODOS = {"GET", "POST", "PUT", "PATCH", "DELETE"}
RE_REFERENCIA = re.compile(r"^(RF|RNF|CA)-\d{2}$")


@dataclass
class Resultado:
    id: str
    descripcion: str
    estado: str
    detalle: str


@dataclass
class Ficha:
    rf: set[str] = field(default_factory=set)
    rnf: set[str] = field(default_factory=set)
    ca: set[str] = field(default_factory=set)
    imprescindibles: list[str] = field(default_factory=list)
    deseables: list[str] = field(default_factory=list)
    fuera: list[str] = field(default_factory=list)
    # Cumplimiento según los hitos de la sección 5 (ficha_datos) y los hitos evaluados por verificar_servicio.py.
    cumplimiento: dict[str, str] = field(default_factory=dict)

    @property
    def referencias(self) -> set[str]:
        return self.rf | self.rnf | self.ca


@dataclass
class Fila:
    id: str
    tipo: str
    resultado: str
    http: str
    hallazgo: str
    decision: str


@dataclass
class Registro:
    huella: str | None
    fecha: str | None
    motor: str | None
    filas: list[Fila]


# --- Lectura de la ficha y del registro ---------------------------------------------------------------------

def leer_ficha(texto: str) -> Ficha:
    """Identificadores reales: filas de tabla `| RF-NN |`, `| RNF-NN |`, viñetas `- CA-NN (` y la clasificación."""
    ficha = Ficha()
    for linea in texto.splitlines():
        if m := re.match(r"^\|\s*(RF-\d{2})\s*\|", linea):
            ficha.rf.add(m.group(1))
        elif m := re.match(r"^\|\s*(RNF-\d{2})\s*\|", linea):
            ficha.rnf.add(m.group(1))
        elif m := re.match(r"^-\s*(CA-\d{2})\s*\(", linea):
            ficha.ca.add(m.group(1))
        elif m := re.match(r"^Imprescindibles?:\s*(.+)$", linea.strip()):
            ficha.imprescindibles = re.findall(r"RF-\d{2}", m.group(1))
        elif m := re.match(r"^Deseables?:\s*(.+)$", linea.strip()):
            ficha.deseables = re.findall(r"RF-\d{2}", m.group(1))
        elif m := re.match(r"^Fuera de alcance:\s*(.+)$", linea.strip()):
            ficha.fuera = re.findall(r"RF-\d{2}", m.group(1))
    ficha.cumplimiento = cumplimiento_por_hitos(texto)
    return ficha


def cumplimiento_por_hitos(texto: str) -> dict[str, str]:
    """RF/RNF -> 'verificado (H1)' o 'PENDIENTE (H2)'. El último hito (pruebas y defensa) no cuenta.

    Usa la misma regla que verificar_servicio.py: solo los hitos de HITOS_EVALUADOS están cerrados. Un escenario
    de la matriz que pasa con el inventario DEMO es evidencia de cobertura, no el cierre de un hito pendiente.
    """
    try:
        hitos = fd.cargar_ficha(texto).hitos
    except Exception:  # noqa: BLE001 - una ficha sin sección 5 legible no tiene hitos que informar
        return {}
    por_ref: dict[str, list[str]] = {}
    for hito in hitos[:-1]:
        for ref in hito.cubre:
            por_ref.setdefault(ref, []).append(hito.id)
    return {ref: (f"verificado ({', '.join(ids)})" if set(ids) & HITOS_EVALUADOS else f"PENDIENTE ({', '.join(ids)})")
            for ref, ids in por_ref.items()}


def _celdas(linea: str) -> list[str]:
    interior = linea.strip()
    interior = interior[1:] if interior.startswith("|") else interior
    interior = interior[:-1] if interior.endswith("|") and not interior.endswith("\\|") else interior
    return [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", interior)]


def leer_registro(texto: str) -> Registro:
    def dato(etiqueta: str) -> str | None:
        m = re.search(rf"^- {re.escape(etiqueta)}:\s*(.+?)\s*$", texto, re.MULTILINE)
        return m.group(1) if m else None

    filas: list[Fila] = []
    lineas = texto.splitlines()
    for k, linea in enumerate(lineas):
        if linea.startswith("| ID | Tipo |"):
            encabezado = _celdas(linea)
            idx = {nombre: i for i, nombre in enumerate(encabezado)}
            for siguiente in lineas[k + 2:]:
                if not siguiente.startswith("|"):
                    break
                c = _celdas(siguiente)
                if len(c) != len(encabezado):
                    continue
                filas.append(Fila(c[idx["ID"]], c[idx["Tipo"]], c[idx["Resultado"]], c[idx["HTTP"]],
                                  c[idx["Hallazgo"]], c[idx["Decisión"]]))
            break
    return Registro(dato("Huella de la matriz"), dato("Fecha de ejecución"), dato("Motor activo (/salud)"), filas)


# --- Controles ------------------------------------------------------------------------------------------------

def mat1(matriz: list[dict[str, Any]]) -> Resultado:
    desc = "Estructura"
    problemas: list[str] = []
    if len(matriz) < MIN_ESCENARIOS:
        problemas.append(f"{len(matriz)} escenarios (mínimo {MIN_ESCENARIOS})")
    ids = [e.get("id") for e in matriz if isinstance(e, dict)]
    repetidos = sorted({i for i in ids if ids.count(i) > 1}, key=str)
    if repetidos:
        problemas.append(f"ids repetidos: {', '.join(map(str, repetidos))}")
    for n, esc in enumerate(matriz, start=1):
        if not isinstance(esc, dict):
            problemas.append(f"escenario {n}: no es un diccionario")
            continue
        nombre = esc.get("id", f"escenario {n}")
        faltan = [c for c in CAMPOS_OBLIGATORIOS if c not in esc]
        if faltan:
            problemas.append(f"{nombre}: faltan {', '.join(faltan)}")
            continue
        if not isinstance(esc["id"], str) or not esc["id"].strip():
            problemas.append(f"escenario {n}: id vacío")
        if esc["tipo"] not in em.TIPOS:
            problemas.append(f"{nombre}: tipo desconocido {esc['tipo']!r} (se admite {', '.join(em.TIPOS)})")
        if not isinstance(esc["escenario"], str) or len(esc["escenario"].strip()) < 10:
            problemas.append(f"{nombre}: descripción del escenario vacía o demasiado corta")
        pet = esc["peticion"]
        if not isinstance(pet, dict) or not {"metodo", "ruta"} <= set(pet):
            problemas.append(f"{nombre}: la petición debe tener metodo y ruta")
        else:
            if pet["metodo"] not in METODOS:
                problemas.append(f"{nombre}: método {pet['metodo']!r} no admitido")
            if not isinstance(pet["ruta"], str) or not pet["ruta"].startswith("/"):
                problemas.append(f"{nombre}: la ruta debe comenzar con '/'")
            if pet["metodo"] == "GET" and "json" in pet:
                problemas.append(f"{nombre}: una petición GET no lleva cuerpo json")
            extra = set(pet) - {"metodo", "ruta", "json"}
            if extra:
                problemas.append(f"{nombre}: claves de petición desconocidas: {', '.join(sorted(extra))}")
        if not isinstance(esc["esperado"], dict):
            problemas.append(f"{nombre}: esperado debe ser un diccionario")
        if not isinstance(esc["cubre"], list) or not esc["cubre"]:
            problemas.append(f"{nombre}: cubre debe ser una lista no vacía")
    presentes = {e.get("tipo") for e in matriz if isinstance(e, dict)}
    faltan_tipos = [t for t in em.TIPOS if t not in presentes]
    if faltan_tipos:
        problemas.append(f"sin escenarios de tipo {', '.join(faltan_tipos)}")
    if problemas:
        return Resultado("MAT-1", desc, FALLA, "; ".join(problemas))
    tipos = ", ".join(f"{t} {sum(e['tipo'] == t for e in matriz)}" for t in em.TIPOS)
    return Resultado("MAT-1", desc, PASA, f"{len(matriz)} escenarios con ids únicos y campos obligatorios ({tipos})")


def _comprobacion_util(clave: str, valor: Any) -> bool:
    if clave in ("contiene", "no_contiene", "campos_invalidos"):
        return isinstance(valor, list) and any(isinstance(v, str) and v for v in valor)
    if clave == "campos_json":
        return isinstance(valor, dict) and bool(valor)
    if clave in ("trace_id", "sin_cifras_de_unidades"):
        return valor is True
    return True  # estado_funcional, producto, nombre, cantidad y fuente admiten None como valor esperado


def mat2(matriz: list[dict[str, Any]]) -> Resultado:
    desc = "Esperados verificables"
    problemas, cuentas = [], []
    for esc in matriz:
        esperado = esc.get("esperado") if isinstance(esc, dict) else None
        nombre = esc.get("id", "?") if isinstance(esc, dict) else "?"
        if not isinstance(esperado, dict):
            problemas.append(f"{nombre}: sin esperado")
            continue
        estado = esperado.get("estado")
        if not isinstance(estado, int) or isinstance(estado, bool) or not 100 <= estado <= 599:
            problemas.append(f"{nombre}: estado HTTP esperado ausente o inválido")
        desconocidas = set(esperado) - {"estado", *em.COMPROBACIONES}
        if desconocidas:
            problemas.append(f"{nombre}: comprobaciones desconocidas {', '.join(sorted(desconocidas))}")
        utiles = [c for c in em.COMPROBACIONES if c in esperado and _comprobacion_util(c, esperado[c])]
        if not utiles:
            problemas.append(f"{nombre}: solo comprueba el estado HTTP")
        cuentas.append(len(utiles))
    if problemas:
        return Resultado("MAT-2", desc, FALLA, "; ".join(problemas))
    return Resultado("MAT-2", desc, PASA, f"cada escenario fija el estado HTTP y entre {min(cuentas)} y {max(cuentas)} "
                                          "comprobaciones adicionales (texto, estado funcional, producto, cantidad, fuente o campos)")


def mat3(matriz: list[dict[str, Any]], ficha: Ficha, registro: Registro | None) -> Resultado:
    desc = "Trazabilidad"
    problemas = []
    if not ficha.rf or not ficha.imprescindibles:
        return Resultado("MAT-3", desc, FALLA, "no se pudieron leer los RF o la clasificación de la ficha")
    no_mvp = set(ficha.deseables) | set(ficha.fuera)
    planificada: dict[str, list[str]] = {rf: [] for rf in ficha.imprescindibles}
    for esc in matriz:
        cubre = esc.get("cubre") if isinstance(esc.get("cubre"), list) else []
        reales = [r for r in cubre if r in ficha.referencias]
        if not reales:
            problemas.append(f"{esc.get('id')}: no cita ningún RF, RNF o CA real")
        for ref in cubre:
            if not isinstance(ref, str) or not RE_REFERENCIA.match(ref):
                problemas.append(f"{esc.get('id')}: referencia mal formada {ref!r}")
            elif ref not in ficha.referencias:
                problemas.append(f"{esc.get('id')}: {ref} no existe en la ficha")
            elif ref in no_mvp:
                problemas.append(f"{esc.get('id')}: {ref} no es imprescindible ni está implementado en el MVP")
            if ref in planificada:
                planificada[ref].append(esc.get("id"))
    sin_plan = [rf for rf, ids in planificada.items() if not ids]
    if sin_plan:
        problemas.append(f"RF imprescindible sin cobertura: {', '.join(sin_plan)}")
    aprobados = {f.id for f in registro.filas if f.resultado == PASA} if registro else set()
    sin_evidencia = [rf for rf, ids in planificada.items() if ids and not set(ids) & aprobados]
    if sin_evidencia:
        problemas.append(f"cobertura solo planificada (ningún escenario PASA en el registro): {', '.join(sin_evidencia)}")
    if problemas:
        return Resultado("MAT-3", desc, FALLA, "; ".join(problemas))
    citados = sorted({r for e in matriz for r in e["cubre"] if r.startswith("CA-")}, key=lambda r: int(r[3:]))
    resumen = ", ".join(f"{rf} {len(ids)} ({len(set(ids) & aprobados)} PASA)" for rf, ids in planificada.items())
    hitos = "; ".join(f"{rf} {ficha.cumplimiento.get(rf, 'sin hito')}" for rf in planificada)
    return Resultado("MAT-3", desc, PASA, f"cobertura de imprescindibles {resumen}; {len(citados)} CA citados de "
                                          f"{len(ficha.ca)}, todos existen en la ficha. Cumplimiento según hitos "
                                          f"(no lo cierra la matriz): {hitos}")


def mat4(matriz: list[dict[str, Any]], registro: Registro | None, vivos: list[em.Resultado] | None) -> Resultado:
    desc = "Registro vigente"
    if registro is None:
        return Resultado("MAT-4", desc, FALLA, f"no existe {em.REGISTRO.as_posix()} (ejecutar_matriz.py --escribir)")
    actual = em.huella(matriz)
    problemas = []
    if not registro.huella:
        problemas.append("el registro no indica 'Huella de la matriz'")
    elif registro.huella != actual:
        problemas.append(f"huella del registro {registro.huella} distinta de la matriz actual {actual}: regenerar el registro")
    if not registro.fecha:
        problemas.append("el registro no indica la fecha de ejecución")
    ids_matriz = [e["id"] for e in matriz]
    ids_registro = [f.id for f in registro.filas]
    if ids_registro != ids_matriz:
        problemas.append(f"el registro tiene {len(ids_registro)} escenarios y la matriz {len(ids_matriz)} (o en otro orden)")
    if vivos is not None and not problemas:
        por_id = {r.id: r for r in vivos}
        distintos = [f.id for f in registro.filas
                     if f.id not in por_id or (f.resultado, f.http) != (por_id[f.id].resultado, str(por_id[f.id].http))]
        if distintos:
            problemas.append(f"el registro no coincide con una ejecución nueva en: {', '.join(distintos)}")
    if problemas:
        return Resultado("MAT-4", desc, FALLA, "; ".join(problemas))
    comprobado = "coincide con una ejecución nueva" if vivos is not None else "ejecución nueva omitida (--sin-ejecutar)"
    return Resultado("MAT-4", desc, PASA, f"huella {actual}; {len(ids_matriz)} escenarios del {registro.fecha}; {comprobado}")


def _clasificacion(celda: str) -> tuple[str | None, str | None]:
    m = re.match(r"^(\w+)\s*\(([^)]*)\)$", celda.strip())
    if m:
        return m.group(1), m.group(2)
    return (None, None) if celda.strip() in ("", "—", "sin clasificar") else (celda.strip(), None)


def mat5(matriz: list[dict[str, Any]], hallazgos: dict[str, dict[str, str]], registro: Registro | None) -> Resultado:
    desc = "Fallas clasificadas"
    if registro is None:
        return Resultado("MAT-5", desc, FALLA, "sin registro no se pueden revisar las fallas")
    problemas = []
    ids = {e["id"] for e in matriz}
    for id_ in sorted(set(hallazgos) - ids):
        problemas.append(f"{id_}: hallazgo de un escenario que ya no está en la matriz (no se borran fallas)")
    fallas = limitaciones = 0
    for f in registro.filas:
        clase, estado = _clasificacion(f.hallazgo)
        declarado = hallazgos.get(f.id)
        if declarado and (clase, estado) != (declarado.get("clasificacion"), declarado.get("estado")):
            problemas.append(f"{f.id}: el registro dice '{f.hallazgo}' y HALLAZGOS '{declarado.get('clasificacion')} "
                             f"({declarado.get('estado')})': regenerar el registro")
        if f.resultado == PASA:
            if clase and estado == "abierto":
                problemas.append(f"{f.id}: PASA con un hallazgo {clase} todavía abierto (cerrarlo con su decisión)")
            continue
        fallas += 1
        sin_conexion = f.http == em.SIN_CONEXION
        if clase is None:
            problemas.append(f"{f.id}: FALLA sin hallazgo")
        elif clase not in em.CLASIFICACIONES:
            problemas.append(f"{f.id}: clasificación desconocida '{clase}' (se admite {', '.join(em.CLASIFICACIONES)})")
        elif clase == "entorno" and not sin_conexion:
            problemas.append(f"{f.id}: clasificada como entorno pero el servicio respondió HTTP {f.http}")
        elif clase != "entorno" and sin_conexion:
            problemas.append(f"{f.id}: sin conexión clasificada como {clase}; es un problema de entorno")
        elif clase == "entorno":
            problemas.append(f"{f.id}: problema de entorno; resolverlo y repetir la ejecución")
        elif clase == "defecto":
            problemas.append(f"{f.id}: defecto abierto; corregir el servicio y conservar la regresión")
        elif clase == "expectativa":
            problemas.append(f"{f.id}: expectativa incorrecta abierta; corregir la matriz con justificación")
        elif clase == "limitacion":
            if estado != "abierto":
                problemas.append(f"{f.id}: limitación '{estado}' pero el escenario sigue fallando")
            elif len(f.decision.strip()) < MIN_DECISION or f.decision.strip() == "—":
                problemas.append(f"{f.id}: limitación sin decisión suficiente (mínimo {MIN_DECISION} caracteres)")
            else:
                limitaciones += 1
    if problemas:
        return Resultado("MAT-5", desc, FALLA, "; ".join(problemas))
    if not fallas:
        return Resultado("MAT-5", desc, PASA, f"0 fallas en el registro; {len(hallazgos)} hallazgo(s) históricos cerrados")
    return Resultado("MAT-5", desc, PASA, f"{fallas} FALLA visibles, todas limitaciones declaradas con decisión ({limitaciones})")


def mat6(registro: Registro | None, vivos: list[em.Resultado] | None) -> Resultado:
    desc = "Sin errores 5xx"
    if registro is None:
        return Resultado("MAT-6", desc, FALLA, "sin registro")
    problemas = []
    for f in registro.filas:
        if f.http.isdigit() and int(f.http) >= 500:
            problemas.append(f"{f.id}: HTTP {f.http} en el registro")
    for r in vivos or []:
        if isinstance(r.http, int) and r.http >= 500:
            problemas.append(f"{r.id}: HTTP {r.http} en la ejecución nueva")
    if registro.motor != "simulado":
        problemas.append(f"motor activo '{registro.motor}': la matriz estándar se ejecuta con el motor simulado")
    if problemas:
        return Resultado("MAT-6", desc, FALLA, "; ".join(problemas))
    return Resultado("MAT-6", desc, PASA, f"{len(registro.filas)} escenarios sin 5xx con el motor simulado; el 503 del "
                                          "Bloque 41 se prueba en su suite propia")


# --- Ejecución ------------------------------------------------------------------------------------------------

def verificar(raiz: Path = RAIZ, nombre_matriz: str = em.MATRIZ_POR_DEFECTO, registro: Path | None = None,
              ejecutar: Callable[[str], list[em.Resultado]] | None = None) -> list[Resultado]:
    """Ejecuta MAT-1 a MAT-6. `ejecutar` (None = sin ejecución nueva) devuelve resultados frescos de la matriz."""
    matriz, hallazgos = em.cargar(nombre_matriz)
    ruta_ficha = raiz / FICHA
    ficha = leer_ficha(ruta_ficha.read_text(encoding="utf-8")) if ruta_ficha.is_file() else Ficha()
    ruta_reg = registro if registro is not None else raiz / em.REGISTRO
    reg = leer_registro(ruta_reg.read_text(encoding="utf-8")) if ruta_reg.is_file() else None
    estructura = mat1(matriz)
    vivos = ejecutar(nombre_matriz) if ejecutar is not None and estructura.estado == PASA else None
    return [estructura, mat2(matriz), mat3(matriz, ficha, reg), mat4(matriz, reg, vivos), mat5(matriz, hallazgos, reg),
            mat6(reg, vivos)]


def _ejecucion_en_proceso(nombre: str) -> list[em.Resultado]:
    return em.ejecutar_matriz(nombre)[0]


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="Verificador de la matriz de pruebas de StockIA (MAT-1 a MAT-6).")
    parser.add_argument("--matriz", default=em.MATRIZ_POR_DEFECTO)
    parser.add_argument("--registro", type=Path)
    parser.add_argument("--raiz", type=Path, default=RAIZ)
    parser.add_argument("--sin-ejecutar", action="store_true", help="no repite la matriz en proceso (MAT-4 parcial)")
    args = parser.parse_args(argv)
    print("VERIFICACIÓN DE LA MATRIZ DE PRUEBAS — StockIA (Bloque 42)\n")
    resultados = verificar(args.raiz.resolve(), args.matriz, args.registro,
                           None if args.sin_ejecutar else _ejecucion_en_proceso)
    for r in resultados:
        print(f"{r.estado} {r.id} {r.descripcion}: {r.detalle}")
    ok = all(r.estado == PASA for r in resultados)
    print("\nRESULTADO: MAT-1 a MAT-6 PASAN (esto no aprueba el Gate 3)" if ok
          else f"\nRESULTADO: FALLA ({', '.join(r.id for r in resultados if r.estado != PASA)})")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
