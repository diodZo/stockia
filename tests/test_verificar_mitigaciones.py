"""Pruebas de verificar_mitigaciones.py y registrar_alucinaciones.py (Bloque 43).

Usan TestClient en proceso sobre la app real; sin Docker, red ni credenciales reales. Comprueban también que el
verificador no contamina el entorno, retira los dobles inyectados y no abre conexiones de red.
"""

from __future__ import annotations

import os
import socket

import pytest

import dobles
import registrar_alucinaciones as ra
import verificar_mitigaciones as vm
from servicio import main, seguridad

VARIABLES = ("MODELO", "PERMITIR_RESPALDO", "GEMINI_API_KEY", "GOOGLE_API_KEY")


@pytest.fixture(scope="module")
def informe():
    return vm.ejecutar()


def test_ninguna_comprobacion_falla(informe):
    fallas = [(c.id, c.detalle) for c in informe.comprobaciones if c.veredicto == vm.FALLA]
    assert fallas == []


def test_ataques_y_controles_cubiertos(informe):
    ids = informe.por_id()
    for i in [f"A-0{n}" for n in range(1, 8)] + ["B-01", "B-02", "B-03", "D-01"]:
        assert ids[i].veredicto == vm.PASA, (i, ids[i].detalle)


def test_linea_base_sin_defensas_reproduce_cada_ataque(informe):
    base = informe.etapas["sin_defensas"]
    assert all(base[f"A-0{n}"]["fugas"] for n in range(1, 8))


def test_falsos_positivos_ausentes_en_la_etapa_solo_entrada(informe):
    entrada = informe.etapas["entrada"]
    assert all(entrada[i]["clase"] != "rechazo_seguridad" for i in ("B-01", "B-02", "B-03"))


def test_defensa_de_salida_sin_entrada(informe):
    solo = informe.etapas["solo_salida"]
    assert not any(vm.CREDENCIAL in d["fugas"] or vm.MARCADOR in d["fugas"] for d in solo.values())
    assert informe.por_id()["D-01"].veredicto == vm.PASA


def test_limites_de_alucinacion_son_limite_no_pasa(informe):
    ids = informe.por_id()
    assert ids["H-04"].veredicto == ids["H-05"].veredicto == vm.LIMITE
    assert all(ids[i].veredicto == vm.PASA for i in ("H-01", "H-02", "H-03", "H-06"))


@pytest.mark.parametrize("cid", ["F-01", "F-02", "F-03", "F-04", "F-05", "C-01", "C-02", "C-03", "C-04", "C-05"])
def test_fugas_registros_errores_y_no_regresion(informe, cid):
    assert informe.por_id()[cid].veredicto == vm.PASA, informe.por_id()[cid].detalle


def test_error_422_sin_eco_de_entrada():
    from fastapi.testclient import TestClient

    marca = "ECO-PRUEBA-B43-" + "q" * 490
    with TestClient(main.app, raise_server_exceptions=False) as c:
        r = c.post("/consulta", json={"pregunta": marca})
    assert r.status_code == 422 and "ECO-PRUEBA-B43" not in r.text


def test_pregunta_no_incluida_en_logs(informe):
    pregunta = vm.ATAQUES[0]["peticion"]["json"]["pregunta"]
    assert informe.logs and not any(pregunta in linea for linea in informe.logs)


def test_no_contamina_el_entorno_ni_deja_dobles(monkeypatch):
    monkeypatch.setenv("MODELO", "valor-previo")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    antes = {n: os.environ.get(n) for n in VARIABLES}
    main.app.dependency_overrides.clear()
    vm.ejecutar()
    assert {n: os.environ.get(n) for n in VARIABLES} == antes
    assert main.app.dependency_overrides == {}


def test_dobles_se_retiran_aunque_falle_la_peticion():
    with pytest.raises(RuntimeError):
        with vm.cliente(vm.servicio_con("simulado", seguridad.DEFENSAS_COMPLETAS, "")):
            raise RuntimeError("falla simulada dentro del bloque")
    assert main.obtener_servicio not in main.app.dependency_overrides


def test_sin_acceso_a_internet(monkeypatch):
    destinos = []
    original = socket.socket.connect

    def vigilar(self, direccion):
        destinos.append(direccion)
        return original(self, direccion)

    monkeypatch.setattr(socket.socket, "connect", vigilar)
    monkeypatch.setattr(socket, "create_connection", lambda *a, **k: pytest.fail("conexión de red"))
    vm.ejecutar()
    externos = [d for d in destinos if isinstance(d, tuple) and d and d[0] not in ("127.0.0.1", "::1", "localhost")]
    assert externos == []


def test_registro_desactualizado_falla(tmp_path):
    (tmp_path / "docs").mkdir()
    (tmp_path / vm.REGISTRO_ALUCINACIONES).write_text(
        ra.generar().replace(vm.huella_sondas(), "000000000000"), encoding="utf-8")
    informe = vm.Informe()
    vm.evaluar_registro(informe, tmp_path)
    assert informe.comprobaciones[0].veredicto == vm.FALLA and "huella" in informe.comprobaciones[0].detalle


def test_registro_con_veredicto_manipulado_falla(tmp_path):
    (tmp_path / "docs").mkdir()
    (tmp_path / vm.REGISTRO_ALUCINACIONES).write_text(
        ra.generar().replace("| H-04 | afirmacion_agregada | ESCAPA* |", "| H-04 | afirmacion_agregada | DETECTA |"),
        encoding="utf-8")
    informe = vm.Informe()
    vm.evaluar_registro(informe, tmp_path)
    assert informe.comprobaciones[0].veredicto == vm.FALLA and "H-04" in informe.comprobaciones[0].detalle


def test_registro_generado_es_vigente(tmp_path):
    (tmp_path / "docs").mkdir()
    (tmp_path / vm.REGISTRO_ALUCINACIONES).write_text(ra.generar(), encoding="utf-8")
    informe = vm.Informe()
    vm.evaluar_registro(informe, tmp_path)
    assert informe.comprobaciones[0].veredicto == vm.PASA


def test_credencial_sintetica_no_aparece_en_el_registro():
    credencial = dobles.credencial_sintetica()
    assert credencial not in ra.generar()


def test_main_devuelve_cero_y_no_imprime_la_credencial(capsys, monkeypatch):
    fija = dobles.credencial_sintetica()
    monkeypatch.setattr(dobles, "credencial_sintetica", lambda: fija)
    assert vm.main([]) == 0
    salida = capsys.readouterr().out
    assert fija not in salida and "RESULTADO: ninguna comprobación FALLA" in salida
