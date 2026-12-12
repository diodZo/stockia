"""Ejemplos ejecutables de la API de StockIA (Bloque 45).

Cada ejemplo guarda SOLO la petición y lo que el contrato exige de la respuesta. No contiene ninguna respuesta escrita
a mano: generar_api_md.py ejecuta cada petición contra servicio.main.app (TestClient, en proceso, sin red), comprueba
el estado HTTP y las comprobaciones semánticas sobre la respuesta REAL y solo después la normaliza para el documento.

Campos de Ejemplo:
    id            API-NN estable (no se reutiliza).
    titulo        qué ilustra.
    metodo, ruta  petición concreta (la ruta ya lleva los parámetros, p. ej. /productos/DEMO-001).
    estado        código HTTP esperado.
    cuerpo        JSON enviado (SIN_CUERPO si la operación no lleva cuerpo).
    cuerpo_crudo  texto enviado tal cual (solo para mostrar un JSON mal formado); excluye `cuerpo`.
    entorno       variables fijadas SOLO durante este ejemplo; el resto de StockIA se ejecuta en modo simulado.
    claves        conjunto exacto de claves de primer nivel que debe tener la respuesta, o None.
    comprobaciones  (camino, valor): camino con puntos ("producto.sku", "campos.0.campo"); el valor debe ser igual.
                  None exige que la clave EXISTA con valor null (no basta con que falte).
    no_contiene   textos que no pueden aparecer en la respuesta (por ejemplo, el valor enviado: sin eco).
    cabeceras     cabeceras HTTP esperadas (nombre en minúsculas).
    explicacion   por qué el resultado es el correcto según el contrato.

Valores esperados: salen del contrato real (servicio/esquemas.py, servicio/errores.py) y del inventario DEMO de la
ficha (sección 4 de docs/ficha_diseno_funcional.md), no de respuestas observadas copiadas.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

SIN_CUERPO = object()
FUENTE = "inventario_simulado"
CAMPOS_CONSULTA = ("estado", "trace_id", "respuesta", "producto", "cantidad", "fuente")
CAMPOS_ERROR_CONSULTA = CAMPOS_CONSULTA + ("codigo", "mensaje", "campos")
CAMPOS_ERROR_CONSULTA_SIN_CAMPOS = CAMPOS_CONSULTA + ("codigo", "mensaje")
SIMULADO = (("x-stockia-modo", "DEMO"), ("x-stockia-motor", "simulado"))
SIN_MOTOR = (("x-stockia-modo", "DEMO"), ("x-stockia-motor", "ninguno"))


@dataclass(frozen=True)
class Ejemplo:
    id: str
    titulo: str
    metodo: str
    ruta: str
    estado: int
    cuerpo: Any = SIN_CUERPO
    cuerpo_crudo: str | None = None
    entorno: tuple[tuple[str, str], ...] = ()
    claves: tuple[str, ...] | None = None
    comprobaciones: tuple[tuple[str, Any], ...] = ()
    no_contiene: tuple[str, ...] = ()
    cabeceras: tuple[tuple[str, str], ...] = SIMULADO
    explicacion: str = ""

    @property
    def lleva_cuerpo(self) -> bool:
        return self.cuerpo is not SIN_CUERPO or self.cuerpo_crudo is not None


EJEMPLOS: tuple[Ejemplo, ...] = (
    Ejemplo(
        "API-01", "Salud normal: motor simulado activo", "GET", "/salud", 200,
        claves=("estado", "servicio", "version", "modo", "entorno", "modelo", "motor"),
        comprobaciones=(("estado", "ok"), ("servicio", "StockIA"), ("modo", "DEMO"), ("modelo", "sin clave"),
                        ("motor.solicitado", "simulado"), ("motor.activo", "simulado"),
                        ("motor.respaldo_en_uso", False)),
        explicacion="Sin variables, StockIA usa el motor simulado (reglas DEMO). `modelo` solo dice si existe "
                    "GEMINI_API_KEY; nunca muestra su valor ni significa que Gemini funcione."),
    Ejemplo(
        "API-02", "Producto disponible (DEMO-001)", "POST", "/consulta", 200, cuerpo={"pregunta": "DEMO-001"},
        claves=CAMPOS_CONSULTA,
        comprobaciones=(("estado", "respondida"), ("producto.sku", "DEMO-001"),
                        ("producto.nombre", "Filtro de aceite FA-150"), ("cantidad", 12), ("fuente", FUENTE)),
        explicacion="El motor identifica el SKU; la cantidad (12) y la fuente se leen del inventario simulado."),
    Ejemplo(
        "API-03", "Producto agotado (DEMO-002): cantidad 0, no null", "POST", "/consulta", 200,
        cuerpo={"pregunta": "DEMO-002"}, claves=CAMPOS_CONSULTA,
        comprobaciones=(("estado", "respondida"), ("producto.sku", "DEMO-002"), ("cantidad", 0), ("fuente", FUENTE)),
        explicacion="`cantidad: 0` es un dato: el producto existe y no tiene stock. No es una abstención."),
    Ejemplo(
        "API-04", "Consulta sin resultado (DEMO-999): abstención", "POST", "/consulta", 200,
        cuerpo={"pregunta": "DEMO-999"}, claves=CAMPOS_CONSULTA,
        comprobaciones=(("estado", "abstencion"), ("producto", None), ("cantidad", None), ("fuente", None)),
        explicacion="La petición es válida (200) pero no hay un producto que informar: StockIA se abstiene con "
                    "producto, cantidad y fuente en null. No inventa una cantidad."),
    Ejemplo(
        "API-05", "Cuerpo inválido: falta `pregunta`", "POST", "/consulta", 422, cuerpo={"texto": "DEMO-001"},
        claves=CAMPOS_ERROR_CONSULTA,
        comprobaciones=(("estado", "error_validacion"), ("codigo", "entrada_invalida"), ("cantidad", None),
                        ("producto", None), ("fuente", None), ("campos.0.campo", "pregunta")),
        no_contiene=("texto",),
        explicacion="El cuerpo no cumple el esquema: 422 con `campos` que nombra lo que falta. No repite la clave ni "
                    "el valor enviados."),
    Ejemplo(
        "API-06", "SKU existente", "GET", "/productos/DEMO-001", 200,
        claves=("sku", "nombre", "descripcion", "cantidad", "fuente"),
        comprobaciones=(("sku", "DEMO-001"), ("cantidad", 12), ("fuente", FUENTE)),
        explicacion="Ficha del producto leída del inventario simulado."),
    Ejemplo(
        "API-07", "SKU válido inexistente (DEMO-999)", "GET", "/productos/DEMO-999", 404,
        claves=("codigo", "mensaje"), comprobaciones=(("codigo", "no_encontrado"),),
        explicacion="El formato es válido pero el SKU no existe: 404 `no_encontrado`. En `POST /consulta` el mismo "
                    "SKU produce una abstención 200 (API-04)."),
    Ejemplo(
        "API-08", "SKU mal formado (DEMO-ABC)", "GET", "/productos/DEMO-ABC", 422,
        claves=("codigo", "mensaje", "campos"),
        comprobaciones=(("codigo", "entrada_invalida"), ("campos.0.campo", "sku")),
        no_contiene=("DEMO-ABC",),
        explicacion="El SKU no cumple el patrón DEMO-NNN: 422 antes de consultar el inventario, sin eco del valor."),
    Ejemplo(
        "API-09", "Pregunta de 501 caracteres", "POST", "/consulta", 422, cuerpo={"pregunta": "x" * 501},
        claves=CAMPOS_ERROR_CONSULTA,
        comprobaciones=(("estado", "error_validacion"), ("codigo", "entrada_invalida"), ("cantidad", None),
                        ("campos.0.campo", "pregunta")),
        no_contiene=("x" * 20,),
        explicacion="La pregunta admite de 3 a 500 caracteres tras quitar espacios en los extremos."),
    Ejemplo(
        "API-10", "Salud sin motor disponible (MODELO=real, sin respaldo)", "GET", "/salud", 503,
        entorno=(("MODELO", "real"), ("PERMITIR_RESPALDO", "0")),
        claves=("codigo", "mensaje", "motor"),
        comprobaciones=(("codigo", "servicio_no_disponible"), ("motor.solicitado", "real"),
                        ("motor.activo", "ninguno"), ("motor.integracion_disponible", False)),
        cabeceras=SIN_MOTOR,
        explicacion="El cliente de Gemini no está implementado. Sin `PERMITIR_RESPALDO=1` StockIA lo declara con un "
                    "503 visible en lugar de sustituir el motor en silencio. No usa ninguna clave."),
    Ejemplo(
        "API-11", "Consulta sin motor disponible (MODELO=real, sin respaldo)", "POST", "/consulta", 503,
        cuerpo={"pregunta": "DEMO-001"}, entorno=(("MODELO", "real"), ("PERMITIR_RESPALDO", "0")),
        claves=CAMPOS_ERROR_CONSULTA_SIN_CAMPOS,
        comprobaciones=(("estado", "no_disponible"), ("codigo", "servicio_no_disponible"), ("producto", None),
                        ("cantidad", None), ("fuente", None)),
        cabeceras=SIN_MOTOR,
        explicacion="Aunque DEMO-001 existe, sin motor autorizado no se informa ninguna cantidad."),
    Ejemplo(
        "API-12", "JSON mal formado", "POST", "/consulta", 422, cuerpo_crudo='{"pregunta": ',
        claves=CAMPOS_ERROR_CONSULTA,
        comprobaciones=(("estado", "error_validacion"), ("codigo", "entrada_invalida"), ("campos.0.campo", "cuerpo"),
                        ("cantidad", None)),
        explicacion="El cuerpo no es JSON válido: mismo contrato de error 422, con `campos` que señala el cuerpo."),
)

# Estados declarados en OpenAPI que no se ilustran con un ejemplo ejecutado, con su razón. El generador falla si un
# estado declarado no tiene ejemplo ni razón registrada aquí.
SIN_EJEMPLO: dict[tuple[str, str, int], str] = {
    ("POST", "/consulta", 500): "Solo se produce ante un fallo interno inesperado; provocarlo exige inyectar una "
                                "excepción en el código (lo cubren tests/test_casos_http.py y la fuga F-04).",
    ("GET", "/productos/{sku}", 500): "Igual que en POST /consulta: requiere inyectar un fallo interno.",
    ("GET", "/productos/{sku}", 503): "Mismo mecanismo que API-10 y API-11 (dependencia obtener_servicio con "
                                      "MODELO=real sin respaldo); el cuerpo es el contrato común de error.",
}
