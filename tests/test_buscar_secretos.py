"""Pruebas del detector de secretos (Bloque 38, buscar_secretos.py).

Todos los secretos son SINTÉTICOS y se construyen en tiempo de ejecución (concatenando partes),
para que este archivo no contenga literales con formato de clave. Los repositorios Git son
temporales: no se toca el historial ni el índice de StockIA. Las pruebas con Docker real solo se
ejecutan con STOCKIA_DOCKER_TESTS=1 y eliminan la imagen de prueba que crean.
"""

import io
import json
import os
import secrets
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

import buscar_secretos as bs  # noqa: E402

NOMBRE = "GEMINI_" + "API_KEY"
CLAVE_GOOGLE = "AI" + "za" + "Sy" + "Q" * 33          # formato de clave de Google, valor inventado
CLAVE_LITERAL = "sintetica-" + "b38-" + "valor-no-real"  # sin formato conocido; se detecta por el nombre


def git(raiz, *args):
    return subprocess.run(["git", *args], cwd=raiz, capture_output=True, text=True, check=True)


class Repo:
    """Repositorio Git temporal con la estructura mínima de StockIA."""

    def __init__(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.raiz = Path(self._tmp.name)
        git(self.raiz, "init", "-q")
        self.escribir(".gitignore", ".env\n.env.*\n!.env.example\n")
        self.escribir(".env.example", f"{NOMBRE}=\nENTORNO=desarrollo\n")
        self.escribir("app.py", "import os\n\ndef clave():\n    return os.environ.get('X', '')\n")

    def escribir(self, rel, texto):
        ruta = self.raiz / rel
        ruta.parent.mkdir(parents=True, exist_ok=True)
        ruta.write_text(texto, encoding="utf-8")

    def cerrar(self):
        self._tmp.cleanup()


class BaseRepo(unittest.TestCase):
    def setUp(self):
        self.repo = Repo()
        self.addCleanup(self.repo.cerrar)

    def resultado(self, id_):
        return {r.id: r for r in bs.verificar(self.repo.raiz, [])}[id_]


class TestRepositorioLimpio(BaseRepo):
    def test_repositorio_limpio_pasa_y_sec5_no_ejecutada(self):
        resultados = bs.verificar(self.repo.raiz, [])
        estados = {r.id: r.estado for r in resultados}
        self.assertEqual(estados, {"SEC-1": bs.PASA, "SEC-2": bs.PASA, "SEC-3": bs.PASA, "SEC-4": bs.PASA,
                                   "SEC-5": bs.NO_EJECUTADA})
        self.assertEqual(bs.codigo_salida(resultados), 2)  # NO EJECUTADA no es PASA


class TestSec1(BaseRepo):
    def test_asignacion_en_python(self):
        self.repo.escribir("servicio/ajustes.py", f'{NOMBRE} = "{CLAVE_LITERAL}"\n')
        r = self.resultado("SEC-1")
        self.assertEqual(r.estado, bs.FALLA)
        self.assertEqual([(h.ubicacion, h.variable) for h in r.hallazgos], [("servicio/ajustes.py:1", NOMBRE)])

    def test_valor_con_formato_de_clave_con_nombre_inocente(self):
        self.repo.escribir("config.py", f'AJUSTE = "{CLAVE_GOOGLE}"\n')
        self.assertEqual(self.resultado("SEC-1").estado, bs.FALLA)

    def test_referencias_y_vacios_no_son_secretos(self):
        self.repo.escribir("compose.yaml", f"services:\n  api:\n    environment:\n      {NOMBRE}: ${{{NOMBRE}:-}}\n")
        self.repo.escribir("ok.py", f'VARIABLE = "{NOMBRE}"\nx = {{"{NOMBRE}": ""}}\nclave = os.environ["{NOMBRE}"]\n')
        self.assertEqual(self.resultado("SEC-1").estado, bs.PASA)

    def test_dockerfile_inseguro(self):
        self.repo.escribir("Dockerfile", f"FROM python:3.11.18-slim-trixie\nARG {NOMBRE}\nENV {NOMBRE}=${NOMBRE}\n")
        r = self.resultado("SEC-1")
        self.assertEqual(r.estado, bs.FALLA)
        self.assertEqual(sorted(h.ubicacion for h in r.hallazgos), ["Dockerfile:2", "Dockerfile:3"])

    def test_compose_con_build_arg_de_credencial(self):
        self.repo.escribir("compose.yaml", "services:\n  api:\n    build:\n      context: .\n      args:\n"
                                           f"        - {NOMBRE}\n    image: x:1\n")
        r = self.resultado("SEC-1")
        self.assertEqual(r.estado, bs.FALLA)
        self.assertIn("build.args", r.hallazgos[0].regla)

    def test_compose_con_valor_literal(self):
        self.repo.escribir("compose.yaml", f"services:\n  api:\n    environment:\n      {NOMBRE}: {CLAVE_LITERAL}\n")
        self.assertEqual(self.resultado("SEC-1").estado, bs.FALLA)

    def test_archivo_ignorado_no_es_versionable(self):
        self.repo.escribir(".env", f"{NOMBRE}={CLAVE_GOOGLE}\n")
        self.assertEqual(self.resultado("SEC-1").estado, bs.PASA)  # lo cubren SEC-2 y SEC-3


class TestSec2Sec3(BaseRepo):
    def test_sin_regla_en_gitignore(self):
        self.repo.escribir(".gitignore", "__pycache__/\n")
        self.assertEqual(self.resultado("SEC-2").estado, bs.FALLA)

    def test_env_forzado_en_el_indice(self):
        self.repo.escribir(".env", f"{NOMBRE}={CLAVE_LITERAL}\n")
        git(self.repo.raiz, "add", "-f", ".env")
        r = self.resultado("SEC-3")
        self.assertEqual(r.estado, bs.FALLA)
        self.assertEqual(r.hallazgos[0].ubicacion, ".env")

    def test_env_variante_versionada(self):
        self.repo.escribir("interfaz/.env.produccion", "ENTORNO=produccion\n")
        git(self.repo.raiz, "add", "-f", "interfaz/.env.produccion")
        self.assertEqual(self.resultado("SEC-3").estado, bs.FALLA)

    def test_env_example_versionado_es_correcto(self):
        git(self.repo.raiz, "add", ".env.example")
        self.assertEqual(self.resultado("SEC-3").estado, bs.PASA)

    def test_fuera_de_git_no_ejecutada(self):
        with tempfile.TemporaryDirectory() as tmp:
            raiz = Path(tmp)
            (raiz / ".env.example").write_text(f"{NOMBRE}=\n", encoding="utf-8")
            estados = {r.id: r.estado for r in bs.verificar(raiz, [])}
        self.assertEqual((estados["SEC-2"], estados["SEC-3"]), (bs.NO_EJECUTADA, bs.NO_EJECUTADA))


class TestSec4(BaseRepo):
    def test_env_example_con_valor_secreto(self):
        self.repo.escribir(".env.example", f"{NOMBRE}={CLAVE_LITERAL}\nENTORNO=desarrollo\n")
        r = self.resultado("SEC-4")
        self.assertEqual(r.estado, bs.FALLA)
        self.assertEqual(r.hallazgos[0].variable, NOMBRE)

    def test_env_example_con_formato_de_clave_en_otra_variable(self):
        self.repo.escribir(".env.example", f"{NOMBRE}=\nOTRA={CLAVE_GOOGLE}\n")
        self.assertEqual(self.resultado("SEC-4").estado, bs.FALLA)

    def test_env_example_ausente(self):
        (self.repo.raiz / ".env.example").unlink()
        self.assertEqual(self.resultado("SEC-4").estado, bs.FALLA)


# --- SEC-5 con Docker simulado -----------------------------------------------------------------

def completado(salida="", codigo=0):
    return subprocess.CompletedProcess([], codigo, salida, "")


class DockerFalso:
    def __init__(self, env=None, historial=None, archivos="", motor=True, imagen=True):
        self.env = env if env is not None else ["PATH=/usr/bin", "PYTHONUNBUFFERED=1"]
        self.historial = historial if historial is not None else ["CMD [\"uvicorn\"]", "ENV PYTHONUNBUFFERED=1"]
        self.archivos, self.motor, self.imagen = archivos, motor, imagen

    def __call__(self, *args, **kwargs):
        if args[:2] == ("docker", "info"):
            return completado("28.3.2") if self.motor else completado("", 1)
        if args[:3] == ("docker", "image", "inspect"):
            return completado(json.dumps({"Env": self.env, "Labels": None})) if self.imagen else completado("", 1)
        if args[:2] == ("docker", "history"):
            return completado("\n".join(self.historial))
        if args[:2] == ("docker", "run"):
            return completado(self.archivos)
        raise AssertionError(args)


class TestSec5(unittest.TestCase):
    def test_sin_imagen_no_ejecutada(self):
        self.assertEqual(bs.sec5([], DockerFalso()).estado, bs.NO_EJECUTADA)

    def test_docker_detenido_no_ejecutada(self):
        self.assertEqual(bs.sec5(["x:1"], DockerFalso(motor=False)).estado, bs.NO_EJECUTADA)

    def test_imagen_inexistente_no_ejecutada(self):
        self.assertEqual(bs.sec5(["x:1"], DockerFalso(imagen=False)).estado, bs.NO_EJECUTADA)

    def test_imagen_limpia_pasa(self):
        self.assertEqual(bs.sec5(["x:1"], DockerFalso()).estado, bs.PASA)

    def test_secreto_en_config_env(self):
        r = bs.sec5(["x:1"], DockerFalso(env=["PATH=/usr/bin", f"{NOMBRE}={CLAVE_LITERAL}"]))
        self.assertEqual(r.estado, bs.FALLA)
        self.assertEqual((r.hallazgos[0].ubicacion, r.hallazgos[0].variable), ("x:1:Config.Env", NOMBRE))

    def test_secreto_en_historial_por_build_arg(self):
        historial = [f"RUN |1 {NOMBRE}={CLAVE_LITERAL} /bin/sh -c echo ok # buildkit", f"ARG {NOMBRE}"]
        r = bs.sec5(["x:1"], DockerFalso(historial=historial))
        self.assertEqual(r.estado, bs.FALLA)
        self.assertEqual(len(r.hallazgos), 2)

    def test_formato_de_clave_en_historial(self):
        r = bs.sec5(["x:1"], DockerFalso(historial=[f"RUN /bin/sh -c echo {CLAVE_GOOGLE} > /tmp/x"]))
        self.assertEqual(r.estado, bs.FALLA)

    def test_archivo_env_dentro_de_app(self):
        r = bs.sec5(["x:1"], DockerFalso(archivos="ARCHIVO\t.env\n"))
        self.assertEqual(r.estado, bs.FALLA)

    def test_la_salida_nunca_muestra_valores(self):
        falso = DockerFalso(env=[f"{NOMBRE}={CLAVE_GOOGLE}"])
        salida = io.StringIO()
        original = bs.ejecutar_docker
        bs.ejecutar_docker = falso
        try:
            with redirect_stdout(salida):
                codigo = bs.main(["x:1", "--raiz", str(RAIZ)])
        finally:
            bs.ejecutar_docker = original
        texto = salida.getvalue()
        self.assertEqual(codigo, 1)
        self.assertIn(NOMBRE, texto)
        for fragmento in (CLAVE_GOOGLE, CLAVE_GOOGLE[:10], CLAVE_GOOGLE[-8:]):
            self.assertNotIn(fragmento, texto)


@unittest.skipUnless(os.environ.get("STOCKIA_DOCKER_TESTS") == "1",
                     "integración Docker omitida: define STOCKIA_DOCKER_TESTS=1 con el motor iniciado")
class TestSec5DockerReal(unittest.TestCase):
    """Escenario E: imagen aislada que almacena un secreto sintético en ENV y en su historial."""

    BASE = "python:3.11.18-slim-trixie"

    def test_imagen_con_fuga_detectada_y_eliminada(self):
        etiqueta = f"stockia-prueba/fuga:b38-{secrets.token_hex(4)}"
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "Dockerfile").write_text(
                f"FROM {self.BASE}\nARG {NOMBRE}\nENV {NOMBRE}=${NOMBRE}\nRUN echo construida > /tmp/marca\n",
                encoding="utf-8")
            r = subprocess.run(["docker", "build", "-q", "--build-arg", f"{NOMBRE}={CLAVE_LITERAL}",
                                "-t", etiqueta, tmp], capture_output=True, text=True, timeout=600)
        self.assertEqual(r.returncode, 0, r.stderr[-400:])
        try:
            resultado = bs.sec5([etiqueta])
            self.assertEqual(resultado.estado, bs.FALLA)
            origenes = {h.ubicacion.split(":")[-1].split("[")[0] for h in resultado.hallazgos}
            self.assertIn("Config.Env", origenes)
            self.assertIn("historial", origenes)
        finally:
            subprocess.run(["docker", "image", "rm", "-f", etiqueta], capture_output=True, timeout=120)
        quedan = subprocess.run(["docker", "images", "-q", etiqueta], capture_output=True, text=True).stdout.strip()
        self.assertEqual(quedan, "", "la imagen de prueba no se eliminó")


if __name__ == "__main__":
    unittest.main()
