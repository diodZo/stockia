"""Verificador de decisiones y limitaciones de StockIA (Bloque 45): DEC-1 a DEC-7.

    DEC-1  Decisiones completas: al menos 5 en docs/decisiones.md, ID D-NN únicos, estado vigente o reemplazada,
           los cinco campos (Contexto, Decisión, Alternativas descartadas, Costo y Estado) y evidencia con rutas que
           existen; una decisión reemplazada indica por cuál.
    DEC-2  Costos reales: alternativas y costo concretos, no genéricos («más fácil», «mejor») ni vacíos.
    DEC-3  README cita decisiones: toda decisión vigente aparece en el README, el README no cita decisiones
           inexistentes y enlaza docs/decisiones.md y docs/limitaciones.md.
    DEC-4  Limitaciones completas: cruce en ambos sentidos entre docs/limitaciones.md y sus fuentes (riesgos.py,
           alucinaciones.py, matriz_pruebas.py, transferencia.py). Filas malformadas o con columnas de más se
           rechazan; una fila sin origen verificable es una limitación sin soporte.
    DEC-5  Limitaciones útiles: efecto, decisión con condición de revisión («Revisar:») y riesgo real cuyo estado y
           categoría residual coinciden con riesgos.py.
    DEC-6  README lista limitaciones: cada LIM-NN aparece en el README y el README no cita limitaciones inexistentes.
    DEC-7  Transferencia registrada: cada observación auténtica de producto figura en docs/limitaciones.md con su
           riesgo. Sin sesión humana real queda PENDIENTE (no se usa ninguna observación inventada).

Código de salida: 0 solo si las siete PASAN; 1 si alguna FALLA; 2 si ninguna falla pero alguna está PENDIENTE.
"""

from __future__ import annotations

import argparse
import re
import sys
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

RAIZ = Path(__file__).resolve().parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

PASA, FALLA, PENDIENTE = "PASA", "FALLA", "PENDIENTE"
DECISIONES = Path("docs") / "decisiones.md"
LIMITACIONES = Path("docs") / "limitaciones.md"
README = Path("README.md")
MIN_DECISIONES = 5
CAMPOS = ("Estado", "Contexto", "Decisión", "Alternativas descartadas", "Costo")
OPCIONALES = ("Evidencia", "Reemplazada por")
ESTADOS = ("vigente", "reemplazada")
MIN_TEXTO = 20
MIN_COSTO = 80
MIN_PALABRAS = 10
GENERICAS = ("más fácil", "mas facil", "más simple", "mas simple", "más rápido", "mas rapido", "mejor", "peor",
             "ninguno", "ninguna", "no aplica", "n/a", "sin costo", "sin alternativas", "no hubo", "más cómodo")
ENCABEZADO_LIM = ("id", "que no hace", "origen", "riesgo", "efecto", "que se decidio")
RE_DEC = re.compile(r"(?<![\w:])D-\d{2}\b")
RE_LIM = re.compile(r"\bLIM-\d{2}\b")
RE_REF = re.compile(r"`(riesgos|alucinacion|matriz|hallazgo|transferencia|proceso|doc):([^`]+)`")
RE_RIESGO = re.compile(r"(R-\d{2}) \((\w+), (\w+)\)")
# Controles de proceso admitidos y el archivo que los implementa.
CONTROLES_PROCESO = {"TRA-2": "verificar_transferencia.py", "ENT-6": "verificar_entrega.py",
                     "REG-3": "verificar_registro.py", "SEC-5": "buscar_secretos.py"}


def _norm(texto: str) -> str:
    plano = unicodedata.normalize("NFKD", texto)
    plano = "".join(c for c in plano if not unicodedata.combining(c)).casefold()
    return re.sub(r"\s+", " ", re.sub(r"[`*_]", "", plano)).strip()


def celdas(linea: str) -> list[str] | None:
    """Celdas de una fila Markdown; respeta «\\|» como carácter literal. None si no es una fila."""
    linea = linea.strip()
    if not (linea.startswith("|") and linea.endswith("|")) or len(linea) < 2:
        return None
    return [p.strip().replace("\\|", "|") for p in re.split(r"(?<!\\)\|", linea[1:-1])]


# --- Fuentes ---------------------------------------------------------------------------------------------------------

@dataclass
class Fuentes:
    riesgos: list[dict[str, Any]]
    limitaciones_riesgos: dict[str, dict[str, Any]]
    sondas: list[dict[str, Any]]
    matriz: list[dict[str, Any]]
    hallazgos: dict[str, dict[str, str]]
    sesion: dict[str, Any] | None

    @classmethod
    def del_repositorio(cls) -> "Fuentes":
        import alucinaciones
        import matriz_pruebas
        import riesgos
        import transferencia

        return cls(riesgos.RIESGOS, riesgos.LIMITACIONES, alucinaciones.SONDAS, matriz_pruebas.MATRIZ,
                   matriz_pruebas.HALLAZGOS, transferencia.SESION)

    def observaciones_producto(self) -> list[dict[str, Any]]:
        return [o for o in (self.sesion or {}).get("observaciones") or [] if o.get("causa") == "producto"]

    def requeridas(self) -> dict[str, str]:
        """Referencias que DEBEN aparecer en docs/limitaciones.md, con su motivo."""
        req = {f"riesgos:{l}": "limitación de riesgos.py" for l in self.limitaciones_riesgos}
        req |= {f"alucinacion:{s['id']}": "sonda que puede escapar" for s in self.sondas if s.get("decision")}
        req |= {f"hallazgo:{i}": "hallazgo clasificado como limitación" for i, h in self.hallazgos.items()
                if h.get("clasificacion") == "limitacion"}
        req |= {f"transferencia:{o['id']}": "observación de producto" for o in self.observaciones_producto()}
        if self.sesion is None:
            req["proceso:TRA-2"] = "transferencia humana pendiente"
        return req

    def resuelve(self, tipo: str, valor: str, raiz: Path) -> bool:
        if tipo == "riesgos":
            return valor in self.limitaciones_riesgos
        if tipo == "alucinacion":
            return any(s["id"] == valor and s.get("decision") for s in self.sondas)
        if tipo == "matriz":
            return any(e.get("id") == valor for e in self.matriz)
        if tipo == "hallazgo":
            return self.hallazgos.get(valor, {}).get("clasificacion") == "limitacion"
        if tipo == "transferencia":
            return any(o.get("id") == valor for o in self.observaciones_producto())
        if tipo == "proceso":
            archivo = CONTROLES_PROCESO.get(valor)
            return bool(archivo) and (raiz / archivo).is_file() and valor in (raiz / archivo).read_text(encoding="utf-8")
        if tipo == "doc":
            return ".." not in valor and (raiz / valor).is_file()
        return False


# --- Lectura de los documentos ---------------------------------------------------------------------------------------

@dataclass
class Decision:
    id: str
    titulo: str
    campos: dict[str, str] = field(default_factory=dict)


def leer_decisiones(texto: str) -> tuple[list[Decision], list[str]]:
    decisiones: list[Decision] = []
    problemas: list[str] = []
    actual: Decision | None = None
    ultimo: str | None = None
    nombres = CAMPOS + OPCIONALES
    for linea in texto.splitlines():
        m = re.match(r"^## (D-\d{2}) — (.+)$", linea)
        if m:
            actual, ultimo = Decision(m.group(1), m.group(2).strip()), None
            decisiones.append(actual)
            continue
        if re.match(r"^## ", linea):
            if re.match(r"^## D-", linea):
                problemas.append(f"encabezado de decisión mal formado: «{linea[:40]}»")
            actual, ultimo = None, None
            continue
        if actual is None:
            continue
        m = re.match(r"^- ([^:]+):\s*(.*)$", linea)
        if m and m.group(1) in nombres:
            if m.group(1) in actual.campos:
                problemas.append(f"{actual.id}: campo «{m.group(1)}» repetido")
            actual.campos[m.group(1)] = m.group(2).strip()
            ultimo = m.group(1)
        elif ultimo and linea.startswith("  ") and linea.strip():
            actual.campos[ultimo] += " " + linea.strip()
        elif linea.strip():
            ultimo = None
    return decisiones, problemas


@dataclass
class Fila:
    id: str
    que_no_hace: str
    origen: str
    riesgo: str
    efecto: str
    decision: str

    @property
    def es_proceso(self) -> bool:
        return self.riesgo.strip().startswith("proceso:")

    def referencias(self) -> list[tuple[str, str]]:
        return RE_REF.findall(self.origen)


def leer_limitaciones(texto: str) -> tuple[list[Fila], list[str]]:
    filas: list[Fila] = []
    problemas: list[str] = []
    en_tabla = False
    for n, linea in enumerate(texto.splitlines(), 1):
        c = celdas(linea)
        if c is None:
            en_tabla = False
            if RE_LIM.search(linea) and linea.lstrip().startswith("LIM-"):
                problemas.append(f"línea {n}: limitación fuera de una tabla")
            continue
        if tuple(_norm(x) for x in c) == ENCABEZADO_LIM:
            en_tabla = True
            continue
        if all(re.fullmatch(r":?-{3,}:?", x) for x in c):
            continue
        if not en_tabla:
            if any(RE_LIM.fullmatch(x) for x in c):
                problemas.append(f"línea {n}: fila de limitación sin el encabezado de seis columnas")
            continue
        if len(c) != len(ENCABEZADO_LIM):
            problemas.append(f"línea {n}: fila malformada ({len(c)} columnas; se esperan 6; un «|» dentro de una "
                             "celda debe escribirse «\\|»)")
            continue
        if not re.fullmatch(r"LIM-\d{2}", c[0]):
            problemas.append(f"línea {n}: ID «{c[0]}» con formato inválido (LIM-NN)")
            continue
        filas.append(Fila(*c))
    return filas, problemas


# --- Reglas ------------------------------------------------------------------------------------------------------------

def _rutas(evidencia: str) -> list[str]:
    return re.findall(r"`([^`\s]+)`", evidencia)


def dec1_completas(decisiones: list[Decision], problemas_lectura: list[str], raiz: Path) -> list[str]:
    p = list(problemas_lectura)
    if len(decisiones) < MIN_DECISIONES:
        p.append(f"{len(decisiones)} decisiones; se exigen al menos {MIN_DECISIONES}")
    ids = [d.id for d in decisiones]
    p += [f"{i}: ID duplicado" for i in sorted({i for i in ids if ids.count(i) > 1})]
    for d in decisiones:
        faltan = [c for c in CAMPOS if len(d.campos.get(c, "").strip()) < (1 if c == "Estado" else MIN_TEXTO)]
        if faltan:
            p.append(f"{d.id}: faltan o están vacíos {', '.join(faltan)}")
        estado = d.campos.get("Estado", "").strip()
        if estado and estado not in ESTADOS:
            p.append(f"{d.id}: estado «{estado}» no válido (vigente o reemplazada)")
        if estado == "reemplazada" and d.campos.get("Reemplazada por", "").strip() not in ids:
            p.append(f"{d.id}: reemplazada sin indicar una decisión existente que la reemplace")
        rutas = _rutas(d.campos.get("Evidencia", ""))
        if not rutas:
            p.append(f"{d.id}: sin evidencia verificable (rutas entre comillas invertidas)")
        faltantes = [r for r in rutas if ".." in r or not (raiz / r).is_file()]
        if faltantes:
            p.append(f"{d.id}: la evidencia no existe: {', '.join(faltantes)}")
    return p


def _concreto(texto: str) -> bool:
    plano = _norm(texto)
    for g in GENERICAS:
        plano = plano.replace(_norm(g), " ")
    palabras = [w for w in re.findall(r"[a-z0-9][\w-]*", plano) if len(w) >= 4]
    return len(palabras) >= MIN_PALABRAS


def dec2_costos(decisiones: list[Decision]) -> list[str]:
    p = []
    for d in decisiones:
        alternativas, costo = d.campos.get("Alternativas descartadas", ""), d.campos.get("Costo", "")
        if _norm(alternativas).rstrip(".") in ("ninguna", "ninguno", "no hubo", "no aplica", "n/a", ""):
            p.append(f"{d.id}: no describe alternativas descartadas")
        elif not _concreto(alternativas):
            p.append(f"{d.id}: alternativas genéricas o insuficientes")
        if len(costo) < MIN_COSTO or not _concreto(costo):
            p.append(f"{d.id}: costo genérico o insuficiente (se exige un costo o una limitación concretos)")
    return p


def dec3_readme(decisiones: list[Decision], readme: str) -> list[str]:
    p = []
    ids = {d.id for d in decisiones}
    vigentes = sorted(d.id for d in decisiones if d.campos.get("Estado", "").strip() == "vigente")
    citadas = set(RE_DEC.findall(readme))
    faltan = [i for i in vigentes if i not in citadas]
    if faltan:
        p.append(f"el README no cita {', '.join(faltan)}")
    inexistentes = sorted(citadas - ids)
    if inexistentes:
        p.append(f"el README cita decisiones inexistentes: {', '.join(inexistentes)}")
    for doc in (DECISIONES, LIMITACIONES):
        if f"]({doc.as_posix()})" not in readme:
            p.append(f"el README no enlaza {doc.as_posix()}")
    return p


def dec4_completas(filas: list[Fila], problemas_lectura: list[str], fuentes: Fuentes, raiz: Path) -> list[str]:
    p = list(problemas_lectura)
    ids = [f.id for f in filas]
    p += [f"{i}: ID duplicado" for i in sorted({i for i in ids if ids.count(i) > 1})]
    if not filas:
        p.append("no hay limitaciones registradas")
    presentes = set()
    for f in filas:
        refs = f.referencias()
        if not refs:
            p.append(f"{f.id}: sin origen verificable (limitación sin soporte)")
        for tipo, valor in refs:
            if fuentes.resuelve(tipo, valor, raiz):
                presentes.add(f"{tipo}:{valor}")
            else:
                p.append(f"{f.id}: el origen `{tipo}:{valor}` no existe en sus fuentes (limitación sin soporte)")
    for ref, motivo in sorted(fuentes.requeridas().items()):
        if ref not in presentes:
            p.append(f"falta registrar {ref} ({motivo})")
    return p


def dec5_utiles(filas: list[Fila], fuentes: Fuentes) -> list[str]:
    p = []
    riesgos = {r["id"]: r for r in fuentes.riesgos}
    import riesgos as rg

    for f in filas:
        if len(f.que_no_hace) < MIN_TEXTO:
            p.append(f"{f.id}: falta describir qué no hace")
        if len(f.efecto) < MIN_TEXTO:
            p.append(f"{f.id}: sin efecto descrito")
        m = re.search(r"Revisar:\s*(.+)$", f.decision)
        if len(f.decision) < MIN_TEXTO or not m or len(m.group(1)) < 10:
            p.append(f"{f.id}: sin decisión o sin condición de revisión («Revisar: ...»)")
        if f.es_proceso:
            control = f.riesgo.split(":", 1)[1].strip()
            if control not in CONTROLES_PROCESO:
                p.append(f"{f.id}: control de proceso desconocido «{control}»")
            continue
        citados = RE_RIESGO.findall(f.riesgo)
        resto = RE_RIESGO.sub("", f.riesgo).replace(";", "").strip()
        if not citados or resto:
            p.append(f"{f.id}: riesgo sin el formato «R-NN (estado, CATEGORÍA)»")
            continue
        for rid, estado, cat in citados:
            r = riesgos.get(rid)
            if r is None:
                p.append(f"{f.id}: riesgo inexistente {rid}")
                continue
            real_cat = rg.categoria(rg.puntaje(r["residual"]))
            if (estado, cat) != (r["estado"], real_cat):
                p.append(f"{f.id}: {rid} figura ({estado}, {cat}) y en riesgos.py es ({r['estado']}, {real_cat})")
            if r["estado"] == "verificada":
                p.append(f"{f.id}: {rid} está «verificada»; una limitación abierta no es coherente con ese estado")
        lims = [v for t, v in f.referencias() if t == "riesgos" and v in fuentes.limitaciones_riesgos]
        if lims:
            esperados = {rid for l in lims for rid in fuentes.limitaciones_riesgos[l].get("riesgos", [])}
            listados = {rid for rid, _, _ in citados}
            if esperados != listados:
                p.append(f"{f.id}: riesgos {sorted(listados)} distintos de los vinculados a {', '.join(lims)} "
                         f"en riesgos.py {sorted(esperados)}")
    return p


def dec6_readme(filas: list[Fila], readme: str) -> list[str]:
    ids = {f.id for f in filas}
    citadas = set(RE_LIM.findall(readme))
    p = []
    faltan = sorted(ids - citadas)
    if faltan:
        p.append(f"el README no cita {', '.join(faltan)}")
    inexistentes = sorted(citadas - ids)
    if inexistentes:
        p.append(f"el README cita limitaciones inexistentes: {', '.join(inexistentes)}")
    return p


def dec7_transferencia(filas: list[Fila], fuentes: Fuentes) -> list[str] | None:
    """None si no hay sesión humana real (PENDIENTE)."""
    if fuentes.sesion is None:
        return None
    p = []
    por_id = {f.id: f for f in filas}
    for o in fuentes.observaciones_producto():
        ref = str(o.get("referencia") or "")
        fila = por_id.get(ref)
        if fila is None:
            p.append(f"{o.get('id')}: observación de producto sin limitación registrada ({ref or 'sin referencia'})")
        elif ("transferencia", o.get("id")) not in fila.referencias():
            p.append(f"{o.get('id')}: {ref} no cita `transferencia:{o.get('id')}` en su origen")
        elif fila.es_proceso or not RE_RIESGO.search(fila.riesgo):
            p.append(f"{o.get('id')}: {ref} no está asociada a un riesgo del producto")
    return p


DESCRIPCIONES = {"DEC-1": "Decisiones completas", "DEC-2": "Costos reales", "DEC-3": "README cita decisiones",
                 "DEC-4": "Limitaciones completas", "DEC-5": "Limitaciones útiles",
                 "DEC-6": "README lista limitaciones", "DEC-7": "Transferencia registrada"}


def _regla(rid: str, problemas: list[str], ok: str) -> tuple[str, str, str]:
    return rid, (FALLA if problemas else PASA), f"{DESCRIPCIONES[rid]}: " + ("; ".join(problemas) if problemas else ok)


def secretos(ruta: Path, texto: str) -> list[str]:
    """Valores con formato de credencial en un documento (búsqueda de buscar_secretos.py; nunca muestra el valor)."""
    from buscar_secretos import buscar_en_texto

    hallazgos = buscar_en_texto(ruta.as_posix(), texto)
    return [f"{ruta.as_posix()} contiene datos con formato sensible ({len(hallazgos)} hallazgos)"] if hallazgos else []


def _leer(raiz: Path, ruta: Path) -> str | None:
    archivo = raiz / ruta
    return archivo.read_text(encoding="utf-8") if archivo.is_file() else None


def verificar(raiz: Path = RAIZ, fuentes: Fuentes | None = None) -> list[tuple[str, str, str]]:
    fuentes = fuentes or Fuentes.del_repositorio()
    textos = {r: _leer(raiz, r) for r in (DECISIONES, LIMITACIONES, README)}
    faltan = [r.as_posix() for r, t in textos.items() if t is None]
    if faltan:
        motivo = [f"no existe {', '.join(faltan)}"]
        return [_regla(rid, motivo, "") for rid in DESCRIPCIONES]
    decisiones, prob_dec = leer_decisiones(textos[DECISIONES])
    filas, prob_lim = leer_limitaciones(textos[LIMITACIONES])
    prob_dec += secretos(DECISIONES, textos[DECISIONES])
    prob_lim += secretos(LIMITACIONES, textos[LIMITACIONES])
    readme = textos[README]
    productos = [f for f in filas if not f.es_proceso]
    reglas = [
        _regla("DEC-1", dec1_completas(decisiones, prob_dec, raiz),
               f"{len(decisiones)} decisiones con ID únicos, estado, cinco campos y evidencia existente"),
        _regla("DEC-2", dec2_costos(decisiones), "alternativas y costos concretos en todas"),
        _regla("DEC-3", dec3_readme(decisiones, readme), "el README cita todas las vigentes y enlaza ambos documentos"),
        _regla("DEC-4", dec4_completas(filas, prob_lim, fuentes, raiz),
               f"{len(filas)} limitaciones ({len(productos)} del producto, {len(filas) - len(productos)} de proceso) "
               f"cruzadas con {len(fuentes.requeridas())} referencias de las fuentes"),
        _regla("DEC-5", dec5_utiles(filas, fuentes), "efecto, decisión con revisión y riesgo coherente con riesgos.py"),
        _regla("DEC-6", dec6_readme(filas, readme), f"el README cita las {len(filas)} limitaciones"),
    ]
    p7 = dec7_transferencia(filas, fuentes)
    if p7 is None:
        reglas.append(("DEC-7", PENDIENTE, f"{DESCRIPCIONES['DEC-7']}: sin sesión humana de transferencia; no hay "
                                           "observaciones auténticas que registrar"))
    else:
        reglas.append(_regla("DEC-7", p7, f"{len(fuentes.observaciones_producto())} observaciones de producto "
                                          "registradas con su riesgo"))
    return reglas


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    argparse.ArgumentParser(description="Verificador DEC-1 a DEC-7 (Bloque 45).").parse_args(argv)
    reglas = verificar()
    for rid, v, d in reglas:
        print(f"{v:9} {rid} {d}")
    pasan = sum(v == PASA for _, v, _ in reglas)
    falla = [rid for rid, v, _ in reglas if v == FALLA]
    pendientes = [rid for rid, v, _ in reglas if v == PENDIENTE]
    print(f"{pasan} de 7 comprobaciones PASAN" + (f"; FALLAN {', '.join(falla)}" if falla else "")
          + (f"; PENDIENTE {', '.join(pendientes)} (revisión humana)" if pendientes else ""))
    return 1 if falla else (2 if pendientes else 0)


if __name__ == "__main__":
    sys.exit(main())
