"""Contratos internos explícitos entre componentes de StockIA (Bloque 39).

Los contratos PÚBLICOS de la API siguen en servicio/esquemas.py y no cambian. Este módulo añade
contratos mínimos para las interfaces INTERNAS que hasta ahora solo eran dataclasses sin validación:

    inventario  --Producto-->        búsqueda   --Identificacion-->   respuestas
    respuestas  --ResultadoConsulta--> adaptador HTTP (RespuestaConsulta)
    configuración --(entorno, modelo)--> GET /salud (RespuestaSalud)

Ninguna ruta usa estos modelos: no alteran el OpenAPI ni el comportamiento HTTP. Los usan las
pruebas parciales (tests/parciales/) y diagnostico.py para localizar el primer componente que
incumple su contrato.

Decisiones:
- Pydantic 2 (model_config, Field, model_validator); nada de la sintaxis de Pydantic 1.
- Modo ESTRICTO: un entero no se acepta como texto ("12"), una colección no se acepta como None.
  El esquema público, en modo laxo, convertiría "12" en 12 y ocultaría el defecto.
- extra="forbid": un campo renombrado o añadido se detecta.
- from_attributes=True: se validan directamente las dataclasses de servicio.logica.
- ContratoResultadoConsulta es SUBCLASE de RespuestaConsulta: todo resultado que cumple el contrato
  interno cumple también el esquema público (no son modelos incompatibles de la misma estructura).
- errores_de() describe los errores sin incluir los valores recibidos (pueden ser sensibles).

Campos y reglas:

    ContratoProducto           sku (obligatorio, "DEMO-NNN" en mayúsculas), nombre y descripcion
                               (obligatorios, no vacíos), existencias (obligatorio, int >= 0).
    ContratoProductoRef        sku, nombre (obligatorios).
    ContratoIdentificacion     tipo (obligatorio: producto | sku_inexistente | ambigua | sin_informacion);
                               producto (opcional, null salvo tipo producto); sku_buscado (opcional);
                               candidatos (tupla, vacía por defecto, nunca null).
                               Invariantes: producto <=> tipo "producto" (y entonces sin candidatos);
                               sku_inexistente exige sku_buscado; sin_informacion no tiene candidatos.
    ContratoResultadoConsulta  los 6 campos de la ficha; trace_id de 32 hexadecimales; cantidad int >= 0 o null.
                               Invariantes: "respondida" exige producto, cantidad y fuente; cualquier otro
                               estado exige los tres en null y una respuesta sin cantidades ("N unidades").
    ContratoConfiguracionPublica  entorno (uno de los admitidos o "desconocido"), modelo ("configurado" | "sin clave").
"""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from servicio.config import ENTORNOS_CONOCIDOS, ESTADO_CONFIGURADO, ESTADO_SIN_CLAVE
from servicio.esquemas import RespuestaConsulta

PATRON_SKU_INTERNO = r"^DEMO-\d{3}$"
PATRON_TRACE_ID = r"^[0-9a-f]{32}$"
RE_CANTIDAD_EN_TEXTO = re.compile(r"\d+\s+unidad", re.I)

TipoIdentificacion = Literal["producto", "sku_inexistente", "ambigua", "sin_informacion"]

_ESTRICTO = ConfigDict(strict=True, extra="forbid", from_attributes=True, frozen=True)


class ContratoProducto(BaseModel):
    """Producto que entrega el inventario (servicio.logica.Producto)."""

    model_config = _ESTRICTO

    sku: str = Field(pattern=PATRON_SKU_INTERNO)
    nombre: str = Field(min_length=1)
    descripcion: str = Field(min_length=1)
    existencias: int = Field(ge=0)


class ContratoProductoRef(BaseModel):
    """Referencia mínima a un producto dentro de un resultado (servicio.logica.ProductoRef)."""

    model_config = _ESTRICTO

    sku: str = Field(pattern=PATRON_SKU_INTERNO)
    nombre: str = Field(min_length=1)


class ContratoIdentificacion(BaseModel):
    """Salida de la búsqueda (servicio.logica.identificar) que consume ServicioConsulta."""

    model_config = _ESTRICTO

    tipo: TipoIdentificacion
    producto: ContratoProducto | None = None
    sku_buscado: str | None = None
    candidatos: tuple[ContratoProducto, ...] = ()

    @model_validator(mode="after")
    def _invariantes(self) -> ContratoIdentificacion:
        if self.tipo == "producto":
            if self.producto is None:
                raise ValueError("tipo 'producto' exige producto")
            if self.candidatos:
                raise ValueError("tipo 'producto' no admite candidatos")
        elif self.producto is not None:
            raise ValueError(f"tipo '{self.tipo}' no admite producto")
        if self.tipo == "sku_inexistente" and not (self.sku_buscado and re.fullmatch(PATRON_SKU_INTERNO, self.sku_buscado)):
            raise ValueError("tipo 'sku_inexistente' exige sku_buscado con formato DEMO-NNN")
        if self.tipo == "sin_informacion" and (self.candidatos or self.sku_buscado):
            raise ValueError("tipo 'sin_informacion' no admite candidatos ni sku_buscado")
        return self


class ContratoResultadoConsulta(RespuestaConsulta):
    """Salida de ServicioConsulta.consultar (servicio.logica.ResultadoConsulta), más estricta que el esquema público."""

    model_config = _ESTRICTO

    trace_id: str = Field(pattern=PATRON_TRACE_ID)
    respuesta: str = Field(min_length=1)
    producto: ContratoProductoRef | None
    cantidad: int | None = Field(ge=0)
    fuente: str | None = Field(min_length=1)

    @model_validator(mode="after")
    def _invariantes(self) -> ContratoResultadoConsulta:
        if self.estado == "respondida":
            faltan = [n for n in ("producto", "cantidad", "fuente") if getattr(self, n) is None]
            if faltan:
                raise ValueError(f"estado 'respondida' exige {', '.join(faltan)}")
        else:
            presentes = [n for n in ("producto", "cantidad", "fuente") if getattr(self, n) is not None]
            if presentes:
                raise ValueError(f"estado '{self.estado}' exige null en {', '.join(presentes)}")
            if RE_CANTIDAD_EN_TEXTO.search(self.respuesta):
                raise ValueError(f"estado '{self.estado}' no puede informar cantidades en la respuesta")
        return self


class ContratoConfiguracionPublica(BaseModel):
    """Información de configuración que puede salir por GET /salud (nunca valores secretos)."""

    model_config = _ESTRICTO

    entorno: Literal[(*ENTORNOS_CONOCIDOS, "desconocido")]  # type: ignore[valid-type]
    modelo: Literal[ESTADO_CONFIGURADO, ESTADO_SIN_CLAVE]  # type: ignore[valid-type]


def errores_de(contrato: type[BaseModel], valor: Any) -> list[str]:
    """Lista de incumplimientos de `valor` frente a `contrato`, SIN los valores recibidos.

    Lista vacía si cumple. Acepta dataclasses, objetos con atributos y diccionarios.
    """
    try:
        contrato.model_validate(valor, from_attributes=not isinstance(valor, dict))
    except ValidationError as exc:
        salida = []
        for e in exc.errors(include_input=False, include_url=False, include_context=False):
            lugar = ".".join(str(p) for p in e["loc"]) or "(objeto)"
            mensaje = e["msg"] if e["type"] == "value_error" else e["type"]
            salida.append(f"{lugar}: {mensaje}")
        return salida
    return []
