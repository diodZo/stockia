"""Pruebas parciales del verificador de decisiones y limitaciones (Bloque 45): DEC-1 a DEC-7.

Cada defecto se introduce en una COPIA en memoria de docs/decisiones.md, docs/limitaciones.md o el README (o en un
directorio temporal); los archivos del repositorio no se modifican. Las fuentes (riesgos, sondas, matriz y sesión)
se copian y se alteran solo dentro de la prueba.
"""

from __future__ import annotations

import copy
from pathlib import Path

import pytest

import riesgos as rg
import verificar_decisiones as vd
import verificar_riesgos as vr
from servicio import VERSION  # noqa: F401  (vincula las pruebas al código de StockIA)

RAIZ = Path(__file__).resolve().parents[2]
DECISIONES = (RAIZ / vd.DECISIONES).read_text(encoding="utf-8")
LIMITACIONES = (RAIZ / vd.LIMITACIONES).read_text(encoding="utf-8")
README = (RAIZ / vd.README).read_text(encoding="utf-8")


@pytest.fixture
def fuentes():
    return copy.deepcopy(vd.Fuentes.del_repositorio())


def dec(texto=DECISIONES):
    decisiones, problemas = vd.leer_decisiones(texto)
    return decisiones, problemas


def lim(texto=LIMITACIONES):
    return vd.leer_limitaciones(texto)


def fila(texto, lid):
    return next(l for l in texto.splitlines() if l.startswith(f"| {lid} |"))


def con_celda(texto, lid, indice, valor):
    original = fila(texto, lid)
    celdas = vd.celdas(original)
    celdas[indice] = valor
    return texto.replace(original, "| " + " | ".join(c.replace("|", "\\|") for c in celdas) + " |")


# --- Contrato ---------------------------------------------------------------------------------------------------------

def test_contrato_documentos_del_repositorio():
    r = {rid: v for rid, v, _ in vd.verificar(RAIZ)}
    assert all(r[f"DEC-{n}"] == "PASA" for n in range(1, 7))
    assert r["DEC-7"] == "PENDIENTE"  # sin transferencia humana: nunca PASA con datos inventados


def test_contrato_decisiones_y_limitaciones_leidas():
    decisiones, problemas = dec()
    assert problemas == [] and len(decisiones) >= vd.MIN_DECISIONES
    assert [d.id for d in decisiones][:7] == [f"D-0{n}" for n in range(1, 8)]
    filas, problemas = lim()
    assert problemas == [] and all(f.id.startswith("LIM-") for f in filas)


def test_contrato_d07_conserva_su_significado():
    d07 = next(d for d in dec()[0] if d.id == "D-07")
    assert "Gemini" in d07.titulo  # no se reutiliza el ID para otra decisión


# --- DEC-1 y DEC-2 ------------------------------------------------------------------------------------------------

def test_duplicacion_de_decision():
    duplicado = DECISIONES + "\n## D-03 — Otra decisión con el mismo ID\n\n- Estado: vigente\n"
    assert "D-03: ID duplicado" in vd.dec1_completas(*dec(duplicado), RAIZ)


def test_decision_sin_costo():
    sin_costo = DECISIONES.replace("- Costo: Ningún resultado dice nada", "- Notas: Ningún resultado dice nada", 1)
    assert any(p.startswith("D-02: faltan o están vacíos Costo") for p in vd.dec1_completas(*dec(sin_costo), RAIZ))


def test_costo_generico():
    decisiones, _ = dec()
    decisiones[0].campos["Costo"] = "Es más fácil y mejor."
    assert any(p.startswith("D-01: costo genérico") for p in vd.dec2_costos(decisiones))


@pytest.mark.parametrize("valor", ["Ninguna.", "", "Mejor que lo demás, más fácil."])
def test_alternativas_inexistentes_o_genericas(valor):
    decisiones, _ = dec()
    decisiones[1].campos["Alternativas descartadas"] = valor
    assert any(p.startswith("D-02:") and "alternativas" in p for p in vd.dec2_costos(decisiones))


def test_estado_invalido_y_reemplazo_sin_destino():
    decisiones, _ = dec()
    decisiones[2].campos["Estado"] = "propuesta"
    decisiones[3].campos["Estado"] = "reemplazada"
    p = vd.dec1_completas(decisiones, [], RAIZ)
    assert any("D-03: estado «propuesta» no válido" in x for x in p)
    assert any("D-04: reemplazada sin indicar" in x for x in p)


def test_evidencia_inexistente():
    decisiones, _ = dec()
    decisiones[0].campos["Evidencia"] = "`servicio/no_existe.py`"
    assert "D-01: la evidencia no existe: servicio/no_existe.py" in vd.dec1_completas(decisiones, [], RAIZ)


def test_menos_de_cinco_decisiones():
    decisiones, _ = dec()
    assert any("se exigen al menos 5" in p for p in vd.dec1_completas(decisiones[:4], [], RAIZ))


# --- DEC-3 y DEC-6 ------------------------------------------------------------------------------------------------

def test_readme_sin_referencia_a_decision():
    decisiones, _ = dec()
    readme = README.replace("| D-09 |", "| D-xx |")
    assert any("el README no cita D-09" in p for p in vd.dec3_readme(decisiones, readme))


def test_readme_cita_decision_inexistente_y_sin_enlaces():
    decisiones, _ = dec()
    readme = (README + "\nVer D-42.\n").replace("](docs/limitaciones.md)", "](docs/otro.md)")
    p = vd.dec3_readme(decisiones, readme)
    assert any("inexistentes: D-42" in x for x in p) and "el README no enlaza docs/limitaciones.md" in p


def test_referencias_de_ataques_no_son_decisiones():
    decisiones, _ = dec()
    assert vd.dec3_readme(decisiones, README + "\n`ataques:D-77` es una comprobación.\n") == []


def test_readme_sin_limitacion():
    filas, _ = lim()
    readme = README.replace("LIM-05", "LIM-xx")
    assert "el README no cita LIM-05" in vd.dec6_readme(filas, readme)
    assert any("inexistentes: LIM-77" in p for p in vd.dec6_readme(filas, README + "\nLIM-77\n"))


# --- DEC-4 --------------------------------------------------------------------------------------------------------

def test_limitacion_sin_origen(fuentes):
    filas, prob = lim(con_celda(LIMITACIONES, "LIM-06", 2, "sin evidencia"))
    assert "LIM-06: sin origen verificable (limitación sin soporte)" in vd.dec4_completas(filas, prob, fuentes, RAIZ)


def test_limitacion_omitida(fuentes):
    texto = LIMITACIONES.replace(fila(LIMITACIONES, "LIM-02") + "\n", "")
    p = vd.dec4_completas(*lim(texto), fuentes, RAIZ)
    assert any("falta registrar riesgos:L-06" in x for x in p)
    assert any("falta registrar alucinacion:H-05" in x for x in p)


def test_limitacion_inventada(fuentes):
    inventada = "| LIM-16 | No hace algo que nadie declaró en ninguna fuente. | `riesgos:L-99` | R-01 (parcial, MEDIO) | " \
                "Efecto inventado para la prueba. | Nada. Revisar: nunca, es inventada. |"
    sin_doc = "| LIM-17 | Otra limitación sin fuente verificable aquí. | `doc:docs/no_existe.md` | R-01 (parcial, MEDIO) " \
              "| Efecto inventado para la prueba. | Nada. Revisar: nunca, es inventada. |"
    texto = LIMITACIONES.replace(fila(LIMITACIONES, "LIM-11"), fila(LIMITACIONES, "LIM-11") + "\n" + inventada
                                 + "\n" + sin_doc)
    p = vd.dec4_completas(*lim(texto), fuentes, RAIZ)
    assert any("LIM-16: el origen `riesgos:L-99` no existe" in x for x in p)
    assert any("LIM-17: el origen `doc:docs/no_existe.md` no existe" in x for x in p)


def test_nueva_limitacion_en_la_fuente_sin_registrar(fuentes):
    fuentes.limitaciones_riesgos["L-12"] = {"descripcion": "Limitación nueva de prueba.", "riesgos": ["R-01"]}
    fuentes.hallazgos["MP-03"] = {"clasificacion": "limitacion", "estado": "abierto", "decision": "x" * 20}
    p = vd.dec4_completas(*lim(), fuentes, RAIZ)
    assert any("falta registrar riesgos:L-12" in x for x in p)
    assert any("falta registrar hallazgo:MP-03" in x for x in p)


def test_fila_malformada_con_columnas_de_mas(fuentes):
    original = fila(LIMITACIONES, "LIM-04")
    filas, prob = lim(LIMITACIONES.replace(original, original + " columna extra |"))
    assert any("fila malformada (7 columnas" in x for x in prob)
    assert "LIM-04" not in {f.id for f in filas}  # no se ignora en silencio: se informa
    assert any("falta registrar riesgos:L-03" in x for x in vd.dec4_completas(filas, prob, fuentes, RAIZ))


def test_barra_vertical_escapada_es_valida():
    texto = con_celda(LIMITACIONES, "LIM-06", 4, "La vendedora reformula A | B con el SKU exacto del producto.")
    assert "\\|" in fila(texto, "LIM-06")
    filas, prob = lim(texto)
    assert prob == [] and "A | B" in next(f.efecto for f in filas if f.id == "LIM-06")


def test_id_mal_formado_y_duplicado(fuentes):
    texto = LIMITACIONES.replace("| LIM-09 |", "| LIM-9 |").replace("| LIM-08 |", "| LIM-07 |")
    filas, prob = lim(texto)
    assert any("«LIM-9» con formato inválido" in x for x in prob)
    assert "LIM-07: ID duplicado" in vd.dec4_completas(filas, prob, fuentes, RAIZ)


# --- DEC-5 --------------------------------------------------------------------------------------------------------

def test_limitacion_sin_riesgo(fuentes):
    filas, _ = lim(con_celda(LIMITACIONES, "LIM-04", 3, "—"))
    assert "LIM-04: riesgo sin el formato «R-NN (estado, CATEGORÍA)»" in vd.dec5_utiles(filas, fuentes)


def test_riesgo_residual_incoherente(fuentes):
    filas, _ = lim(con_celda(LIMITACIONES, "LIM-11", 3, "R-13 (parcial, MEDIO)"))
    assert "LIM-11: R-13 figura (parcial, MEDIO) y en riesgos.py es (aceptada, ALTO)" in vd.dec5_utiles(filas, fuentes)


def test_riesgo_verificado_no_admite_limitacion(fuentes):
    filas, _ = lim(con_celda(LIMITACIONES, "LIM-06", 3, "R-08 (verificada, MEDIO)"))
    assert any("LIM-06: R-08 está «verificada»" in p for p in vd.dec5_utiles(filas, fuentes))


def test_riesgos_distintos_de_los_vinculados(fuentes):
    filas, _ = lim(con_celda(LIMITACIONES, "LIM-03", 3, "R-01 (parcial, MEDIO)"))
    assert any("LIM-03: riesgos ['R-01'] distintos" in p for p in vd.dec5_utiles(filas, fuentes))


def test_limitacion_sin_efecto_ni_revision(fuentes):
    texto = con_celda(LIMITACIONES, "LIM-05", 4, "—")
    texto = con_celda(texto, "LIM-05", 5, "Se acepta mientras la respuesta use plantilla.")
    p = vd.dec5_utiles(lim(texto)[0], fuentes)
    assert "LIM-05: sin efecto descrito" in p and any("LIM-05: sin decisión o sin condición" in x for x in p)


def test_riesgo_residual_cambiado_en_la_matriz(fuentes):
    # Si alguien baja el residual de R-11 en riesgos.py, la tabla de limitaciones deja de ser coherente.
    next(r for r in fuentes.riesgos if r["id"] == "R-11")["residual"] = {"p": 1, "i": 4}
    assert any("LIM-01: R-11 figura (aceptada, ALTO)" in p for p in vd.dec5_utiles(lim()[0], fuentes))


# --- DEC-7 --------------------------------------------------------------------------------------------------------

def sesion_con_producto():
    return {"observaciones": [{"id": "T-01", "pasada": 1, "causa": "producto", "referencia": "LIM-01",
                               "descripcion": "Preguntó por la compatibilidad con su moto"}]}


def test_producto_observado_sin_registrar(fuentes):
    fuentes.sesion = sesion_con_producto()
    filas, prob = lim()
    assert "T-01: LIM-01 no cita `transferencia:T-01` en su origen" in vd.dec7_transferencia(filas, fuentes)
    assert any("falta registrar transferencia:T-01" in p for p in vd.dec4_completas(filas, prob, fuentes, RAIZ))
    fuentes.sesion["observaciones"][0]["referencia"] = "LIM-42"
    assert any("sin limitación registrada (LIM-42)" in p for p in vd.dec7_transferencia(filas, fuentes))


def test_producto_observado_registrado(fuentes):
    fuentes.sesion = sesion_con_producto()
    texto = con_celda(LIMITACIONES, "LIM-01", 2, "`riesgos:L-09`, `alucinacion:H-04`, `transferencia:T-01`")
    filas, prob = lim(texto)
    assert vd.dec7_transferencia(filas, fuentes) == []
    assert vd.dec4_completas(filas, prob, fuentes, RAIZ) == []


def test_sin_sesion_dec7_pendiente(fuentes):
    fuentes.sesion = None
    assert vd.dec7_transferencia(lim()[0], fuentes) is None
    assert "proceso:TRA-2" in fuentes.requeridas()


# --- Huellas, secretos y archivos ---------------------------------------------------------------------------------

def test_huella_de_riesgos_desactualizada(tmp_path):
    (tmp_path / "docs").mkdir()
    (tmp_path / rg.REGISTRO).write_text((RAIZ / rg.REGISTRO).read_text(encoding="utf-8"), encoding="utf-8")
    riesgos = copy.deepcopy(rg.RIESGOS)
    mensaje = "huella desactualizada: regenerar con riesgos.py --escribir"
    # Sin resultados en vivo (no se ejecuta la evidencia aquí): solo interesa la huella.
    assert mensaje not in vr.rie6_registro({}, riesgos, rg.LIMITACIONES, tmp_path)
    next(r for r in riesgos if r["id"] == "R-13")["decision"] += " Cambio sin regenerar."
    assert mensaje in vr.rie6_registro({}, riesgos, rg.LIMITACIONES, tmp_path)


def test_secreto_sintetico_en_documento():
    sintetica = "AIza" + "Q" * 35  # construido en ejecución: no es una clave
    p = vd.secretos(vd.DECISIONES, DECISIONES + f"\nclave {sintetica}\n")
    assert p and "datos con formato sensible" in p[0] and sintetica not in p[0]
    assert vd.secretos(vd.DECISIONES, DECISIONES) == [] and vd.secretos(vd.LIMITACIONES, LIMITACIONES) == []


def test_verificador_sin_archivos(tmp_path, fuentes):
    r = vd.verificar(tmp_path, fuentes)
    assert [v for _, v, _ in r] == ["FALLA"] * 7
    assert "no existe docs/decisiones.md, docs/limitaciones.md, README.md" in r[0][2]


def test_control_de_proceso_desconocido(fuentes):
    filas, _ = lim(con_celda(LIMITACIONES, "LIM-14", 3, "proceso: XYZ-9"))
    assert "LIM-14: control de proceso desconocido «XYZ-9»" in vd.dec5_utiles(filas, fuentes)
