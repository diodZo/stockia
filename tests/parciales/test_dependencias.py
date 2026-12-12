"""Dependencias fijadas de StockIA (Bloque 45): evidencia de R-13 en la matriz de riesgos.

Comprueba lo que SÍ está mitigado (dependencias directas e imagen base con versión exacta) y que la limitación L-11
siga declarada mientras las transitivas no estén fijadas. No instala nada ni consulta la red.
"""

from __future__ import annotations

import re
from pathlib import Path

import riesgos
from servicio import VERSION  # noqa: F401  (vincula las pruebas al código de StockIA)

RAIZ = Path(__file__).resolve().parents[2]
REQUISITOS = ("requirements.txt", "requirements-dev.txt", "interfaz/requirements.txt")
RE_FIJADA = re.compile(r"^([A-Za-z0-9_.-]+)==\d+(\.\d+)*$")


def lineas(archivo):
    return [l.strip() for l in (RAIZ / archivo).read_text(encoding="utf-8").splitlines()
            if l.strip() and not l.strip().startswith("#")]


def fijadas(archivo):
    return {m.group(1).lower(): l for l in lineas(archivo) if (m := RE_FIJADA.match(l))}


def test_contrato_dependencias_directas_fijadas():
    for archivo in REQUISITOS:
        for linea in lineas(archivo):
            if linea.startswith("-r "):
                assert (RAIZ / Path(archivo).parent / linea[3:].strip()).is_file(), linea
                continue
            assert RE_FIJADA.match(linea), f"{archivo}: '{linea}' no está fijada con =="


def test_api_e_interfaz_usan_las_mismas_versiones():
    api, interfaz = fijadas("requirements.txt"), fijadas("interfaz/requirements.txt")
    assert interfaz and all(api.get(n) == l for n, l in interfaz.items())


def test_imagenes_base_con_version_exacta():
    for dockerfile in ("Dockerfile", "interfaz/Dockerfile"):
        desde = [l for l in (RAIZ / dockerfile).read_text(encoding="utf-8").splitlines() if l.startswith("FROM ")]
        assert desde and all(re.match(r"^FROM python:\d+\.\d+\.\d+-", l) for l in desde), dockerfile


def test_limitacion_declarada_mientras_las_transitivas_no_esten_fijadas():
    todas = set()
    for archivo in REQUISITOS:
        todas |= set(fijadas(archivo))
    if {"starlette", "opentelemetry-api"} - todas:
        assert "R-13" in riesgos.LIMITACIONES["L-11"]["riesgos"]
        r13 = next(r for r in riesgos.RIESGOS if r["id"] == "R-13")
        assert r13["residual"] == r13["inherente"], "fijar las directas no reduce R-13"
