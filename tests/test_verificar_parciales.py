"""Pruebas negativas de verificar_parciales.py y verificar_defectos.py (Bloque 39).

Se trabaja sobre PROYECTOS TEMPORALES sintéticos con cuatro componentes mínimos; el código de StockIA
nunca se modifica. Algunas pruebas lanzan pytest en subprocesos (por eso no están en tests/parciales/).
"""

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

import verificar_defectos as vd  # noqa: E402
import verificar_parciales as vp  # noqa: E402

COMPONENTES = ("uno", "dos", "tres", "cuatro")
RETORNO = '    return {"valor": n * 2, "estado": "ok"}'
MODULO = f'''def calcular(n: int) -> dict:
    if n < 0:
        raise ValueError("negativo")
{RETORNO}
'''
PRUEBAS = '''import pytest

from servicio.m_{c} import calcular


def test_comportamiento():
    assert calcular(2)["valor"] == 4


def test_limite():
    assert calcular(0)["valor"] == 0
    with pytest.raises(ValueError):
        calcular(-1)


def test_contrato_salida():
    for n in (0, 1, 7):
        r = calcular(n)
        assert set(r) == {{"valor", "estado"}}
        assert type(r["valor"]) is int and r["estado"] == "ok"
'''
ENCABEZADO = "| " + " | ".join(vp.COLUMNAS) + " |\n|" + "---|" * 7 + "\n"


def fila(c, detectado="sí"):
    return (f"| `{c}` | `n: int` | `dict` | ninguno | `tests/parciales/test_{c}.py` | D-{c}-1: valor como texto "
            f"| {detectado} |\n")


class Proyecto:
    def __init__(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="stockia-proyecto-")
        self.raiz = Path(self._tmp.name)
        self.escribir("servicio/__init__.py", "")
        shutil.copy(RAIZ / "tests" / "parciales" / "conftest.py", self.raiz / "conftest.tmp")
        self.escribir("tests/parciales/conftest.py", (self.raiz / "conftest.tmp").read_text(encoding="utf-8"))
        (self.raiz / "conftest.tmp").unlink()
        for c in COMPONENTES:
            self.escribir(f"servicio/m_{c}.py", MODULO)
            self.escribir(f"tests/parciales/test_{c}.py", PRUEBAS.format(c=c))
        self.escribir("docs/pruebas_parciales.md", "# Plan\n\n" + ENCABEZADO + "".join(fila(c) for c in COMPONENTES))
        self.catalogo([{"id": f"D-{c}-1", "componente": c, "archivo": f"servicio/m_{c}.py", "original": RETORNO,
                        "reemplazo": RETORNO.replace("n * 2", "str(n * 2)"), "prueba": f"tests/parciales/test_{c}.py",
                        "descripcion": "valor como texto"} for c in COMPONENTES])

    def escribir(self, rel, texto):
        ruta = self.raiz / rel
        ruta.parent.mkdir(parents=True, exist_ok=True)
        ruta.write_text(texto, encoding="utf-8")

    def leer(self, rel):
        return (self.raiz / rel).read_text(encoding="utf-8")

    def catalogo(self, defectos):
        self.escribir("docs/defectos_parciales.json", json.dumps(defectos, ensure_ascii=False))

    def guardar_evidencia(self):
        resultados = vd.ejecutar_catalogo(self.raiz, vd.leer_catalogo(self.raiz))
        self.escribir("docs/evidencia_defectos.json", json.dumps({"defectos": resultados}, ensure_ascii=False))

    def cerrar(self):
        self._tmp.cleanup()


class Base(unittest.TestCase):
    def setUp(self):
        self.p = Proyecto()
        self.addCleanup(self.p.cerrar)

    def estados(self, mutaciones=False):
        return {r.id: r for r in vp.verificar(self.p.raiz, mutaciones=mutaciones)}


class TestProyectoCorrecto(Base):
    def test_todo_pasa_con_mutaciones_reales(self):
        self.p.guardar_evidencia()
        resultados = vp.verificar(self.p.raiz, mutaciones=True)
        self.assertEqual({r.id: r.estado for r in resultados}, {f"PAR-{n}": vp.PASA for n in range(1, 6)},
                         [r.detalle for r in resultados if r.estado != vp.PASA])
        self.assertEqual(vp.codigo_salida(resultados), 0)
        self.assertEqual(self.p.leer("servicio/m_uno.py"), MODULO)  # el original no cambió

    def test_sin_mutaciones_no_es_un_aprobado(self):
        r = self.estados()
        self.assertEqual(r["PAR-5"].estado, vp.NO_EJECUTADO)
        self.assertEqual(vp.codigo_salida(list(r.values())), 2)


class TestPar1(Base):
    def test_1_plan_inexistente(self):
        (self.p.raiz / "docs/pruebas_parciales.md").unlink()
        self.assertEqual(self.estados()["PAR-1"].estado, vp.FALLA)

    def test_2_columnas_incompletas(self):
        plan = self.p.leer("docs/pruebas_parciales.md").replace(" Doble de prueba |", "")
        self.p.escribir("docs/pruebas_parciales.md", plan)
        r = self.estados()["PAR-1"]
        self.assertEqual(r.estado, vp.FALLA)
        self.assertIn("6 columnas", r.detalle)

    def test_3_menos_de_cuatro_componentes(self):
        self.p.escribir("docs/pruebas_parciales.md", ENCABEZADO + "".join(fila(c) for c in COMPONENTES[:3]))
        r = self.estados()["PAR-1"]
        self.assertEqual(r.estado, vp.FALLA)
        self.assertIn("3 componentes", r.detalle)

    def test_4_archivo_de_pruebas_inexistente(self):
        (self.p.raiz / "tests/parciales/test_cuatro.py").unlink()
        r = self.estados()["PAR-1"]
        self.assertEqual(r.estado, vp.FALLA)
        self.assertIn("test_cuatro.py", r.detalle)

    def test_barra_escapada_no_rompe_la_tabla(self):
        plan = self.p.leer("docs/pruebas_parciales.md").replace("| `dict` |", "| `dict \\| None` |")
        self.p.escribir("docs/pruebas_parciales.md", plan)
        self.assertEqual(self.estados()["PAR-1"].estado, vp.PASA)


class TestPar2(Base):
    def test_5_menos_de_tres_pruebas(self):
        texto = self.p.leer("tests/parciales/test_dos.py").replace("def test_limite():", "def ayuda_limite():")
        self.p.escribir("tests/parciales/test_dos.py", texto)
        r = self.estados()["PAR-2"]
        self.assertEqual(r.estado, vp.FALLA)
        self.assertIn("test_dos.py: 2 pruebas", r.detalle)

    def test_6_sin_test_contrato(self):
        texto = self.p.leer("tests/parciales/test_tres.py").replace("test_contrato_salida", "test_forma_salida")
        self.p.escribir("tests/parciales/test_tres.py", texto)
        r = self.estados()["PAR-2"]
        self.assertEqual(r.estado, vp.FALLA)
        self.assertIn("sin prueba test_contrato", r.detalle)

    def test_archivo_no_vinculado_al_componente(self):
        texto = self.p.leer("tests/parciales/test_uno.py").replace("from servicio.m_uno import calcular",
                                                                   "def calcular(n):\n    return {'valor': n * 2, 'estado': 'ok'}")
        self.p.escribir("tests/parciales/test_uno.py", texto)
        self.assertIn("no importa código de StockIA", self.estados()["PAR-2"].detalle)


class TestPar3(Base):
    def comprobar(self, codigo_extra, fragmento):
        texto = self.p.leer("tests/parciales/test_uno.py") + "\n" + codigo_extra + "\n"
        self.p.escribir("tests/parciales/test_uno.py", texto)
        r = self.estados()["PAR-3"]
        self.assertEqual(r.estado, vp.FALLA, codigo_extra)
        self.assertIn(fragmento, r.detalle)

    def test_7_red(self):
        self.comprobar("import socket", "importa socket")
        self.p.escribir("tests/parciales/test_uno.py", PRUEBAS.format(c="uno"))
        self.comprobar("import httpx2", "importa httpx2")

    def test_7_docker_y_procesos(self):
        self.comprobar("import subprocess", "importa subprocess")
        self.p.escribir("tests/parciales/test_uno.py", PRUEBAS.format(c="uno"))
        self.comprobar("COMANDO = 'docker compose up'", "docker compose")

    def test_7_servidor_http_y_testclient(self):
        self.comprobar("from fastapi.testclient import TestClient", "fastapi.testclient")

    def test_8_acceso_al_entorno_real(self):
        self.comprobar("import os\nCLAVE = os.environ.get('GEMINI_API_KEY')", "accede al entorno real")
        self.p.escribir("tests/parciales/test_uno.py", PRUEBAS.format(c="uno"))
        self.comprobar("import os\nX = os.getenv('ENTORNO')", "getenv")

    def test_8_entorno_sin_monkeypatch(self):
        self.comprobar("class Falso:\n    def setenv(self, *a): pass\nFalso().setenv('A', 'b')", "sin monkeypatch")

    def test_clave_con_formato_real(self):
        self.comprobar("CLAVE = '" + "AI" + "za" + "Q" * 35 + "'", "formato de clave")

    def test_conftest_sin_aislamiento(self):
        self.p.escribir("tests/parciales/conftest.py", "import pytest\n")
        self.assertIn("conftest.py sin fixture autouse", self.estados()["PAR-3"].detalle)


class TestPar4(Base):
    def test_9_prueba_rota(self):
        texto = self.p.leer("tests/parciales/test_dos.py").replace('== 4', '== 5')
        self.p.escribir("tests/parciales/test_dos.py", texto)
        r = self.estados()["PAR-4"]
        self.assertEqual(r.estado, vp.FALLA)
        self.assertIn("test_dos.py: código 1, 1 fallidas", r.detalle)

    def test_archivo_sin_pruebas_recolectadas(self):
        self.p.escribir("tests/parciales/test_vacio.py", "VALOR = 1\n")
        r = self.estados()["PAR-4"]
        self.assertEqual(r.estado, vp.FALLA)
        self.assertIn("0 pruebas recolectadas", r.detalle)

    def test_red_bloqueada_en_ejecucion(self):
        """Una conexión que esquiva el análisis estático falla igualmente por el conftest."""
        extra = "\n\ndef test_conecta():\n    __import__('so' + 'cket').create_connection(('203.0.113.1', 80), timeout=1)\n"
        self.p.escribir("tests/parciales/test_uno.py", PRUEBAS.format(c="uno") + extra)
        r = self.estados()["PAR-4"]
        self.assertEqual(r.estado, vp.FALLA)
        self.assertIn("test_uno.py", r.detalle)


class TestPar5(Base):
    def test_10_defecto_no_detectado(self):
        defectos = vd.leer_catalogo(self.p.raiz)
        defectos[1].update(original='        raise ValueError("negativo")', reemplazo='        raise ValueError("otro")')
        self.p.catalogo(defectos)
        r = vp.verificar(self.p.raiz, mutaciones=True)[4]
        self.assertEqual(r.estado, vp.FALLA)
        self.assertIn("D-dos-1: NO DETECTADO", r.detalle)
        self.assertIn("el plan dice 'sí'", r.detalle)

    def test_defecto_detectado_por_otro_componente(self):
        defectos = vd.leer_catalogo(self.p.raiz)
        defectos[0]["prueba"] = "tests/parciales/test_dos.py"
        self.p.catalogo(defectos)
        self.assertIn("lo debe detectar tests/parciales/test_uno.py", vp.verificar(self.p.raiz)[4].detalle)

    def test_componente_sin_defecto_y_sin_evidencia(self):
        self.p.catalogo(vd.leer_catalogo(self.p.raiz)[:3])
        detalle = vp.verificar(self.p.raiz)[4].detalle
        self.assertIn("cuatro: sin defecto", detalle)
        self.assertIn("no existe evidencia guardada", detalle)


class TestVerificarDefectos(Base):
    def test_detectado_y_original_intacto(self):
        inf = vd.mutar(self.p.raiz, "servicio/m_uno.py", RETORNO, RETORNO.replace("n * 2", "str(n * 2)"),
                       "tests/parciales/test_uno.py")
        self.assertEqual(inf.resultado, vd.DETECTADO)
        self.assertTrue(inf.original_sin_cambios)
        self.assertEqual(self.p.leer("servicio/m_uno.py"), MODULO)

    def test_10_no_detectado(self):
        inf = vd.mutar(self.p.raiz, "servicio/m_uno.py", '"negativo"', '"otro"', "tests/parciales/test_uno.py")
        self.assertEqual(inf.resultado, vd.NO_DETECTADO)

    def test_11_reemplazo_ambiguo_o_inexistente(self):
        for original, mensaje in (("n", "ambiguo"), ('"', "ambiguo"), ("texto que no existe", "no aparece")):
            with self.assertRaisesRegex(vd.MutacionRechazada, mensaje):
                vd.mutar(self.p.raiz, "servicio/m_uno.py", original, "x", "tests/parciales/test_uno.py")
        self.assertEqual(self.p.leer("servicio/m_uno.py"), MODULO)
        with self.assertRaisesRegex(vd.MutacionRechazada, "idéntico"):
            vd.mutar(self.p.raiz, "servicio/m_uno.py", RETORNO, RETORNO, "tests/parciales/test_uno.py")

    def test_12_rutas_fuera_del_repositorio(self):
        exterior = Path(tempfile.gettempdir()) / "fuera_b39.py"
        for archivo, prueba in (("../m_uno.py", "tests/parciales/test_uno.py"),
                                (str(exterior), "tests/parciales/test_uno.py"),
                                ("C:/Windows/win.ini", "tests/parciales/test_uno.py"),
                                ("servicio/../../x.py", "tests/parciales/test_uno.py"),
                                ("tests/parciales/test_uno.py", "tests/parciales/test_uno.py"),  # no es código
                                (".env", "tests/parciales/test_uno.py"),
                                ("servicio/m_uno.py", "../test_uno.py"),
                                ("servicio/m_uno.py", "servicio/m_dos.py"),                     # no es prueba
                                ("servicio/no_existe.py", "tests/parciales/test_uno.py")):
            with self.subTest(archivo=archivo, prueba=prueba), self.assertRaises(vd.MutacionRechazada):
                vd.mutar(self.p.raiz, archivo, RETORNO, "x", prueba)

    def test_13_error_de_importacion_no_es_deteccion(self):
        inf = vd.mutar(self.p.raiz, "servicio/m_uno.py", "def calcular(n: int) -> dict:",
                       "import modulo_inexistente_b39\n\n\ndef calcular(n: int) -> dict:", "tests/parciales/test_uno.py")
        self.assertEqual(inf.resultado, vd.INVALIDO)
        self.assertIn("código 2", inf.motivo)

    def test_13_error_de_sintaxis_no_es_deteccion(self):
        inf = vd.mutar(self.p.raiz, "servicio/m_uno.py", RETORNO, "    return {", "tests/parciales/test_uno.py")
        self.assertEqual(inf.resultado, vd.INVALIDO)
        self.assertIn("no compila", inf.motivo)

    def test_prueba_rota_sin_defecto_no_es_deteccion(self):
        self.p.escribir("tests/parciales/test_uno.py", PRUEBAS.format(c="uno").replace("== 4", "== 5"))
        inf = vd.mutar(self.p.raiz, "servicio/m_uno.py", RETORNO, RETORNO.replace("n * 2", "str(n * 2)"),
                       "tests/parciales/test_uno.py")
        self.assertEqual(inf.resultado, vd.INVALIDO)
        self.assertIn("SIN el defecto", inf.motivo)

    def test_la_copia_excluye_archivos_sensibles(self):
        for rel in (".env", "servicio/.env", "tests/parciales/datos.csv", ".git/config", "servicio/__pycache__/x.pyc",
                    "servicio/clave.pem", "tests/parciales/captura.png"):
            self.p.escribir(rel, "SINTETICO")
        copiados = vd.subconjunto(self.p.raiz)
        self.assertIn("servicio/m_uno.py", copiados)
        for rel in (".env", "servicio/.env", "tests/parciales/datos.csv", ".git/config", "servicio/__pycache__/x.pyc",
                    "servicio/clave.pem", "tests/parciales/captura.png"):
            self.assertNotIn(rel, copiados)

    def test_cli_rechaza_sin_ejecutar(self):
        r = subprocess.run([sys.executable, str(RAIZ / "verificar_defectos.py"), "--archivo", "../x.py", "--original", "a",
                            "--reemplazo", "b", "--prueba", "tests/parciales/test_inventario.py"],
                           capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, 2)
        self.assertIn("RECHAZADO", r.stdout)


if __name__ == "__main__":
    unittest.main()
