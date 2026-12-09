"""Verificador de la matriz de riesgos de StockIA (Bloque 43).

Imprime exactamente seis líneas de reglas (más un resumen) y termina con código 0 solo si las seis PASAN:

    RIE-1  Estructura: campos obligatorios, ID únicos R-NN, P e I enteros de 1 a 5, estado válido, evidencia.
    RIE-2  Residual coherente: no supera al inherente; toda reducción tiene evidencia que PASA; «verificada» exige
           que toda la evidencia PASE; «aceptada» exige nota de decisión.
    RIE-3  Evidencia ejecutada: cada referencia existe, se ejecuta y no FALLA (LIMITE solo en riesgos no
           verificados); los comandos se limitan a COMANDOS_PERMITIDOS y se ejecutan sin shell.
    RIE-4  Limitaciones declaradas: «parcial» y «aceptada» declaran al menos una; cada limitación existe, está
           vinculada en ambos sentidos y ninguna queda huérfana.
    RIE-5  Supervisión: todo residual ALTO o CRÍTICO tiene responsable, frecuencia, indicador y acción.
    RIE-6  docs/matriz_riesgos.md vigente: huella y resultados registrados iguales a los de esta ejecución.

Las referencias se resuelven en vivo: verificar_mitigaciones.py (en proceso), ejecutar_matriz.py (en proceso),
pytest y los comandos permitidos (subprocess con lista de argumentos, sin shell, sin red ni credenciales reales).
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable

RAIZ = Path(__file__).resolve().parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

import riesgos as rg  # noqa: E402

PASA, FALLA, LIMITE = "PASA", "FALLA", "LIMITE"
NO_EJECUTADA = "NO EJECUTADA"
MIN_TEXTO = 20
TIEMPO_COMANDO = 600
# Nombre -> argumentos tras el intérprete. Nada fuera de esta lista se ejecuta.
COMANDOS_PERMITIDOS: dict[str, list[str]] = {
    "verificar_mitigaciones": ["verificar_mitigaciones.py"],
    "registrar_alucinaciones": ["registrar_alucinaciones.py"],
    "verificar_matriz": ["verificar_matriz.py"],
}
RE_ID = re.compile(r"^R-\d{2}$")
RE_LIM = re.compile(r"^L-\d{2}$")
RE_REF = re.compile(r"^(ataques|fuga|alucinacion|control|matriz|pruebas|comando):(.+)$")
PREFIJOS = {"ataques": re.compile(r"^[ABD]-\d{2}$"), "fuga": re.compile(r"^F-\d{2}$"),
            "alucinacion": re.compile(r"^[HN]-\d{2}$"), "control": re.compile(r"^C-\d{2}$"),
            "matriz": re.compile(r"^MP-\d{2}$"),
            "pruebas": re.compile(r"^tests/[\w/]+\.py(::[\w\[\]\-]+)?$"),
            "comando": re.compile(r"^\w+$")}
ENTORNO_RETIRADO = ("GEMINI_API_KEY", "GOOGLE_API_KEY", "API_URL")

Resultado = tuple[str, str]  # (veredicto, detalle)


# --- Resolución de evidencia ------------------------------------------------------------------------------------

def _entorno_hijo() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k not in ENTORNO_RETIRADO}
    env.update({"MODELO": "simulado", "PERMITIR_RESPALDO": "0", "PYTHONIOENCODING": "utf-8"})
    return env


def ejecutar_argumentos(argumentos: list[str], raiz: Path = RAIZ) -> Resultado:
    """Ejecuta [python, *argumentos] sin shell. Solo lo invocan los resolvedores de pruebas y comandos."""
    try:
        r = subprocess.run([sys.executable, *argumentos], cwd=raiz, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=TIEMPO_COMANDO, env=_entorno_hijo(),
                           shell=False)
    except subprocess.TimeoutExpired:
        return FALLA, f"tiempo de espera agotado ({TIEMPO_COMANDO} s)"
    except OSError as exc:
        return NO_EJECUTADA, f"no se pudo ejecutar ({type(exc).__name__})"
    ultima = next((l.strip() for l in reversed(r.stdout.splitlines()) if l.strip()), "sin salida")
    return (PASA if r.returncode == 0 else FALLA), f"código {r.returncode}: {ultima[:160]}"


def resolver_comando(nombre: str, raiz: Path = RAIZ,
                     ejecutor: Callable[[list[str], Path], Resultado] = ejecutar_argumentos) -> Resultado:
    if nombre not in COMANDOS_PERMITIDOS:
        return FALLA, f"comando no permitido: '{nombre}' (permitidos: {', '.join(COMANDOS_PERMITIDOS)})"
    script = raiz / COMANDOS_PERMITIDOS[nombre][0]
    if not script.is_file():
        return FALLA, f"no existe {script.name}"
    return ejecutor(list(COMANDOS_PERMITIDOS[nombre]), raiz)


def resolver_pruebas(objetivo: str, raiz: Path = RAIZ,
                     ejecutor: Callable[[list[str], Path], Resultado] = ejecutar_argumentos) -> Resultado:
    ruta = objetivo.split("::", 1)[0]
    if ".." in ruta or not (raiz / ruta).is_file():
        return FALLA, f"no existe el archivo de pruebas {ruta}"
    veredicto, detalle = ejecutor(["-m", "pytest", "-q", "-p", "no:cacheprovider", objetivo], raiz)
    if veredicto == PASA and re.search(r"\bno tests ran\b|\b0 passed\b", detalle):
        return FALLA, "pytest no ejecutó pruebas (una prueba omitida no cuenta como aprobada)"
    return veredicto, detalle


def _mitigaciones() -> dict[str, Resultado]:
    import verificar_mitigaciones as vm

    return {c.id: (c.veredicto, c.detalle) for c in vm.ejecutar_en_cache().comprobaciones}


def _matriz() -> dict[str, Resultado]:
    import ejecutar_matriz as em

    resultados, motor = em.ejecutar_matriz()
    return {r.id: (r.resultado, f"HTTP {r.http}, motor {motor}" + (f": {'; '.join(r.motivos)}" if r.motivos else ""))
            for r in resultados}


class Resolvedor:
    """Resuelve referencias con caché: cada fuente se ejecuta como mucho una vez por proceso."""

    def __init__(self, raiz: Path = RAIZ, mitigaciones: Callable[[], dict[str, Resultado]] = _mitigaciones,
                 matriz: Callable[[], dict[str, Resultado]] = _matriz,
                 ejecutor: Callable[[list[str], Path], Resultado] = ejecutar_argumentos):
        self.raiz, self._fuentes, self.ejecutor = raiz, {"mitigaciones": mitigaciones, "matriz": matriz}, ejecutor
        self._cache: dict[str, Any] = {}

    def _fuente(self, nombre: str) -> dict[str, Resultado]:
        if nombre not in self._cache:
            try:
                self._cache[nombre] = self._fuentes[nombre]()
            except Exception as exc:  # noqa: BLE001 - una fuente rota no puede aprobar nada
                self._cache[nombre] = {"__error__": (FALLA, f"{nombre} no se pudo ejecutar ({type(exc).__name__})")}
        return self._cache[nombre]

    def resolver(self, ref: str) -> Resultado:
        if ref in self._cache:
            return self._cache[ref]
        m = RE_REF.match(ref)
        if not m or not PREFIJOS[m.group(1)].match(m.group(2)):
            resultado = (FALLA, "formato de referencia no reconocido")
        else:
            tipo, objetivo = m.groups()
            if tipo == "pruebas":
                resultado = resolver_pruebas(objetivo, self.raiz, self.ejecutor)
            elif tipo == "comando":
                resultado = resolver_comando(objetivo, self.raiz, self.ejecutor)
            else:
                fuente = self._fuente("matriz" if tipo == "matriz" else "mitigaciones")
                resultado = fuente.get(objetivo) or fuente.get("__error__") or (FALLA, f"referencia inexistente: {ref}")
        self._cache[ref] = resultado
        return resultado


def resolver_todo(riesgos: list[dict[str, Any]], resolvedor: Resolvedor | None = None) -> dict[str, Resultado]:
    resolvedor = resolvedor or Resolvedor()
    refs = sorted({ref for r in riesgos for ref in r.get("evidencia") or [] if isinstance(ref, str)})
    return {ref: resolvedor.resolver(ref) for ref in refs}


# --- Reglas ------------------------------------------------------------------------------------------------------

def _es_pi(valor: Any) -> bool:
    return (isinstance(valor, dict) and set(valor) == {"p", "i"}
            and all(type(valor[k]) is int and 1 <= valor[k] <= 5 for k in ("p", "i")))


def rie1_estructura(riesgos: list[dict[str, Any]]) -> list[str]:
    problemas, vistos = [], set()
    for n, r in enumerate(riesgos, 1):
        rid = r.get("id", f"#{n}")
        faltan = [c for c in rg.CAMPOS_RIESGO if c not in r]
        if faltan:
            problemas.append(f"{rid}: faltan {', '.join(faltan)}")
            continue
        if not isinstance(rid, str) or not RE_ID.match(rid):
            problemas.append(f"{rid}: ID con formato inválido")
        if rid in vistos:
            problemas.append(f"{rid}: ID duplicado")
        vistos.add(rid)
        for campo in ("inherente", "residual"):
            if not _es_pi(r[campo]):
                problemas.append(f"{rid}: {campo} fuera de escala (P e I enteros de 1 a 5)")
        if r["estado"] not in rg.ESTADOS:
            problemas.append(f"{rid}: estado '{r['estado']}' no válido")
        if not isinstance(r["evidencia"], list) or not r["evidencia"]:
            problemas.append(f"{rid}: sin evidencia")
        for campo in ("descripcion", "mitigacion"):
            if not str(r[campo]).strip():
                problemas.append(f"{rid}: {campo} vacío")
    return problemas


def _validos(riesgos: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [r for r in riesgos if all(c in r for c in rg.CAMPOS_RIESGO) and _es_pi(r["inherente"])
            and _es_pi(r["residual"]) and isinstance(r["evidencia"], list)]


def rie2_residual(riesgos: list[dict[str, Any]], resultados: dict[str, Resultado]) -> list[str]:
    problemas = []
    for r in _validos(riesgos):
        inh, res = r["inherente"], r["residual"]
        veredictos = [resultados.get(ref, (NO_EJECUTADA, ""))[0] for ref in r["evidencia"]]
        # Un comando genérico (p. ej. un verificador completo) no demuestra por sí solo la mitigación de ESTE
        # riesgo: una reducción exige al menos una evidencia específica (ataque, fuga, sonda, control, matriz o
        # pruebas) que PASE.
        especificos = [resultados.get(ref, (NO_EJECUTADA, ""))[0] for ref in r["evidencia"]
                       if not ref.startswith("comando:")]
        if res["p"] > inh["p"] or res["i"] > inh["i"]:
            problemas.append(f"{r['id']}: el residual supera al inherente")
        reduce = res["p"] < inh["p"] or res["i"] < inh["i"]
        if reduce and PASA not in especificos:
            problemas.append(f"{r['id']}: reduce el riesgo sin evidencia específica que PASE")
        if r["estado"] == "verificada":
            if any(v != PASA for v in veredictos):
                problemas.append(f"{r['id']}: «verificada» con evidencia que no PASA")
            if not reduce:
                problemas.append(f"{r['id']}: «verificada» sin reducción del riesgo")
        if r["estado"] == "parcial" and PASA not in especificos:
            problemas.append(f"{r['id']}: «parcial» sin ninguna evidencia específica que PASE")
        if r["estado"] == "aceptada" and len(str(r.get("decision", "")).strip()) < MIN_TEXTO:
            problemas.append(f"{r['id']}: «aceptada» sin nota de decisión")
    return problemas


def rie3_evidencia(riesgos: list[dict[str, Any]], resultados: dict[str, Resultado]) -> list[str]:
    problemas = []
    for r in _validos(riesgos):
        for ref in r["evidencia"]:
            veredicto, detalle = resultados.get(ref, (NO_EJECUTADA, "no se resolvió"))
            if veredicto == FALLA or veredicto == NO_EJECUTADA:
                problemas.append(f"{r['id']} {ref}: {veredicto} ({detalle})")
            elif veredicto == LIMITE and r["estado"] == "verificada":
                problemas.append(f"{r['id']} {ref}: LIMITE en un riesgo «verificada»")
            elif veredicto not in (PASA, LIMITE):
                problemas.append(f"{r['id']} {ref}: veredicto desconocido {veredicto!r}")
    return problemas


def rie4_limitaciones(riesgos: list[dict[str, Any]], limitaciones: dict[str, Any]) -> list[str]:
    problemas = []
    ids = {r["id"] for r in riesgos if "id" in r}
    for lid, datos in limitaciones.items():
        if not RE_LIM.match(lid) or len(str(datos.get("descripcion", "")).strip()) < MIN_TEXTO:
            problemas.append(f"{lid}: formato o descripción insuficiente")
        vinculados = datos.get("riesgos") or []
        if not vinculados:
            problemas.append(f"{lid}: limitación huérfana (sin riesgo)")
        for rid in vinculados:
            if rid not in ids:
                problemas.append(f"{lid}: vinculada a un riesgo inexistente {rid}")
    for r in riesgos:
        if "limitaciones" not in r or "id" not in r:
            continue
        if r.get("estado") in ("parcial", "aceptada") and not r["limitaciones"]:
            problemas.append(f"{r['id']}: «{r['estado']}» sin limitaciones declaradas")
        for lid in r["limitaciones"]:
            if lid not in limitaciones:
                problemas.append(f"{r['id']}: limitación inexistente {lid}")
            elif r["id"] not in (limitaciones[lid].get("riesgos") or []):
                problemas.append(f"{r['id']}: {lid} no lo incluye entre sus riesgos")
    return problemas


def rie5_supervision(riesgos: list[dict[str, Any]]) -> list[str]:
    problemas = []
    for r in _validos(riesgos):
        if rg.puntaje(r["residual"]) < rg.UMBRAL_SUPERVISION:
            continue
        s = r.get("supervision")
        if not isinstance(s, dict):
            problemas.append(f"{r['id']}: residual {rg.categoria(rg.puntaje(r['residual']))} sin supervisión")
            continue
        cortos = [c for c in rg.CAMPOS_SUPERVISION if len(str(s.get(c, "")).strip()) < MIN_TEXTO]
        if cortos:
            problemas.append(f"{r['id']}: supervisión incompleta ({', '.join(cortos)})")
        if re.match(r"^\s*revis(ar|ión) manual(mente)?\W*$", str(s.get("accion", "")), re.IGNORECASE):
            problemas.append(f"{r['id']}: la acción de supervisión no puede ser solo «revisar manualmente»")
    return problemas


def rie6_registro(resultados: dict[str, Resultado], riesgos: list[dict[str, Any]], limitaciones: dict[str, Any],
                  raiz: Path = RAIZ) -> list[str]:
    ruta = raiz / rg.REGISTRO
    if not ruta.is_file():
        return [f"no existe {rg.REGISTRO.as_posix()}: ejecutar riesgos.py --escribir"]
    texto = ruta.read_text(encoding="utf-8")
    problemas = []
    m = re.search(r"^- Huella de la matriz: ([0-9a-f]{12})$", texto, re.MULTILINE)
    if not m or m.group(1) != rg.huella(riesgos, limitaciones):
        problemas.append("huella desactualizada: regenerar con riesgos.py --escribir")
    registrados = dict(re.findall(r"^- `([^`]+)` → ([A-Z ]+?):", texto, re.MULTILINE))
    for ref, (veredicto, _) in resultados.items():
        if registrados.get(ref) != veredicto:
            problemas.append(f"{ref}: registrado {registrados.get(ref, 'ausente')}, en vivo {veredicto}")
    for ref in set(registrados) - set(resultados):
        problemas.append(f"{ref}: registrado pero ya no es evidencia de ningún riesgo")
    return problemas


DESCRIPCIONES = {"RIE-1": "Estructura de los riesgos", "RIE-2": "Residual coherente con la evidencia",
                 "RIE-3": "Evidencia ejecutada", "RIE-4": "Limitaciones declaradas y vinculadas",
                 "RIE-5": "Supervisión de residuales ALTO o CRÍTICO", "RIE-6": "Registro de la matriz vigente"}


def _regla(rid: str, problemas: list[str], ok: str) -> tuple[str, str, str]:
    return rid, (FALLA if problemas else PASA), f"{DESCRIPCIONES[rid]}: " + ("; ".join(problemas) if problemas else ok)


def reglas_sin_registro(riesgos: list[dict[str, Any]], limitaciones: dict[str, Any],
                        resultados: dict[str, Resultado]) -> list[tuple[str, str, str]]:
    n_ref = len(resultados)
    limite = sum(v == LIMITE for v, _ in resultados.values())
    altos = [r["id"] for r in _validos(riesgos) if rg.puntaje(r["residual"]) >= rg.UMBRAL_SUPERVISION]
    return [
        _regla("RIE-1", rie1_estructura(riesgos), f"{len(riesgos)} riesgos con campos, ID únicos y escala 1–5"),
        _regla("RIE-2", rie2_residual(riesgos, resultados), "ningún residual supera al inherente y toda reducción "
                                                             "tiene evidencia que PASA"),
        _regla("RIE-3", rie3_evidencia(riesgos, resultados), f"{n_ref} referencias ejecutadas, ninguna FALLA "
                                                              f"({limite} LIMITE en riesgos no verificados)"),
        _regla("RIE-4", rie4_limitaciones(riesgos, limitaciones), f"{len(limitaciones)} limitaciones vinculadas, "
                                                                  "sin huérfanas"),
        _regla("RIE-5", rie5_supervision(riesgos), f"residual ALTO o superior con supervisión: {', '.join(altos) or 'ninguno'}"),
    ]


def verificar(riesgos: list[dict[str, Any]] | None = None, limitaciones: dict[str, Any] | None = None,
              resolvedor: Resolvedor | None = None, raiz: Path = RAIZ) -> list[tuple[str, str, str]]:
    riesgos = rg.RIESGOS if riesgos is None else riesgos
    limitaciones = rg.LIMITACIONES if limitaciones is None else limitaciones
    resultados = resolver_todo(riesgos, resolvedor or Resolvedor(raiz))
    reglas = reglas_sin_registro(riesgos, limitaciones, resultados)
    reglas.append(_regla("RIE-6", rie6_registro(resultados, riesgos, limitaciones, raiz),
                         f"huella {rg.huella(riesgos, limitaciones)} y {len(resultados)} resultados coinciden"))
    return reglas


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    argparse.ArgumentParser(description="Verificador de la matriz de riesgos de StockIA (Bloque 43).").parse_args(argv)
    reglas = verificar()
    for rid, veredicto, detalle in reglas:
        print(f"{veredicto} {rid} {detalle}")
    falla = [rid for rid, v, _ in reglas if v != PASA]
    print("RESULTADO: " + (f"FALLAN {', '.join(falla)}" if falla else
                           "las seis reglas PASAN (no aprueba el Gate 3 ni garantiza el comportamiento de Gemini)"))
    return 1 if falla else 0


if __name__ == "__main__":
    sys.exit(main())
