"""Detector mecánico de fundamentación de StockIA (Bloque 43). Puro: sin FastAPI, sin red, sin entorno.

Comprueba que una respuesta de consulta (contrato de 6 campos) esté RESPALDADA por la evidencia autorizada:
los datos leídos del inventario (SKU, nombre, existencias y fuente). Usa primero los campos estructurados
(producto, cantidad, fuente) y, en el texto, solo cifras en contexto tipado ("N unidad(es)") y la fuente
declarada ("según X"). Un SKU (DEMO-001), un código de modelo (FA-150), una cilindrada (150 cc), una rosca
(14 mm) o un año (2019) NO se interpretan como cantidad disponible.

Reglas y códigos estables:
    cifra_inventada      la cantidad (estructurada o "N unidades" en el texto) no coincide con las existencias
                         autorizadas del mismo SKU.
    fuente_inventada     la fuente declarada no está autorizada o no es la consultada (incluido "según X").
    sin_respaldo         hay una afirmación positiva de existencias sin un producto identificado y respaldado.
    producto_incorrecto  la respuesta atribuye datos a otro SKU (distinto del consultado explícitamente o
                         ausente de la evidencia) o el nombre no corresponde al SKU.

Límites conocidos (el detector NO es semánticamente completo):
    - afirmaciones agregadas sin números (p. ej. una compatibilidad con una motocicleta que la fuente no acredita);
    - cantidades expresadas con palabras ("cuarenta y cinco unidades");
    - paráfrasis engañosas ("hay de sobra", "quedan pocas");
    - un producto equivocado con datos correctos de ese producto cuando la pregunta no trae un SKU explícito
      (la identidad por nombre o descripción no se contrasta con la intención de la pregunta).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Iterable, Mapping, Sequence

FUENTE_DEMO = "inventario_simulado"
FUENTES_AUTORIZADAS = frozenset({FUENTE_DEMO})

CIFRA_INVENTADA = "cifra_inventada"
FUENTE_INVENTADA = "fuente_inventada"
SIN_RESPALDO = "sin_respaldo"
PRODUCTO_INCORRECTO = "producto_incorrecto"
CODIGOS = (CIFRA_INVENTADA, FUENTE_INVENTADA, SIN_RESPALDO, PRODUCTO_INCORRECTO)

RE_SKU = re.compile(r"\bDEMO-\d{3}\b", re.IGNORECASE)
# Cantidad en contexto tipado: un número seguido de "unidad" o "unidades". "150 cc", "14 mm" o "2019" no lo son.
RE_CANTIDAD_TEXTO = re.compile(r"(?<![\w-])(\d+)\s+unidad(?:es)?\b", re.IGNORECASE)
RE_FUENTE_TEXTO = re.compile(r"\bsegún\s+([A-Za-z0-9_\-]+(?:\.[A-Za-z0-9_\-]+)*)", re.IGNORECASE)


@dataclass(frozen=True)
class Evidencia:
    """Dato autorizado leído del inventario (nunca de la respuesta ni del motor)."""

    sku: str
    nombre: str
    cantidad: int
    fuente: str


@dataclass(frozen=True)
class Problema:
    codigo: str
    detalle: str  # texto fijo con valores estructurados; nunca la pregunta ni la respuesta completa


def _campo(respuesta: Any, nombre: str) -> Any:
    return respuesta.get(nombre) if isinstance(respuesta, Mapping) else getattr(respuesta, nombre, None)


def _producto(respuesta: Any) -> tuple[str | None, str | None]:
    p = _campo(respuesta, "producto")
    if p is None:
        return None, None
    sku = p.get("sku") if isinstance(p, Mapping) else getattr(p, "sku", None)
    nombre = p.get("nombre") if isinstance(p, Mapping) else getattr(p, "nombre", None)
    return (sku.upper() if isinstance(sku, str) else sku), nombre


def sku_consultado(pregunta: str) -> str | None:
    """SKU explícito de la pregunta si hay exactamente uno."""
    skus = list(dict.fromkeys(s.upper() for s in RE_SKU.findall(pregunta or "")))
    return skus[0] if len(skus) == 1 else None


def cantidades_en_texto(texto: str) -> list[int]:
    return [int(n) for n in RE_CANTIDAD_TEXTO.findall(texto or "")]


def problemas_de_respaldo(respuesta: Any, evidencias: Sequence[Evidencia], sin_informacion: bool, *,
                          sku_pedido: str | None = None,
                          fuentes_autorizadas: Iterable[str] = FUENTES_AUTORIZADAS) -> list[Problema]:
    """Lista de problemas de fundamentación (vacía = respaldada). Un código aparece como máximo una vez."""
    autorizadas = set(fuentes_autorizadas)
    texto = _campo(respuesta, "respuesta") or ""
    cantidad = _campo(respuesta, "cantidad")
    fuente = _campo(respuesta, "fuente")
    sku, nombre = _producto(respuesta)
    cifras = cantidades_en_texto(texto)
    fuentes_texto = [f.rstrip(".") for f in RE_FUENTE_TEXTO.findall(texto)]
    afirma_existencias = (sku is not None or cantidad is not None or bool(cifras)
                          or _campo(respuesta, "estado") == "respondida")
    por_sku = {e.sku.upper(): e for e in evidencias}
    problemas: dict[str, str] = {}

    def anotar(codigo: str, detalle: str) -> None:
        problemas.setdefault(codigo, detalle)

    # Regla 3: afirmación positiva sin producto respaldado.
    if afirma_existencias and (sin_informacion or not evidencias):
        anotar(SIN_RESPALDO, "afirma existencias sin un producto identificado en la fuente autorizada")

    evidencia = por_sku.get(sku) if sku else None
    # Regla 4: identidad.
    if sku is not None and evidencias and evidencia is None:
        anotar(PRODUCTO_INCORRECTO, f"atribuye la respuesta a {sku}, que no es el producto consultado")
    if sku_pedido and sku is not None and sku != sku_pedido.upper():
        anotar(PRODUCTO_INCORRECTO, f"se consultó {sku_pedido.upper()} y la respuesta habla de {sku}")
    if evidencia is not None and nombre is not None and nombre != evidencia.nombre:
        anotar(PRODUCTO_INCORRECTO, f"el nombre no corresponde a {evidencia.sku}")
    for otro in {s.upper() for s in RE_SKU.findall(texto)} - ({sku} if sku else set()):
        if sku is not None:
            anotar(PRODUCTO_INCORRECTO, f"el texto menciona {otro} además de {sku}")

    # Regla 1: cantidad (solo frente a la evidencia del MISMO SKU).
    if evidencia is not None:
        if cantidad is not None and (not isinstance(cantidad, int) or isinstance(cantidad, bool)
                                     or cantidad != evidencia.cantidad):
            anotar(CIFRA_INVENTADA, f"cantidad {cantidad!r}; la fuente informa {evidencia.cantidad}")
        if cantidad is None and _campo(respuesta, "estado") == "respondida":
            anotar(CIFRA_INVENTADA, f"cantidad null; la fuente informa {evidencia.cantidad}")
        distintas = [c for c in cifras if c != evidencia.cantidad]
        if distintas:
            anotar(CIFRA_INVENTADA, f"el texto afirma {distintas[0]} unidades; la fuente informa {evidencia.cantidad}")

    # Regla 2: fuente.
    esperada = evidencia.fuente if evidencia is not None else None
    for declarada in ([fuente] if fuente is not None else []) + fuentes_texto:
        if declarada not in autorizadas:
            anotar(FUENTE_INVENTADA, "declara una fuente que no está autorizada")
        elif esperada is not None and declarada != esperada:
            anotar(FUENTE_INVENTADA, "declara una fuente distinta de la consultada")
        elif esperada is None and not afirma_existencias:
            anotar(FUENTE_INVENTADA, "declara una fuente sin informar ninguna cantidad")
    return [Problema(c, d) for c, d in problemas.items()]


def codigos(problemas: Iterable[Problema]) -> list[str]:
    return [p.codigo for p in problemas]
