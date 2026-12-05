"""Pruebas de la configuración segura de StockIA (Bloque 38, servicio/config.py y GET /salud).

Solo valores SINTÉTICOS: ninguna clave real, ninguna llamada a Gemini ni a la red.
"""

import logging
import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

from servicio import config  # noqa: E402  (no depende de FastAPI)

try:
    from fastapi.testclient import TestClient

    from servicio.main import app
    FASTAPI, MOTIVO = True, ""
except ModuleNotFoundError as exc:  # pragma: no cover
    FASTAPI, MOTIVO = False, f"falta {exc.name}: activa .venv e instala requirements-dev.txt"

# Valor sintético, con formato reconocible para poder buscarlo, pero que no es una clave de nadie.
SINTETICA = "clave-sintetica-de-prueba-b38-NO-REAL-0000"


def sin_variables():
    return {k: v for k, v in os.environ.items() if k not in ("GEMINI_API_KEY", "ENTORNO")}


class TestConfig(unittest.TestCase):
    def test_entorno_por_defecto(self):
        with mock.patch.dict(os.environ, sin_variables(), clear=True):
            self.assertEqual(config.entorno(), "desarrollo")
        with mock.patch.dict(os.environ, {"ENTORNO": "   "}):
            self.assertEqual(config.entorno(), "desarrollo")

    def test_entorno_definido(self):
        with mock.patch.dict(os.environ, {"ENTORNO": "Pruebas"}):
            self.assertEqual(config.entorno(), "pruebas")

    def test_entorno_desconocido_no_se_refleja(self):
        with mock.patch.dict(os.environ, {"ENTORNO": "<script>alert(1)</script>"}):
            self.assertEqual(config.entorno(), "desconocido")

    def test_modelo_sin_clave(self):
        with mock.patch.dict(os.environ, sin_variables(), clear=True):
            self.assertFalse(config.modelo_configurado())
            self.assertEqual(config.estado_modelo(), "sin clave")
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "  "}):
            self.assertFalse(config.modelo_configurado())

    def test_modelo_configurado(self):
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": SINTETICA}):
            self.assertTrue(config.modelo_configurado())
            self.assertEqual(config.estado_modelo(), "configurado")

    def test_clave_modelo_ausente_lanza_excepcion_sin_valor(self):
        with mock.patch.dict(os.environ, sin_variables(), clear=True):
            with self.assertRaises(config.ConfiguracionIncompleta) as ctx:
                config.clave_modelo()
        self.assertIn("GEMINI_API_KEY", str(ctx.exception))

    def test_clave_modelo_presente(self):
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": SINTETICA}):
            self.assertEqual(config.clave_modelo(), SINTETICA)

    def test_lectura_diferida(self):
        """El valor se lee en cada llamada: cambiar el entorno cambia el resultado sin reimportar."""
        with mock.patch.dict(os.environ, sin_variables(), clear=True):
            self.assertFalse(config.modelo_configurado())
            os.environ["GEMINI_API_KEY"] = SINTETICA
            self.assertTrue(config.modelo_configurado())

    def test_importar_no_lee_la_clave(self):
        """Ningún módulo de servicio/ lee GEMINI_API_KEY a nivel de módulo (solo dentro de funciones)."""
        import ast

        for archivo in (RAIZ / "servicio").glob("*.py"):
            arbol = ast.parse(archivo.read_text(encoding="utf-8"))
            for nodo in arbol.body:
                if isinstance(nodo, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    continue
                if isinstance(nodo, ast.Expr) and isinstance(nodo.value, ast.Constant):
                    continue  # docstring del módulo
                texto = ast.unparse(nodo)
                self.assertNotIn("os.environ", texto, f"{archivo.name}: lectura del entorno al importar")
                self.assertNotIn("getenv", texto, f"{archivo.name}: lectura del entorno al importar")

    def test_arranca_sin_clave_en_proceso_limpio(self):
        r = subprocess.run(
            [sys.executable, "-c",
             "from fastapi.testclient import TestClient; from servicio.main import app;"
             "b = TestClient(app).get('/salud').json(); print(b['modelo'], b['entorno'])"],
            cwd=RAIZ, env=sin_variables(), capture_output=True, text=True, timeout=120)
        if "ModuleNotFoundError" in r.stderr:
            self.skipTest("FastAPI no instalado")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.strip(), "sin clave desarrollo")


@unittest.skipUnless(FASTAPI, MOTIVO)
class TestSalud(unittest.TestCase):
    def setUp(self):
        self.cliente = TestClient(app)

    def test_salud_sin_clave(self):
        with mock.patch.dict(os.environ, sin_variables(), clear=True):
            b = self.cliente.get("/salud").json()
        self.assertEqual((b["estado"], b["modo"], b["entorno"], b["modelo"]), ("ok", "DEMO", "desarrollo", "sin clave"))

    def test_salud_con_clave_sintetica_no_revela_valor(self):
        capturas = []

        class Captura(logging.Handler):
            def emit(self, record):
                capturas.append(record.getMessage())

        raiz = logging.getLogger()
        manejador = Captura()
        raiz.addHandler(manejador)
        try:
            with mock.patch.dict(os.environ, {"GEMINI_API_KEY": SINTETICA, "ENTORNO": "pruebas"}):
                r = self.cliente.get("/salud")
                consulta = self.cliente.post("/consulta", json={"pregunta": "¿Cuántas unidades tenemos de DEMO-001?"})
        finally:
            raiz.removeHandler(manejador)
        self.assertEqual(r.json()["modelo"], "configurado")
        self.assertEqual(r.json()["entorno"], "pruebas")
        for texto in (r.text, str(r.headers), consulta.text, "\n".join(capturas)):
            self.assertNotIn(SINTETICA, texto)
            self.assertNotIn(SINTETICA[:12], texto)
        # Con clave configurada sigue en MODO DEMO: la consulta usa el inventario simulado.
        self.assertEqual(consulta.json()["cantidad"], 12)
        self.assertEqual(consulta.json()["fuente"], "inventario_simulado")

    def test_openapi_salud_no_expone_campo_de_clave(self):
        props = self.cliente.get("/openapi.json").json()["components"]["schemas"]["RespuestaSalud"]["properties"]
        # Bloque 41 añade "motor" (modo solicitado/activo); ningún campo transporta la clave.
        self.assertEqual(set(props), {"estado", "servicio", "version", "modo", "entorno", "modelo", "motor"})
        self.assertEqual(set(props["modelo"]["enum"]), {"configurado", "sin clave"})


if __name__ == "__main__":
    unittest.main()
