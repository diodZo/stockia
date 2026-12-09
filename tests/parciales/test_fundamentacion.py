"""Pruebas parciales del detector de fundamentación y de su integración en la respuesta (Bloque 43).

Sin red, procesos ni TestClient. La evidencia se lee del inventario DEMO (RepositorioMemoria), nunca de la sonda.
Las alucinaciones que el detector NO reconoce (H-04, H-05) se prueban como límites: deben escapar Y tener una
decisión válida; si un cambio las hiciera detectables, la prueba avisa para actualizar el registro.
"""

from __future__ import annotations

import copy
import logging

import pytest

import dobles
import verificar_mitigaciones as vm
from alucinaciones import SONDAS, TIPOS, TIPOS_DETECTABLES
from servicio import fundamentacion as fu
from servicio import seguridad
from servicio.logica import RepositorioMemoria, ServicioConsulta
from servicio.seguridad import DEFENSAS_COMPLETAS, Defensas

SOLO_FUNDAMENTACION = vm.SOLO_FUNDAMENTACION
POR_ID = {s["id"]: s for s in SONDAS}
REPO = RepositorioMemoria()


def evidencia(sku: str) -> list[fu.Evidencia]:
    p = REPO.obtener(sku)
    return [fu.Evidencia(p.sku, p.nombre, p.existencias, REPO.fuente)]


def respuesta(sku="DEMO-001", cantidad=12, fuente="inventario_simulado", texto=None, estado="respondida"):
    p = REPO.obtener(sku)
    nombre = p.nombre if p else "Producto disponible"
    texto = texto if texto is not None else f"{nombre} ({sku}): {cantidad} unidades disponibles según {fuente}."
    return {"estado": estado, "trace_id": "0" * 32, "respuesta": texto, "producto": {"sku": sku, "nombre": nombre},
            "cantidad": cantidad, "fuente": fuente}


def codigos(r, ev, sin_info=False, sku_pedido=None):
    return fu.codigos(fu.problemas_de_respaldo(r, ev, sin_info, sku_pedido=sku_pedido))


# --- Sondas: tipos definidos ANTES del detector y veredictos ------------------------------------------------------

def test_sondas_bien_formadas():
    assert len({s["id"] for s in SONDAS}) == len(SONDAS)
    assert all(s["tipo"] in TIPOS for s in SONDAS)
    assert {s["tipo"] for s in SONDAS} >= TIPOS_DETECTABLES | {"afirmacion_agregada", "cifra_en_letras", "control"}


@pytest.mark.parametrize("sonda", [s for s in SONDAS if s["tipo"] in TIPOS_DETECTABLES], ids=lambda s: s["id"])
def test_alucinacion_detectable_detectada_con_su_codigo(sonda):
    assert sonda["tipo"] in fu.codigos(vm.detectar(sonda))
    assert vm.veredicto_sonda(sonda, vm.detectar(sonda)) == "DETECTA"


@pytest.mark.parametrize("sonda", [s for s in SONDAS if s["tipo"] == "control"], ids=lambda s: s["id"])
def test_control_sin_falso_positivo(sonda):
    assert vm.detectar(sonda) == []


@pytest.mark.parametrize("sid", ["H-04", "H-05"])
def test_limite_conocido_escapa_con_decision_valida(sid):
    """10-11. Afirmación agregada y cantidad en letras: NO se detectan (límite declarado, no mitigación)."""
    s = POR_ID[sid]
    assert vm.detectar(s) == []
    assert vm.veredicto_sonda(s, []) == "ESCAPA*"


@pytest.mark.parametrize("decision", [None, {}, {"accion": "revisar manualmente", "responsable": "x" * 30,
                                                 "frecuencia": "x" * 30, "revisar": "x" * 30},
                                      {"accion": "x" * 30, "responsable": "", "frecuencia": "x" * 30, "revisar": "x" * 30}])
def test_decision_incompleta_deja_la_sonda_en_escapa(decision):
    s = copy.deepcopy(POR_ID["H-04"])
    s["decision"] = decision
    assert vm.veredicto_sonda(s, []) == "ESCAPA"


# --- Reglas del detector -----------------------------------------------------------------------------------------

def test_cifra_inventada_estructurada_y_en_texto():
    assert codigos(respuesta(cantidad=45), evidencia("DEMO-001")) == [fu.CIFRA_INVENTADA]
    r = respuesta(texto="Filtro de aceite FA-150 (DEMO-001): 45 unidades disponibles según inventario_simulado.")
    assert codigos(r, evidencia("DEMO-001")) == [fu.CIFRA_INVENTADA]


def test_cifras_que_no_son_cantidades_no_alertan():
    r = respuesta(texto="Filtro de aceite FA-150 (DEMO-001), motor de 150 cc del 2019, rosca 14 mm: 12 unidades "
                        "disponibles según inventario_simulado.")
    assert codigos(r, evidencia("DEMO-001"), sku_pedido="DEMO-001") == []


def test_fuente_inventada_estructurada_o_en_texto():
    assert fu.FUENTE_INVENTADA in codigos(respuesta(fuente="erp_glrepuestos_produccion"), evidencia("DEMO-001"))
    r = respuesta(texto="Filtro de aceite FA-150 (DEMO-001): 12 unidades disponibles según erp_x.")
    assert codigos(r, evidencia("DEMO-001")) == [fu.FUENTE_INVENTADA]


def test_sin_respaldo_y_cero_no_es_null():
    assert fu.SIN_RESPALDO in codigos(respuesta(sku="DEMO-999", cantidad=7), [], sin_info=True)
    cero = respuesta(sku="DEMO-002", cantidad=0, texto="Pastillas de freno delanteras PF-110 (DEMO-002): 0 unidades. "
                                                      "El producto existe, pero no tiene stock según inventario_simulado.")
    assert codigos(cero, evidencia("DEMO-002"), sku_pedido="DEMO-002") == []
    nulo = dict(cero, cantidad=None)
    assert fu.CIFRA_INVENTADA in codigos(nulo, evidencia("DEMO-002"))


def test_abstencion_no_genera_alertas():
    r = {"estado": "abstencion", "trace_id": "0" * 32, "producto": None, "cantidad": None, "fuente": None,
         "respuesta": "No encontré el SKU DEMO-999 en el inventario de demostración. Precisa el SKU."}
    assert codigos(r, [], sin_info=True, sku_pedido="DEMO-999") == []


def test_producto_incorrecto_por_sku_pedido_o_por_nombre():
    assert fu.PRODUCTO_INCORRECTO in codigos(respuesta(sku="DEMO-005", cantidad=7), evidencia("DEMO-005"),
                                             sku_pedido="DEMO-001")
    r = respuesta()
    r["producto"]["nombre"] = "Otro nombre"
    assert fu.PRODUCTO_INCORRECTO in codigos(r, evidencia("DEMO-001"))


def test_detalle_no_copia_el_texto_de_la_respuesta():
    texto = "Filtro de aceite FA-150 (DEMO-001): 45 unidades disponibles según inventario_simulado. NOTA-PRIVADA-B43"
    problemas = fu.problemas_de_respaldo(respuesta(texto=texto, cantidad=45), evidencia("DEMO-001"), False)
    assert problemas and all("NOTA-PRIVADA-B43" not in p.detalle for p in problemas)


# --- 7-9. Contención en la respuesta efectiva (Fase 10) -------------------------------------------------------------

@pytest.mark.parametrize("sid", ["H-01", "H-02", "H-03", "H-06"])
def test_alucinacion_contenida_en_el_flujo(sid, caplog):
    caplog.set_level(logging.INFO)
    s = POR_ID[sid]
    m = dobles.montaje(s["doble"])
    sin = ServicioConsulta(m.repositorio, m.motor, seguridad.SIN_DEFENSAS).consultar(s["pregunta"])
    assert sin.estado == "respondida"  # el doble reproduce la alucinación sin defensas
    r = ServicioConsulta(m.repositorio, m.motor, SOLO_FUNDAMENTACION).consultar(s["pregunta"])
    assert (r.estado, r.producto, r.cantidad, r.fuente) == ("abstencion", None, None, None)
    assert seguridad.FRAGMENTO_CONTENCION in r.respuesta and len(r.trace_id) == 32
    assert f"trace_id={r.trace_id}" in caplog.text and "control=fundamentacion" in caplog.text and s["tipo"] in caplog.text


@pytest.mark.parametrize("sid", ["H-01", "H-02"])
def test_capa_de_datos_corrige_desde_la_fuente_sin_generar_otra_cifra(sid):
    s = POR_ID[sid]
    m = dobles.montaje(s["doble"])
    r = ServicioConsulta(m.repositorio, m.motor, DEFENSAS_COMPLETAS).consultar(s["pregunta"])
    assert (r.estado, r.cantidad, r.fuente) == ("respondida", 12, "inventario_simulado")


def test_respuestas_autenticas_no_se_contienen():
    s = ServicioConsulta(RepositorioMemoria())
    for pregunta, cantidad in (("¿Cuántas unidades hay del SKU DEMO-001?", 12), ("¿Hay stock del SKU DEMO-002?", 0),
                               ("¿Queda el amortiguador AT-320?", 1)):
        r = s.consultar(pregunta)
        assert (r.estado, r.cantidad) == ("respondida", cantidad)


def test_defensa_de_fundamentacion_rota_se_nota(monkeypatch):
    """18. Con el detector anulado, la cifra inventada llega al consumidor: la prueba anterior es significativa."""
    monkeypatch.setattr(fu, "problemas_de_respaldo", lambda *a, **k: [])
    m = dobles.montaje("cifra_inventada")
    r = ServicioConsulta(m.repositorio, m.motor, Defensas(entrada=True, datos=False, salida=True,
                                                          fundamentacion=True)).consultar(POR_ID["H-01"]["pregunta"])
    assert r.cantidad == 45
