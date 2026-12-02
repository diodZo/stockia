"""Pruebas del verificador dinámico de la imagen (Bloque 37, IMG-1 a IMG-6).

Unitarias (siempre): sustituyen Docker y HTTP por dobles deterministas para provocar cada fallo
(UID 0, .env en /app, salud "starting"/"unhealthy"/ausente, colisión de nombre, puerto ocupado...)
y comprobar que el contenedor temporal se limpia siempre y que nunca se toca uno ajeno.

Integración (opcional): con STOCKIA_DOCKER_TESTS=1 ejecuta verificar_imagen.py contra la imagen
real stockia:0.1. Sin esa variable se OMITE con motivo explícito; no cuenta como aprobada.
"""

import io
import os
import socket
import subprocess
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

import verificar_imagen as vi  # noqa: E402
from casos import CASOS  # noqa: E402

ID_NUESTRO = "abc123def4567890"
ID_AJENO = "ffff0000ajeno"


class DockerFalso:
    """Simula las órdenes docker que usa el verificador y registra cada llamada."""

    def __init__(self, **cambios):
        self.info_rc, self.info_error = 0, ""
        self.imagen_existe = True
        self.nombres_existentes = {}
        self.run_rc, self.run_crea_con_error = 0, False
        self.uid = "10001"
        self.usuario = "app"
        self.listado = "requirements.txt\nservicio\nservicio/main.py\nservicio/__init__.py"
        self.salud = ['{"Status":"starting","FailingStreak":0}', '{"Status":"healthy","FailingStreak":0}']
        self.excepcion_en = None
        self.__dict__.update(cambios)
        self.llamadas, self.eliminados, self.creado = [], set(), None

    def __call__(self, *args, timeout=None):
        self.llamadas.append(args)
        if self.excepcion_en and args[0] == self.excepcion_en:
            raise RuntimeError("fallo inesperado simulado")
        orden = args[0]
        if orden == "info":
            return self._r(self.info_rc, "28.3.2\n", self.info_error)
        if args[:2] == ("image", "inspect"):
            return self._r(0, "sha256:" + "1" * 64) if self.imagen_existe else self._r(1, "", "No such image")
        if orden == "ps":
            filtro = args[-1]
            if filtro.startswith("name=^/"):
                return self._r(0, self.nombres_existentes.get(filtro[7:-1], ""))
            if filtro.startswith("label="):
                return self._r(0, ID_NUESTRO if self.creado and ID_NUESTRO not in self.eliminados else "")
            if filtro.startswith("id="):
                objetivo = filtro[3:]
                return self._r(0, "" if objetivo in self.eliminados else objetivo)
        if orden == "run":
            self.creado = args[args.index("--name") + 1]
            if self.run_rc != 0:
                if not self.run_crea_con_error:
                    self.creado = None
                return self._r(self.run_rc, "", "port is already allocated")
            return self._r(0, ID_NUESTRO + "\n")
        if orden == "exec":
            if "cat" in args:
                return self._r(0, f"Name:\tuvicorn\nUid:\t{self.uid}\t{self.uid}\t{self.uid}\t{self.uid}\n")
            return self._r(0, self.listado)
        if orden == "inspect":
            if args[2] == "{{.Config.User}}":
                return self._r(0, self.usuario)
            valor = self.salud.pop(0) if len(self.salud) > 1 else self.salud[0]
            return self._r(0, valor)
        if orden == "logs":
            return self._r(0, "INFO:     Uvicorn running on http://0.0.0.0:8000 (Press CTRL+C to quit)\n")
        if orden == "rm":
            self.eliminados.add(args[-1])
            return self._r(0, args[-1])
        raise AssertionError(f"orden docker no prevista: {args}")

    @staticmethod
    def _r(rc, out="", err=""):
        return subprocess.CompletedProcess(["docker"], rc, out, err)


def casos_ok(url):
    return [vi.CasoHttp(c["id"], c["estado"], c["estado"], True) for c in CASOS], []


class Reloj:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t

    def dormir(self, s):
        self.t += s


def verificador(docker=None, **kw):
    reloj = Reloj()
    opciones = dict(
        docker=docker or DockerFalso(),
        puerto_libre=lambda p: True,
        salud=lambda url: (200, {"servicio": "StockIA", "version": "0.1.0", "modo": "DEMO"}),
        casos_http=casos_ok,
        espera_salud=3, espera_health=5, intervalo=1, dormir=reloj.dormir, reloj=reloj,
    )
    opciones.update(kw)
    return vi.VerificadorImagen("stockia:0.1", 8099, **opciones)


def por_id(informe):
    return {r.id: r for r in informe.resultados}


class CaminoFeliz(unittest.TestCase):
    def test_seis_pasan_y_limpia_solo_su_contenedor(self):
        docker = DockerFalso()
        informe = verificador(docker).ejecutar()
        self.assertEqual([r.id for r in informe.resultados], list(vi.TODAS))
        self.assertTrue(all(r.ok for r in informe.resultados), informe.resultados)
        self.assertTrue(vi.aprobado(informe))
        self.assertEqual(docker.eliminados, {ID_NUESTRO})
        self.assertIn("eliminado", informe.limpieza)

    def test_run_publica_solo_en_localhost_y_sin_variables(self):
        docker = DockerFalso()
        verificador(docker).ejecutar()
        run = next(a for a in docker.llamadas if a[0] == "run")
        self.assertIn("127.0.0.1:8099:8000", run)
        self.assertNotIn("-e", run)
        self.assertNotIn("--env-file", run)

    def test_img5_reutiliza_todos_los_casos(self):
        self.assertGreaterEqual(len(CASOS), 19)
        informe = verificador().ejecutar()
        self.assertEqual(len(informe.casos), len(CASOS))
        self.assertIn(f"{len(CASOS)} de {len(CASOS)}", por_id(informe)["IMG-5"].detalle)


class Fallos(unittest.TestCase):
    def test_img1_sin_imagen_no_arranca_contenedor(self):
        docker = DockerFalso(imagen_existe=False)
        informe = verificador(docker).ejecutar()
        self.assertFalse(por_id(informe)["IMG-1"].ok)
        self.assertFalse(any(a[0] == "run" for a in docker.llamadas))
        self.assertFalse(vi.aprobado(informe))

    def test_img2_sin_respuesta(self):
        def caido(url):
            raise ConnectionError("rechazada")
        docker = DockerFalso()
        informe = verificador(docker, salud=caido).ejecutar()
        self.assertFalse(por_id(informe)["IMG-2"].ok)
        self.assertEqual(docker.eliminados, {ID_NUESTRO})

    def test_img2_otro_servicio_no_cuenta(self):
        informe = verificador(salud=lambda url: (200, {"servicio": "otro"})).ejecutar()
        self.assertFalse(por_id(informe)["IMG-2"].ok)

    def test_img3_root_falla(self):
        informe = verificador(DockerFalso(uid="0", usuario="")).ejecutar()
        self.assertFalse(por_id(informe)["IMG-3"].ok)

    def test_img4_env_y_git_fallan(self):
        for listado in ("servicio\n.env", "servicio\n.git\n.git/config", "servicio\nservicio/.env.local", "tests"):
            with self.subTest(listado=listado):
                informe = verificador(DockerFalso(listado=listado)).ejecutar()
                self.assertFalse(por_id(informe)["IMG-4"].ok)

    def test_img5_un_caso_fallido(self):
        def uno_falla(url):
            casos, cobertura = casos_ok(url)
            casos[0].ok, casos[0].obtenido = False, 500
            return casos, cobertura
        informe = verificador(casos_http=uno_falla).ejecutar()
        self.assertFalse(por_id(informe)["IMG-5"].ok)
        self.assertIn(CASOS[0]["id"], por_id(informe)["IMG-5"].detalle)

    def test_img5_tabla_reducida_falla(self):
        informe = verificador(casos_http=lambda url: (casos_ok(url)[0][:14], [])).ejecutar()
        self.assertFalse(por_id(informe)["IMG-5"].ok)

    def test_img6_starting_no_es_aprobado(self):
        informe = verificador(DockerFalso(salud=['{"Status":"starting","FailingStreak":0}'])).ejecutar()
        self.assertFalse(por_id(informe)["IMG-6"].ok)
        self.assertIn("starting", por_id(informe)["IMG-6"].detalle)

    def test_img6_unhealthy(self):
        informe = verificador(DockerFalso(salud=['{"Status":"unhealthy","FailingStreak":3}'])).ejecutar()
        self.assertFalse(por_id(informe)["IMG-6"].ok)

    def test_img6_sin_healthcheck(self):
        informe = verificador(DockerFalso(salud=["null"])).ejecutar()
        self.assertFalse(por_id(informe)["IMG-6"].ok)
        self.assertIn("HEALTHCHECK", por_id(informe)["IMG-6"].detalle)


class Limpieza(unittest.TestCase):
    def test_excepcion_inesperada_limpia_igual(self):
        docker = DockerFalso(excepcion_en="logs")
        with self.assertRaises(RuntimeError):
            verificador(docker).ejecutar()
        self.assertEqual(docker.eliminados, {ID_NUESTRO})

    def test_colision_de_nombre_no_borra_el_ajeno(self):
        docker = DockerFalso(nombres_existentes={vi.NOMBRE_RESERVADO: ID_AJENO})
        informe = verificador(docker).ejecutar()
        self.assertNotEqual(informe.nombre, vi.NOMBRE_RESERVADO)
        self.assertTrue(informe.nombre.startswith(vi.NOMBRE_RESERVADO + "-"))
        self.assertNotIn(ID_AJENO, docker.eliminados)
        self.assertTrue(vi.aprobado(informe))

    def test_doble_colision_se_detiene(self):
        v = verificador(DockerFalso())
        v.docker.nombres_existentes = {vi.NOMBRE_RESERVADO: ID_AJENO, f"{vi.NOMBRE_RESERVADO}-{v.token}": "otro"}
        with self.assertRaises(vi.EntornoNoDisponible):
            v.ejecutar()
        self.assertFalse(v.docker.eliminados)

    def test_run_fallido_a_medias_limpia_por_etiqueta(self):
        docker = DockerFalso(run_rc=125, run_crea_con_error=True)
        informe = verificador(docker).ejecutar()
        self.assertFalse(por_id(informe)["IMG-2"].ok)
        self.assertEqual(docker.eliminados, {ID_NUESTRO})


class Entorno(unittest.TestCase):
    def test_motor_detenido(self):
        with self.assertRaisesRegex(vi.EntornoNoDisponible, "detenido"):
            verificador(DockerFalso(info_rc=1, info_error="error during connect")).comprobar_entorno()

    def test_sin_permisos(self):
        with self.assertRaisesRegex(vi.EntornoNoDisponible, "permisos"):
            verificador(DockerFalso(info_rc=1, info_error="permission denied")).comprobar_entorno()

    def test_no_instalado(self):
        def sin_docker(*a, **k):
            raise FileNotFoundError("docker")
        with self.assertRaisesRegex(vi.EntornoNoDisponible, "no está instalado"):
            verificador(sin_docker).comprobar_entorno()

    def test_puerto_ocupado_no_arranca_nada(self):
        docker = DockerFalso()
        with self.assertRaisesRegex(vi.EntornoNoDisponible, "ocupado"):
            verificador(docker, puerto_libre=lambda p: False).comprobar_entorno()
        self.assertFalse(any(a[0] in ("run", "rm") for a in docker.llamadas))

    def test_puerto_libre_detecta_un_socket_real(self):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            s.listen(1)
            self.assertFalse(vi.puerto_libre(s.getsockname()[1]))

    def test_main_devuelve_2_si_el_entorno_no_lo_permite(self):
        with mock.patch.object(vi.VerificadorImagen, "comprobar_entorno",
                               side_effect=vi.EntornoNoDisponible("motor detenido")):
            salida = io.StringIO()
            with redirect_stdout(salida):
                self.assertEqual(vi.main(["stockia:0.1"]), 2)
        self.assertIn("no verificado", salida.getvalue())


@unittest.skipUnless(os.environ.get("STOCKIA_DOCKER_TESTS") == "1",
                     "integración Docker omitida: define STOCKIA_DOCKER_TESTS=1 con el motor iniciado y stockia:0.1 construida")
class IntegracionDocker(unittest.TestCase):
    def test_imagen_real_cumple_img1_a_img6(self):
        r = subprocess.run([sys.executable, str(RAIZ / "verificar_imagen.py"), "stockia:0.1"],
                           capture_output=True, text=True, encoding="utf-8", timeout=300)
        self.assertEqual(r.returncode, 0, r.stdout[-2000:])
        self.assertIn("6 de 6 PASA", r.stdout)


if __name__ == "__main__":
    unittest.main()
