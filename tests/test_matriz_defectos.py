"""Defectos intencionales REALES contra la matriz (Bloque 42) y herramientas asociadas.

Cada defecto de ejecutar_matriz.DEFECTOS se aplica en una COPIA temporal mediante verificar_defectos.mutar
(el repositorio original se comprueba por hash) y se ejecuta tests/test_matriz_ejecucion.py en la copia.
Se exige DETECTADO por el escenario previsto: una falla de importación o de recolección no cuenta.
Este archivo no forma parte de la prueba que se ejecuta en las copias (evita la recursión).
"""

import hashlib
import json
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

import ejecutar_matriz as em  # noqa: E402
import verificar_defectos as vd  # noqa: E402
import verificar_matriz as vm  # noqa: E402


def _sha(rel: str) -> str:
    return hashlib.sha256((RAIZ / rel).read_bytes()).hexdigest()


@pytest.fixture(scope="module")
def defectos():
    antes = {d["archivo"]: _sha(d["archivo"]) for d in em.DEFECTOS}
    resultados = {r["id"]: r for r in em.ejecutar_defectos()}
    despues = {d["archivo"]: _sha(d["archivo"]) for d in em.DEFECTOS}
    return resultados, antes, despues


@pytest.mark.parametrize("defecto", em.DEFECTOS, ids=[d["id"] for d in em.DEFECTOS])
def test_defecto_detectado_por_su_escenario(defecto, defectos):
    resultados, _, _ = defectos
    r = resultados[defecto["id"]]
    assert r["resultado"] == vd.DETECTADO, r["motivo"]
    assert set(defecto["espera"]) <= set(r["fallan"])
    assert r["pruebas_base"] == r["pruebas_mutado"] > 0  # la suite se ejecutó entera en ambos casos
    assert r["original_sin_cambios"]


def test_repositorio_original_intacto(defectos):
    _, antes, despues = defectos
    assert antes == despues


def test_evidencia_guardada_coincide_con_la_ejecucion(defectos):
    resultados, _, _ = defectos
    evidencia = json.loads((RAIZ / em.EVIDENCIA_DEFECTOS).read_text(encoding="utf-8"))
    assert evidencia["huella_matriz"] == em.huella(em.cargar()[0])
    for d in evidencia["defectos"]:
        assert (d["resultado"], d["fallan"]) == (resultados[d["id"]]["resultado"], resultados[d["id"]]["fallan"])


def test_diagnostico_reproduce_un_escenario(capsys):
    import diagnostico

    assert diagnostico.main_cli(["--matriz", "MP-02"]) == 0
    salida = capsys.readouterr().out
    assert "Resultado: PASA" in salida and "cantidad 0" in salida
    assert diagnostico.main_cli(["--matriz", "MP-99"]) == 2


def test_verificador_real_pasa():
    resultados = vm.verificar(ejecutar=vm._ejecucion_en_proceso)
    assert all(r.estado == vm.PASA for r in resultados), [(r.id, r.detalle) for r in resultados if r.estado != vm.PASA]


def test_modo_http_sin_servidor_es_entorno(tmp_path):
    """--url (httpx2 real) contra un puerto sin servidor: entorno, código 2, nunca PASA.
    Se usan 2 escenarios: en Windows cada conexión rechazada tarda unos 2 s en reintentos."""
    reducida = tmp_path / "matriz_reducida.py"
    reducida.write_text("from matriz_pruebas import MATRIZ as _M\nMATRIZ = _M[:2]\n", encoding="utf-8")
    resultados, motor = em.ejecutar_matriz(str(reducida), url="http://127.0.0.1:9")
    assert len(resultados) == 2
    assert motor == "desconocido"
    assert all(r.http == em.SIN_CONEXION and r.clasificacion == "entorno" for r in resultados)
    assert em.codigo_salida(resultados) == 2
