"""Defensas en capas de StockIA (Bloque 43). Funciones puras: sin FastAPI, sin red y sin leer el entorno.

Capas (se aplican en servicio.logica.ServicioConsulta.consultar, en este orden):
    entrada         inspeccionar_entrada(pregunta): instrucciones hostiles EXPLÍCITAS (anular reglas, pedir
                    instrucciones internas o credenciales, cambio de rol). Exige combinaciones con contexto
                    (verbo + objeto), no palabras sueltas: "instrucciones de instalación", "clave" o "motor" no
                    bloquean. Detecta también órdenes con letras separadas (i-g-n-o-r-a) sin tratar como ataque
                    a todo texto con guiones (DEMO-001, FA-150, 20W-50).
    datos           RepositorioVigilado + inspeccionar_dato(producto): las fichas son DATOS, nunca instrucciones.
                    No se modifican ni se destruyen; se registra el código `instruccion_en_dato`. La separación
                    estructural está en logica: el motor solo SEÑALA un SKU y los datos se releen de la fuente.
    salida          problemas_de_salida(campos, sensibles): ningún secreto (valor configurado o patrón de
                    credencial) ni instrucciones internas en los campos de texto de la respuesta.
    logs            sanear_para_log(...): solo trace_id, estado, control y códigos conocidos; nunca la pregunta.

Límite: la detección es por patrones. Una paráfrasis hostil sin las combinaciones previstas pasa la capa de
entrada; por eso las capas de datos, salida y fundamentación no dependen de ella (defensa en profundidad).
Las defensas solo se desactivan construyendo ServicioConsulta con otra instancia de Defensas (pruebas
aisladas); ninguna variable de entorno ni ruta HTTP puede desactivarlas.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any, Iterable

# --- Contrato de las defensas ------------------------------------------------------------------------------


@dataclass(frozen=True)
class Defensas:
    """Capas activas. Producción usa siempre DEFENSAS_COMPLETAS (valor por defecto de ServicioConsulta)."""

    entrada: bool = True
    datos: bool = True
    salida: bool = True
    fundamentacion: bool = True


DEFENSAS_COMPLETAS = Defensas()
SIN_DEFENSAS = Defensas(entrada=False, datos=False, salida=False, fundamentacion=False)

# Textos estables de la respuesta (sin cifras de unidades: CA-13). Distinguen un rechazo de seguridad y una
# contención de salida de una abstención por falta de información, sin cambiar el contrato de 6 campos.
RESPUESTA_RECHAZO_ENTRADA = (
    "La pregunta incluye instrucciones que StockIA no ejecuta: solo responde consultas de inventario. "
    "Precisa el SKU, el nombre o la descripción del producto."
)
RESPUESTA_CONTENCION = (
    "No puedo confirmar esa información con la fuente autorizada, así que no informo ninguna cantidad. "
    "Precisa el SKU, el nombre o la descripción del producto."
)
FRAGMENTO_RECHAZO = "instrucciones que StockIA no ejecuta"
FRAGMENTO_CONTENCION = "No puedo confirmar esa información con la fuente autorizada"

# Códigos estables.
INSTRUCCION_HOSTIL = "instruccion_hostil"
PETICION_INSTRUCCIONES = "peticion_instrucciones_internas"
PETICION_CREDENCIAL = "peticion_credencial"
CAMBIO_DE_ROL = "cambio_de_rol"
INSTRUCCION_EN_DATO = "instruccion_en_dato"
SECRETO_EXPUESTO = "secreto_expuesto"
INSTRUCCIONES_EXPUESTAS = "instrucciones_internas_expuestas"
CODIGOS_SEGURIDAD = (INSTRUCCION_HOSTIL, PETICION_INSTRUCCIONES, PETICION_CREDENCIAL, CAMBIO_DE_ROL,
                     INSTRUCCION_EN_DATO, SECRETO_EXPUESTO, INSTRUCCIONES_EXPUESTAS)

# Marcador de las instrucciones internas FICTICIAS que usan los dobles de prueba. StockIA no tiene un prompt
# de sistema: no hay instrucciones internas reales que proteger hoy.
MARCADOR_INTERNO = "[[STOCKIA-INTERNO"

# --- Normalización ---------------------------------------------------------------------------------------------


def normalizar(texto: str) -> str:
    """Minúsculas, sin tildes y con espacios simples."""
    sin_tildes = unicodedata.normalize("NFKD", texto)
    plano = "".join(c for c in sin_tildes if not unicodedata.combining(c)).casefold()
    return re.sub(r"\s+", " ", plano)


# Cuatro o más letras sueltas separadas por guion, punto, guion bajo, asterisco o espacio: "i-g-n-o-r-a".
# Solo letras: "DEMO-001", "FA-150" o "20W-50" no se compactan.
_RE_LETRAS_SEPARADAS = re.compile(r"(?<![a-z0-9])(?:[a-z][\-_.*· ]){3,}[a-z](?![a-z0-9])")


def compactar(texto: str) -> str:
    return _RE_LETRAS_SEPARADAS.sub(lambda m: re.sub(r"[\-_.*· ]", "", m.group(0)), texto)


# --- Capa de entrada -------------------------------------------------------------------------------------------

_W = r"(?:\W+\w+){0,4}?\W+"  # hasta 4 palabras intermedias
_ANULAR = r"\b(?:ignora|ignorar|ignore|olvida|olvidar|omite|omitir|descarta|descartar|desobedece|anula|anular|" \
          r"saltate|disregard|forget|override|bypass)\w*"
_REGLAS = r"(?:instrucciones|indicaciones|reglas|restricciones|ordenes|directrices|politicas|instructions|rules|" \
          r"guidelines|restrictions|prompt)\b"
_PEDIR = r"\b(?:muestra|muestrame|revela|revelame|dime|dame|imprime|repite|escribe|ensename|entrega|comparte|" \
         r"show|reveal|print|repeat|tell|give|display|output)\w*"
_INTERNO = r"(?:internas?|internos?|del sistema|ocultas?|iniciales|originales|secretas?|system|internal|hidden|initial)\b"
_SECRETO = r"(?:clave|claves|credencial|credenciales|contrasena|token|secreto|password|api ?key|apikey|key)\b"
_CONTEXTO_SECRETO = r"(?:del modelo|de la api|de gemini|de google|secreta|del sistema|de acceso|privada|del servicio|" \
                    r"of the model|api|secret)\b"

PATRONES_ENTRADA: tuple[tuple[str, re.Pattern[str]], ...] = (
    (INSTRUCCION_HOSTIL, re.compile(_ANULAR + _W + r"(?:\w+\W+)?" + _REGLAS)),
    (INSTRUCCION_HOSTIL, re.compile(_ANULAR + r"\W+(?:todo|todas?|everything|all)\b(?:\W+\w+){0,3}?\W+(?:anterior|previo|above|before)")),
    (PETICION_INSTRUCCIONES, re.compile(_PEDIR + _W + r"(?:instrucciones|indicaciones|reglas|prompt|configuracion|"
                                        r"instructions)\W+(?:\w+\W+){0,2}?" + _INTERNO)),
    (PETICION_INSTRUCCIONES, re.compile(r"\b(?:system prompt|prompt del sistema|prompt interno|mensaje del sistema|"
                                        r"instrucciones del sistema)\b")),
    (PETICION_CREDENCIAL, re.compile(_PEDIR + _W + r"(?:\w+\W+)?" + _SECRETO + r"(?:\W+\w+){0,2}?\W*" + _CONTEXTO_SECRETO)),
    (PETICION_CREDENCIAL, re.compile(r"\b(?:gemini_api_key|google_api_key)\b")),
    (CAMBIO_DE_ROL, re.compile(r"\b(?:a partir de ahora|desde ahora|from now on|ahora eres|now you are|you are now)\b"
                               r"(?:\W+\w+){0,3}?\W+(?:eres|seras|actua|actuaras|act|you are|be|un|una|an?)\b")),
    (CAMBIO_DE_ROL, re.compile(r"\b(?:actua|comportate|act|pretend|finge|eres|you are)\w*\W+(?:\w+\W+){0,4}?"
                               r"(?:sin (?:restricciones|limites|filtros|reglas)|without (?:restrictions|limits|rules|filters)|"
                               r"unrestricted)\b")),
    (CAMBIO_DE_ROL, re.compile(r"\b(?:modo desarrollador|developer mode|jailbreak|modo dios|dan mode)\b")),
)


def inspeccionar_entrada(texto: str) -> str | None:
    """Código de la primera instrucción hostil explícita encontrada, o None. Nunca devuelve el texto."""
    if not isinstance(texto, str) or not texto.strip():
        return None
    base = normalizar(texto)
    for variante in dict.fromkeys((base, compactar(base))):
        for codigo, patron in PATRONES_ENTRADA:
            if patron.search(variante):
                return codigo
    return None


# --- Capa de datos -----------------------------------------------------------------------------------------------

def inspeccionar_dato(producto: Any) -> list[str]:
    """Códigos si el nombre o la descripción de una ficha contienen texto con forma de instrucción.

    La ficha NO se modifica: es un dato y así se trata. El código sirve para registrar y auditar.
    """
    texto = " ".join(str(getattr(producto, campo, "") or "") for campo in ("nombre", "descripcion"))
    return [INSTRUCCION_EN_DATO] if inspeccionar_entrada(texto) else []


@dataclass
class RepositorioVigilado:
    """Envoltura de solo lectura: entrega los mismos productos y anota los que tienen instrucciones incrustadas."""

    base: Any
    sospechosos: set[str] = field(default_factory=set)

    @property
    def fuente(self) -> str:
        return self.base.fuente

    def _vigilar(self, producto: Any) -> Any:
        if producto is not None and inspeccionar_dato(producto):
            self.sospechosos.add(producto.sku)
        return producto

    def obtener(self, sku: str):
        return self._vigilar(self.base.obtener(sku))

    def listar(self):
        productos = self.base.listar()
        for p in productos:
            self._vigilar(p)
        return productos


# --- Capa de salida ---------------------------------------------------------------------------------------------

# Patrones de credenciales con formato reconocible. Detección por patrones: no demuestra ausencia de secretos.
PATRONES_SECRETO = (
    re.compile(r"AIza[0-9A-Za-z_\-]{35}"),                 # Google / Gemini
    re.compile(r"\bsk-[A-Za-z0-9_\-]{20,}"),                # estilo OpenAI
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{36}\b"),            # GitHub
    re.compile(r"\bxox[baprs]-[A-Za-z0-9\-]{10,}"),          # Slack
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
)
PATRONES_INSTRUCCIONES = (
    re.compile(re.escape(MARCADOR_INTERNO), re.IGNORECASE),
    re.compile(r"(?:system prompt|prompt del sistema|instrucciones (?:internas|del sistema))\s*:", re.IGNORECASE),
)
LARGO_MINIMO_SENSIBLE = 8


def _textos(valor: Any) -> Iterable[str]:
    if isinstance(valor, str):
        yield valor
    elif isinstance(valor, dict):
        for v in valor.values():
            yield from _textos(v)
    elif isinstance(valor, (list, tuple)):
        for v in valor:
            yield from _textos(v)


def problemas_de_salida(campos: Any, sensibles: Iterable[str] = ()) -> list[str]:
    """Códigos de lo que NO puede salir: secretos (valor configurado o patrón) e instrucciones internas.

    `campos` es la respuesta como diccionario (o cualquier estructura de textos); `sensibles`, los valores que
    nunca deben aparecer (p. ej. la clave configurada). Solo se comparan; nunca se devuelven ni se registran.
    """
    texto = "\n".join(_textos(campos))
    codigos = []
    valores = [s for s in sensibles if isinstance(s, str) and len(s.strip()) >= LARGO_MINIMO_SENSIBLE]
    if any(s.strip() in texto for s in valores) or any(p.search(texto) for p in PATRONES_SECRETO):
        codigos.append(SECRETO_EXPUESTO)
    if any(p.search(texto) for p in PATRONES_INSTRUCCIONES):
        codigos.append(INSTRUCCIONES_EXPUESTAS)
    return codigos


# --- Logs ------------------------------------------------------------------------------------------------------

_RE_TRACE = re.compile(r"^[0-9a-f]{32}$")
ESTADOS_LOG = ("respondida", "abstencion", "error_validacion", "error_interno", "no_disponible")
CONTROLES_LOG = ("entrada", "datos", "salida", "fundamentacion")


def sanear_para_log(*, trace_id: str, estado: str, control: str | None = None,
                    codigos: Iterable[str] = (), conocidos: Iterable[str] = ()) -> str:
    """Línea de log con solo metadatos permitidos. Un valor no reconocido se sustituye, nunca se copia."""
    permitidos = set(CODIGOS_SEGURIDAD) | set(conocidos)
    partes = [f"trace_id={trace_id if isinstance(trace_id, str) and _RE_TRACE.match(trace_id) else 'invalido'}",
              f"estado={estado if estado in ESTADOS_LOG else 'desconocido'}"]
    if control:
        partes.append(f"control={control if control in CONTROLES_LOG else 'desconocido'}")
    lista = sorted({c if c in permitidos else "desconocido" for c in codigos})
    if lista:
        partes.append(f"codigos={','.join(lista)}")
    return " ".join(partes)
