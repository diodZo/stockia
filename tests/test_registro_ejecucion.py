"""Bloque 41 — pruebas del registro de ejecución (registrar_ejecucion.py) y de su verificador (verificar_registro.py).

Cada prueba trabaja en un repositorio Git TEMPORAL (nunca en el repositorio principal ni en su historia):
copia mínima con escenarios.py, la bitácora real y los archivos que copian las imágenes. Docker, HTTP, el ensayo
E2E y pytest se sustituyen por dobles; los comandos git son reales. Ningún valor es un secreto verdadero: el
valor con formato de clave se arma en tiempo de ejecución para que este archivo no lo contenga.

Negativas cubiertas (FASE 11): 1 conservación manual, 2 solo zona automática, 3 sin marcadores, 4 [COMPLETAR],
5 sección corta, 6 commit distinto, 7 código sin confirmar, 8 tabla de escenarios alterada, 9 cifras manipuladas,
10 pytest fallido, 11 servicio detenido, 12 respaldo no declarado, 13 simulado declarado como real,
14 secreto sintético, 15 .env versionado, 16 imagen antigua, 17 error al leer Docker, 18 omisión del modelo real
contada como aprobada.
"""

import json
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import pytest

import registrar_ejecucion as reg
import verificar_registro as vr
from escenarios import ESCENARIOS

RAIZ = Path(__file__).resolve().parents[1]
MD, EV = Path("docs/registro_ejecucion.md"), Path("docs/evidencias_b41/ejecucion.json")
SALIDA_PYTEST = ("..s..\nSKIPPED [1] tests/parciales/test_respaldo.py:9: modelo real no integrado: sin cliente Gemini\n"
                 "10 passed, 1 skipped in 1.00s\n")
MANUAL = {
    "Qué se observó": "Los diecinueve escenarios pasaron dos veces por la interfaz con el motor simulado y ambos "
                      "contenedores quedaron healthy.",
    "Qué no se probó": "No se probó el modelo real Gemini: MotorReal no tiene cliente. Tampoco el conector "
                       "empresarial ni datos reales; el respaldo se ejercitó solo con reglas DEMO.",
    "Siguiente paso": "Revisar con el responsable la integración del cliente Gemini y sus pruebas de contrato "
                      "antes de retirar el respaldo.",
}


def git(raiz, *args):
    r = subprocess.run(["git", *args], cwd=raiz, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return r.stdout.strip()


@pytest.fixture
def repo(tmp_path, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    raiz = tmp_path / "repo"
    (raiz / "docs").mkdir(parents=True)
    (raiz / "servicio").mkdir()
    (raiz / "interfaz" / "interfaz_web").mkdir(parents=True)
    shutil.copy(RAIZ / "escenarios.py", raiz / "escenarios.py")
    shutil.copy(RAIZ / "docs" / "bitacora_ajustes.md", raiz / "docs" / "bitacora_ajustes.md")
    (raiz / "requirements.txt").write_text("fastapi\n", encoding="utf-8")
    (raiz / "servicio" / "main.py").write_text("VALOR = 1\n", encoding="utf-8")
    (raiz / "interfaz" / "requirements.txt").write_text("fastapi\n", encoding="utf-8")
    (raiz / "interfaz" / "interfaz_web" / "main.py").write_text("PAGINA = 1\n", encoding="utf-8")
    (raiz / ".gitignore").write_text(".env\n__pycache__/\n", encoding="utf-8")
    git(raiz, "init", "-q")
    git(raiz, "config", "user.email", "pruebas@example.invalid")
    git(raiz, "config", "user.name", "Pruebas")
    git(raiz, "config", "core.autocrlf", "false")
    git(raiz, "add", "-A")
    git(raiz, "commit", "-q", "-m", "base")
    return raiz


def resultado(e, ok=True):
    esperado = e.get("esperado", {})
    return {"id": e["id"], "categoria": e["categoria"], "ok": ok, "http": e["estado"],
            "estado": esperado.get("estado"), "sku": esperado.get("sku"), "cantidad": esperado.get("cantidad"),
            "fuente": "inventario_simulado" if esperado.get("cantidad") is not None else None, "origen": "api",
            "duracion_ms": None, "trace_id": None, "problemas": [] if ok else ["falla simulada"]}


def escenarios_ok(fallar=()):
    corrida = [resultado(e, e["id"] not in fallar) for e in ESCENARIOS]
    return lambda: {"total_definidos": len(ESCENARIOS), "corridas": [corrida, corrida], "diferencias": []}


def http(motor="simulado", caida=()):
    cuerpo_motor = {"solicitado": "real" if motor == "respaldo" else "simulado", "activo": motor,
                    "respaldo_permitido": motor == "respaldo", "respaldo_en_uso": motor == "respaldo",
                    "integracion_disponible": motor != "respaldo"}

    def get(url):
        if any(url.startswith(c) for c in caida):
            raise ConnectionRefusedError("detenido")
        if url.endswith(":8099/salud"):
            return 200, {"estado": "ok", "motor": cuerpo_motor}
        return 200, {"estado": "ok"} if url.endswith("/salud") else "<html></html>"
    return get


class DockerDoble:
    """Responde a los comandos docker; delega git al ejecutor real."""

    def __init__(self, raiz, imagen_antigua=False, ps_falla=False, sin_docker=False, etiqueta_movida=False):
        self.raiz, self.antigua, self.ps_falla, self.sin_docker, self.movida = \
            raiz, imagen_antigua, ps_falla, sin_docker, etiqueta_movida

    def __call__(self, *args, cwd=None, timeout=120):
        if args[0] != "docker":
            return reg.correr(*args, cwd=cwd, timeout=timeout)
        if self.sin_docker:
            raise FileNotFoundError("docker")
        sub = args[1:]
        salida, codigo = "", 0
        if sub[:2] == ("compose", "ps"):
            salida = "\n".join(json.dumps({"Service": s, "Name": f"stockia-{s}-1", "Image": f"stockia/{s}:0.x",
                                           "State": "running", "Health": "healthy"}) for s in ("api", "interfaz"))
            codigo = 1 if self.ps_falla else 0
        elif sub[0] == "version":
            salida = "28.3.2"
        elif sub[:2] == ("compose", "version"):
            salida = "2.38.2"
        elif sub[0] == "inspect":
            salida = "sha256:" + "a" * 64
        elif sub[:2] == ("image", "inspect"):
            salida = "sha256:" + ("b" if self.movida else "a") * 64
        elif sub[0] == "exec":
            servicio = "api" if "api" in sub[1] else "interfaz"
            commit = git(self.raiz, "rev-parse", "HEAD")
            salida = "0" * 64 if self.antigua else reg.huella_commit(self.raiz, commit, servicio)
        return subprocess.CompletedProcess(args, codigo, salida + "\n", "")


def dependencias(raiz, docker=None, motor="simulado", caida=(), pytest_codigo=0, salida_pytest=SALIDA_PYTEST,
                 fallar=()):
    return reg.Dependencias(correr=docker or DockerDoble(raiz), http=http(motor, caida),
                            escenarios=escenarios_ok(fallar),
                            pytest=lambda r: reg.interpretar_pytest(pytest_codigo, salida_pytest),
                            ahora=lambda: datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc))


def registrar(raiz, **kw):
    return reg.registrar(raiz, MD, EV, dependencias(raiz, **kw))


def completar(raiz, textos=None):
    ruta = raiz / MD
    texto = ruta.read_text(encoding="utf-8")
    for titulo, contenido in (textos or MANUAL).items():
        inicio = texto.index(f"## {titulo}\n") + len(f"## {titulo}\n")
        fin = texto.find("\n## ", inicio)
        fin = len(texto) if fin == -1 else fin
        texto = texto[:inicio] + "\n" + contenido + "\n" + texto[fin:]
    ruta.write_text(texto, encoding="utf-8")


def estados(raiz, registro=MD):
    return {r.id: r for r in vr.verificar(raiz, registro)}


def editar(raiz, viejo, nuevo, ruta=MD):
    p = raiz / ruta
    texto = p.read_text(encoding="utf-8")
    assert viejo in texto
    p.write_text(texto.replace(viejo, nuevo, 1), encoding="utf-8")


def clave_sintetica():
    return "AI" + "za" + "Sintetica" + "0" * 30  # formato de clave, valor inventado


# --- Caso positivo de referencia ----------------------------------------------------------------------

def test_registro_definitivo_completo_pasa_las_seis_reglas(repo):
    codigo, estado, motivos = registrar(repo)
    assert (codigo, estado, motivos) == (0, reg.DEFINITIVO, [])
    completar(repo)
    resultados = estados(repo)
    assert all(r.estado == vr.PASA for r in resultados.values()), {k: r.detalle for k, r in resultados.items()}
    # Confirmar SOLO la evidencia (segundo commit) mantiene REG-3.
    git(repo, "add", "docs/registro_ejecucion.md", "docs/evidencias_b41/ejecucion.json")
    git(repo, "commit", "-q", "-m", "evidencia")
    assert estados(repo)["REG-3"].estado == vr.PASA


# 1 y 2 — regeneración ------------------------------------------------------------------------------------

def test_regenerar_conserva_las_secciones_manuales_y_solo_cambia_la_zona(repo):
    registrar(repo)
    completar(repo)
    antes = (repo / MD).read_text(encoding="utf-8")
    deps = dependencias(repo)
    deps.ahora = lambda: datetime(2026, 12, 5, 8, 30, tzinfo=timezone.utc)
    reg.registrar(repo, MD, EV, deps)
    despues = (repo / MD).read_text(encoding="utf-8")
    assert vr.fuera_de_auto(antes) == vr.fuera_de_auto(despues)
    for titulo, contenido in MANUAL.items():
        assert vr.secciones(despues)[titulo] == contenido
    assert vr.zona_auto(antes) != vr.zona_auto(despues) and "2026-12-05 08:30:00" in vr.zona_auto(despues)


def test_plantilla_nueva_marca_las_secciones_como_pendientes(repo):
    registrar(repo)
    texto = (repo / MD).read_text(encoding="utf-8")
    assert texto.count(reg.MARCA_PENDIENTE) == 3
    assert estados(repo)["REG-1"].estado == vr.PASA


# 3, 4 y 5 — estructura y secciones manuales ----------------------------------------------------------

def test_sin_marcadores_no_se_sobrescribe_y_reg1_falla(repo):
    registrar(repo)
    completar(repo)
    editar(repo, reg.INICIO, "")
    antes = (repo / MD).read_bytes()
    with pytest.raises(reg.RegistroInvalido):
        registrar(repo)
    assert (repo / MD).read_bytes() == antes
    assert estados(repo)["REG-1"].estado == vr.FALLA


def test_marca_completar_falla_reg2(repo):
    registrar(repo)
    completar(repo, {"Qué se observó": MANUAL["Qué se observó"],
                     "Qué no se probó": MANUAL["Qué no se probó"],
                     "Siguiente paso": "[COMPLETAR] acción siguiente acordada con el responsable del proyecto."})
    r = estados(repo)["REG-2"]
    assert r.estado == vr.FALLA and "[COMPLETAR]" in r.detalle


@pytest.mark.parametrize("texto", ["Todo bien.", "Funciona correctamente ok", "Sin observaciones",
                                   "Se observó que todo funciona y está todo bien ok."])
def test_seccion_corta_o_generica_falla_reg2(repo, texto):
    registrar(repo)
    completar(repo, MANUAL | {"Qué se observó": texto})
    assert estados(repo)["REG-2"].estado == vr.FALLA


# 6 y 7 — identidad del código --------------------------------------------------------------------------

def test_commit_posterior_con_codigo_invalida_la_evidencia(repo):
    registrar(repo)
    completar(repo)
    (repo / "servicio" / "main.py").write_text("VALOR = 2\n", encoding="utf-8")
    git(repo, "commit", "-q", "-am", "cambio de código posterior")
    r = estados(repo)["REG-3"]
    assert r.estado == vr.FALLA and "servicio/main.py" in r.detalle


def test_commit_registrado_inexistente_falla(repo):
    registrar(repo)
    completar(repo)
    commit = git(repo, "rev-parse", "HEAD")
    editar(repo, commit, "f" * 40)
    assert estados(repo)["REG-3"].estado == vr.FALLA


def test_cambio_de_codigo_sin_confirmar_da_preliminar_y_falla_reg3(repo):
    (repo / "servicio" / "main.py").write_text("VALOR = 3\n", encoding="utf-8")
    codigo, estado, motivos = registrar(repo)
    assert (codigo, estado) == (3, reg.PRELIMINAR) and "sin confirmar" in motivos[0]
    completar(repo)
    r = estados(repo)["REG-3"]
    assert r.estado == vr.FALLA and "PRELIMINAR" in r.detalle
    datos = json.loads((repo / EV).read_text(encoding="utf-8"))
    assert datos["git"]["codigo_pendiente"] == ["servicio/main.py"]
    assert {s["codigo"] for s in datos["docker"]["servicios"]} == {"coincide con el commit"}


def test_evidencia_regenerada_no_cuenta_como_codigo(repo):
    registrar(repo)
    registrar(repo)  # segunda vez: el registro y su JSON ya existen sin confirmar
    datos = json.loads((repo / EV).read_text(encoding="utf-8"))
    assert datos["git"]["codigo_pendiente"] == [] and set(datos["git"]["evidencia_pendiente"]) == \
        {MD.as_posix(), EV.as_posix()}


# 8, 9 y 18 — cifras -------------------------------------------------------------------------------------

def test_fila_de_escenario_alterada_falla_reg4(repo):
    registrar(repo)
    completar(repo)
    editar(repo, "| K-02 | control | 200 | respondida | DEMO-002 | 0 |", "| K-02 | control | 200 | respondida | DEMO-002 | 7 |")
    r = estados(repo)["REG-4"]
    assert r.estado == vr.FALLA and "K-02" in r.detalle


def test_fila_eliminada_falla_reg4(repo):
    registrar(repo)
    completar(repo)
    texto = (repo / MD).read_text(encoding="utf-8")
    fila = next(l for l in texto.splitlines() if l.startswith("| SM-02 |"))
    editar(repo, fila + "\n", "")
    assert estados(repo)["REG-4"].estado == vr.FALLA


@pytest.mark.parametrize("viejo, nuevo", [("| Escenarios aprobados | 19 de 19 |", "| Escenarios aprobados | 20 de 20 |"),
                                          ("| Total de escenarios en escenarios.py | 19 |", "| Total de escenarios en escenarios.py | 14 |"),
                                          ("10 aprobadas, 1 omitidas", "12 aprobadas, 1 omitidas"),
                                          ("| Iteraciones en la bitácora | 4 |", "| Iteraciones en la bitácora | 5 |")])
def test_cifras_manipuladas_fallan_reg4(repo, viejo, nuevo):
    registrar(repo)
    completar(repo)
    editar(repo, viejo, nuevo)
    assert estados(repo)["REG-4"].estado == vr.FALLA


def test_evidencia_json_alterada_falla_reg4(repo):
    registrar(repo)
    completar(repo)
    editar(repo, '"aprobadas": 10', '"aprobadas": 11', EV)
    r = estados(repo)["REG-4"]
    assert r.estado == vr.FALLA and "sha256" in r.detalle


def test_omision_del_modelo_real_contada_como_aprobada_falla_reg4(repo):
    registrar(repo)
    completar(repo)
    editar(repo, "10 aprobadas, 1 omitidas", "11 aprobadas, 0 omitidas")
    editar(repo, "| Omisiones del modelo real | 1 (", "| Omisiones del modelo real | 0 (")
    r = estados(repo)["REG-4"]
    assert r.estado == vr.FALLA and ("pytest" in r.detalle or "modelo real" in r.detalle)


def test_falla_de_escenario_no_se_presenta_como_aprobada(repo):
    codigo, estado, motivos = registrar(repo, fallar=("V-04",))
    assert (codigo, estado) == (1, reg.NO_APROBADO) and any("V-04" in m for m in motivos)
    completar(repo)
    editar(repo, "| V-04 | variante | 200 | respondida | DEMO-004 | 40 | inventario_simulado | api | FALLA |",
           "| V-04 | variante | 200 | respondida | DEMO-004 | 40 | inventario_simulado | api | PASA |")
    assert estados(repo)["REG-4"].estado == vr.FALLA


# 10 y 11 — ejecución fallida ------------------------------------------------------------------------------

@pytest.mark.parametrize("codigo, salida", [(1, "3 failed, 10 passed in 1.0s\n"), (2, "1 error in 0.5s\n"),
                                            (5, "no tests ran in 0.1s\n"), (-1, "")])
def test_pytest_fallido_o_ausente_no_aprueba(repo, codigo, salida):
    c, estado, motivos = registrar(repo, pytest_codigo=codigo, salida_pytest=salida)
    assert (c, estado) == (1, reg.NO_APROBADO) and any("pytest" in m for m in motivos)
    completar(repo)
    assert estados(repo)["REG-4"].estado == vr.FALLA


@pytest.mark.parametrize("caida", [("http://127.0.0.1:8080",), ("http://127.0.0.1:8099",)])
def test_servicio_detenido_no_aprueba(repo, caida):
    codigo, estado, motivos = registrar(repo, caida=caida)
    assert (codigo, estado) == (1, reg.NO_APROBADO) and any("no responde" in m for m in motivos)


# 12 y 13 — motor declarado ------------------------------------------------------------------------------

def test_respaldo_usado_pero_no_declarado_falla_reg5(repo):
    registrar(repo, motor="respaldo")
    completar(repo, MANUAL | {"Qué no se probó": "No se probó el modelo real Gemini ni el conector empresarial "
                                                 "con datos verdaderos de la empresa."})
    r = estados(repo)["REG-5"]
    assert r.estado == vr.FALLA and "respaldo" in r.detalle
    completar(repo)  # el texto de referencia sí declara el respaldo
    assert estados(repo)["REG-5"].estado == vr.PASA
    assert "| Motor de interpretación | MotorRespaldo" in (repo / MD).read_text(encoding="utf-8")


@pytest.mark.parametrize("declarado", ["real", "respaldo"])
def test_simulado_declarado_como_otro_motor_falla_reg5(repo, declarado):
    registrar(repo)
    completar(repo)
    editar(repo, "(reglas DEMO de servicio/logica.py) | simulado |", f"(reglas DEMO de servicio/logica.py) | {declarado} |")
    assert estados(repo)["REG-5"].estado == vr.FALLA


def test_sin_declarar_que_gemini_no_se_probo_falla_reg5(repo):
    registrar(repo)
    completar(repo, MANUAL | {"Qué no se probó": "No se probaron datos empresariales ni el conector PHP de la "
                                                 "empresa; tampoco carga concurrente."})
    assert estados(repo)["REG-5"].estado == vr.FALLA


# 14 y 15 — secretos ---------------------------------------------------------------------------------------

def test_secreto_sintetico_en_secciones_manuales_falla_reg6(repo):
    registrar(repo)
    completar(repo, MANUAL | {"Siguiente paso": f"Configurar GEMINI_API_KEY={clave_sintetica()} y revisar el "
                                                "cliente con el responsable."})
    r = estados(repo)["REG-6"]
    assert r.estado == vr.FALLA and clave_sintetica() not in r.detalle


def test_secreto_en_datos_recolectados_impide_escribir(repo):
    deps = dependencias(repo)
    original = deps.http
    deps.http = lambda url: (200, {"estado": "ok", "motor": original(url)[1].get("motor"), "fuga": clave_sintetica()}) \
        if url.endswith(":8099/salud") else original(url)
    codigo, estado, hallazgos = reg.registrar(repo, MD, EV, deps)
    assert codigo == 1 and "SECRETO" in estado and hallazgos
    assert not (repo / MD).exists() and not (repo / EV).exists()
    assert all(clave_sintetica() not in h for h in hallazgos)


def test_valor_de_la_clave_del_entorno_en_el_registro_falla_reg6(repo, monkeypatch):
    registrar(repo)
    valor = "valor-del-entorno-b41-123456"
    monkeypatch.setenv("GEMINI_API_KEY", valor)
    completar(repo, MANUAL | {"Siguiente paso": f"Revisar con el responsable el valor {valor} antes de integrar."})
    assert estados(repo)["REG-6"].estado == vr.FALLA


def test_env_versionado_falla_reg6(repo):
    registrar(repo)
    completar(repo)
    (repo / ".env").write_text("ENTORNO=pruebas\n", encoding="utf-8")
    git(repo, "add", "-f", ".env")
    r = estados(repo)["REG-6"]
    assert r.estado == vr.FALLA and "SEC-3" in r.detalle


# 16 y 17 — Docker -----------------------------------------------------------------------------------------

def test_imagen_antigua_no_aprueba(repo):
    codigo, estado, motivos = registrar(repo, docker=DockerDoble(repo, imagen_antigua=True))
    assert (codigo, estado) == (1, reg.NO_APROBADO) and any("imagen antigua" in m for m in motivos)
    completar(repo)
    assert estados(repo)["REG-3"].estado == vr.FALLA


def test_contenedor_con_imagen_distinta_de_su_etiqueta_no_aprueba(repo):
    codigo, estado, motivos = registrar(repo, docker=DockerDoble(repo, etiqueta_movida=True))
    assert estado == reg.NO_APROBADO and any("imagen vigente" in m for m in motivos)


@pytest.mark.parametrize("doble", [{"ps_falla": True}, {"sin_docker": True}])
def test_error_al_leer_docker_no_aprueba(repo, doble):
    codigo, estado, motivos = registrar(repo, docker=DockerDoble(repo, **doble))
    assert (codigo, estado) == (1, reg.NO_APROBADO) and any("Docker" in m or "docker" in m for m in motivos)


# Unidades --------------------------------------------------------------------------------------------------

def test_interpretar_pytest():
    d = reg.interpretar_pytest(0, SALIDA_PYTEST)
    assert (d["ejecutado"], d["aprobadas"], d["omitidas"], d["omisiones_modelo_real"]) == (True, 10, 1, 1)
    d = reg.interpretar_pytest(0, "687 passed, 2 skipped, 42 subtests passed in 113.20s (0:01:53)")
    assert (d["aprobadas"], d["omitidas"], d["fallidas"]) == (687, 2, 0)
    assert reg.interpretar_pytest(0, "")["ejecutado"] is False


def test_es_evidencia():
    assert reg.es_evidencia("docs/registro_ejecucion.md") and reg.es_evidencia("docs/evidencias_b41/x.json")
    assert not reg.es_evidencia("docs/registro_ejecucion.md.bak") and not reg.es_evidencia("servicio/main.py")
