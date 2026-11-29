"""Contratos Pydantic del servicio StockIA (capa de contratos).

Los nombres de campo siguen el "Contrato observable de POST /consulta" de la
sección 4 de docs/ficha_diseno_funcional.md (criterios CA-01 a CA-19):
estado, trace_id, respuesta, producto, cantidad y fuente.

Extensión documentada del Bloque 35: el valor de estado "error_interno" (HTTP 500)
distingue un fallo inesperado. La ficha no lo prohíbe ni lo exige; no añade campos.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

MAX_LARGO_PREGUNTA = 500  # CA-03: una pregunta de 501 caracteres se rechaza.

EstadoConsulta = Literal["respondida", "abstencion", "error_validacion", "error_interno"]

TextoPregunta = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_LARGO_PREGUNTA),
]


class PeticionConsulta(BaseModel):
    """Pregunta de inventario en lenguaje natural."""

    pregunta: TextoPregunta = Field(
        description=(
            "Pregunta sobre el inventario de demostración. Puede incluir un SKU (DEMO-NNN), "
            f"el nombre o la descripción de un producto. Entre 1 y {MAX_LARGO_PREGUNTA} caracteres "
            "tras quitar espacios en los extremos."
        ),
        examples=["¿Cuántas unidades hay del SKU DEMO-001?"],
    )

    model_config = ConfigDict(
        json_schema_extra={"examples": [{"pregunta": "¿Cuántas unidades hay del SKU DEMO-001?"}]}
    )


class ProductoResumen(BaseModel):
    """Producto identificado por la consulta."""

    sku: str = Field(description="SKU del producto en el inventario de demostración.", examples=["DEMO-001"])
    nombre: str = Field(description="Nombre comercial del producto.", examples=["Filtro de aceite FA-150"])


class RespuestaConsulta(BaseModel):
    """Resultado de una consulta: respuesta con producto, cantidad y fuente, o abstención explícita."""

    estado: EstadoConsulta = Field(
        description=(
            "Resultado de la consulta: 'respondida' (producto identificado y cantidad leída de la fuente), "
            "'abstencion' (no hay información suficiente o el producto no existe), "
            "'error_validacion' (la petición no cumple el esquema, HTTP 422) o "
            "'error_interno' (fallo inesperado, HTTP 500)."
        ),
        examples=["respondida"],
    )
    trace_id: str = Field(
        min_length=1,
        description="Identificador de seguimiento único de la consulta, para trazabilidad y logs.",
        examples=["3f2c9a1e8b7d4c6f9e0a1b2c3d4e5f60"],
    )
    respuesta: str = Field(
        description="Texto para la vendedora. En una abstención explica qué falta; nunca incluye cantidades inventadas.",
        examples=["Filtro de aceite FA-150 (DEMO-001): 12 unidades disponibles según inventario_simulado."],
    )
    producto: ProductoResumen | None = Field(
        description="Producto identificado, o null si no se identificó un único producto.",
        examples=[{"sku": "DEMO-001", "nombre": "Filtro de aceite FA-150"}],
    )
    cantidad: int | None = Field(
        ge=0,
        description=(
            "Existencias leídas de la fuente. 0 significa producto existente sin stock; "
            "null significa que no hay cantidad que informar (abstención o error)."
        ),
        examples=[12],
    )
    fuente: str | None = Field(
        description="Identificador del origen de la cantidad, o null cuando no se informa cantidad.",
        examples=["inventario_simulado"],
    )

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "estado": "respondida",
                    "trace_id": "3f2c9a1e8b7d4c6f9e0a1b2c3d4e5f60",
                    "respuesta": "Filtro de aceite FA-150 (DEMO-001): 12 unidades disponibles según inventario_simulado.",
                    "producto": {"sku": "DEMO-001", "nombre": "Filtro de aceite FA-150"},
                    "cantidad": 12,
                    "fuente": "inventario_simulado",
                },
                {
                    "estado": "abstencion",
                    "trace_id": "9b8a7c6d5e4f40312a1b0c9d8e7f6a5b",
                    "respuesta": "No encontré el SKU DEMO-999 en el inventario de demostración.",
                    "producto": None,
                    "cantidad": None,
                    "fuente": None,
                },
            ]
        }
    )


class RespuestaSalud(BaseModel):
    """Estado técnico del servicio. No requiere claves de IA ni credenciales."""

    estado: Literal["ok"] = Field(description="'ok' si el servicio puede atender peticiones.", examples=["ok"])
    servicio: Literal["StockIA"] = Field(description="Nombre del servicio.", examples=["StockIA"])
    version: str = Field(description="Versión de la API.", examples=["0.1.0"])
    modo: Literal["DEMO"] = Field(
        description="'DEMO': el servicio usa solo el inventario simulado con datos ficticios.", examples=["DEMO"]
    )


class ProductoDetalle(BaseModel):
    """Ficha de un producto ficticio del inventario de demostración (extensión técnica de prueba)."""

    sku: str = Field(description="SKU del producto.", examples=["DEMO-002"])
    nombre: str = Field(description="Nombre comercial del producto.", examples=["Pastillas de freno delanteras PF-110"])
    descripcion: str = Field(
        description="Descripción del producto.", examples=["Juego de pastillas orgánicas para freno de disco delantero"]
    )
    cantidad: int = Field(ge=0, description="Existencias en la fuente; 0 significa sin stock.", examples=[0])
    fuente: str = Field(description="Identificador del origen de la cantidad.", examples=["inventario_simulado"])


class ErrorDetalle(BaseModel):
    """Error de una ruta auxiliar."""

    detalle: str = Field(
        description="Motivo del error, sin datos sensibles.",
        examples=["No existe el SKU DEMO-999 en el inventario de demostración."],
    )
