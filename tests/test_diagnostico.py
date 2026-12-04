"""Pruebas del diagnóstico de integración (Bloque 39, diagnostico.py). Entorno controlado; sin red."""

import io
import os
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

import diagnostico as dg  # noqa: E402
from servicio.logica import Producto, RepositorioMemoria  # noqa: E402

LIMPIO = {k: v for k, v in os.environ.items() if k not in ("GEMINI_API_KEY", "ENTORNO")}


class TestDiagnostico(unittest.TestCase):
    def setUp(self):
        parche = mock.patch.dict(os.environ, LIMPIO, clear=True)
        parche.start()
        self.addCleanup(parche.stop)

    def test_ejemplos_sin_incumplimientos(self):
        for nombre in ("producto_encontrado", "producto_inexistente", "cantidad_cero"):
            diag = dg.ejecutar_ejemplo(nombre)
            self.assertIsNone(diag.responsable, nombre)
            self.assertEqual([p.estado for p in diag.pasos], [dg.PASA] * 6)

    def test_ejemplos_defectuosos_senalan_al_primer_responsable(self):
        self.assertEqual(dg.ejecutar_ejemplo("esquema_incompatible").responsable, "respuestas")
        diag = dg.ejecutar_ejemplo("campo_renombrado")
        self.assertEqual(diag.responsable, "adaptador HTTP")
        self.assertIn("existencias", diag.pasos[4].detalle)
        self.assertEqual(diag.pasos[5].estado, dg.OMITIDO)

    def test_entrada_invalida_no_culpa_a_un_componente(self):
        diag = dg.diagnosticar("ab")
        self.assertEqual(diag.responsable, "entrada")
        self.assertEqual(dg.codigo(diag), 2)

    def test_inventario_defectuoso(self):
        malo = RepositorioMemoria((Producto("demo-1", "", "x", -1),))
        diag = dg.diagnosticar("DEMO-001", repositorio=malo)
        self.assertEqual(diag.responsable, "inventario")

    def test_no_imprime_la_pregunta_ni_la_clave(self):
        sintetica = "sintetica-diagnostico-" + "0" * 16
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": sintetica}):
            salida = io.StringIO()
            with redirect_stdout(salida):
                codigo = dg.main_cli(["pregunta-privada sobre DEMO-001"])
        self.assertEqual(codigo, 0)
        self.assertNotIn("pregunta-privada", salida.getvalue())
        self.assertNotIn(sintetica, salida.getvalue())
        self.assertIn("modelo 'configurado'", salida.getvalue())

    def test_todos(self):
        with redirect_stdout(io.StringIO()):
            self.assertEqual(dg.main_cli(["--todos"]), 0)

    def test_modo_http_sin_servidor(self):
        with mock.patch.object(dg, "comprobar_http", side_effect=ConnectionError("URLError")), \
                redirect_stdout(io.StringIO()) as salida:
            codigo = dg.main_cli(["--ejemplo", "producto_encontrado", "--http", "http://127.0.0.1:9"])
        self.assertEqual(codigo, 2)
        self.assertIn("NO EJECUTADO", salida.getvalue())


if __name__ == "__main__":
    unittest.main()
