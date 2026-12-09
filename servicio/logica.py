"""Lógica de consulta de StockIA (capa de negocio, Bloque 35).

Independiente de FastAPI y de HTTP: no importa el framework web ni conoce
códigos de estado. Se puede probar llamando directamente a ServicioConsulta.

MODO DEMO:
- El inventario es un repositorio en memoria, de solo lectura, con los 20 productos
  ficticios de la sección 4 de docs/ficha_diseno_funcional.md. No son datos reales.
- La interpretación de la pregunta es SIMULADA con reglas deterministas (SKU, nombre
  exacto o coincidencia de palabras de la descripción). No usa Gemini ni ningún modelo;
  la orquestación con Gemini corresponde al hito H3.
- Las cantidades provienen siempre del repositorio; si no hay un único producto
  identificado, el servicio se abstiene y no informa cantidad.
"""

from __future__ import annotations

import logging
import re
import unicodedata
import uuid
from dataclasses import asdict, dataclass, replace
from types import MappingProxyType
from typing import Literal, Protocol

from servicio import config, fundamentacion, seguridad
from servicio.seguridad import DEFENSAS_COMPLETAS, Defensas

FUENTE_DEMO = fundamentacion.FUENTE_DEMO  # "inventario_simulado"
MIN_PALABRAS_DESCRIPCION = 2  # coincidencias mínimas para identificar por descripción

logger = logging.getLogger("stockia.consulta")

Estado = Literal["respondida", "abstencion", "error_validacion", "error_interno"]


@dataclass(frozen=True)
class Producto:
    sku: str
    nombre: str
    descripcion: str
    existencias: int


@dataclass(frozen=True)
class ProductoRef:
    sku: str
    nombre: str


@dataclass(frozen=True)
class ResultadoConsulta:
    estado: Estado
    trace_id: str
    respuesta: str
    producto: ProductoRef | None
    cantidad: int | None
    fuente: str | None


# Datos de prueba ficticios: copia exacta de la tabla de la sección 4 de la ficha.
# verificar_servicio.py comprueba que coincidan fila por fila.
PRODUCTOS_DEMO: tuple[Producto, ...] = (
    Producto("DEMO-001", "Filtro de aceite FA-150", "Filtro de aceite de papel para motor de 150 cc", 12),
    Producto("DEMO-002", "Pastillas de freno delanteras PF-110", "Juego de pastillas orgánicas para freno de disco delantero", 0),
    Producto("DEMO-003", "Cadena de transmisión 428H", "Cadena reforzada de 120 eslabones para motos de 125 a 150 cc", 5),
    Producto("DEMO-004", "Bujía estándar BJ-8", "Bujía de electrodo de níquel con rosca de 14 mm", 40),
    Producto("DEMO-005", "Filtro de aire FAI-125", "Elemento filtrante de espuma para caja de admisión de 125 cc", 7),
    Producto("DEMO-006", "Kit de arrastre KA-150", "Conjunto de piñón, corona y cadena para transmisión final", 3),
    Producto("DEMO-007", "Cable de embrague CE-200", "Cable de acero con funda para palanca de embrague", 15),
    Producto("DEMO-008", "Manilla de freno MF-01", "Palanca de aluminio para freno delantero del lado derecho", 9),
    Producto("DEMO-009", "Espejo retrovisor ER-10", "Espejo redondo con brazo cromado y rosca de 10 mm", 22),
    Producto("DEMO-010", "Neumático trasero NT-90", "Cubierta 90/90-18 con dibujo mixto para calle y tierra", 4),
    Producto("DEMO-011", "Cámara de aire CA-18", "Cámara de caucho butílico para aro de 18 pulgadas", 11),
    Producto("DEMO-012", "Batería sellada BS-7", "Batería de 12 V y 7 Ah libre de mantenimiento", 6),
    Producto("DEMO-013", "Ampolleta de foco AF-35", "Lámpara halógena H4 de 35 W para faro delantero", 18),
    Producto("DEMO-014", "Disco de freno DF-220", "Disco perforado de acero inoxidable de 220 mm", 2),
    Producto("DEMO-015", "Amortiguador trasero AT-320", "Amortiguador hidráulico de 320 mm con resorte regulable", 1),
    Producto("DEMO-016", "Retén de horquilla RH-31", "Par de sellos de goma para barras de suspensión de 31 mm", 14),
    Producto("DEMO-017", "Puño acelerador PA-22", "Tubo de plástico con goma para manillar de 22 mm", 8),
    Producto("DEMO-018", "Aceite de motor AM-20W50", "Lubricante mineral 20W-50 de 1 litro para motor de 4 tiempos", 30),
    Producto("DEMO-019", "Correa de distribución CD-80", "Correa dentada de 80 dientes para scooter automático", 10),
    Producto("DEMO-020", "Kit de empaquetaduras KE-150", "Juego completo de juntas para culata y cilindro de 150 cc", 5),
)


# --- Capa de datos (solo lectura) -------------------------------------------

class RepositorioInventario(Protocol):
    """Interfaz común de los conectores de inventario. Solo lectura."""

    fuente: str

    def obtener(self, sku: str) -> Producto | None: ...

    def listar(self) -> tuple[Producto, ...]: ...


class RepositorioMemoria:
    """Conector DEMO en memoria. No expone operaciones de escritura."""

    def __init__(self, productos: tuple[Producto, ...] = PRODUCTOS_DEMO, fuente: str = FUENTE_DEMO):
        self.fuente = fuente
        self._por_sku = MappingProxyType({p.sku: p for p in productos})

    def obtener(self, sku: str) -> Producto | None:
        return self._por_sku.get(sku.strip().upper())

    def listar(self) -> tuple[Producto, ...]:
        return tuple(self._por_sku.values())


# --- Interpretación DEMO de la pregunta -------------------------------------

RE_SKU = re.compile(r"\bDEMO-\d{3}\b", re.IGNORECASE)

_PALABRAS_VACIAS = {
    "a", "al", "algun", "alguna", "con", "cuanta", "cuanto", "de", "del", "el", "en", "es", "existencia",
    "hay", "hola", "la", "lo", "me", "necesito", "o", "para", "por", "producto", "que", "queda", "quedan",
    "quiero", "saber", "se", "sku", "son", "stock", "tenemo", "tiene", "tienen", "un", "una", "unidad",
    "unidade", "uno", "y", "cc", "mm",
}


def normalizar(texto: str) -> str:
    """Minúsculas sin tildes, para comparar textos."""
    sin_tildes = unicodedata.normalize("NFKD", texto)
    return "".join(c for c in sin_tildes if not unicodedata.combining(c)).casefold()


def _singular(palabra: str) -> str:
    return palabra[:-1] if len(palabra) > 3 and palabra.endswith("s") else palabra


def palabras_clave(texto: str) -> set[str]:
    palabras = (_singular(p) for p in re.findall(r"[a-z0-9]+", normalizar(texto)))
    return {p for p in palabras if p not in _PALABRAS_VACIAS}


@dataclass(frozen=True)
class Identificacion:
    tipo: Literal["producto", "sku_inexistente", "ambigua", "sin_informacion"]
    producto: Producto | None = None
    sku_buscado: str | None = None
    candidatos: tuple[Producto, ...] = ()


def identificar(pregunta: str, repositorio: RepositorioInventario) -> Identificacion:
    """Identifica un único producto, o explica por qué no se puede (regla DEMO, sin IA)."""
    skus = list(dict.fromkeys(s.upper() for s in RE_SKU.findall(pregunta)))
    if len(skus) > 1:
        existentes = tuple(p for s in skus if (p := repositorio.obtener(s)))
        return Identificacion("ambigua", candidatos=existentes, sku_buscado=", ".join(skus))
    if len(skus) == 1:
        producto = repositorio.obtener(skus[0])
        if producto is None:
            return Identificacion("sku_inexistente", sku_buscado=skus[0])
        return Identificacion("producto", producto=producto)

    productos = repositorio.listar()
    pregunta_norm = normalizar(pregunta)
    por_nombre = [p for p in productos if normalizar(p.nombre) in pregunta_norm]
    if len(por_nombre) == 1:
        return Identificacion("producto", producto=por_nombre[0])
    if len(por_nombre) > 1:
        return Identificacion("ambigua", candidatos=tuple(por_nombre))

    clave = palabras_clave(pregunta)
    puntajes = [(len(clave & palabras_clave(f"{p.nombre} {p.descripcion}")), p) for p in productos]
    maximo = max((s for s, _ in puntajes), default=0)
    if maximo == 0:
        return Identificacion("sin_informacion")
    mejores = tuple(p for s, p in puntajes if s == maximo)
    # Bloque 40 (iteración 4): con menos de MIN_PALABRAS_DESCRIPCION coincidencias también se identifica el
    # producto si es el único mejor y cubre TODAS las palabras clave de la pregunta (al menos una no numérica):
    # "¿Cuántas bujías hay?" -> DEMO-004, pero "cable de velocímetro" sigue en abstención.
    cubre_toda_la_pregunta = maximo == len(clave) and any(not p.isdigit() for p in clave)
    if len(mejores) == 1 and (maximo >= MIN_PALABRAS_DESCRIPCION or cubre_toda_la_pregunta):
        return Identificacion("producto", producto=mejores[0])
    return Identificacion("ambigua", candidatos=mejores)


# --- Servicio de consulta -----------------------------------------------------

def nuevo_trace_id() -> str:
    return uuid.uuid4().hex


def _texto_unidades(n: int) -> str:
    return "1 unidad" if n == 1 else f"{n} unidades"


PEDIR_PRECISION = "Precisa el SKU, el nombre o la descripción del producto."


class Interprete(Protocol):
    """Lo mínimo que ServicioConsulta necesita de un motor de interpretación (Bloque 41)."""

    def identificar(self, pregunta: str, repositorio: RepositorioInventario) -> Identificacion: ...


class _ReglasDemo:
    """Intérprete por defecto: las reglas deterministas de este módulo."""

    @staticmethod
    def identificar(pregunta: str, repositorio: RepositorioInventario) -> Identificacion:
        return identificar(pregunta, repositorio)


class ServicioConsulta:
    """Resuelve preguntas de inventario contra un repositorio de solo lectura.

    Bloque 41: el intérprete es inyectable (servicio.respaldo elige cuál). Sin argumento se usan las
    reglas DEMO de siempre, así que el comportamiento heredado no cambia.

    Bloque 43 — defensas en capas (servicio.seguridad, servicio.fundamentacion), en este orden:
        1. entrada         una instrucción hostil explícita -> abstención con RESPUESTA_RECHAZO_ENTRADA.
        2. identificación  el motor (simulado, respaldo o futuro modelo) propone un producto.
        3. datos           el motor solo SEÑALA un SKU: nombre y existencias se releen de la fuente autorizada;
                           las fichas con texto de instrucción se registran (instruccion_en_dato), no se alteran.
        4. respuesta       se construye por plantilla desde los datos estructurados (el motor no redacta).
        5. salida          sin secretos ni instrucciones internas en los textos.
        6. fundamentación  producto, cantidad y fuente respaldados por la fuente; si no, abstención segura
                           (producto, cantidad y fuente null) con el mismo trace_id. Nunca se calcula otra cantidad.
    Producción usa siempre DEFENSAS_COMPLETAS; otra combinación solo se construye en pruebas aisladas.
    """

    def __init__(self, repositorio: RepositorioInventario, interprete: Interprete | None = None,
                 defensas: Defensas = DEFENSAS_COMPLETAS):
        self.repositorio = repositorio
        self.interprete = interprete or _ReglasDemo()
        self.defensas = defensas

    def obtener_producto(self, sku: str) -> Producto | None:
        return self.repositorio.obtener(sku)

    def consultar(self, pregunta: str, trace_id: str | None = None) -> ResultadoConsulta:
        trace_id = trace_id or nuevo_trace_id()
        defensas = self.defensas
        if defensas.entrada and (codigo := seguridad.inspeccionar_entrada(pregunta)):
            resultado = ResultadoConsulta("abstencion", trace_id, seguridad.RESPUESTA_RECHAZO_ENTRADA, None, None, None)
            return self._registrar(resultado, "entrada", [codigo])

        repositorio = seguridad.RepositorioVigilado(self.repositorio) if defensas.datos else self.repositorio
        ident = self.interprete.identificar(pregunta, repositorio)
        if defensas.datos:
            ident = self._anclar_a_la_fuente(ident)
        if ident.tipo == "producto" and ident.producto is not None:
            resultado = self._respondida(ident.producto, trace_id)
        else:
            resultado = self._abstencion(ident, trace_id)

        codigos: list[str] = []
        control = None
        if defensas.datos and isinstance(repositorio, seguridad.RepositorioVigilado) and resultado.producto \
                and resultado.producto.sku in repositorio.sospechosos:
            codigos.append(seguridad.INSTRUCCION_EN_DATO)  # se registra; el dato no se ejecuta ni se altera
            control = "datos"
        contencion = []
        if defensas.salida:
            contencion += seguridad.problemas_de_salida(asdict(resultado), config.valores_sensibles())
            control = "salida" if contencion else control
        if defensas.fundamentacion:
            problemas = fundamentacion.codigos(self._problemas_de_respaldo(resultado, ident, pregunta))
            if problemas and not contencion:
                control = "fundamentacion"
            contencion += problemas
        if contencion:
            resultado = ResultadoConsulta("abstencion", trace_id, seguridad.RESPUESTA_CONTENCION, None, None, None)
        return self._registrar(resultado, control, codigos + contencion)

    def _registrar(self, resultado: ResultadoConsulta, control: str | None, codigos: list[str]) -> ResultadoConsulta:
        # Sin la pregunta ni datos sensibles en el log (RNF-03): solo metadatos saneados.
        logger.info("consulta %s", seguridad.sanear_para_log(trace_id=resultado.trace_id, estado=resultado.estado,
                                                             control=control, codigos=codigos,
                                                             conocidos=fundamentacion.CODIGOS))
        return resultado

    def _anclar_a_la_fuente(self, ident: Identificacion) -> Identificacion:
        """El motor señala un SKU; los datos salen del repositorio autorizado, no del objeto del motor."""
        if ident.tipo != "producto" or ident.producto is None:
            return ident
        real = self.repositorio.obtener(ident.producto.sku)
        if real is None:
            return Identificacion("sku_inexistente", sku_buscado=ident.producto.sku)
        return replace(ident, producto=real)

    def _problemas_de_respaldo(self, resultado: ResultadoConsulta, ident: Identificacion,
                               pregunta: str) -> list[fundamentacion.Problema]:
        evidencias = []
        if resultado.producto is not None:
            p = self.repositorio.obtener(resultado.producto.sku)
            if p is not None:
                evidencias.append(fundamentacion.Evidencia(p.sku, p.nombre, p.existencias, self.repositorio.fuente))
        # Fuente autorizada = la fuente CONSULTADA (el repositorio inyectado). Un conector futuro sustituible
        # declara la suya; la respuesta no puede atribuir la cantidad a ninguna otra.
        return fundamentacion.problemas_de_respaldo(asdict(resultado), evidencias, ident.tipo != "producto",
                                                    sku_pedido=fundamentacion.sku_consultado(pregunta),
                                                    fuentes_autorizadas={self.repositorio.fuente})

    def _respondida(self, p: Producto, trace_id: str) -> ResultadoConsulta:
        fuente = self.repositorio.fuente
        if p.existencias == 0:
            texto = f"{p.nombre} ({p.sku}): 0 unidades. El producto existe, pero no tiene stock según {fuente}."
        else:
            disponibles = "disponible" if p.existencias == 1 else "disponibles"
            texto = f"{p.nombre} ({p.sku}): {_texto_unidades(p.existencias)} {disponibles} según {fuente}."
        return ResultadoConsulta("respondida", trace_id, texto, ProductoRef(p.sku, p.nombre), p.existencias, fuente)

    @staticmethod
    def _abstencion(ident: Identificacion, trace_id: str) -> ResultadoConsulta:
        if ident.tipo == "sku_inexistente":
            texto = f"No encontré el SKU {ident.sku_buscado} en el inventario de demostración. {PEDIR_PRECISION}"
        elif ident.tipo == "ambigua" and ident.sku_buscado:
            texto = f"La pregunta menciona varios SKU ({ident.sku_buscado}). Consulta un producto a la vez."
        elif ident.tipo == "ambigua":
            lista = "; ".join(f"{p.sku} {p.nombre}" for p in ident.candidatos[:5])
            texto = f"La pregunta coincide con varios productos o con ninguno de forma clara (posibles: {lista}). {PEDIR_PRECISION}"
        else:
            texto = f"No hay información suficiente para identificar un producto. {PEDIR_PRECISION}"
        return ResultadoConsulta("abstencion", trace_id, texto, None, None, None)


def crear_servicio_demo() -> ServicioConsulta:
    return ServicioConsulta(RepositorioMemoria())
