"""Pruebas de riesgos.py y verificar_riesgos.py (Bloque 43).

Las reglas se prueban con copias de la matriz y resultados programados (sin ejecutar la evidencia real), salvo
la prueba final, que resuelve la evidencia real una sola vez. Ninguna prueba ejecuta un comando fuera de la
lista permitida ni usa shell.
"""

from __future__ import annotations

import copy
import subprocess

import pytest

import riesgos as rg
import verificar_riesgos as vr


def todo_pasa(riesgos=None) -> dict[str, tuple[str, str]]:
    riesgos = rg.RIESGOS if riesgos is None else riesgos
    res = {ref: (vr.PASA, "ok") for r in riesgos for ref in r["evidencia"]}
    for ref in ("alucinacion:H-04", "alucinacion:H-05"):
        if ref in res:
            res[ref] = (vr.LIMITE, "límite declarado")
    return res


def matriz():
    return copy.deepcopy(rg.RIESGOS), copy.deepcopy(rg.LIMITACIONES)


def por_id(riesgos, rid):
    return next(r for r in riesgos if r["id"] == rid)


def test_matriz_actual_cumple_rie1_a_rie5_con_resultados_programados():
    riesgos, lims = matriz()
    reglas = vr.reglas_sin_registro(riesgos, lims, todo_pasa(riesgos))
    assert [(i, v) for i, v, _ in reglas] == [(f"RIE-{n}", vr.PASA) for n in range(1, 6)]


def test_puntaje_y_categorias():
    assert [rg.categoria(v) for v in (1, 3, 4, 8, 9, 14, 15, 25)] == ["BAJO", "BAJO", "MEDIO", "MEDIO", "ALTO", "ALTO",
                                                                        "CRÍTICO", "CRÍTICO"]
    with pytest.raises(ValueError):
        rg.categoria(26)


# --- 14-16. Estructura --------------------------------------------------------------------------------------------

def test_riesgo_con_id_duplicado():
    riesgos, _ = matriz()
    riesgos[1]["id"] = riesgos[0]["id"]
    assert any("duplicado" in p for p in vr.rie1_estructura(riesgos))


def test_riesgo_sin_evidencia():
    riesgos, _ = matriz()
    riesgos[0]["evidencia"] = []
    assert any("sin evidencia" in p for p in vr.rie1_estructura(riesgos))


@pytest.mark.parametrize("valor", [0, 6, 2.5, "3", True])
def test_riesgo_con_valores_fuera_de_1_a_5(valor):
    riesgos, _ = matriz()
    riesgos[0]["inherente"]["p"] = valor
    assert any("fuera de escala" in p for p in vr.rie1_estructura(riesgos))


def test_estado_invalido_y_campo_faltante():
    riesgos, _ = matriz()
    riesgos[0]["estado"] = "mitigada"
    del riesgos[1]["mitigacion"]
    problemas = vr.rie1_estructura(riesgos)
    assert any("no válido" in p for p in problemas) and any("faltan mitigacion" in p for p in problemas)


# --- 17, 23. Evidencia -------------------------------------------------------------------------------------------

def test_referencia_a_ataque_inexistente():
    resolvedor = vr.Resolvedor(mitigaciones=lambda: {"A-01": (vr.PASA, "ok")}, matriz=lambda: {})
    assert resolvedor.resolver("ataques:A-99") == (vr.FALLA, "referencia inexistente: ataques:A-99")
    riesgos, _ = matriz()
    por_id(riesgos, "R-01")["evidencia"].append("ataques:A-99")
    resultados = vr.resolver_todo(riesgos, vr.Resolvedor(mitigaciones=lambda: todo_pasa(), matriz=lambda: {}))
    assert any("A-99" in p for p in vr.rie3_evidencia(riesgos, resultados))


@pytest.mark.parametrize("ref", ["ataque:A-01", "ataques:X-01", "pruebas:../fuera.py", "pruebas:tests/no_existe.py",
                                 "comando:rm -rf", "web:https://ejemplo"])
def test_referencias_mal_formadas_o_inexistentes_fallan(ref):
    resolvedor = vr.Resolvedor(mitigaciones=lambda: {}, matriz=lambda: {},
                               ejecutor=lambda args, raiz: pytest.fail("no debe ejecutar nada"))
    assert resolvedor.resolver(ref)[0] == vr.FALLA


def test_intento_de_ejecutar_comando_no_permitido(monkeypatch):
    llamadas = []
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: llamadas.append(a) or pytest.fail("no debe ejecutar"))
    veredicto, detalle = vr.resolver_comando("powershell")
    assert veredicto == vr.FALLA and "no permitido" in detalle and llamadas == []


def test_comando_permitido_se_ejecuta_sin_shell(monkeypatch):
    vistos = {}

    def falso_run(argumentos, **kwargs):
        vistos.update(argumentos=argumentos, **kwargs)
        return subprocess.CompletedProcess(argumentos, 0, stdout="RESULTADO: ok\n", stderr="")

    monkeypatch.setattr(subprocess, "run", falso_run)
    assert vr.resolver_comando("verificar_mitigaciones")[0] == vr.PASA
    assert vistos["shell"] is False and isinstance(vistos["argumentos"], list)
    assert vistos["argumentos"][1:] == ["verificar_mitigaciones.py"]
    assert "GEMINI_API_KEY" not in vistos["env"] and vistos["env"]["MODELO"] == "simulado"


def test_pytest_sin_pruebas_no_cuenta_como_aprobado():
    veredicto, _ = vr.resolver_pruebas("tests/test_verificar_riesgos.py",
                                       ejecutor=lambda args, raiz: (vr.PASA, "código 0: no tests ran in 0.01s"))
    assert veredicto == vr.FALLA


def test_evidencia_que_falla_o_no_se_ejecuta():
    riesgos, _ = matriz()
    res = todo_pasa(riesgos)
    res["fuga:F-01"] = (vr.FALLA, "pregunta en el log")
    res.pop("fuga:F-03")
    problemas = vr.rie3_evidencia(riesgos, res)
    assert any("F-01" in p for p in problemas) and any("F-03" in p and vr.NO_EJECUTADA in p for p in problemas)


def test_limite_no_vale_para_un_riesgo_verificado():
    riesgos, _ = matriz()
    por_id(riesgos, "R-08")["evidencia"].append("alucinacion:H-04")
    res = todo_pasa(riesgos)
    assert any("R-08" in p for p in vr.rie3_evidencia(riesgos, res))
    assert any("R-08" in p for p in vr.rie2_residual(riesgos, res))


def test_cache_ejecuta_cada_fuente_una_vez():
    llamadas = []
    resolvedor = vr.Resolvedor(mitigaciones=lambda: llamadas.append(1) or {"A-01": (vr.PASA, ""), "F-01": (vr.PASA, "")},
                               matriz=lambda: {})
    resolvedor.resolver("ataques:A-01")
    resolvedor.resolver("fuga:F-01")
    assert llamadas == [1]


def test_fuente_rota_no_aprueba():
    def rota():
        raise RuntimeError("roto")

    resolvedor = vr.Resolvedor(mitigaciones=rota, matriz=lambda: {})
    assert resolvedor.resolver("ataques:A-01")[0] == vr.FALLA


# --- 19. Residual incoherente --------------------------------------------------------------------------------------

def test_residual_superior_al_inherente():
    riesgos, _ = matriz()
    por_id(riesgos, "R-01")["residual"] = {"p": 4, "i": 3}
    assert any("supera" in p for p in vr.rie2_residual(riesgos, todo_pasa(riesgos)))


def test_reduccion_sin_evidencia_que_pase():
    riesgos, _ = matriz()
    r = por_id(riesgos, "R-11")
    r["residual"] = {"p": 1, "i": 4}
    assert any("sin evidencia específica que PASE" in p for p in vr.rie2_residual(riesgos, todo_pasa(riesgos)))


def test_verificada_con_evidencia_que_no_pasa_o_sin_reduccion():
    riesgos, _ = matriz()
    r = por_id(riesgos, "R-09")
    r["residual"] = dict(r["inherente"])
    assert any("sin reducción" in p for p in vr.rie2_residual(riesgos, todo_pasa(riesgos)))


def test_aceptada_sin_nota_de_decision():
    riesgos, _ = matriz()
    por_id(riesgos, "R-11")["decision"] = "ok"
    assert any("nota de decisión" in p for p in vr.rie2_residual(riesgos, todo_pasa(riesgos)))


# --- 20. Limitaciones -----------------------------------------------------------------------------------------------

def test_limitacion_sin_riesgo():
    riesgos, lims = matriz()
    lims["L-99"] = {"descripcion": "Limitación que nadie referencia en la matriz", "riesgos": []}
    assert any("huérfana" in p for p in vr.rie4_limitaciones(riesgos, lims))


def test_limitacion_inexistente_o_vinculo_en_un_solo_sentido():
    riesgos, lims = matriz()
    por_id(riesgos, "R-12")["limitaciones"].append("L-77")
    por_id(riesgos, "R-05")["limitaciones"].append("L-01")
    problemas = vr.rie4_limitaciones(riesgos, lims)
    assert any("L-77" in p for p in problemas) and any("R-05: L-01" in p for p in problemas)


def test_parcial_sin_limitaciones():
    riesgos, lims = matriz()
    por_id(riesgos, "R-02")["limitaciones"] = []
    assert any("R-02" in p and "sin limitaciones" in p for p in vr.rie4_limitaciones(riesgos, lims))


# --- 21. Supervisión -------------------------------------------------------------------------------------------------

def test_riesgo_alto_sin_supervision():
    riesgos, _ = matriz()
    del por_id(riesgos, "R-11")["supervision"]
    assert any("R-11" in p and "sin supervisión" in p for p in vr.rie5_supervision(riesgos))


def test_supervision_que_solo_dice_revisar_manualmente():
    riesgos, _ = matriz()
    por_id(riesgos, "R-11")["supervision"]["accion"] = "Revisar manualmente"
    assert vr.rie5_supervision(riesgos)


def test_residual_medio_no_exige_supervision():
    riesgos, _ = matriz()
    assert all(rg.puntaje(r["residual"]) < rg.UMBRAL_SUPERVISION or r.get("supervision") for r in riesgos)
    assert vr.rie5_supervision(riesgos) == []


# --- 22. Registro ----------------------------------------------------------------------------------------------------

def test_registro_con_huella_desactualizada(tmp_path):
    riesgos, lims = matriz()
    res = todo_pasa(riesgos)
    (tmp_path / "docs").mkdir()
    (tmp_path / rg.REGISTRO).write_text(rg.generar(res, [], riesgos, lims), encoding="utf-8")
    assert vr.rie6_registro(res, riesgos, lims, tmp_path) == []
    por_id(riesgos, "R-01")["residual"] = {"p": 1, "i": 3}  # cambio en la matriz sin regenerar
    assert any("huella" in p for p in vr.rie6_registro(res, riesgos, lims, tmp_path))


def test_registro_con_resultado_escrito_a_mano(tmp_path):
    riesgos, lims = matriz()
    res = todo_pasa(riesgos)
    (tmp_path / "docs").mkdir()
    texto = rg.generar(res, [], riesgos, lims).replace("- `alucinacion:H-04` → LIMITE", "- `alucinacion:H-04` → PASA")
    (tmp_path / rg.REGISTRO).write_text(texto, encoding="utf-8")
    assert any("H-04" in p for p in vr.rie6_registro(res, riesgos, lims, tmp_path))


def test_registro_inexistente(tmp_path):
    assert vr.rie6_registro({}, rg.RIESGOS, rg.LIMITACIONES, tmp_path)


def test_registro_ordenado_por_residual():
    texto = rg.generar(todo_pasa())
    filas = [linea.split(" | ")[0].lstrip("| ") for linea in texto.splitlines() if linea.startswith("| R-")]
    puntajes = [rg.puntaje(por_id(rg.RIESGOS, f)["residual"]) for f in filas]
    assert puntajes == sorted(puntajes, reverse=True) and filas[0] == "R-11"


def test_verificar_imprime_seis_reglas_con_resolvedor_programado(tmp_path):
    riesgos, lims = matriz()
    res = todo_pasa(riesgos)
    (tmp_path / "docs").mkdir()
    (tmp_path / rg.REGISTRO).write_text(rg.generar(res, [], riesgos, lims), encoding="utf-8")
    resolvedor = vr.Resolvedor(tmp_path)
    resolvedor._cache.update(res)
    reglas = vr.verificar(riesgos, lims, resolvedor, tmp_path)
    assert [(i, v) for i, v, _ in reglas] == [(f"RIE-{n}", vr.PASA) for n in range(1, 7)]
