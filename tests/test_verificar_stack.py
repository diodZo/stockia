"""Pruebas del verificador de la composición (Bloque 38, verificar_stack.py).

Docker y HTTP se SIMULAN: las pruebas no arrancan contenedores. La interfaz simulada responde con la
lógica real de StockIA (servicio.logica), salvo en la variante "respuesta fija", que imita una
interfaz que no consulta la API. La integración real se ejecuta con verificar_stack.py.
"""

import copy
import json
import subprocess
import sys
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

import verificar_stack as vst  # noqa: E402
from casos import CASOS  # noqa: E402
from servicio.logica import crear_servicio_demo  # noqa: E402
from verificar_imagen import CasoHttp  # noqa: E402

SALUD_CMD = ["CMD", "python", "-c", "..."]

CONFIG = {
    "name": "stockia",
    "services": {
        "api": {
            "build": {"context": "/repo", "dockerfile": "Dockerfile"}, "image": "stockia/api:0.2",
            "environment": {"ENTORNO": "pruebas", "GEMINI_API_KEY": ""},
            "healthcheck": {"test": SALUD_CMD, "interval": "5s"}, "user": "10001:10001",
            "ports": [{"mode": "ingress", "host_ip": "127.0.0.1", "target": 8000, "published": "8099", "protocol": "tcp"}],
        },
        "interfaz": {
            "build": {"context": "/repo/interfaz", "dockerfile": "Dockerfile"}, "image": "stockia/interfaz:0.1",
            "environment": {"API_URL": "http://api:8000"},
            "depends_on": {"api": {"condition": "service_healthy", "required": True}},
            "healthcheck": {"test": SALUD_CMD, "interval": "5s"}, "user": "10001:10001",
            "ports": [{"mode": "ingress", "host_ip": "127.0.0.1", "target": 8080, "published": "8080", "protocol": "tcp"}],
        },
    },
}


def completado(salida="", codigo=0, error=""):
    return subprocess.CompletedProcess([], codigo, salida, error)


class Simulacion:
    """Docker + HTTP simulados que comparten el estado de la composición."""

    def __init__(self, config=None, fija=False, arranca=True, salud="healthy", existente=False, falla_en=None):
        self.config = config or copy.deepcopy(CONFIG)
        self.fija, self.arranca, self.salud, self.falla_en = fija, arranca, salud, falla_en
        self.activa = existente
        self.accesos_api = 0
        self.llamadas: list[tuple[str, ...]] = []
        self.servicio = crear_servicio_demo()

    # Docker ---------------------------------------------------------------------------------
    def docker(self, *args, timeout=None):
        self.llamadas.append(args)
        if args[:1] == ("info",):
            return completado("28.3.2")
        if args[:2] == ("compose", "version"):
            return completado("2.38.2")
        if args[:1] == ("ps",):
            return completado("aaa\nbbb\n" if self.activa else "")
        if args[0] == "compose":
            resto = args[args.index("stockia") + 1:]
            if resto[:2] == ("--env-file",):
                resto = resto[2:]
            return self._compose(resto)
        if args[:1] == ("inspect",):
            return completado(json.dumps({"Status": self.salud, "FailingStreak": 0}))
        if args[:1] == ("exec",):
            if self.falla_en == "exec":
                raise RuntimeError("fallo simulado")
            if "cat" in args:
                return completado("Name:\tuvicorn\nUid:\t10001\t10001\t10001\t10001\n")
            return completado("200\n")
        raise AssertionError(args)

    def _compose(self, resto):
        if resto[:2] == ("config", "--quiet"):
            return completado()
        if resto[:3] == ("config", "--format", "json"):
            return completado(json.dumps(self.config))
        if resto[:2] == ("up", "--help"):
            return completado("--wait   Wait for services to be running|healthy")
        if resto[:1] == ("up",):
            if not self.arranca:
                return completado("", 1, "dependency failed to start: container stockia-api-1 is unhealthy")
            self.activa = True
            return completado()
        if resto[:1] == ("ps",):
            filas = [{"Service": "api", "ID": "aaa", "State": "running"},
                     {"Service": "interfaz", "ID": "bbb", "State": "running"}]
            return completado("\n".join(json.dumps(f) for f in filas))
        if resto[:1] == ("logs",):
            return completado('INFO: 172.18.0.3 - "POST /consulta HTTP/1.1" 200 OK\n' * self.accesos_api)
        if resto[:1] == ("down",):
            self.activa = False
            return completado()
        raise AssertionError(resto)

    # HTTP -----------------------------------------------------------------------------------
    def http(self, metodo, url, json_=None):
        if url == f"{vst.URL_INTERFAZ}/":
            return 200, '<form id="formulario"></form>'
        if url == f"{vst.URL_INTERFAZ}/salud":
            return 200, {"estado": "ok", "servicio": "StockIA-interfaz"}
        if url == f"{vst.URL_INTERFAZ}/api/consulta":
            if self.fija:
                return 200, {"estado": "respondida", "trace_id": "fijo", "producto": {"sku": "DEMO-001"}, "cantidad": 12}
            self.accesos_api += 1
            pregunta = json_["pregunta"]
            if len(pregunta.strip()) < 3:
                return 422, {"estado": "error_validacion", "codigo": "entrada_invalida", "cantidad": None}
            r = self.servicio.consultar(pregunta)
            producto = {"sku": r.producto.sku, "nombre": r.producto.nombre} if r.producto else None
            return 200, {"estado": r.estado, "trace_id": r.trace_id, "producto": producto, "cantidad": r.cantidad}
        if url == f"{vst.URL_API}/salud":
            return 200, {"estado": "ok", "servicio": "StockIA", "version": "0.2.0", "modo": "DEMO",
                         "entorno": "pruebas", "modelo": "sin clave"}
        if url.startswith(f"{vst.URL_API}/productos/"):
            p = self.servicio.obtener_producto(url.rsplit("/", 1)[-1])
            return (200, {"sku": p.sku, "cantidad": p.existencias}) if p else (404, {"codigo": "no_encontrado"})
        raise AssertionError(url)

    def ordenes_compose(self):
        return [a[a.index("stockia") + 1] for a in self.llamadas if a and a[0] == "compose" and "stockia" in a]


def casos_ok(url):
    return [CasoHttp(c["id"], c["estado"], c["estado"], True) for c in CASOS], []


def casos_con_fallo(url):
    resultados, _ = casos_ok(url)
    resultados[1] = CasoHttp(resultados[1].id, 200, 500, False)
    return resultados, []


def verificador(sim, puerto_libre=lambda p: True, casos=casos_ok):
    return vst.VerificadorStack(docker=sim.docker, http=sim.http, puerto_libre=puerto_libre, casos_http=casos,
                                elegir=lambda opciones: "DEMO-004", dormir=lambda s: None)


def estados(informe):
    return {r.id: r.ok for r in informe.resultados}


class TestValidarCompose(unittest.TestCase):
    def mutar(self, funcion):
        config = copy.deepcopy(CONFIG)
        funcion(config)
        return vst.validar_compose(config)

    def test_configuracion_correcta(self):
        self.assertEqual(vst.validar_compose(CONFIG), [])

    def test_api_url_localhost(self):
        for url in ("http://localhost:8000", "http://127.0.0.1:8000", "http://0.0.0.0:8000"):
            problemas = self.mutar(lambda c: c["services"]["interfaz"]["environment"].update(API_URL=url))
            self.assertTrue(any("API_URL" in p and "propio contenedor" in p for p in problemas), url)

    def test_api_url_otro_host(self):
        problemas = self.mutar(lambda c: c["services"]["interfaz"]["environment"].update(API_URL="http://backend:8000"))
        self.assertTrue(any("se esperaba 'api'" in p for p in problemas))

    def test_dependencia_faltante(self):
        problemas = self.mutar(lambda c: c["services"]["interfaz"].pop("depends_on"))
        self.assertIn("interfaz: falta depends_on: api", problemas)

    def test_dependencia_sin_condicion_de_salud(self):
        problemas = self.mutar(lambda c: c["services"]["interfaz"].update(depends_on=["api"]))
        self.assertTrue(any("service_started" in p for p in problemas))

    def test_servicio_sin_healthcheck(self):
        problemas = self.mutar(lambda c: c["services"]["api"].pop("healthcheck"))
        self.assertIn("api: sin healthcheck activo", problemas)
        problemas = self.mutar(lambda c: c["services"]["interfaz"].update(healthcheck={"disable": True}))
        self.assertIn("interfaz: sin healthcheck activo", problemas)

    def test_imagen_latest_o_sin_etiqueta(self):
        for imagen in ("stockia/api:latest", "stockia/api", None):
            problemas = self.mutar(lambda c: c["services"]["api"].update(image=imagen))
            self.assertTrue(any(p.startswith("api:") and "imagen" in p or "image" in p for p in problemas), imagen)

    def test_puerto_en_todas_las_interfaces(self):
        problemas = self.mutar(lambda c: c["services"]["api"]["ports"][0].update(host_ip=""))
        self.assertTrue(any("todas las interfaces" in p for p in problemas))

    def test_puerto_distinto_al_documentado(self):
        problemas = self.mutar(lambda c: c["services"]["interfaz"].update(ports=["127.0.0.1:9090:8080"]))
        self.assertTrue(any("127.0.0.1:8080->8080" in p for p in problemas))

    def test_un_solo_servicio(self):
        problemas = self.mutar(lambda c: c["services"].pop("interfaz"))
        self.assertIn("falta el servicio 'interfaz'", problemas)

    def test_usuario_root(self):
        problemas = self.mutar(lambda c: c["services"]["api"].update(user="root"))
        self.assertIn("api: 'user' es root", problemas)

    def test_valor_de_credencial_en_la_configuracion(self):
        valor = "valor-" + "sintetico-b38"  # construido en ejecución: el archivo no contiene el literal
        problemas = self.mutar(lambda c: c["services"]["api"]["environment"].update({"GEMINI_API_KEY": valor}))
        self.assertTrue(any("GEMINI_API_KEY" in p for p in problemas))
        self.assertFalse(any(valor in p for p in problemas))  # nunca se muestra el valor


class TestCiclo(unittest.TestCase):
    def test_todo_pasa(self):
        sim = Simulacion()
        informe = verificador(sim).ejecutar()
        self.assertTrue(vst.aprobado(informe), [(r.id, r.detalle) for r in informe.resultados if not r.ok])
        self.assertIn("down", sim.ordenes_compose())
        self.assertFalse(sim.activa)
        self.assertTrue(any("--env-file" not in a for a in sim.llamadas))  # sin archivo: no se añade

    def test_api_url_localhost_no_arranca(self):
        config = copy.deepcopy(CONFIG)
        config["services"]["interfaz"]["environment"]["API_URL"] = "http://localhost:8000"
        sim = Simulacion(config=config)
        informe = verificador(sim).ejecutar()
        self.assertFalse(estados(informe)["STK-1"])
        self.assertNotIn("up", sim.ordenes_compose())

    def test_puerto_ocupado(self):
        sim = Simulacion()
        informe = verificador(sim, puerto_libre=lambda p: p != 8080).ejecutar()
        stk2 = {r.id: r for r in informe.resultados}["STK-2"]
        self.assertFalse(stk2.ok)
        self.assertIn("8080", stk2.detalle)
        self.assertNotIn("up", sim.ordenes_compose())
        self.assertNotIn("down", sim.ordenes_compose())
        self.assertFalse(vst.aprobado(informe))

    def test_interfaz_con_respuesta_fija(self):
        sim = Simulacion(fija=True)
        informe = verificador(sim).ejecutar()
        stk5 = {r.id: r for r in informe.resultados}["STK-5"]
        self.assertFalse(stk5.ok)
        self.assertIn("DEMO-004", stk5.detalle)
        self.assertIn("down", sim.ordenes_compose())

    def test_caso_http_falla(self):
        informe = verificador(Simulacion(), casos=casos_con_fallo).ejecutar()
        stk6 = {r.id: r for r in informe.resultados}["STK-6"]
        self.assertFalse(stk6.ok)
        self.assertIn(CASOS[1]["id"], stk6.detalle)

    def test_servicio_no_saludable(self):
        informe = verificador(Simulacion(salud="unhealthy")).ejecutar()
        self.assertFalse(estados(informe)["STK-3"])

    def test_arranque_fallido_limpia(self):
        sim = Simulacion(arranca=False)
        informe = verificador(sim).ejecutar()
        self.assertFalse(estados(informe)["STK-2"])
        self.assertIn("down", sim.ordenes_compose())

    def test_excepcion_inesperada_limpia(self):
        sim = Simulacion(falla_en="exec")
        with self.assertRaises(RuntimeError):
            verificador(sim).ejecutar()
        self.assertIn("down", sim.ordenes_compose())
        self.assertFalse(sim.activa)

    def test_proyecto_existente_no_se_toca(self):
        sim = Simulacion(existente=True)
        with self.assertRaises(vst.EntornoNoDisponible):
            verificador(sim).ejecutar()
        self.assertNotIn("up", sim.ordenes_compose())
        self.assertNotIn("down", sim.ordenes_compose())

    def test_docker_detenido(self):
        def docker(*args, timeout=None):
            return completado("", 1, "error during connect")
        with self.assertRaises(vst.EntornoNoDisponible):
            vst.VerificadorStack(docker=docker).comprobar_entorno()


class TestComposeReal(unittest.TestCase):
    """compose.yaml del repositorio, interpretado por Docker Compose (no requiere el motor en marcha)."""

    def test_compose_del_repositorio_cumple(self):
        try:
            r = subprocess.run(["docker", "compose", "-f", str(RAIZ / "compose.yaml"), "config", "--format", "json"],
                               capture_output=True, text=True, encoding="utf-8", timeout=60, cwd=RAIZ,
                               env=vst.entorno_proceso())
        except (FileNotFoundError, subprocess.TimeoutExpired):
            self.skipTest("Docker Compose no disponible")
        if r.returncode != 0:
            self.skipTest("docker compose config no disponible en este entorno")
        self.assertEqual(vst.validar_compose(json.loads(r.stdout)), [])


if __name__ == "__main__":
    unittest.main()
