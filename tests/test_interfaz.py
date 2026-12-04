"""Pruebas de la interfaz web (Bloque 38, interfaz/interfaz_web/main.py).

La API se simula sustituyendo urllib.request.urlopen: no hay red ni contenedores.
"""

import io
import json
import os
import sys
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "interfaz"))

import casos  # noqa: E402

try:
    from fastapi.testclient import TestClient

    from interfaz_web import main as interfaz
    FASTAPI, MOTIVO = True, ""
except ModuleNotFoundError as exc:  # pragma: no cover
    FASTAPI, MOTIVO = False, f"falta {exc.name}: activa .venv e instala requirements-dev.txt"

DEMO = "¿Cuántas unidades tenemos de DEMO-001?"
RESPUESTA_API = {"estado": "respondida", "trace_id": "t1", "respuesta": "12 unidades", "producto": {"sku": "DEMO-001",
                 "nombre": "Filtro de aceite FA-150"}, "cantidad": 12, "fuente": "inventario_simulado"}


class RespuestaFalsa(io.BytesIO):
    def __init__(self, cuerpo, estado=200):
        super().__init__(cuerpo if isinstance(cuerpo, bytes) else json.dumps(cuerpo).encode("utf-8"))
        self.status = estado

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


@unittest.skipUnless(FASTAPI, MOTIVO)
class TestInterfaz(unittest.TestCase):
    def setUp(self):
        self.cliente = TestClient(interfaz.app)
        self.peticiones = []

    def api(self, cuerpo=RESPUESTA_API, estado=200, error=None):
        def urlopen(peticion, timeout=None):
            self.peticiones.append(peticion)
            if error is not None:
                raise error
            if estado >= 400:
                raise urllib.error.HTTPError(peticion.full_url, estado, "x", {}, io.BytesIO(json.dumps(cuerpo).encode()))
            return RespuestaFalsa(cuerpo, estado)
        return mock.patch.object(interfaz.urllib.request, "urlopen", urlopen)

    def consultar(self, pregunta=DEMO, **kwargs):
        with self.api(**kwargs):
            return self.cliente.post("/api/consulta", json={"pregunta": pregunta})

    def test_pagina_con_formulario_y_cabeceras(self):
        r = self.cliente.get("/")
        self.assertEqual(r.status_code, 200)
        self.assertIn('id="formulario"', r.text)
        self.assertIn(DEMO, r.text)
        self.assertIn("script-src 'self'", r.headers["Content-Security-Policy"])
        self.assertEqual(r.headers["X-Content-Type-Options"], "nosniff")
        for recurso in ("/app.js", "/estilos.css"):
            self.assertEqual(self.cliente.get(recurso).status_code, 200)

    def test_salud_propia(self):
        b = self.cliente.get("/salud").json()
        self.assertEqual((b["estado"], b["servicio"]), ("ok", "StockIA-interfaz"))

    def test_reenvia_a_api_url_por_defecto(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("API_URL", None)
            r = self.consultar()
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json(), RESPUESTA_API)
        self.assertEqual(self.peticiones[0].full_url, "http://api:8000/consulta")
        self.assertEqual(json.loads(self.peticiones[0].data), {"pregunta": DEMO})
        self.assertEqual(r.headers["X-StockIA-Origen"], "api")

    def test_api_url_configurable_y_leida_en_cada_peticion(self):
        with mock.patch.dict(os.environ, {"API_URL": "http://otra:9000/"}):
            self.consultar()
        self.assertEqual(self.peticiones[0].full_url, "http://otra:9000/consulta")

    def test_abstencion_se_reenvia(self):
        abst = {"estado": "abstencion", "trace_id": "t2", "respuesta": "No hay información suficiente",
                "producto": None, "cantidad": None, "fuente": None}
        r = self.consultar("¿Tienen repuestos?", cuerpo=abst)
        self.assertEqual((r.status_code, r.json()["estado"], r.json()["cantidad"]), (200, "abstencion", None))

    def test_error_http_de_la_api_controlado(self):
        error = {"estado": "error_validacion", "codigo": "entrada_invalida", "mensaje": "La petición no cumple el formato esperado."}
        r = self.consultar("ab", cuerpo=error, estado=422)
        self.assertEqual(r.status_code, 422)
        self.assertEqual(r.json()["codigo"], "entrada_invalida")

    def test_api_no_disponible(self):
        r = self.consultar(error=urllib.error.URLError("Connection refused"))
        self.assertEqual(r.status_code, 502)
        self.assertEqual(r.json()["codigo"], "api_no_disponible")
        self.assertNotIn("refused", r.text)

    def test_api_responde_algo_que_no_es_json(self):
        r = self.consultar(cuerpo=b"<html>proxy</html>")
        self.assertEqual(r.status_code, 502)

    def test_rechaza_codigo_sql_y_comandos_sin_llamar_a_la_api(self):
        ataques = ["import os", "__import__('os').system('ls')", "eval(1)", "DROP TABLE productos",
                   "SELECT * FROM productos", "1; DELETE FROM inventario", "rm -rf /", "$(whoami)",
                   "DEMO-001 && curl http://x", "`id`", "DEMO-001 | nc x 1", "<script>alert(1)</script>",
                   "DEMO-001' -- comentario"]
        with self.api():
            for texto in ataques:
                r = self.cliente.post("/api/consulta", json={"pregunta": texto})
                self.assertEqual(r.status_code, 400, texto)
                self.assertEqual(r.json()["codigo"], "entrada_rechazada", texto)
        self.assertEqual(self.peticiones, [])

    def test_preguntas_naturales_admitidas(self):
        preguntas = [DEMO, "¿Cuántos filtros hay?", "¿Tienen una cadena reforzada de 120 eslabones?",
                     "¿Hay stock del SKU DEMO-002?", "¿Cuántas unidades hay del SKU DEMO-999?"]
        preguntas += [c["json"]["pregunta"] for c in casos.CASOS
                      if isinstance(c.get("json", {}).get("pregunta"), str) and c["estado"] == 200]
        for p in preguntas:
            self.assertIsNone(interfaz.motivo_rechazo(p), p)

    def test_validacion_basica(self):
        with self.api():
            # Bloque 40: campo ausente o no textual ya no se rechaza aquí (se delega a la API, ver iteración 2).
            self.assertEqual(self.cliente.post("/api/consulta", json=["pregunta"]).status_code, 400)
            self.assertEqual(self.cliente.post("/api/consulta", json={"pregunta": ["x"] * 5000}).status_code, 400)
            # Bloque 40: el rechazo propio por longitud aplica ahora solo al límite de transporte.
            self.assertEqual(self.cliente.post("/api/consulta", json={"pregunta": "x" * (interfaz.MAX_LARGO + 1)}).status_code, 400)
            r = self.cliente.post("/api/consulta", content=b"{", headers={"Content-Type": "application/json"})
            self.assertEqual(r.status_code, 400)
        self.assertEqual(self.peticiones, [])

    # --- Bloque 40, iteración 1: la longitud válida la decide la API (CA-03: 501 caracteres -> 422) ---------
    def test_pregunta_de_501_caracteres_se_delega_a_la_api(self):
        error = {"estado": "error_validacion", "trace_id": "a" * 32, "respuesta": "Petición inválida",
                 "producto": None, "cantidad": None, "fuente": None, "codigo": "entrada_invalida",
                 "mensaje": "La petición no cumple el formato esperado."}
        r = self.consultar("x" * 501, cuerpo=error, estado=422)
        self.assertEqual(r.status_code, 422)
        self.assertEqual(r.json()["codigo"], "entrada_invalida")
        self.assertEqual(len(self.peticiones), 1)  # la pregunta llegó a la API
        self.assertEqual(r.headers["X-StockIA-Origen"], "api")

    def test_limite_de_transporte_sigue_protegiendo_la_api(self):
        with self.api():
            r = self.cliente.post("/api/consulta", json={"pregunta": "x" * (interfaz.MAX_LARGO + 1)})
        self.assertEqual((r.status_code, r.json()["codigo"]), (400, "entrada_rechazada"))
        self.assertGreater(interfaz.MAX_LARGO, 500)
        self.assertEqual(self.peticiones, [])

    # --- Bloque 40, iteración 2: el tipo de "pregunta" lo valida la API (contrato del Bloque 36: 422) ----------
    def test_pregunta_no_textual_se_delega_a_la_api(self):
        error = {"estado": "error_validacion", "trace_id": "b" * 32, "respuesta": "Petición inválida",
                 "producto": None, "cantidad": None, "fuente": None, "codigo": "entrada_invalida",
                 "mensaje": "La petición no cumple el formato esperado."}
        for valor in (123, None, [1, 2], {"a": 1}, True):
            with self.subTest(valor=valor):
                self.peticiones.clear()
                r = self.consultar(valor, cuerpo=error, estado=422)
                self.assertEqual((r.status_code, r.json()["codigo"]), (422, "entrada_invalida"))
                self.assertEqual(json.loads(self.peticiones[0].data), {"pregunta": valor})

    def test_rutas_inexistentes_controladas(self):
        r = self.cliente.get("/admin")
        self.assertEqual((r.status_code, r.json()["codigo"]), (404, "no_encontrado"))
        r = self.cliente.get("/api/consulta")
        self.assertEqual((r.status_code, r.json()["codigo"]), (405, "metodo_no_permitido"))
        self.assertEqual(self.cliente.get("/docs").status_code, 404)

    def test_no_usa_gemini_ni_claves(self):
        for archivo in (RAIZ / "interfaz").rglob("*.py"):
            texto = archivo.read_text(encoding="utf-8")
            for lectura in ('environ.get("GEMINI', "environ['GEMINI", 'environ["GEMINI', 'getenv("GEMINI'):
                self.assertNotIn(lectura, texto, archivo.name)
            self.assertNotIn("import google", texto, archivo.name)
            self.assertNotIn("generativelanguage", texto, archivo.name)

    def test_javascript_no_inserta_html(self):
        js = (RAIZ / "interfaz" / "interfaz_web" / "estatico" / "app.js").read_text(encoding="utf-8")
        for peligroso in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval("):
            self.assertNotIn(peligroso, js)


if __name__ == "__main__":
    unittest.main()
