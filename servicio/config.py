"""Configuración de StockIA leída del entorno (Bloque 38).

Reglas:
- Lectura DIFERIDA: ninguna variable se lee al importar el módulo; cada función consulta
  os.environ en el momento de la llamada. Así un contenedor recreado con otro valor, o una
  prueba que cambia el entorno, ven el valor vigente.
- StockIA arranca y responde sin GEMINI_API_KEY (MODO DEMO). La clave es OPCIONAL.
- El valor de la clave nunca se devuelve por HTTP ni se registra en logs. Solo clave_modelo()
  lo entrega, y únicamente debe llamarla una operación autorizada que necesite el modelo
  (hito H3; en el Bloque 38 ninguna ruta la llama).
- modelo_configurado() == True significa solo que la variable existe y no está vacía:
  NO valida la clave ni comprueba la conexión con Gemini.
"""

from __future__ import annotations

import os

VARIABLE_CLAVE = "GEMINI_API_KEY"
VARIABLE_ENTORNO = "ENTORNO"
ENTORNO_POR_DEFECTO = "desarrollo"
# Valores admitidos para el informe de /salud. Cualquier otro valor se informa como "desconocido"
# para no reflejar por HTTP un texto arbitrario recibido del entorno.
ENTORNOS_CONOCIDOS = ("desarrollo", "pruebas", "demo", "produccion")

ESTADO_CONFIGURADO = "configurado"
ESTADO_SIN_CLAVE = "sin clave"


class ConfiguracionIncompleta(RuntimeError):
    """Falta una variable obligatoria para la operación solicitada. El mensaje nunca incluye valores."""


def entorno() -> str:
    """Nombre del entorno de ejecución (ENTORNO); 'desarrollo' si no está definido o está vacío."""
    valor = os.environ.get(VARIABLE_ENTORNO, "").strip().lower()
    if not valor:
        return ENTORNO_POR_DEFECTO
    return valor if valor in ENTORNOS_CONOCIDOS else "desconocido"


def modelo_configurado() -> bool:
    """True si GEMINI_API_KEY está definida con un valor no vacío. No valida la clave."""
    return bool(os.environ.get(VARIABLE_CLAVE, "").strip())


def estado_modelo() -> str:
    """Texto no sensible para /salud: 'configurado' o 'sin clave'."""
    return ESTADO_CONFIGURADO if modelo_configurado() else ESTADO_SIN_CLAVE


def clave_modelo() -> str:
    """Devuelve la clave SOLO para una operación autorizada que la necesite.

    Lanza ConfiguracionIncompleta si falta. No registra ni imprime el valor.
    """
    valor = os.environ.get(VARIABLE_CLAVE, "").strip()
    if not valor:
        raise ConfiguracionIncompleta(f"{VARIABLE_CLAVE} no está definida; StockIA sigue en MODO DEMO.")
    return valor
