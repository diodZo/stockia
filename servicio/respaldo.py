"""Motores de interpretación y componente de respaldo de StockIA (Bloque 41).

Qué es un "motor" aquí: la pieza que convierte la pregunta en una Identificacion (producto, sku_inexistente,
ambigua o sin_informacion). Es exactamente la frontera que ya existía entre la búsqueda y las respuestas
(servicio.logica.identificar -> ServicioConsulta). No hay cadena RAG ni API generar(prompt): el resto del
flujo (cantidades leídas del repositorio, abstención, contrato de 6 campos) no cambia según el motor.

Contrato común (MotorInterpretacion):
    nombre: "simulado" | "real" | "respaldo"
    disponible() -> bool
    identificar(pregunta, repositorio) -> Identificacion   (cumple servicio.contratos.ContratoIdentificacion)

Implementaciones:
    MotorSimulado   reglas DEMO actuales; sin llamadas externas. Es el modo normal de StockIA, NO un respaldo.
    MotorReal       integración futura con Gemini. NO existe cliente implementado ni probado: disponible() es
                    False y identificar() lanza MotorNoDisponible. No hace llamadas de red ni lee la clave.
    MotorRespaldo   reutiliza las mismas reglas DEMO, pero se declara "respaldo" y SOLO acepta el inventario
                    simulado (fuente "inventario_simulado"): nunca consulta un inventario empresarial.

Selección (elegir_modelo):
    simulado                                  -> MotorSimulado
    real y real disponible                    -> MotorReal
    real, no disponible, respaldo permitido   -> MotorRespaldo
    real, no disponible, respaldo no permitido-> MotorNoDisponible (HTTP 503)
    modo o permiso no reconocido              -> MotorNoDisponible (HTTP 503; nunca se corrige en silencio)

La disponibilidad del motor real la informa el propio motor real; no hay constante que la active. Las pruebas
de la rama "real disponible" usan un doble inyectado y NO verifican Gemini.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from servicio import config
from servicio.logica import (
    FUENTE_DEMO,
    Identificacion,
    RepositorioInventario,
    RepositorioMemoria,
    ServicioConsulta,
    identificar,
)

MOTOR_SIMULADO = "simulado"
MOTOR_REAL = "real"
MOTOR_RESPALDO = "respaldo"
MOTOR_NINGUNO = "ninguno"

# Motivos estables (no sensibles) de no disponibilidad.
MOTIVO_REAL_NO_INTEGRADO = "real_no_integrado"
MOTIVO_CONFIGURACION_INVALIDA = "configuracion_invalida"


class MotorNoDisponible(RuntimeError):
    """El motor solicitado no puede atender y no hay sustituto autorizado. El texto nunca incluye valores."""

    def __init__(self, motivo: str):
        super().__init__(motivo)
        self.motivo = motivo


@runtime_checkable
class MotorInterpretacion(Protocol):
    nombre: str

    def disponible(self) -> bool: ...

    def identificar(self, pregunta: str, repositorio: RepositorioInventario) -> Identificacion: ...


class MotorSimulado:
    """Modo DEMO normal: reglas deterministas de servicio.logica, sin llamadas externas."""

    nombre = MOTOR_SIMULADO

    def disponible(self) -> bool:
        return True

    def identificar(self, pregunta: str, repositorio: RepositorioInventario) -> Identificacion:
        return identificar(pregunta, repositorio)


class MotorReal:
    """Marcador de la integración futura con Gemini (hito H3). Hoy no está implementada.

    No importa ningún SDK, no lee GEMINI_API_KEY y no abre conexiones. Tener una clave configurada no lo
    hace disponible: falta el cliente, sus pruebas de contrato y la revisión de seguridad (docs/respaldos.md).
    """

    nombre = MOTOR_REAL

    def disponible(self) -> bool:
        return False

    def identificar(self, pregunta: str, repositorio: RepositorioInventario) -> Identificacion:
        raise MotorNoDisponible(MOTIVO_REAL_NO_INTEGRADO)


class MotorRespaldo:
    """Respaldo explícito del motor real: reglas DEMO, declarado como "respaldo" y limitado al inventario simulado."""

    nombre = MOTOR_RESPALDO

    def disponible(self) -> bool:
        return True

    def identificar(self, pregunta: str, repositorio: RepositorioInventario) -> Identificacion:
        if getattr(repositorio, "fuente", None) != FUENTE_DEMO:
            # Un respaldo no debe responder sobre datos empresariales con una interpretación no validada.
            raise MotorNoDisponible(MOTIVO_CONFIGURACION_INVALIDA)
        return identificar(pregunta, repositorio)


@dataclass(frozen=True)
class EstadoMotor:
    """Descripción pública (no sensible) del motor, para /salud y para el registro de ejecución."""

    solicitado: str            # simulado | real | invalido
    activo: str                # simulado | real | respaldo | ninguno
    respaldo_permitido: bool
    integracion_disponible: bool  # ¿está disponible la integración solicitada?
    motivo: str | None = None  # solo cuando activo == "ninguno"

    @property
    def respaldo_en_uso(self) -> bool:
        return self.activo == MOTOR_RESPALDO

    @property
    def operativo(self) -> bool:
        return self.activo != MOTOR_NINGUNO


def elegir_modelo(modo: str, permitir_respaldo: bool | None,
                  motor_real: MotorInterpretacion | None = None) -> MotorInterpretacion:
    """Aplica la tabla de selección. Lanza MotorNoDisponible en vez de sustituir sin permiso."""
    if modo == config.MODO_SIMULADO and permitir_respaldo is not None:
        return MotorSimulado()
    if modo != config.MODO_REAL or permitir_respaldo is None:
        raise MotorNoDisponible(MOTIVO_CONFIGURACION_INVALIDA)
    real = motor_real if motor_real is not None else MotorReal()
    if real.disponible():
        return real
    if permitir_respaldo:
        return MotorRespaldo()
    raise MotorNoDisponible(MOTIVO_REAL_NO_INTEGRADO)


def estado_motor(motor_real: MotorInterpretacion | None = None) -> EstadoMotor:
    """Lee la configuración vigente (lectura diferida) y describe el motor sin lanzar excepciones."""
    modo, permiso = config.modo_solicitado(), config.permiso_respaldo()
    real = motor_real if motor_real is not None else MotorReal()
    solicitado_disponible = modo == config.MODO_SIMULADO or (modo == config.MODO_REAL and real.disponible())
    try:
        activo, motivo = elegir_modelo(modo, permiso, real).nombre, None
    except MotorNoDisponible as exc:
        activo, motivo = MOTOR_NINGUNO, exc.motivo
    return EstadoMotor(solicitado=modo, activo=activo, respaldo_permitido=bool(permiso),
                       integracion_disponible=solicitado_disponible, motivo=motivo)


def crear_servicio(motor_real: MotorInterpretacion | None = None) -> ServicioConsulta:
    """ServicioConsulta sobre el inventario DEMO con el motor que corresponde a la configuración vigente.

    Lanza MotorNoDisponible si no hay motor autorizado. Ningún motor accede a inventarios empresariales:
    el único repositorio disponible es el simulado.
    """
    motor = elegir_modelo(config.modo_solicitado(), config.permiso_respaldo(), motor_real)
    return ServicioConsulta(RepositorioMemoria(), interprete=motor)
