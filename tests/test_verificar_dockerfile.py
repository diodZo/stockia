"""Pruebas del verificador estático del Dockerfile (Bloque 37, DF-1 a DF-7).

Parten del Dockerfile y el .dockerignore reales del repositorio y aplican alteraciones
(regresiones) para demostrar que cada regla las detecta. No necesitan Docker ni dependencias.
"""

import io
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

import verificar_dockerfile as vd  # noqa: E402

DOCKERFILE = (RAIZ / "Dockerfile").read_text(encoding="utf-8")
DOCKERIGNORE = (RAIZ / ".dockerignore").read_text(encoding="utf-8")


def resultados(dockerfile=DOCKERFILE, dockerignore=DOCKERIGNORE):
    return {r.id: r for r in vd.verificar(dockerfile, dockerignore)}


def reemplazar(original, nuevo, texto=DOCKERFILE):
    assert original in texto, f"el Dockerfile ya no contiene {original!r}"
    return texto.replace(original, nuevo)


class DockerfileReal(unittest.TestCase):
    def test_cumple_las_siete_reglas(self):
        r = resultados()
        self.assertEqual(list(r), ["DF-1", "DF-2", "DF-3", "DF-4", "DF-5", "DF-6", "DF-7"])
        for regla in r.values():
            self.assertTrue(regla.ok, f"{regla.id}: {regla.detalle}")

    def test_solo_copia_requirements_y_servicio(self):
        copias = [i.argumentos for i in vd.leer_instrucciones(DOCKERFILE) if i.nombre in ("COPY", "ADD")]
        self.assertEqual(copias, ["requirements.txt .", "servicio/ servicio/"])

    def test_requirements_de_ejecucion_sin_herramientas_de_prueba(self):
        ejecucion = (RAIZ / "requirements.txt").read_text(encoding="utf-8").lower()
        for paquete in ("pytest", "httpx2"):
            self.assertNotIn(paquete, ejecucion)
        desarrollo = (RAIZ / "requirements-dev.txt").read_text(encoding="utf-8")
        self.assertIn("-r requirements.txt", desarrollo)
        self.assertIn("pytest==9.1.1", desarrollo)
        self.assertIn("httpx2==2.13.0", desarrollo)


class LecturaComoDocker(unittest.TestCase):
    def test_comentarios_y_continuaciones(self):
        ins = vd.leer_instrucciones("FROM python:3.11.18-slim\n# USER app\nRUN echo a \\\n  # comentario interno\n  && echo b\n")
        self.assertEqual([i.nombre for i in ins], ["FROM", "RUN"])
        self.assertEqual(ins[1].argumentos, "echo a && echo b")

    def test_dockerignore_ultima_regla_gana_y_directorios(self):
        reglas = vd.leer_dockerignore(".git\n.env\n!.env\n")
        self.assertTrue(vd.excluida(".git/config", reglas))
        self.assertFalse(vd.excluida(".env", reglas))


class DF1ImagenBase(unittest.TestCase):
    def comprobar(self, desde, ok):
        texto = reemplazar("FROM python:3.11.18-slim-trixie", desde)
        self.assertEqual(resultados(texto)["DF-1"].ok, ok, desde)

    def test_latest_falla(self):
        self.comprobar("FROM python:latest", False)

    def test_sin_etiqueta_falla(self):
        self.comprobar("FROM python", False)

    def test_etiqueta_sin_version_falla(self):
        self.comprobar("FROM python:slim", False)

    def test_variable_no_comprobable_falla(self):
        self.comprobar("FROM python:${VERSION}", False)

    def test_digest_y_version_menor_pasan(self):
        self.comprobar("FROM python@sha256:" + "a" * 64, True)
        self.comprobar("FROM python:3.11-slim", True)

    def test_multietapa_referencia_a_etapa_previa(self):
        texto = "FROM python:3.11.18-slim AS base\nFROM base\n" + DOCKERFILE.split("FROM python:3.11.18-slim-trixie", 1)[1]
        self.assertTrue(resultados(texto)["DF-1"].ok)


class DF2OrdenDeCapas(unittest.TestCase):
    def test_copiar_todo_antes_de_instalar_falla(self):
        texto = reemplazar("COPY requirements.txt .", "COPY . .")
        self.assertFalse(resultados(texto)["DF-2"].ok)

    def test_copiar_codigo_antes_de_instalar_falla(self):
        texto = reemplazar("COPY requirements.txt .", "COPY requirements.txt .\nCOPY servicio/ servicio/")
        self.assertFalse(resultados(texto)["DF-2"].ok)

    def test_sin_instalacion_falla(self):
        texto = reemplazar("RUN pip install --no-cache-dir -r requirements.txt", "RUN echo sin dependencias")
        self.assertFalse(resultados(texto)["DF-2"].ok)


class DF3Host(unittest.TestCase):
    def test_localhost_falla(self):
        texto = reemplazar('"--host", "0.0.0.0"', '"--host", "127.0.0.1"')
        self.assertFalse(resultados(texto)["DF-3"].ok)

    def test_sin_host_falla_aunque_un_comentario_diga_0000(self):
        texto = reemplazar('"--host", "0.0.0.0", ', "")
        self.assertIn("0.0.0.0", texto)  # sigue en los comentarios
        self.assertFalse(resultados(texto)["DF-3"].ok)

    def test_forma_shell_y_host_con_igual(self):
        texto = reemplazar('CMD ["uvicorn", "servicio.main:app", "--host", "0.0.0.0", "--port", "8000"]',
                           "CMD uvicorn servicio.main:app --host=0.0.0.0 --port 8000")
        self.assertTrue(resultados(texto)["DF-3"].ok)


class DF4Usuario(unittest.TestCase):
    def test_user_comentado_falla(self):
        self.assertFalse(resultados(reemplazar("USER app", "# USER app"))["DF-4"].ok)

    def test_sin_user_falla(self):
        self.assertFalse(resultados(reemplazar("USER app\n", ""))["DF-4"].ok)

    def test_user_root_posterior_falla(self):
        self.assertFalse(resultados(reemplazar("USER app", "USER app\nUSER root"))["DF-4"].ok)

    def test_uid_cero_falla(self):
        self.assertFalse(resultados(reemplazar("USER app", "USER 0:0"))["DF-4"].ok)

    def test_root_solo_en_etapa_previa_no_cuenta(self):
        texto = "FROM python:3.11.18-slim AS construccion\nUSER root\n" + DOCKERFILE
        self.assertTrue(resultados(texto)["DF-4"].ok)


class DF5Secretos(unittest.TestCase):
    def test_env_con_nombre_de_clave_falla(self):
        texto = reemplazar("WORKDIR /app", "ENV GEMINI_API_KEY=ficticia\nWORKDIR /app")
        self.assertFalse(resultados(texto)["DF-5"].ok)

    def test_arg_sin_valor_tambien_falla(self):
        texto = reemplazar("WORKDIR /app", "ARG GEMINI_API_KEY\nWORKDIR /app")
        self.assertFalse(resultados(texto)["DF-5"].ok)

    def test_valor_con_formato_de_clave_falla(self):
        texto = reemplazar("WORKDIR /app", "ENV CONFIG=AIza" + "X" * 35 + "\nWORKDIR /app")
        self.assertFalse(resultados(texto)["DF-5"].ok)

    def test_literal_en_run_falla(self):
        texto = reemplazar("WORKDIR /app", "RUN echo sk-" + "a" * 30 + " > /tmp/x\nWORKDIR /app")
        self.assertFalse(resultados(texto)["DF-5"].ok)

    def test_secreto_comentado_no_es_instruccion(self):
        texto = reemplazar("WORKDIR /app", "# ENV GEMINI_API_KEY=ficticia\nWORKDIR /app")
        self.assertTrue(resultados(texto)["DF-5"].ok)


class DF6Dockerignore(unittest.TestCase):
    def sin_linea(self, linea):
        lineas = DOCKERIGNORE.splitlines()
        self.assertIn(linea, lineas)
        return "\n".join(l for l in lineas if l != linea)

    def test_sin_env_falla(self):
        texto = "\n".join(l for l in DOCKERIGNORE.splitlines() if ".env" not in l)
        self.assertFalse(resultados(dockerignore=texto)["DF-6"].ok)

    def test_sin_git_falla(self):
        self.assertFalse(resultados(dockerignore=self.sin_linea(".git"))["DF-6"].ok)

    def test_excepcion_posterior_reincluye_env(self):
        self.assertFalse(resultados(dockerignore=DOCKERIGNORE + "\n!.env\n")["DF-6"].ok)

    def test_sin_venv_falla(self):
        texto = "\n".join(l for l in DOCKERIGNORE.splitlines() if not l.startswith(".venv"))
        self.assertFalse(resultados(dockerignore=texto)["DF-6"].ok)

    def test_inexistente_falla(self):
        self.assertFalse(resultados(dockerignore=None)["DF-6"].ok)

    def test_copia_explicita_de_env_falla(self):
        texto = reemplazar("COPY servicio/ servicio/", "COPY servicio/ servicio/\nCOPY .env .")
        self.assertFalse(resultados(texto)["DF-6"].ok)


class DF7Healthcheck(unittest.TestCase):
    INICIO = "HEALTHCHECK --interval=5s"

    def test_comentado_falla(self):
        texto = DOCKERFILE.replace(self.INICIO, "# " + self.INICIO).replace(
            "    CMD [\"python\", \"-c\"", "#    CMD [\"python\", \"-c\"")
        self.assertFalse(resultados(texto)["DF-7"].ok)

    def test_none_falla(self):
        self.assertFalse(resultados(DOCKERFILE + "\nHEALTHCHECK NONE\n")["DF-7"].ok)

    def test_sin_consulta_a_salud_falla(self):
        self.assertFalse(resultados(DOCKERFILE + "\nHEALTHCHECK CMD true\n")["DF-7"].ok)


class Ejecucion(unittest.TestCase):
    def ejecutar(self, dockerfile, dockerignore=None, nombre_ignore=".dockerignore"):
        with tempfile.TemporaryDirectory() as tmp:
            ruta = Path(tmp) / "Dockerfile"
            if dockerfile is not None:
                ruta.write_text(dockerfile, encoding="utf-8")
            if dockerignore is not None:
                (Path(tmp) / nombre_ignore).write_text(dockerignore, encoding="utf-8")
            salida = io.StringIO()
            with redirect_stdout(salida):
                codigo = vd.main(["--dockerfile", str(ruta)])
        return codigo, salida.getvalue()

    def test_codigo_0_solo_con_siete_pasa(self):
        codigo, texto = self.ejecutar(DOCKERFILE, DOCKERIGNORE)
        self.assertEqual(codigo, 0)
        self.assertIn("7 de 7 PASA", texto)

    def test_regresion_sin_user_devuelve_1(self):
        codigo, texto = self.ejecutar(reemplazar("USER app\n", ""), DOCKERIGNORE)
        self.assertEqual(codigo, 1)
        self.assertIn("[FALLA] DF-4", texto)

    def test_dockerignore_txt_no_cuenta(self):
        codigo, texto = self.ejecutar(DOCKERFILE, DOCKERIGNORE, ".dockerignore.txt")
        self.assertEqual(codigo, 1)
        self.assertIn("nombre exacto .dockerignore", texto)

    def test_sin_dockerfile_devuelve_2(self):
        codigo, _ = self.ejecutar(None)
        self.assertEqual(codigo, 2)


if __name__ == "__main__":
    unittest.main()
