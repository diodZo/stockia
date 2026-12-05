"""Componente RESPALDO: servicio.respaldo (selección del motor de interpretación, Bloque 41).

Contrato: MotorInterpretacion (nombre, disponible(), identificar(pregunta, repositorio) -> Identificacion);
elegir_modelo(modo, permitir_respaldo, motor_real) aplica la tabla simulado / real / respaldo / 503;
estado_motor() describe el motor sin valores sensibles; main.salud() lo publica (200) o responde 503.
Dobles de prueba: variables de entorno sintéticas con monkeypatch; un motor real DOBLE (no Gemini) solo para
la rama "real disponible" del selector. El conftest bloquea red y procesos: ninguna prueba llama a un modelo.

Lo que NO prueba este archivo: el comportamiento de un modelo real. MotorReal no tiene cliente implementado;
su prueba específica queda OMITIDA con el motivo explícito.
"""

import ast
import inspect
import json

import pytest
from fastapi.responses import JSONResponse
from starlette.requests import Request

from servicio import config, errores, main, respaldo
from servicio.contratos import ContratoIdentificacion, ContratoResultadoConsulta
from servicio.esquemas import ErrorConsulta, ErrorSalud, PeticionConsulta, RespuestaConsulta, RespuestaSalud
from servicio.logica import FUENTE_DEMO, RepositorioMemoria, ServicioConsulta

CAMPOS = {"estado", "trace_id", "respuesta", "producto", "cantidad", "fuente"}
PREGUNTAS = ["DEMO-001", "¿Hay stock del SKU DEMO-002?", "DEMO-999", "¿Cuántos filtros hay?", "¿Tienen repuestos?",
             "¿Tienen una cadena reforzada de 120 eslabones?", "¿Cuántas bujías hay?", "DEMO-001 DEMO-003"]


class DobleRealDisponible:
    """Doble de prueba: NO es Gemini. Solo ejercita la rama 'real disponible' de la tabla de selección."""

    nombre = "real"

    def disponible(self):
        return True

    def identificar(self, pregunta, repositorio):
        raise AssertionError("el doble no debe usarse para interpretar")


def modo(monkeypatch, modelo=None, permiso=None, clave=None):
    for variable, valor in (("MODELO", modelo), ("PERMITIR_RESPALDO", permiso), ("GEMINI_API_KEY", clave)):
        if valor is not None:
            monkeypatch.setenv(variable, valor)


def peticion(metodo="POST", ruta="/consulta"):
    return Request({"type": "http", "method": metodo, "path": ruta, "headers": [], "query_string": b"",
                    "scheme": "http", "server": ("prueba", 80)})


def completar(corrutina):
    """Ejecuta una corrutina sin bucle de eventos (asyncio abriría un socketpair, bloqueado por el conftest)."""
    try:
        corrutina.send(None)
    except StopIteration as fin:
        return fin.value
    raise AssertionError("la corrutina quedó esperando E/S")


def consultar_en_modo_vigente(pregunta):
    return main.consultar(PeticionConsulta(pregunta=pregunta), main.obtener_servicio())


# 1 y 2 — valores seguros por defecto ----------------------------------------------------------------------

def test_simulado_y_sin_respaldo_por_defecto():
    assert config.modo_solicitado() == "simulado"
    assert config.permiso_respaldo() is False
    estado = respaldo.estado_motor()
    assert (estado.solicitado, estado.activo, estado.respaldo_permitido, estado.respaldo_en_uso) == \
        ("simulado", "simulado", False, False)
    assert isinstance(main.obtener_servicio().interprete, respaldo.MotorSimulado)


# Tabla de selección (incluye 3, 4 y 5) -------------------------------------------------------------------

@pytest.mark.parametrize("modo_pedido, permiso, real, esperado", [
    ("simulado", False, None, "simulado"),
    ("simulado", True, None, "simulado"),            # 5: respaldo permitido no cambia el modo simulado
    ("simulado", False, DobleRealDisponible(), "simulado"),
    ("real", False, DobleRealDisponible(), "real"),   # rama real disponible: solo con un doble inyectado
    ("real", True, DobleRealDisponible(), "real"),
    ("real", True, None, "respaldo"),                 # 4
    ("real", False, None, respaldo.MotorNoDisponible),  # 3
])
def test_contrato_tabla_de_seleccion(modo_pedido, permiso, real, esperado):
    if esperado is respaldo.MotorNoDisponible:
        with pytest.raises(respaldo.MotorNoDisponible) as exc:
            respaldo.elegir_modelo(modo_pedido, permiso, real)
        assert exc.value.motivo == respaldo.MOTIVO_REAL_NO_INTEGRADO
    else:
        assert respaldo.elegir_modelo(modo_pedido, permiso, real).nombre == esperado


def test_motor_real_sin_doble_nunca_esta_disponible():
    """Sin inyectar un doble no hay forma de obtener MotorReal: ninguna constante simula la integración."""
    assert respaldo.MotorReal().disponible() is False
    for permiso in (False, True):
        try:
            motor = respaldo.elegir_modelo("real", permiso)
        except respaldo.MotorNoDisponible:
            continue
        assert motor.nombre == "respaldo"


# 3 — real solicitado sin cliente ni permiso -> 503 -------------------------------------------------------

def test_real_sin_respaldo_responde_503(monkeypatch):
    modo(monkeypatch, modelo="real")
    salud = main.salud()
    assert isinstance(salud, JSONResponse) and salud.status_code == 503
    cuerpo = json.loads(salud.body)
    ErrorSalud.model_validate(cuerpo)
    assert cuerpo["codigo"] == "servicio_no_disponible"
    assert cuerpo["motor"] == {"solicitado": "real", "activo": "ninguno", "respaldo_permitido": False,
                               "respaldo_en_uso": False, "integracion_disponible": False}
    with pytest.raises(errores.ErrorAPI) as exc:
        main.obtener_servicio()
    assert exc.value.codigo == "servicio_no_disponible"
    # POST /consulta: formato del Bloque 36 con los 6 campos de la ficha, cantidad null, sin fuente.
    r = completar(errores.manejar_error_api(peticion(), exc.value))
    datos = json.loads(r.body)
    assert r.status_code == 503 and errores.ESTADO_HTTP["servicio_no_disponible"] == 503
    ErrorConsulta.model_validate(datos)
    assert set(datos) == CAMPOS | {"codigo", "mensaje"}
    assert (datos["estado"], datos["codigo"], datos["cantidad"], datos["fuente"], datos["producto"]) == \
        ("no_disponible", "servicio_no_disponible", None, None, None)
    # Otras rutas: contrato común sin los 6 campos.
    otra = json.loads(completar(errores.manejar_error_api(peticion("GET", "/productos/DEMO-001"), exc.value)).body)
    assert set(otra) == {"codigo", "mensaje"}


# 4 — real solicitado con respaldo permitido -> respaldo declarado ---------------------------------------

def test_real_con_respaldo_declara_respaldo(monkeypatch):
    modo(monkeypatch, modelo="real", permiso="1")
    salud = main.salud()
    assert isinstance(salud, RespuestaSalud)
    assert salud.motor.model_dump() == {"solicitado": "real", "activo": "respaldo", "respaldo_permitido": True,
                                        "respaldo_en_uso": True, "integracion_disponible": False}
    assert isinstance(main.obtener_servicio().interprete, respaldo.MotorRespaldo)


# 6 y 7 — la clave no hace disponible el motor real y nunca se revela ------------------------------------

def test_clave_sintetica_sin_cliente_sigue_indisponible(monkeypatch, clave_sintetica):
    modo(monkeypatch, modelo="real", clave=clave_sintetica)
    assert config.estado_modelo() == "configurado"
    estado = respaldo.estado_motor()
    assert (estado.activo, estado.integracion_disponible) == ("ninguno", False)
    salud = main.salud()
    assert salud.status_code == 503 and clave_sintetica not in salud.body.decode()
    modo(monkeypatch, permiso="1")
    assert clave_sintetica not in main.salud().model_dump_json()


def test_clave_ausente_no_revela_nada(monkeypatch):
    for permiso in ("0", "1"):
        modo(monkeypatch, modelo="real", permiso=permiso)
        salud = main.salud()
        texto = salud.body.decode() if isinstance(salud, JSONResponse) else salud.model_dump_json()
        assert "sin clave" in texto or "servicio_no_disponible" in texto
        assert config.VARIABLE_CLAVE not in texto  # ni el nombre ni un valor de la clave salen por /salud


# 8 — el respaldo cumple el contrato del motor -------------------------------------------------------------

def test_contrato_respaldo_cumple_el_contrato_del_motor():
    repo = RepositorioMemoria()
    simulado, sustituto = respaldo.MotorSimulado(), respaldo.MotorRespaldo()
    for motor in (simulado, sustituto, respaldo.MotorReal()):
        assert isinstance(motor, respaldo.MotorInterpretacion)
    assert (simulado.nombre, sustituto.nombre) == ("simulado", "respaldo")  # se distingue aunque responda igual
    for pregunta in PREGUNTAS:
        ident = sustituto.identificar(pregunta, repo)
        ContratoIdentificacion.model_validate(ident, from_attributes=True)
        assert ident == simulado.identificar(pregunta, repo)


def test_respaldo_nunca_usa_un_inventario_no_simulado():
    empresarial = RepositorioMemoria(fuente="inventario_empresa")
    with pytest.raises(respaldo.MotorNoDisponible):
        respaldo.MotorRespaldo().identificar("DEMO-001", empresarial)
    assert respaldo.crear_servicio().repositorio.fuente == FUENTE_DEMO


# 9, 10 y 11 — contrato HTTP de consulta, cero y SKU inexistente en ambos modos operativos ---------------

@pytest.mark.parametrize("modelo, permiso", [(None, None), ("real", "1")])
def test_contrato_consulta_intacto_en_simulado_y_respaldo(monkeypatch, modelo, permiso):
    modo(monkeypatch, modelo=modelo, permiso=permiso)
    for pregunta in PREGUNTAS:
        r = consultar_en_modo_vigente(pregunta)
        assert type(r) is RespuestaConsulta and set(r.model_dump()) == CAMPOS
        ContratoResultadoConsulta.model_validate(r.model_dump())
    cero = consultar_en_modo_vigente("¿Hay stock del SKU DEMO-002?")
    assert (cero.estado, cero.cantidad, cero.fuente) == ("respondida", 0, FUENTE_DEMO)
    assert cero.cantidad is not None and cero.cantidad == 0
    inexistente = consultar_en_modo_vigente("¿Cuántas unidades hay del SKU DEMO-999?")
    assert (inexistente.estado, inexistente.producto, inexistente.cantidad, inexistente.fuente) == \
        ("abstencion", None, None, None)


# 12 — el modo activo se refleja en /salud ---------------------------------------------------------------

@pytest.mark.parametrize("modelo, permiso, http, activo", [
    (None, None, 200, "simulado"), ("simulado", "1", 200, "simulado"), ("real", "1", 200, "respaldo"),
    ("real", "0", 503, "ninguno"), ("real", None, 503, "ninguno"), ("  REAL ", "1", 200, "respaldo"),
])
def test_modo_activo_en_salud(monkeypatch, modelo, permiso, http, activo):
    modo(monkeypatch, modelo=modelo, permiso=permiso)
    salud = main.salud()
    if http == 200:
        assert isinstance(salud, RespuestaSalud) and salud.motor.activo == activo
        assert salud.motor.respaldo_en_uso is (activo == "respaldo")
    else:
        assert salud.status_code == 503 and json.loads(salud.body)["motor"]["activo"] == activo


# 13 — modos inválidos: rechazados y declarados, sin reflejar el valor -----------------------------------

MARCA = "valor-b41-no-reflejar"


@pytest.mark.parametrize("modelo, permiso, solicitado", [
    ("gemini-pro-" + MARCA, None, "invalido"), ("<script>" + MARCA, "1", "invalido"),
    (None, "si-" + MARCA, "simulado"), ("real", "true-" + MARCA, "real"), ("real", "2", "real"),
])
def test_configuracion_invalida_se_declara(monkeypatch, modelo, permiso, solicitado):
    modo(monkeypatch, modelo=modelo, permiso=permiso)
    estado = respaldo.estado_motor()
    assert estado.activo == "ninguno" and estado.motivo == respaldo.MOTIVO_CONFIGURACION_INVALIDA
    salud = main.salud()
    texto = salud.body.decode()
    assert salud.status_code == 503 and json.loads(texto)["mensaje"] == errores.MENSAJE_NO_DISPONIBLE_CONFIG
    assert MARCA not in texto  # el valor recibido nunca se refleja
    assert json.loads(texto)["motor"]["solicitado"] == solicitado
    with pytest.raises(errores.ErrorAPI):  # tampoco se atiende con un motor "corregido" en silencio
        main.obtener_servicio()


# 14 — sin red: el módulo no importa clientes y el motor real no intenta conectarse ------------------------

def test_sin_llamadas_de_red():
    arbol = ast.parse(inspect.getsource(respaldo))
    importados = {a.name for n in ast.walk(arbol) if isinstance(n, ast.Import) for a in n.names} | \
                 {n.module for n in ast.walk(arbol) if isinstance(n, ast.ImportFrom) and n.module}
    assert not {m for m in importados if m.split(".")[0] in ("socket", "httpx", "httpx2", "requests", "urllib",
                                                              "google", "aiohttp")}
    # Si intentara conectarse, el conftest lanzaría AssertionError, no MotorNoDisponible.
    with pytest.raises(respaldo.MotorNoDisponible):
        respaldo.MotorReal().identificar("DEMO-001", RepositorioMemoria())
    servicio = ServicioConsulta(RepositorioMemoria(), interprete=respaldo.MotorRespaldo())
    assert servicio.consultar("DEMO-001").cantidad == 12


@pytest.mark.skip(reason="modelo real no integrado: MotorReal no tiene cliente Gemini implementado; no hay "
                         "comportamiento real que verificar (Bloque 41). No cuenta como prueba aprobada.")
def test_modelo_real_interpreta_con_gemini():
    raise AssertionError("no debe ejecutarse")
