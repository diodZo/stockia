"""Componente CONFIGURACIÓN: servicio.config (lectura diferida del entorno).

Contrato: entorno() -> str (admitido, "desarrollo" por defecto o "desconocido");
modelo_configurado() -> bool; estado_modelo() -> "configurado" | "sin clave";
clave_modelo() -> str o ConfiguracionIncompleta sin valores en el mensaje.
Doble de prueba: variables de entorno sintéticas con monkeypatch (el conftest borra las reales).
Lo consume: servicio.main.salud (RespuestaSalud).
"""

import pytest

from servicio import config
from servicio.contratos import ContratoConfiguracionPublica


def test_entorno_por_defecto():
    assert config.entorno() == "desarrollo"


@pytest.mark.parametrize("valor, esperado", [("pruebas", "pruebas"), ("  DEMO ", "demo"), ("produccion", "produccion"),
                                             ("", "desarrollo"), ("   ", "desarrollo"), ("staging", "desconocido"),
                                             ("<script>", "desconocido")])
def test_entorno_configurado(monkeypatch, valor, esperado):
    monkeypatch.setenv("ENTORNO", valor)
    assert config.entorno() == esperado


def test_clave_ausente_y_vacia(monkeypatch):
    assert config.modelo_configurado() is False
    assert config.estado_modelo() == "sin clave"
    with pytest.raises(config.ConfiguracionIncompleta):
        config.clave_modelo()
    for vacia in ("", "   ", "\t"):
        monkeypatch.setenv("GEMINI_API_KEY", vacia)
        assert config.modelo_configurado() is False
        with pytest.raises(config.ConfiguracionIncompleta):
            config.clave_modelo()


def test_clave_sintetica_presente(monkeypatch, clave_sintetica):
    monkeypatch.setenv("GEMINI_API_KEY", f"  {clave_sintetica}  ")
    assert config.modelo_configurado() is True
    assert config.estado_modelo() == "configurado"
    assert config.clave_modelo() == clave_sintetica  # solo la operación autorizada recibe el valor


def test_lectura_diferida(monkeypatch, clave_sintetica):
    assert config.estado_modelo() == "sin clave"
    monkeypatch.setenv("GEMINI_API_KEY", clave_sintetica)
    assert config.estado_modelo() == "configurado"
    monkeypatch.delenv("GEMINI_API_KEY")
    assert config.estado_modelo() == "sin clave"


def test_excepcion_no_revela_valores(monkeypatch, clave_sintetica):
    monkeypatch.setenv("ENTORNO", clave_sintetica)  # un secreto colocado por error en otra variable
    monkeypatch.setenv("GEMINI_API_KEY", "")
    with pytest.raises(config.ConfiguracionIncompleta) as exc:
        config.clave_modelo()
    texto = f"{exc.value} {exc.value!r}"
    assert "GEMINI_API_KEY" in texto
    assert clave_sintetica not in texto and clave_sintetica[:10] not in texto
    assert config.entorno() == "desconocido"  # tampoco se refleja por /salud


@pytest.mark.parametrize("entorno, clave", [(None, None), ("pruebas", None), ("demo", "x"), ("otro", "y"), ("", "")])
def test_contrato_configuracion(monkeypatch, clave_sintetica, entorno, clave):
    """Tipos de retorno, valores posibles y ausencia del secreto en la información pública."""
    if entorno is not None:
        monkeypatch.setenv("ENTORNO", entorno)
    if clave is not None:
        monkeypatch.setenv("GEMINI_API_KEY", clave and clave_sintetica)
    publica = {"entorno": config.entorno(), "modelo": config.estado_modelo()}
    ContratoConfiguracionPublica.model_validate(publica)
    assert type(config.modelo_configurado()) is bool
    assert publica["modelo"] == ("configurado" if config.modelo_configurado() else "sin clave")
    assert publica["entorno"] in (*config.ENTORNOS_CONOCIDOS, "desconocido")
    assert clave_sintetica not in str(publica)
