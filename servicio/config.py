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

# Bloque 41: selección explícita del motor de interpretación.
#   MODELO=simulado (por defecto) | real            -> modo solicitado
#   PERMITIR_RESPALDO=0 (por defecto) | 1            -> autoriza el respaldo si el real no está disponible
# Un valor no reconocido NO se corrige en silencio: se informa como "invalido" y el servicio se declara
# no disponible (503). Tener GEMINI_API_KEY NO convierte el modo en "real" ni hace disponible el motor real.
VARIABLE_MODELO = "MODELO"
VARIABLE_PERMITIR_RESPALDO = "PERMITIR_RESPALDO"
MODO_SIMULADO = "simulado"
MODO_REAL = "real"
MODO_INVALIDO = "invalido"
MODOS_ADMITIDOS = (MODO_SIMULADO, MODO_REAL)
RESPALDO_SI, RESPALDO_NO = "1", "0"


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


def modo_solicitado() -> str:
    """'simulado' (por defecto o vacío), 'real', o 'invalido' si el valor no se reconoce (nunca se refleja)."""
    valor = os.environ.get(VARIABLE_MODELO, "").strip().lower()
    if not valor:
        return MODO_SIMULADO
    return valor if valor in MODOS_ADMITIDOS else MODO_INVALIDO


def permiso_respaldo() -> bool | None:
    """True con PERMITIR_RESPALDO=1; False con 0 o sin definir; None si el valor no se reconoce."""
    valor = os.environ.get(VARIABLE_PERMITIR_RESPALDO, "").strip()
    if valor in ("", RESPALDO_NO):
        return False
    if valor == RESPALDO_SI:
        return True
    return None


VARIABLES_SENSIBLES = (VARIABLE_CLAVE, "GOOGLE_API_KEY")


def valores_sensibles() -> tuple[str, ...]:
    """Valores que NUNCA deben salir del servicio (Bloque 43): solo para COMPARARLOS en la capa de salida.

    Nunca se devuelven por HTTP, nunca se registran y no habilitan ninguna integración.
    """
    return tuple(v for v in (os.environ.get(n, "").strip() for n in VARIABLES_SENSIBLES) if v)


def clave_modelo() -> str:
    """Devuelve la clave SOLO para una operación autorizada que la necesite.

    Lanza ConfiguracionIncompleta si falta. No registra ni imprime el valor.
    """
    valor = os.environ.get(VARIABLE_CLAVE, "").strip()
    if not valor:
        raise ConfiguracionIncompleta(f"{VARIABLE_CLAVE} no está definida; StockIA sigue en MODO DEMO.")
    return valor
