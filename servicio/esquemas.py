"""Contratos Pydantic del servicio StockIA (capa de contratos).

Los nombres de campo siguen el "Contrato observable de POST /consulta" de la
sección 4 de docs/ficha_diseno_funcional.md (criterios CA-01 a CA-19):
estado, trace_id, respuesta, producto, cantidad y fuente.

Extensión documentada del Bloque 35: el valor de estado "error_interno" (HTTP 500)
distingue un fallo inesperado. La ficha no lo prohíbe ni lo exige; no añade campos.

Bloque 36: contrato común de error (CampoInvalido, RespuestaError) con `codigo`, `mensaje`
y `campos` opcional. En POST /consulta los errores 422/500 usan ErrorConsulta, que conserva
los 6 campos de la ficha (CA-02, CA-03, CA-19) y añade los 3 campos del contrato común.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

# Bloque 36. La ficha (CA-02, CA-03) solo fija que "" y 501 caracteres se rechacen; no fija un mínimo.
# Se adopta el mínimo de 3 del material del curso: ninguna pregunta de 1-2 caracteres puede contener
# un SKU (DEMO-NNN), un nombre ni dos palabras de una descripción, así que antes solo producía abstención.
MIN_LARGO_PREGUNTA = 3
MAX_LARGO_PREGUNTA = 500  # CA-03: una pregunta de 501 caracteres se rechaza.

# Identificador DEMO de GET /productos/{sku}: "DEMO-" y 3 dígitos, sin distinguir mayúsculas
# (la lógica ya normalizaba "demo-002" a "DEMO-002" en el Bloque 35).
PATRON_SKU_DEMO = r"^[Dd][Ee][Mm][Oo]-\d{3}$"

# Bloque 41: "no_disponible" / "servicio_no_disponible" (HTTP 503) cuando el motor solicitado no está
# disponible y no hay respaldo autorizado. Extienden el contrato común sin añadir campos a las respuestas 200.
EstadoConsulta = Literal["respondida", "abstencion", "error_validacion", "error_interno", "no_disponible"]
CodigoError = Literal["entrada_invalida", "no_encontrado", "metodo_no_permitido", "error_interno",
                      "servicio_no_disponible"]
MotorSolicitado = Literal["simulado", "real", "invalido"]
MotorActivo = Literal["simulado", "real", "respaldo", "ninguno"]

TextoPregunta = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=MIN_LARGO_PREGUNTA, max_length=MAX_LARGO_PREGUNTA),
]


class PeticionConsulta(BaseModel):
    """Pregunta de inventario en lenguaje natural."""

    pregunta: TextoPregunta = Field(
        description=(
            "Pregunta sobre el inventario de demostración. Puede incluir un SKU (DEMO-NNN), "
            f"el nombre o la descripción de un producto. Entre {MIN_LARGO_PREGUNTA} y {MAX_LARGO_PREGUNTA} "
            "caracteres tras quitar espacios en los extremos."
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
            "'error_validacion' (la petición no cumple el esquema, HTTP 422), "
            "'error_interno' (fallo inesperado, HTTP 500) o "
            "'no_disponible' (el motor solicitado no está disponible y no hay respaldo autorizado, HTTP 503)."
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


class EstadoMotorSalud(BaseModel):
    """Motor de interpretación en uso (Bloque 41). Información no sensible: nunca incluye la clave."""

    solicitado: MotorSolicitado = Field(
        description="Modo pedido en la variable MODELO: 'simulado' (por defecto), 'real' o 'invalido' (no reconocido).",
        examples=["simulado"],
    )
    activo: MotorActivo = Field(
        description=(
            "Motor que atiende realmente: 'simulado' (reglas DEMO), 'respaldo' (reglas DEMO que SUSTITUYEN al modelo "
            "real por autorización explícita), 'real' o 'ninguno' (no disponible: HTTP 503)."
        ),
        examples=["simulado"],
    )
    respaldo_permitido: bool = Field(description="PERMITIR_RESPALDO=1. Falso por defecto.", examples=[False])
    respaldo_en_uso: bool = Field(description="Verdadero solo si el motor activo es 'respaldo'.", examples=[False])
    integracion_disponible: bool = Field(
        description=(
            "Si la integración SOLICITADA está disponible. Con 'real' es falso: el cliente de Gemini no está "
            "implementado, aunque GEMINI_API_KEY esté configurada."
        ),
        examples=[True],
    )


class RespuestaSalud(BaseModel):
    """Estado técnico del servicio. No requiere claves de IA ni credenciales."""

    estado: Literal["ok"] = Field(description="'ok' si el servicio puede atender peticiones.", examples=["ok"])
    servicio: Literal["StockIA"] = Field(description="Nombre del servicio.", examples=["StockIA"])
    version: str = Field(description="Versión de la API.", examples=["0.2.0"])
    modo: Literal["DEMO"] = Field(
        description="'DEMO': el servicio usa solo el inventario simulado con datos ficticios.", examples=["DEMO"]
    )
    # Bloque 38: información de configuración NO sensible. Nunca se devuelve el valor de la clave.
    entorno: str = Field(
        description="Entorno de ejecución (variable ENTORNO; 'desarrollo' por defecto, 'desconocido' si no se reconoce).",
        examples=["desarrollo"],
    )
    modelo: Literal["configurado", "sin clave"] = Field(
        description=(
            "'configurado' si GEMINI_API_KEY tiene un valor no vacío; 'sin clave' si no. 'configurado' NO significa "
            "que la clave sea válida ni que Gemini responda: no se valida ni se conecta en este bloque."
        ),
        examples=["sin clave"],
    )
    motor: EstadoMotorSalud = Field(
        description="Motor de interpretación solicitado y activo (Bloque 41).",
        examples=[{"solicitado": "simulado", "activo": "simulado", "respaldo_permitido": False,
                   "respaldo_en_uso": False, "integracion_disponible": True}],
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


# --- Contrato común de error (Bloque 36) ---------------------------------------

class CampoInvalido(BaseModel):
    """Campo de la petición que no cumple el formato. Nunca incluye el valor recibido."""

    campo: str = Field(
        description="Nombre del campo o parte de la petición: 'pregunta', 'sku' o 'cuerpo'.",
        examples=["pregunta"],
    )
    problema: str = Field(
        description="Problema detectado, con un texto estable que no repite el valor recibido.",
        examples=["La pregunta no cumple la longitud permitida."],
    )


class RespuestaError(BaseModel):
    """Contrato común de error: código estable, mensaje comprensible y campos inválidos si corresponde."""

    codigo: CodigoError = Field(
        description=(
            "Código estable para consumidores automatizados: 'entrada_invalida' (422), "
            "'no_encontrado' (404), 'metodo_no_permitido' (405), 'error_interno' (500) o "
            "'servicio_no_disponible' (503)."
        ),
        examples=["entrada_invalida"],
    )
    mensaje: str = Field(
        description="Mensaje comprensible y estable. No incluye valores recibidos, trazas ni rutas internas.",
        examples=["La petición no cumple el formato esperado."],
    )
    campos: list[CampoInvalido] | None = Field(
        default=None,
        description="Campos inválidos (solo en errores 422). Se omite cuando no corresponde.",
        examples=[[{"campo": "pregunta", "problema": "La pregunta no cumple la longitud permitida."}]],
    )

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {"codigo": "entrada_invalida", "mensaje": "La petición no cumple el formato esperado.",
                 "campos": [{"campo": "sku", "problema": "El SKU debe tener el formato DEMO-NNN."}]},
                {"codigo": "no_encontrado", "mensaje": "No existe ese SKU en el inventario de demostración."},
                {"codigo": "error_interno", "mensaje": "Ocurrió un error inesperado."},
            ]
        }
    )


class ErrorConsulta(RespuestaConsulta):
    """Error de POST /consulta (422 o 500).

    Conserva los 6 campos del contrato de la ficha (estado 'error_validacion' o 'error_interno',
    trace_id, cantidad null; CA-02, CA-03, CA-19) y añade el contrato común: codigo, mensaje y campos.
    """

    codigo: CodigoError = Field(
        description="Código estable: 'entrada_invalida' (422) o 'error_interno' (500).",
        examples=["entrada_invalida"],
    )
    mensaje: str = Field(
        description="Mensaje comprensible y estable, sin valores recibidos ni detalles internos.",
        examples=["La petición no cumple el formato esperado."],
    )
    campos: list[CampoInvalido] | None = Field(
        default=None,
        description="Campos inválidos (solo en errores 422). Se omite cuando no corresponde.",
        examples=[[{"campo": "pregunta", "problema": "La pregunta no cumple la longitud permitida."}]],
    )

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "estado": "error_validacion",
                    "trace_id": "5a1d2c3b4e5f46a7b8c9d0e1f2a3b4c5",
                    "respuesta": "Petición inválida: la pregunta no cumple la longitud permitida.",
                    "producto": None, "cantidad": None, "fuente": None,
                    "codigo": "entrada_invalida",
                    "mensaje": "La petición no cumple el formato esperado.",
                    "campos": [{"campo": "pregunta", "problema": "La pregunta no cumple la longitud permitida."}],
                },
                {
                    "estado": "error_interno",
                    "trace_id": "0f1e2d3c4b5a49687766554433221100",
                    "respuesta": "Ocurrió un error interno al procesar la consulta. Reporta el trace_id.",
                    "producto": None, "cantidad": None, "fuente": None,
                    "codigo": "error_interno",
                    "mensaje": "Ocurrió un error inesperado.",
                },
            ]
        }
    )


class ErrorSalud(RespuestaError):
    """GET /salud cuando el motor solicitado no está disponible y no hay respaldo autorizado (HTTP 503, Bloque 41).

    Contrato común de error (codigo 'servicio_no_disponible', mensaje fijo) más el bloque `motor`, para que el
    operador vea qué se pidió y por qué no se sustituyó. Nunca incluye valores de configuración sensibles.
    """

    motor: EstadoMotorSalud = Field(
        description="Motor solicitado; 'activo' es 'ninguno'.",
        examples=[{"solicitado": "real", "activo": "ninguno", "respaldo_permitido": False,
                   "respaldo_en_uso": False, "integracion_disponible": False}],
    )

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {"codigo": "servicio_no_disponible",
                 "mensaje": "El motor de interpretación solicitado no está disponible y el respaldo no está permitido.",
                 "motor": {"solicitado": "real", "activo": "ninguno", "respaldo_permitido": False,
                           "respaldo_en_uso": False, "integracion_disponible": False}},
            ]
        }
    )
