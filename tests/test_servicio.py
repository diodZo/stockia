"""Pruebas del servicio HTTP de StockIA (Bloque 35 / hito H1).

Requieren las dependencias de requirements.txt en el entorno virtual (.venv).
Sin FastAPI instalado se omiten con un motivo explícito; no se dan por aprobadas.
Usan solo datos ficticios (DEMO-001 a DEMO-020, DEMO-999) y TestClient, sin red ni Uvicorn.
"""

import ast
import io
import os
import re
import subprocess
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

try:
    from fastapi.testclient import TestClient

    from servicio import logica
    from servicio.esquemas import RespuestaConsulta
    from servicio.main import app, obtener_servicio
    import verificar_servicio as vs
    DEPENDENCIAS, MOTIVO = True, ""
except ModuleNotFoundError as exc:  # pragma: no cover
    DEPENDENCIAS, MOTIVO = False, f"falta {exc.name}: activa .venv e instala requirements.txt"

import ficha_datos as fd  # noqa: E402

FICHA = fd.leer_ficha()
CAMPOS = {"estado", "trace_id", "respuesta", "producto", "cantidad", "fuente"}
RE_UNIDADES = re.compile(r"\d+\s+unidad")


def entorno_sin_claves():
    return {k: v for k, v in os.environ.items() if k not in ("GEMINI_API_KEY", "GOOGLE_API_KEY")}


@unittest.skipUnless(DEPENDENCIAS, MOTIVO)
class BaseServicio(unittest.TestCase):
    def setUp(self):
        self.cliente = TestClient(app, raise_server_exceptions=False)
        self.addCleanup(app.dependency_overrides.clear)

    def consultar(self, pregunta):
        r = self.cliente.post("/consulta", json={"pregunta": pregunta})
        return r, r.json()


class TestArranqueYSalud(BaseServicio):
    # 1. Arranque sin credenciales de Gemini (proceso aparte, sin variables de IA)
    def test_arranque_sin_claves_de_gemini(self):
        r = subprocess.run(
            [sys.executable, "-c",
             "from fastapi.testclient import TestClient; from servicio.main import app;"
             "print(TestClient(app).get('/salud').status_code)"],
            cwd=RAIZ, env=entorno_sin_claves(), capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.strip(), "200")

    # 14. Importación del módulo sin llamadas de red
    def test_importacion_sin_red(self):
        r = subprocess.run(
            [sys.executable, "-c",
             "import socket\n"
             "def b(*a, **k): raise RuntimeError('red')\n"
             "socket.socket.connect = b; socket.create_connection = b; socket.getaddrinfo = b\n"
             "import servicio.main; print('ok')"],
            cwd=RAIZ, env=entorno_sin_claves(), capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stderr)

    # 2. Endpoint de salud
    def test_salud(self):
        r = self.cliente.get("/salud")
        self.assertEqual(r.status_code, 200)
        # Bloque 38: los 4 campos heredados no cambian; se añaden entorno y modelo (no sensibles).
        # entorno_sin_claves() no se aplica al proceso de pruebas, así que se fija el entorno aquí.
        with mock.patch.dict(os.environ, {"ENTORNO": ""}, clear=False):
            os.environ.pop("GEMINI_API_KEY", None)
            r = self.cliente.get("/salud")
        self.assertEqual(r.json(), {"estado": "ok", "servicio": "StockIA", "version": "0.2.0", "modo": "DEMO",
                                    "entorno": "desarrollo", "modelo": "sin clave",
                                    # Bloque 41: motor declarado; por defecto simulado y sin respaldo.
                                    "motor": {"solicitado": "simulado", "activo": "simulado", "respaldo_permitido": False, "respaldo_en_uso": False, "integracion_disponible": True}})
        self.assertEqual(r.headers["X-StockIA-Modo"], "DEMO")
        self.assertEqual(r.headers["X-StockIA-Motor"], "simulado")


class TestConsulta(BaseServicio):
    # 3. Pregunta válida  /  9. SKU existente
    def test_sku_existente(self):
        r, b = self.consultar("¿Cuántas unidades hay del SKU DEMO-001?")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(b["estado"], "respondida")
        self.assertEqual(b["producto"], {"sku": "DEMO-001", "nombre": "Filtro de aceite FA-150"})
        self.assertEqual((b["cantidad"], b["fuente"]), (12, "inventario_simulado"))
        self.assertIn("12 unidades", b["respuesta"])

    def test_sku_en_minusculas(self):
        _, b = self.consultar("¿hay stock de demo-004?")
        self.assertEqual((b["producto"]["sku"], b["cantidad"]), ("DEMO-004", 40))

    def test_por_nombre_y_por_descripcion(self):
        _, b = self.consultar("¿Cuántas unidades quedan de Filtro de aceite FA-150?")
        self.assertEqual(b["producto"]["sku"], "DEMO-001")
        _, b = self.consultar("¿Tienen una cadena reforzada de 120 eslabones?")
        self.assertEqual(b["producto"]["sku"], "DEMO-003")

    # 10. SKU inexistente
    def test_sku_inexistente(self):
        r, b = self.consultar("¿Cuántas unidades hay del SKU DEMO-999?")
        self.assertEqual(r.status_code, 200)  # sin resultado no es un error del servidor
        self.assertEqual(b["estado"], "abstencion")
        self.assertIsNone(b["producto"]); self.assertIsNone(b["cantidad"]); self.assertIsNone(b["fuente"])
        self.assertIn("DEMO-999", b["respuesta"])

    # 11. Producto agotado: existe, cantidad 0, no es abstención
    def test_producto_agotado(self):
        _, b = self.consultar("¿Hay stock del SKU DEMO-002?")
        self.assertEqual(b["estado"], "respondida")
        self.assertEqual(b["cantidad"], 0)
        self.assertIn("0 unidades", b["respuesta"])

    def test_sin_informacion_y_ambigua(self):
        for pregunta in ("¿Tienen repuestos?", "¿Cuántos filtros hay?", "¿Hay DEMO-001 y DEMO-002?"):
            r, b = self.consultar(pregunta)
            self.assertEqual((r.status_code, b["estado"], b["cantidad"]), (200, "abstencion", None), pregunta)
        _, b = self.consultar("¿Cuántos filtros hay?")
        self.assertIn("DEMO-001", b["respuesta"]); self.assertIn("DEMO-005", b["respuesta"])

    # 12. Ausencia de cantidades inventadas
    def test_no_inventa_cantidades(self):
        for pregunta in ("¿Cuántas unidades hay del SKU DEMO-999?", "¿Tienen repuestos?", "¿Cuántos filtros hay?"):
            _, b = self.consultar(pregunta)
            self.assertIsNone(b["cantidad"])
            self.assertIsNone(RE_UNIDADES.search(b["respuesta"]), b["respuesta"])

    def test_cantidad_sale_de_la_fuente(self):
        modificados = tuple(logica.Producto(p.sku, p.nombre, p.descripcion, 7 if p.sku == "DEMO-001" else p.existencias)
                            for p in logica.PRODUCTOS_DEMO)
        servicio = logica.ServicioConsulta(logica.RepositorioMemoria(modificados))
        app.dependency_overrides[obtener_servicio] = lambda: servicio
        _, b = self.consultar("¿Cuántas unidades hay del SKU DEMO-001?")
        self.assertEqual(b["cantidad"], 7)

    def test_error_interno_controlado(self):
        class Roto:
            def consultar(self, pregunta, trace_id=None):
                raise RuntimeError("secreto interno")
        app.dependency_overrides[obtener_servicio] = lambda: Roto()
        with self.assertLogs("stockia.http", "ERROR"):
            r, b = self.consultar("¿Cuántas unidades hay del SKU DEMO-001?")
        self.assertEqual((r.status_code, b["estado"], b["cantidad"]), (500, "error_interno", None))
        self.assertTrue(b["trace_id"])
        self.assertNotIn("secreto", b["respuesta"])


class TestValidacion(BaseServicio):
    # 4. Solicitud vacía
    def test_pregunta_vacia_y_solo_espacios(self):
        for valor in ("", "   "):
            r = self.cliente.post("/consulta", json={"pregunta": valor})
            self.assertEqual(r.status_code, 422)
            b = r.json()
            self.assertEqual((b["estado"], b["cantidad"]), ("error_validacion", None))
            self.assertTrue(b["trace_id"])

    def test_cuerpo_ausente_campo_ausente_y_pregunta_larga(self):
        for kwargs in ({}, {"json": {"texto": "DEMO-001"}}, {"json": {"pregunta": "x" * 501}},
                       {"json": {"pregunta": 123}}, {"json": ["DEMO-001"]}):
            r = self.cliente.post("/consulta", **kwargs)
            self.assertEqual(r.status_code, 422, kwargs)
            self.assertEqual(r.json()["estado"], "error_validacion")
        self.assertEqual(self.cliente.post("/consulta", json={"pregunta": "x" * 500}).status_code, 200)

    # 5. JSON malformado
    def test_json_malformado(self):
        r = self.cliente.post("/consulta", content=b'{"pregunta": ', headers={"Content-Type": "application/json"})
        self.assertEqual(r.status_code, 422)
        self.assertEqual(r.json()["estado"], "error_validacion")
        self.assertIn("JSON", r.json()["respuesta"])

    def test_error_no_repite_la_entrada(self):
        r = self.cliente.post("/consulta", json={"pregunta": "dato-sensible " * 60})
        self.assertNotIn("dato-sensible", r.text)


class TestContrato(BaseServicio):
    # 6. Esquema estable en todos los casos
    # Bloque 36: los errores 422 conservan los 6 campos y añaden el contrato común (codigo, mensaje, campos).
    def test_esquema_estable(self):
        peticiones = [{"pregunta": p} for p in ("¿Cuántas unidades hay del SKU DEMO-001?", "¿Hay stock del SKU DEMO-002?",
                                                 "¿Cuántas unidades hay del SKU DEMO-999?", "¿Tienen repuestos?", "")]
        peticiones.append({"texto": "x"})
        trazas = set()
        for cuerpo in peticiones:
            r = self.cliente.post("/consulta", json=cuerpo)
            b = r.json()
            esperados = CAMPOS if r.status_code == 200 else CAMPOS | {"codigo", "mensaje", "campos"}
            self.assertEqual(set(b), esperados, cuerpo)
            RespuestaConsulta.model_validate(b)
            trazas.add(b["trace_id"])
        self.assertEqual(len(trazas), len(peticiones))

    # 16. La ruta aprobada es singular
    def test_ruta_singular(self):
        rutas = app.openapi()["paths"]
        self.assertIn("post", rutas["/consulta"])
        self.assertNotIn("/consultas", rutas)
        self.assertEqual(self.cliente.post("/consultas", json={"pregunta": "DEMO-001"}).status_code, 404)

    def test_solo_lectura(self):
        metodos = {m for ops in app.openapi()["paths"].values() for m in ops}
        self.assertFalse(metodos & {"put", "patch", "delete"})

    def test_producto_por_sku_extension(self):
        r = self.cliente.get("/productos/DEMO-002")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["cantidad"], 0)
        self.assertEqual(self.cliente.get("/productos/DEMO-999").status_code, 404)


class TestDocumentacion(BaseServicio):
    # 7. OpenAPI
    def test_docs_redoc_openapi(self):
        self.assertIn("swagger-ui", self.cliente.get("/docs").text)
        self.assertEqual(self.cliente.get("/redoc").status_code, 200)
        esquema = self.cliente.get("/openapi.json").json()
        self.assertEqual(esquema["info"]["title"], "StockIA")
        op = esquema["paths"]["/consulta"]["post"]
        self.assertTrue(op["summary"] and op["description"] and op["tags"])
        # Bloque 41: 503 si el motor solicitado no está disponible y el respaldo no está permitido.
        self.assertEqual(set(op["responses"]), {"200", "422", "500", "503"})

    # 8. Modelos con descripciones
    def test_campos_descritos(self):
        esquemas = app.openapi()["components"]["schemas"]
        for modelo in vs.MODELOS_STOCKIA:
            for campo, prop in esquemas[modelo]["properties"].items():
                self.assertTrue(prop.get("description"), f"{modelo}.{campo}")

    def test_catalogo_igual_a_la_ficha(self):
        demo = [(p.sku, p.nombre, p.descripcion, p.existencias) for p in logica.PRODUCTOS_DEMO]
        self.assertEqual(demo, [(p.sku, p.nombre, p.descripcion, p.existencias) for p in FICHA.productos])


class TestSeparacion(BaseServicio):
    # 13. Separación entre HTTP y lógica
    def test_logica_no_importa_http(self):
        arbol = ast.parse((RAIZ / "servicio" / "logica.py").read_text(encoding="utf-8"))
        modulos = {a.name.split(".")[0] for n in ast.walk(arbol) if isinstance(n, ast.Import) for a in n.names}
        modulos |= {n.module.split(".")[0] for n in ast.walk(arbol) if isinstance(n, ast.ImportFrom) and n.module}
        self.assertFalse(modulos & {"fastapi", "starlette", "uvicorn", "httpx", "httpx2"})

    def test_logica_se_prueba_sin_http(self):
        servicio = logica.crear_servicio_demo()
        r = servicio.consultar("¿Hay stock del SKU DEMO-002?")
        self.assertEqual((r.estado, r.cantidad, r.fuente), ("respondida", 0, "inventario_simulado"))
        self.assertEqual(servicio.consultar("¿Tienen repuestos?").estado, "abstencion")

    def test_repositorio_es_solo_lectura(self):
        repo = logica.RepositorioMemoria()
        with self.assertRaises(TypeError):
            repo._por_sku["DEMO-001"] = None  # MappingProxyType no admite escritura
        with self.assertRaises(AttributeError):
            repo.obtener("DEMO-001").existencias = 99  # dataclass congelada

    def test_logs_sin_pregunta(self):
        with self.assertLogs("stockia", "INFO") as logs:
            _, b = self.consultar("¿Cuántas unidades hay del SKU DEMO-001? texto-privado")
        self.assertTrue(any(b["trace_id"] in l and "estado=respondida" in l for l in logs.output))
        self.assertFalse(any("texto-privado" in l for l in logs.output))


class TestVerificador(BaseServicio):
    def ejecutar_main(self):
        with redirect_stdout(io.StringIO()) as salida:
            codigo = vs.main([])
        return codigo, salida.getvalue()

    def test_verificador_real_sin_fallos(self):
        a, b = vs.ejecutar(app, FICHA)
        self.assertEqual([r.id for r in a + b if r.estado == vs.FALLA], [])
        estados = {r.id: r.estado for r in b}
        for ca in ("CA-01", "CA-02", "CA-03", "CA-18", "CA-19"):
            self.assertEqual(estados[ca], vs.PASA, ca)
        self.assertEqual(estados["CA-17"], vs.PENDIENTE)
        self.assertEqual(sum(e == vs.PASA for e in estados.values()), 5)  # solo H1 se declara cumplido

    def test_main_devuelve_0(self):
        codigo, salida = self.ejecutar_main()
        self.assertEqual(codigo, 0, salida)
        self.assertIn("5 PASA, 14 PENDIENTE, 0 FALLA", salida)

    # 15. El verificador detecta una respuesta rota
    def test_detecta_respuesta_rota(self):
        class ServicioRoto:
            """Devuelve siempre el mismo trace_id y una cantidad inventada."""
            repositorio = logica.RepositorioMemoria()

            def consultar(self, pregunta, trace_id=None):
                return logica.ResultadoConsulta("respondida", "fijo", "99 unidades", logica.ProductoRef("DEMO-001", "x"),
                                                99, "inventario_simulado")

            def obtener_producto(self, sku):
                return None

        app.dependency_overrides[obtener_servicio] = lambda: ServicioRoto()
        a, b = vs.ejecutar(app, FICHA)
        fallidos = {r.id for r in a + b if r.estado == vs.FALLA}
        self.assertIn("CA-18", fallidos)  # trace_id repetido
        self.assertIn("CA-15", fallidos)  # cantidades distintas de la ficha
        self.assertIn("A-06", fallidos)   # ejemplos incoherentes con la ficha

    def test_main_devuelve_1_con_fallo(self):
        app.dependency_overrides[obtener_servicio] = lambda: None  # servicio ausente: error interno
        with self.assertLogs("stockia.http", "ERROR"):  # cada consulta registra su error_interno
            codigo, salida = self.ejecutar_main()
        self.assertEqual(codigo, 1)
        self.assertIn("FALLA", salida)


if __name__ == "__main__":
    unittest.main()
