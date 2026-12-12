"""Genera docs/api.md desde OpenAPI y respuestas REALES de StockIA (Bloque 45).

    .\\.venv\\Scripts\\python.exe generar_api_md.py              regenera docs/api.md
    .\\.venv\\Scripts\\python.exe generar_api_md.py --comprobar  regenera en memoria y compara; no escribe nada

Dos fuentes, nunca respuestas escritas a mano:
    1. servicio.main.app.openapi(): operaciones, parámetros, cuerpo, campos obligatorios, reglas y estados.
    2. ejemplos_api.EJEMPLOS ejecutados con TestClient EN PROCESO (sin red, sin Gemini, sin inventarios reales),
       con el entorno aislado y restaurado en cada ejemplo.

Las comprobaciones (estado HTTP, claves, valores, cabeceras, sin eco, sin secretos, campos obligatorios del esquema
declarado) se hacen sobre la respuesta REAL antes de normalizarla. La normalización solo sustituye los valores no
deterministas declarados (trace_id) y comprueba que el resto de la respuesta queda idéntico.

Código de salida: 0 si todo pasa (y, con --comprobar, si el documento coincide); 1 si hay problemas o el documento
está desactualizado; 2 si el entorno impide ejecutar (por ejemplo, falta TestClient).
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import re
import sys
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterator

RAIZ = Path(__file__).resolve().parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

import ejemplos_api as ea  # noqa: E402
from buscar_secretos import buscar_en_texto  # noqa: E402

DOCUMENTO = Path("docs") / "api.md"
BASE_A = "http://127.0.0.1:8000"
BASE_B = "http://127.0.0.1:8099"
# Variables que lee StockIA. Se retiran durante la ejecución (nunca se usa una clave) y se restauran al terminar.
VARIABLES_AISLADAS = ("GEMINI_API_KEY", "GOOGLE_API_KEY", "ENTORNO", "API_URL", "MODELO", "PERMITIR_RESPALDO")
ENTORNO_BASE = {"MODELO": "simulado", "PERMITIR_RESPALDO": "0"}
CODIGOS_OBLIGATORIOS = (200, 404, 422, 503)
RE_ID = re.compile(r"^API-\d{2}$")
# Valores no deterministas: solo se sustituyen en estas claves; en cualquier otro lugar son un problema.
NORMALIZAR_CLAVES = {"trace_id": "<trace-id>"}
RE_VARIABLE = re.compile(r"\b[0-9a-f]{32}\b|\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b"
                         r"|\b\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}")
METODOS = ("get", "post", "put", "patch", "delete")


class ErrorContrato(ValueError):
    """El esquema OpenAPI no se puede interpretar (por ejemplo, una $ref que no existe)."""


# --- Lectura de OpenAPI -----------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Campo:
    nombre: str
    tipo: str
    requerido: bool
    reglas: str
    descripcion: str


@dataclass(frozen=True)
class Respuesta:
    codigo: int
    descripcion: str
    esquema: str | None
    cabeceras: tuple[str, ...] = ()


@dataclass
class Operacion:
    metodo: str
    ruta: str
    resumen: str
    descripcion: str
    parametros: list[tuple[str, Campo]] = field(default_factory=list)  # (ubicación, campo)
    cuerpo: str | None = None
    cuerpo_requerido: bool = False
    campos_cuerpo: list[Campo] = field(default_factory=list)
    respuestas: dict[int, Respuesta] = field(default_factory=dict)

    @property
    def clave(self) -> tuple[str, str]:
        return self.metodo, self.ruta


def resolver_ref(esquema: dict[str, Any], ref: str) -> tuple[str, dict[str, Any]]:
    if not ref.startswith("#/"):
        raise ErrorContrato(f"referencia externa no admitida: {ref}")
    nodo: Any = esquema
    for parte in ref[2:].split("/"):
        if not isinstance(nodo, dict) or parte not in nodo:
            raise ErrorContrato(f"referencia inexistente: {ref}")
        nodo = nodo[parte]
    return ref.rsplit("/", 1)[-1], nodo


def tipo_de(esquema: dict[str, Any], s: dict[str, Any]) -> str:
    if "$ref" in s:
        return resolver_ref(esquema, s["$ref"])[0]
    for clave in ("anyOf", "oneOf"):
        if clave in s:
            return " | ".join(tipo_de(esquema, x) for x in s[clave])
    if s.get("type") == "array":
        return f"lista de {tipo_de(esquema, s.get('items', {}))}"
    if "enum" in s:
        return " | ".join(json.dumps(v, ensure_ascii=False) for v in s["enum"])
    if "const" in s:
        return json.dumps(s["const"], ensure_ascii=False)
    return {"null": "null", "string": "texto", "integer": "entero", "boolean": "booleano",
            "number": "número", "object": "objeto"}.get(s.get("type", ""), s.get("type", "cualquiera"))


def reglas_de(esquema: dict[str, Any], s: dict[str, Any]) -> str:
    partes = []
    for x in [s, *s.get("anyOf", [])]:
        if "minLength" in x or "maxLength" in x:
            partes.append(f"longitud {x.get('minLength', 0)}–{x.get('maxLength', '∞')}")
        if "pattern" in x:
            partes.append(f"patrón `{x['pattern']}`")
        if "minimum" in x:
            partes.append(f"≥ {x['minimum']}")
        if "enum" in x and x is not s:
            partes.append("valores " + ", ".join(map(str, x["enum"])))
    return "; ".join(partes)


def campos_de(esquema: dict[str, Any], s: dict[str, Any]) -> list[Campo]:
    if "$ref" in s:
        s = resolver_ref(esquema, s["$ref"])[1]
    requeridos = set(s.get("required", []))
    return [Campo(n, tipo_de(esquema, p), n in requeridos, reglas_de(esquema, p), p.get("description", ""))
            for n, p in s.get("properties", {}).items()]


def _nombre_esquema(esquema: dict[str, Any], contenido: dict[str, Any]) -> str | None:
    s = contenido.get("application/json", {}).get("schema")
    if not s:
        return None
    if "$ref" in s:
        return resolver_ref(esquema, s["$ref"])[0]
    return tipo_de(esquema, s)


def operaciones(esquema: dict[str, Any]) -> list[Operacion]:
    """Todas las operaciones HTTP declaradas, en el orden del esquema."""
    ops = []
    for ruta, metodos in esquema.get("paths", {}).items():
        for metodo, op in metodos.items():
            if metodo not in METODOS:
                continue
            o = Operacion(metodo.upper(), ruta, op.get("summary", ""), op.get("description", ""))
            for p in op.get("parameters", []):
                s = p.get("schema", {})
                o.parametros.append((p.get("in", ""), Campo(p["name"], tipo_de(esquema, s), bool(p.get("required")),
                                                            reglas_de(esquema, s),
                                                            p.get("description") or s.get("description", ""))))
            cuerpo = op.get("requestBody")
            if cuerpo:
                s = cuerpo.get("content", {}).get("application/json", {}).get("schema", {})
                o.cuerpo = _nombre_esquema(esquema, cuerpo.get("content", {}))
                o.cuerpo_requerido = bool(cuerpo.get("required"))
                o.campos_cuerpo = campos_de(esquema, s)
            for codigo, r in op.get("responses", {}).items():
                o.respuestas[int(codigo)] = Respuesta(int(codigo), r.get("description", ""),
                                                      _nombre_esquema(esquema, r.get("content", {})),
                                                      tuple(sorted(k.lower() for k in r.get("headers", {}))))
            ops.append(o)
    return ops


def requeridos_de(esquema: dict[str, Any], nombre: str | None) -> list[str]:
    if not nombre or nombre not in esquema.get("components", {}).get("schemas", {}):
        return []
    return list(esquema["components"]["schemas"][nombre].get("required", []))


def huella_contrato(esquema: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(esquema, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:12]


def _regex_plantilla(plantilla: str) -> re.Pattern[str]:
    partes = re.split(r"(\{[^}]+\})", plantilla)
    return re.compile("^" + "".join("[^/]+" if p.startswith("{") else re.escape(p) for p in partes if p) + "$")


def operacion_de(ejemplo: ea.Ejemplo, ops: list[Operacion]) -> Operacion | None:
    for o in ops:
        if o.metodo == ejemplo.metodo and _regex_plantilla(o.ruta).match(ejemplo.ruta):
            return o
    return None


# --- Ejecución real ----------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Observacion:
    estado: int
    cabeceras: dict[str, str]
    texto: str


@contextmanager
def entorno_controlado(valores: dict[str, str]) -> Iterator[None]:
    """Retira las variables de StockIA, fija `valores` y restaura EXACTAMENTE el entorno anterior al salir."""
    claves = set(VARIABLES_AISLADAS) | set(valores)
    previo = {k: os.environ.get(k) for k in claves}
    try:
        for k in VARIABLES_AISLADAS:
            os.environ.pop(k, None)
        os.environ.update(valores)
        yield
    finally:
        for k, v in previo.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def ejecutar_real(ejemplos: tuple[ea.Ejemplo, ...] | list[ea.Ejemplo]) -> dict[str, Observacion]:
    """Ejecuta cada ejemplo con TestClient en proceso (ASGI, sin red). Cada uno con su propio entorno aislado."""
    from fastapi.testclient import TestClient

    from servicio.main import app

    observaciones = {}
    for e in ejemplos:
        with entorno_controlado({**ENTORNO_BASE, **dict(e.entorno)}):
            with TestClient(app, raise_server_exceptions=False) as cliente:
                opciones: dict[str, Any] = {}
                if e.cuerpo_crudo is not None:
                    opciones = {"content": e.cuerpo_crudo.encode("utf-8"),
                                "headers": {"content-type": "application/json"}}
                elif e.cuerpo is not ea.SIN_CUERPO:
                    opciones = {"json": e.cuerpo}
                r = cliente.request(e.metodo, e.ruta, **opciones)
                observaciones[e.id] = Observacion(r.status_code, {k.lower(): v for k, v in r.headers.items()}, r.text)
    return observaciones


# --- Comprobaciones sobre la respuesta real ------------------------------------------------------------------------

_FALTA = object()


def valor_en(doc: Any, camino: str) -> Any:
    actual = doc
    for parte in camino.split("."):
        if isinstance(actual, dict) and parte in actual:
            actual = actual[parte]
        elif isinstance(actual, list) and parte.isdigit() and int(parte) < len(actual):
            actual = actual[int(parte)]
        else:
            return _FALTA
    return actual


def _igual(a: Any, b: Any) -> bool:
    # Estricto con los tipos: 0 no es False ni null, 12 no es "12".
    return type(a) is type(b) and a == b


def comprobar(ejemplo: ea.Ejemplo, op: Operacion | None, obs: Observacion | None,
              esquema: dict[str, Any]) -> tuple[list[str], Any]:
    """Problemas del ejemplo y el JSON real (sin normalizar)."""
    p = []
    if op is None:
        return [f"{ejemplo.id}: la ruta {ejemplo.metodo} {ejemplo.ruta} no corresponde a ninguna operación"], None
    if obs is None:
        return [f"{ejemplo.id}: no se ejecutó"], None
    if obs.estado != ejemplo.estado:
        p.append(f"{ejemplo.id}: estado HTTP {obs.estado}, se esperaba {ejemplo.estado}")
    if obs.estado not in op.respuestas:
        p.append(f"{ejemplo.id}: el estado {obs.estado} no está declarado en OpenAPI para {op.metodo} {op.ruta}")
    try:
        cuerpo = json.loads(obs.texto)
    except ValueError:
        return p + [f"{ejemplo.id}: la respuesta no es JSON válido"], None
    if ejemplo.claves is not None and (not isinstance(cuerpo, dict) or set(cuerpo) != set(ejemplo.claves)):
        reales = sorted(cuerpo) if isinstance(cuerpo, dict) else type(cuerpo).__name__
        p.append(f"{ejemplo.id}: claves {reales}, se esperaban {sorted(ejemplo.claves)}")
    declarada = op.respuestas.get(obs.estado)
    for requerido in requeridos_de(esquema, declarada.esquema if declarada else None):
        if not isinstance(cuerpo, dict) or requerido not in cuerpo:
            p.append(f"{ejemplo.id}: falta '{requerido}', obligatorio en {declarada.esquema} (contrato ≠ comportamiento)")
    for camino, esperado in ejemplo.comprobaciones:
        real = valor_en(cuerpo, camino)
        if real is _FALTA:
            p.append(f"{ejemplo.id}: falta '{camino}' en la respuesta")
        elif not _igual(real, esperado):
            p.append(f"{ejemplo.id}: '{camino}' vale {json.dumps(real, ensure_ascii=False)}, "
                     f"se esperaba {json.dumps(esperado, ensure_ascii=False)}")
    for texto in ejemplo.no_contiene:
        if texto in obs.texto:
            p.append(f"{ejemplo.id}: la respuesta repite un valor enviado (eco)")
    for nombre, valor in ejemplo.cabeceras:
        if obs.cabeceras.get(nombre) != valor:
            p.append(f"{ejemplo.id}: cabecera {nombre}={obs.cabeceras.get(nombre)!r}, se esperaba {valor!r}")
    hallazgos = buscar_en_texto(ejemplo.id, obs.texto + "\n" + json.dumps(obs.cabeceras))
    if hallazgos:
        p.append(f"{ejemplo.id}: la respuesta contiene datos con formato sensible "
                 f"({', '.join(sorted({h.regla for h in hallazgos}))}); no se documenta")
    return p, cuerpo


def normalizar(doc: Any, camino: str = "") -> tuple[Any, list[str]]:
    """Sustituye SOLO las claves de NORMALIZAR_CLAVES. Devuelve (copia normalizada, caminos sustituidos)."""
    cambios: list[str] = []
    if isinstance(doc, dict):
        salida = {}
        for k, v in doc.items():
            sub = f"{camino}.{k}" if camino else k
            if k in NORMALIZAR_CLAVES and isinstance(v, str):
                salida[k] = NORMALIZAR_CLAVES[k]
                cambios.append(sub)
            else:
                salida[k], c = normalizar(v, sub)
                cambios += c
        return salida, cambios
    if isinstance(doc, list):
        salida_l = []
        for i, v in enumerate(doc):
            n, c = normalizar(v, f"{camino}.{i}" if camino else str(i))
            salida_l.append(n)
            cambios += c
        return salida_l, cambios
    return doc, cambios


def _hojas(doc: Any, camino: str = "") -> dict[str, Any]:
    if isinstance(doc, dict):
        return {k2: v2 for k, v in doc.items() for k2, v2 in _hojas(v, f"{camino}.{k}" if camino else k).items()} \
            or {camino: {}}
    if isinstance(doc, list):
        return {k2: v2 for i, v in enumerate(doc) for k2, v2 in _hojas(v, f"{camino}.{i}" if camino else str(i)).items()} \
            or {camino: []}
    return {camino: doc}


def comprobar_normalizacion(id_: str, original: Any, normalizado: Any, cambios: list[str]) -> list[str]:
    """La normalización no puede quitar campos ni cambiar ningún valor funcional; no deja valores variables."""
    p = []
    a, b = _hojas(original), _hojas(normalizado)
    if set(a) != set(b):
        p.append(f"{id_}: la normalización cambió los campos de la respuesta")
    for k in set(a) & set(b):
        if k not in cambios and not _igual(a[k], b[k]):
            p.append(f"{id_}: la normalización alteró '{k}'")
    for k, v in b.items():
        if isinstance(v, str) and RE_VARIABLE.search(v):
            p.append(f"{id_}: valor variable sin normalizar en '{k}'")
    return p


# --- Cobertura -------------------------------------------------------------------------------------------------------

def cobertura(ops: list[Operacion], ejemplos: tuple[ea.Ejemplo, ...] | list[ea.Ejemplo],
              sin_ejemplo: dict[tuple[str, str, int], str]) -> list[str]:
    p = []
    ids = [e.id for e in ejemplos]
    for i in sorted({i for i in ids if ids.count(i) > 1}):
        p.append(f"{i}: ID duplicado")
    for i in ids:
        if not RE_ID.match(i):
            p.append(f"{i}: ID con formato inválido (API-NN)")
    por_op: dict[tuple[str, str], list[ea.Ejemplo]] = {o.clave: [] for o in ops}
    for e in ejemplos:
        o = operacion_de(e, ops)
        if o is not None:
            por_op[o.clave].append(e)
    for o in ops:
        lista = por_op[o.clave]
        if not lista:
            p.append(f"{o.metodo} {o.ruta}: operación sin ejemplo")
            continue
        if any(c >= 400 for c in o.respuestas) and all(e.estado < 400 for e in lista):
            p.append(f"{o.metodo} {o.ruta}: solo tiene ejemplos con éxito; falta ilustrar un error")
        for c in o.respuestas:
            if not any(e.estado == c for e in lista) and (o.metodo, o.ruta, c) not in sin_ejemplo:
                p.append(f"{o.metodo} {o.ruta}: el estado {c} no tiene ejemplo ni razón en SIN_EJEMPLO")
    for (m, r, c) in sin_ejemplo:
        o = next((x for x in ops if x.clave == (m, r)), None)
        if o is None or c not in o.respuestas:
            p.append(f"SIN_EJEMPLO: {m} {r} {c} no está declarado en OpenAPI")
    for c in CODIGOS_OBLIGATORIOS:
        if not any(e.estado == c for e in ejemplos):
            p.append(f"ningún ejemplo ilustra el estado {c}")
    return p


# --- Comandos copiables ----------------------------------------------------------------------------------------------

def _ps_texto(valor: str) -> str:
    if len(valor) > 40 and len(set(valor)) == 1:
        return f"('{valor[0]}' * {len(valor)})"
    return "'" + valor.replace("'", "''") + "'"


def _ps_hashtable(cuerpo: dict[str, Any]) -> str:
    partes = []
    for k, v in cuerpo.items():
        if not isinstance(v, str):
            raise ValueError("los ejemplos POST solo usan valores de texto")
        partes.append(f"{k} = {_ps_texto(v)}")
    return "@{ " + "; ".join(partes) + " }"


def comando_powershell(e: ea.Ejemplo, base: str = BASE_A) -> str:
    url = base + e.ruta
    if not e.lleva_cuerpo:
        return f"curl.exe -s -i {url}"
    if e.cuerpo_crudo is not None:
        cuerpo = "$cuerpo = " + _ps_texto(e.cuerpo_crudo)
    else:
        cuerpo = f"$cuerpo = {_ps_hashtable(e.cuerpo)} | ConvertTo-Json"
    llamada = (f"Invoke-RestMethod -Method {e.metodo.capitalize()} -Uri {url} "
               "-ContentType 'application/json; charset=utf-8' -Body $cuerpo")
    if e.estado >= 400:
        # Windows PowerShell 5.1 lanza una excepción en 4xx/5xx: el cuerpo de error está en ErrorDetails.
        llamada = (f"try {{ {llamada} }} catch {{ \"HTTP $($_.Exception.Response.StatusCode.value__)\"; "
                   "$_.ErrorDetails.Message }")
    return cuerpo + "\n" + llamada


def comando_bash(e: ea.Ejemplo, base: str = BASE_A) -> str:
    url = base + e.ruta
    if not e.lleva_cuerpo:
        return f"curl -s -i {url}"
    if e.cuerpo_crudo is not None:
        datos = "'" + e.cuerpo_crudo + "'"
    elif any(isinstance(v, str) and len(v) > 40 and len(set(v)) == 1 for v in e.cuerpo.values()):
        (k, v), = e.cuerpo.items()
        datos = f"\"{{\\\"{k}\\\": \\\"$(printf '{v[0]}%.0s' $(seq {len(v)}))\\\"}}\""
    else:
        datos = "'" + json.dumps(e.cuerpo, ensure_ascii=False) + "'"
    return f"curl -s -i -X {e.metodo} {url} -H 'Content-Type: application/json' -d {datos}"


def problemas_powershell(comando: str) -> list[str]:
    """Patrones que fallan o cambian de significado en Windows PowerShell 5.1."""
    p = []
    for linea in comando.splitlines():
        l = linea.strip()
        if re.match(r"^curl\s", l):
            p.append("`curl` es un alias de Invoke-WebRequest en Windows PowerShell 5.1: usar curl.exe")
        if re.match(r"^curl\.exe\b", l) and re.search(r"\s(-d|--data\S*)\s+'?\{", l):
            p.append("curl.exe con JSON entre comillas simples: PowerShell 5.1 quita las comillas dobles interiores")
        if l.endswith("\\"):
            p.append("continuación de línea con \\ (sintaxis de Bash)")
        if "&&" in l or "||" in l:
            p.append("&& y || no existen en Windows PowerShell 5.1")
        if "$'" in l:
            p.append("cadena $'...' de Bash")
    return p


# --- Documento -----------------------------------------------------------------------------------------------------

def _celda(texto: Any) -> str:
    return str(texto).replace("|", "\\|").replace("\n", " ").strip() or "—"


def _tabla_campos(campos: list[Campo]) -> list[str]:
    filas = ["| Campo | Tipo | Obligatorio | Reglas | Descripción |", "|---|---|---|---|---|"]
    filas += [f"| `{c.nombre}` | {_celda(c.tipo)} | {'sí' if c.requerido else 'no'} | {_celda(c.reglas)} | "
              f"{_celda(c.descripcion)} |" for c in campos]
    return filas


@dataclass
class Resultado:
    texto: str
    problemas: list[str]
    discrepancias: list[str]


def generar(esquema: dict[str, Any], ejemplos: tuple[ea.Ejemplo, ...] | list[ea.Ejemplo],
            observaciones: dict[str, Observacion], sin_ejemplo: dict[tuple[str, str, int], str],
            rutas_documentacion: list[str]) -> Resultado:
    """Documento completo y problemas. Función pura: no ejecuta nada ni lee el entorno."""
    esquema = copy.deepcopy(esquema)
    problemas: list[str] = []
    try:
        ops = operaciones(esquema)
    except ErrorContrato as exc:
        return Resultado("", [f"OpenAPI: {exc}"], [])
    problemas += cobertura(ops, ejemplos, sin_ejemplo)
    sin_declarar: dict[tuple[str, str], list[str]] = {}
    normalizados: dict[str, Any] = {}
    for e in ejemplos:
        op = operacion_de(e, ops)
        obs = observaciones.get(e.id)
        p, cuerpo = comprobar(e, op, obs, esquema)
        problemas += p
        for cmd in (comando_powershell(e), comando_powershell(e, BASE_B)):
            problemas += [f"{e.id}: {x}" for x in problemas_powershell(cmd)]
        if cuerpo is None:
            continue
        norm, cambios = normalizar(cuerpo)
        problemas += comprobar_normalizacion(e.id, cuerpo, norm, cambios)
        normalizados[e.id] = norm
        if op and obs:
            declaradas = op.respuestas.get(obs.estado, Respuesta(0, "", None)).cabeceras
            for nombre in sorted(k for k in obs.cabeceras if k.startswith("x-stockia-") and k not in declaradas):
                sin_declarar.setdefault((f"{op.metodo} {op.ruta}", nombre), []).append(e.id)
    discrepancias = [f"`{op}` responde la cabecera `{nombre}`, que OpenAPI no declara (observado en {', '.join(ids)})."
                     for (op, nombre), ids in sorted(sin_declarar.items())]
    texto = _documento(esquema, ops, ejemplos, observaciones, normalizados, sin_ejemplo, rutas_documentacion,
                       discrepancias)
    hallazgos = buscar_en_texto(str(DOCUMENTO), texto)
    if hallazgos:
        problemas.append(f"el documento contiene datos con formato sensible ({len(hallazgos)} hallazgos)")
    return Resultado(texto, problemas, discrepancias)


def _documento(esquema: dict[str, Any], ops: list[Operacion], ejemplos: Any, observaciones: dict[str, Observacion],
               normalizados: dict[str, Any], sin_ejemplo: dict[tuple[str, str, int], str],
               rutas_documentacion: list[str], discrepancias: list[str]) -> str:
    info = esquema.get("info", {})
    L = ["# Referencia de la API — StockIA", "",
         "> Generado por `generar_api_md.py` a partir de OpenAPI (`servicio.main.app.openapi()`) y de respuestas "
         "obtenidas ejecutando cada ejemplo de `ejemplos_api.py` contra la aplicación. **No editar a mano**: "
         "`generar_api_md.py --comprobar` detecta cualquier diferencia.", "",
         f"- Versión de la API: {info.get('version', '?')} · OpenAPI {esquema.get('openapi', '?')} · "
         f"huella del contrato: `{huella_contrato(esquema)}`",
         f"- Operaciones de negocio: {len(ops)} · ejemplos ejecutados: {len(ejemplos)}",
         "- Ejecución: en proceso (TestClient), **MODO DEMO** con el motor simulado salvo donde el ejemplo indica otra "
         "configuración. Sin red, sin Gemini y sin inventarios reales. Los datos son ficticios.", "",
         "## Cómo usar esta referencia", "",
         f"- **Ruta A** (sin Docker, ver README): la API escucha en `{BASE_A}`.",
         f"- **Ruta B** (Docker Compose): la API escucha en `{BASE_B}`. Cambia el puerto en los comandos.",
         "- Los comandos de **PowerShell** usan `curl.exe` para GET (en Windows PowerShell 5.1 `curl` es un alias de "
         "`Invoke-WebRequest`) e `Invoke-RestMethod` con `ConvertTo-Json` para POST, sin JSON entre comillas que "
         "PowerShell pueda alterar. Los de **Bash** usan `curl`.",
         "- `Invoke-RestMethod` muestra la respuesta como objeto; en los ejemplos de error (4xx/5xx) el bloque "
         "`try/catch` imprime el código HTTP y el JSON de error.",
         "- La documentación interactiva está en `/docs` mientras el servicio está en marcha.", "",
         "## Conceptos que hay que distinguir", "",
         "- **`cantidad: 0` frente a `cantidad: null`.** `0` es un dato leído de la fuente: el producto existe y está "
         "agotado (API-03). `null` significa que no hay cantidad que informar: abstención, error o servicio no "
         "disponible (API-04, API-05, API-11). StockIA nunca convierte uno en otro.",
         "- **Abstención (200) frente a 422 y 404.** Una abstención es una respuesta válida a una pregunta bien "
         "formada que no identifica un único producto (`estado: \"abstencion\"`, API-04). Un **422** indica que la "
         "petición no cumple el contrato y no se llegó a consultar (API-05, API-08, API-09, API-12). Un **404** solo "
         "lo devuelve `GET /productos/{sku}` con un SKU bien formado que no existe (API-07).",
         "- **`trace_id`.** Toda respuesta de `POST /consulta`, incluidos sus errores, lleva un identificador único "
         "para seguir la consulta en los registros. Cambia en cada petición: aquí se muestra como `<trace-id>`.",
         "- **Cabeceras.** Toda respuesta lleva `X-StockIA-Modo: DEMO` y `X-StockIA-Motor` (`simulado`, `respaldo` o "
         "`ninguno`).", "",
         "## Operaciones", "",
         "| Método | Ruta | Resumen | Estados declarados | Ejemplos |", "|---|---|---|---|---|"]
    for o in ops:
        ids = [e.id for e in ejemplos if operacion_de(e, ops) is o]
        L.append(f"| {o.metodo} | `{o.ruta}` | {_celda(o.resumen)} | {', '.join(map(str, o.respuestas))} | "
                 f"{', '.join(ids)} |")
    for o in ops:
        L += ["", f"## `{o.metodo} {o.ruta}`", "", f"**{o.resumen}.** {o.descripcion}", "", "### Parámetros", ""]
        if o.parametros:
            L += ["| Parámetro | Ubicación | Tipo | Obligatorio | Reglas | Descripción |", "|---|---|---|---|---|---|"]
            L += [f"| `{c.nombre}` | {en} | {_celda(c.tipo)} | {'sí' if c.requerido else 'no'} | {_celda(c.reglas)} | "
                  f"{_celda(c.descripcion)} |" for en, c in o.parametros]
        else:
            L.append("Sin parámetros.")
        L += ["", "### Cuerpo JSON", ""]
        if o.cuerpo:
            L += [f"Esquema `{o.cuerpo}` ({'obligatorio' if o.cuerpo_requerido else 'opcional'}).", "",
                  *_tabla_campos(o.campos_cuerpo)]
        else:
            L.append("Sin cuerpo.")
        L += ["", "### Estados HTTP", "", "| Código | Esquema | Significado | Ejemplo |", "|---|---|---|---|"]
        for c, r in o.respuestas.items():
            ids = [e.id for e in ejemplos if operacion_de(e, ops) is o and e.estado == c]
            nota = ", ".join(ids) or "sin ejemplo: " + sin_ejemplo.get((o.metodo, o.ruta, c), "—")
            L.append(f"| {c} | {('`' + r.esquema + '`') if r.esquema else '—'} | {_celda(r.descripcion)} | "
                     f"{_celda(nota)} |")
        L += ["", "### Ejemplos"]
        for e in ejemplos:
            if operacion_de(e, ops) is not o:
                continue
            obs = observaciones.get(e.id)
            L += ["", f"#### {e.id} — {e.titulo}", ""]
            if e.entorno:
                asignaciones = "; ".join(f"$env:{k} = '{v}'" for k, v in e.entorno)
                L += ["Requiere arrancar StockIA con otra configuración (en la terminal del servidor, antes de "
                      f"`uvicorn`): `{asignaciones}`. Al terminar, quítalas con "
                      f"`Remove-Item {', '.join('Env:' + k for k, _ in e.entorno)}`. No usa ninguna clave.", ""]
            L += ["PowerShell:", "", "```powershell", comando_powershell(e), "```", "",
                  "Bash:", "", "```bash", comando_bash(e), "```", ""]
            if obs is not None and e.id in normalizados:
                cab = ", ".join(f"`{k}: {obs.cabeceras[k]}`" for k in sorted(obs.cabeceras) if k.startswith("x-stockia-"))
                L += [f"Respuesta obtenida: **HTTP {obs.estado}** · {cab}", "", "```json",
                      json.dumps(normalizados[e.id], ensure_ascii=False, indent=2), "```", ""]
            L.append(e.explicacion)
    L += ["", "## Esquemas", "",
          "Campos de cada esquema declarado en OpenAPI (las `$ref` ya están resueltas)."]
    for nombre, s in sorted(esquema.get("components", {}).get("schemas", {}).items()):
        L += ["", f"### `{nombre}`", "", _celda(s.get("description", "")), "", *_tabla_campos(campos_de(esquema, s))]
    L += ["", "## Rutas de documentación (no son endpoints de negocio)", "",
          "FastAPI las publica automáticamente y no forman parte del contrato de StockIA:", ""]
    L += [f"- `{r}`" for r in rutas_documentacion] or ["- (ninguna)"]
    L += ["", "## Estados declarados sin ejemplo ejecutado", ""]
    L += [f"- `{m} {r}` → {c}: {razon}" for (m, r, c), razon in sorted(sin_ejemplo.items())] or ["- (ninguno)"]
    L += ["", "## Discrepancias entre OpenAPI y el comportamiento observado", "",
          "Se registran; la API no se cambió para ocultarlas.", ""]
    L += [f"- {d}" for d in discrepancias] or ["- Ninguna detectada en los ejemplos ejecutados."]
    L += ["- Los errores 405 (`metodo_no_permitido`) y 404 de rutas inexistentes los produce el enrutador con el "
          "contrato común `RespuestaError`; están descritos en la descripción general de OpenAPI, no en cada "
          "operación.",
          "", "## Normalización", "",
          "Las comprobaciones se hacen sobre la respuesta real. Para que el documento sea reproducible solo se "
          f"sustituyen los valores de {', '.join(f'`{k}` → `{v}`' for k, v in NORMALIZAR_CLAVES.items())}; "
          "ningún otro campo se elimina ni se modifica (el generador lo comprueba). Un identificador o una fecha en "
          "cualquier otro campo hace fallar la generación.", ""]
    return "\n".join(L)


def rutas_documentacion_de(app: Any) -> list[str]:
    return sorted(getattr(r, "path", "") for r in app.routes if getattr(r, "include_in_schema", True) is False)


def construir(ejecutor: Callable[[Any], dict[str, Observacion]] = ejecutar_real) -> Resultado:
    from servicio.main import app

    esquema = copy.deepcopy(app.openapi())
    return generar(esquema, ea.EJEMPLOS, ejecutor(ea.EJEMPLOS), ea.SIN_EJEMPLO, rutas_documentacion_de(app))


def primera_diferencia(a: str, b: str) -> str:
    la, lb = a.splitlines(), b.splitlines()
    for n, (x, y) in enumerate(zip(la, lb), 1):
        if x != y:
            return f"línea {n}: documento «{x[:80]}» · regenerado «{y[:80]}»"
    return f"longitud distinta ({len(la)} frente a {len(lb)} líneas)"


def comprobar_documento(ruta: Path, regenerado: str) -> str | None:
    """None si el documento coincide con la regeneración; si no, el motivo. No escribe nada."""
    if not ruta.is_file():
        return f"no existe {ruta.name}: ejecutar generar_api_md.py"
    actual = ruta.read_text(encoding="utf-8")
    if actual != regenerado:
        return f"{ruta.name} desactualizado o editado a mano ({primera_diferencia(actual, regenerado)})"
    return None


def main(argv: list[str] | None = None, raiz: Path = RAIZ) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    a = argparse.ArgumentParser(description="Genera o comprueba docs/api.md (Bloque 45).")
    a.add_argument("--comprobar", action="store_true", help="compara con docs/api.md sin escribir")
    args = a.parse_args(argv)
    try:
        resultado = construir()
    except ImportError as exc:
        print(f"BLOQUEADO_POR_ENTORNO: no se pudo importar {exc.name} (instalar requirements-dev.txt)")
        return 2
    for d in resultado.discrepancias:
        print(f"DISCREPANCIA {d}")
    if resultado.problemas:
        for p in resultado.problemas:
            print(f"FALLA {p}")
        print(f"RESULTADO: {len(resultado.problemas)} problemas; docs/api.md no se escribe ni se da por vigente")
        return 1
    ruta = raiz / DOCUMENTO
    if args.comprobar:
        motivo = comprobar_documento(ruta, resultado.texto)
        if motivo:
            print(f"FALLA {motivo}")
            return 1
        print(f"PASA {DOCUMENTO.as_posix()} vigente: {len(ea.EJEMPLOS)} ejemplos ejecutados y comprobados")
        return 0
    ruta.write_text(resultado.texto, encoding="utf-8", newline="\n")
    print(f"Escrito {DOCUMENTO.as_posix()}: {len(ea.EJEMPLOS)} ejemplos ejecutados y comprobados")
    return 0


if __name__ == "__main__":
    sys.exit(main())
