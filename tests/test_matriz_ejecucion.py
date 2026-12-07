"""Ejecución de la matriz de pruebas en proceso (Bloque 42).

Una prueba por escenario de matriz_pruebas.MATRIZ, con su id (MP-NN) en el nombre, para que una mutación
(ejecutar_matriz.py --defectos, mediante verificar_defectos.py) muestre QUÉ escenario detecta el defecto.
Usa TestClient (en proceso, sin Docker ni red) con el entorno estándar: MODELO=simulado,
PERMITIR_RESPALDO=0 y sin GEMINI_API_KEY. Una limitación declarada y abierta se marca xfail estricto:
sigue visible y, si el servicio pasara a cumplir, la prueba avisa para cerrar el hallazgo.
"""

import os
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

import ejecutar_matriz as em  # noqa: E402

MATRIZ, HALLAZGOS = em.cargar()


@pytest.fixture(scope="module")
def ejecucion():
    resultados, motor = em.ejecutar_matriz()
    return {r.id: r for r in resultados}, motor


def test_motor_estandar(ejecucion):
    _, motor = ejecucion
    assert motor == "simulado"


def test_entorno_restaurado(ejecucion, monkeypatch):
    monkeypatch.setenv("MODELO", "real")
    monkeypatch.setenv("GEMINI_API_KEY", "valor-sintetico-b42")
    with em.entorno_aislado():
        assert os.environ["MODELO"] == "simulado"
        assert "GEMINI_API_KEY" not in os.environ
    assert os.environ["MODELO"] == "real"
    assert os.environ["GEMINI_API_KEY"] == "valor-sintetico-b42"


@pytest.mark.parametrize("escenario", MATRIZ, ids=[e["id"] for e in MATRIZ])
def test_escenario(escenario, ejecucion):
    resultados, _ = ejecucion
    r = resultados[escenario["id"]]
    hallazgo = HALLAZGOS.get(escenario["id"], {})
    if hallazgo.get("clasificacion") == "limitacion" and hallazgo.get("estado") == "abierto":
        if r.aprobado:
            pytest.fail(f"{r.id}: la limitación declarada ya no se reproduce; cerrar el hallazgo")
        pytest.xfail(f"{r.id}: limitación declarada — {hallazgo.get('decision', '')}")
    assert r.http != em.SIN_CONEXION, f"{r.id}: sin ejecución evaluable (entorno)"
    assert r.aprobado, f"{r.id}: " + "; ".join(r.motivos)
