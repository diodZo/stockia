"""Verificador de la composición Docker de StockIA (Bloque 38).

Siete controles:

    STK-1  compose.yaml válido: "docker compose config" sin errores y reglas de StockIA
           (servicios api e interfaz, imagen con versión explícita no "latest", build propio,
           healthcheck, depends_on con condition: service_healthy, API_URL con el hostname
           interno "api", puertos publicados solo en 127.0.0.1:8099 y 127.0.0.1:8080).
    STK-2  Los servicios arrancan ("docker compose up -d --build --wait").
    STK-3  Todos los servicios están "healthy" y su PID 1 no se ejecuta como UID 0.
    STK-4  La API responde en http://127.0.0.1:8099/salud (StockIA, modelo "sin clave").
    STK-5  La interfaz se comunica de verdad con la API: la página carga, y consultas enviadas
           a la INTERFAZ devuelven lo mismo que la API (un SKU elegido al azar en cada ejecución),
           con trace_id distintos, y el registro de acceso de la API muestra las peticiones.
    STK-6  Todos los casos de casos.CASOS pasan por HTTP real contra la API publicada.
    STK-7  "docker compose down" no deja contenedores del proyecto (activos ni detenidos).

Seguridad de la ejecución:
- Configuración AISLADA: se usa un --env-file temporal con valores sintéticos inocuos
  (ENTORNO=pruebas y GEMINI_API_KEY vacía) y se quitan esas variables del entorno del proceso.
  El .env del usuario no se lee ni se modifica, y ninguna clave real llega a los contenedores.
- Antes de arrancar se comprueba que 127.0.0.1:8099 y 127.0.0.1:8080 estén libres y que no
  exista ya una composición "stockia": si existe, no se toca (código 2).
- La limpieza (try/finally) ejecuta solo "docker compose down --remove-orphans" del proyecto
  "stockia": sin -v ni --rmi, así que no borra volúmenes ni imágenes, y nunca toca contenedores ajenos.
- No imprime la salida de "docker compose config" (podría contener valores de variables) ni los logs.

Uso:
    .\\.venv\\Scripts\\python.exe verificar_stack.py

Código de salida: 0 solo si STK-1 a STK-7 PASAN; 1 si alguno FALLA; 2 si el entorno no lo permite.
"""

from __future__ import annotations

import json
import os
import random
import re
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlsplit

RAIZ = Path(__file__).resolve().parent
sys.path.insert(0, str(RAIZ))

from casos import CASOS  # noqa: E402
from verificar_dockerfile import NOMBRE_SECRETO  # noqa: E402
from verificar_imagen import CasoHttp, ejecutar_casos_http, puerto_libre  # noqa: E402

COMPOSE = RAIZ / "compose.yaml"
PROYECTO = "stockia"
# Puertos publicados en el anfitrión (adaptación de StockIA; deben coincidir con README y compose.yaml).
PUERTOS = {"api": (8099, 8000), "interfaz": (8080, 8080)}
URL_API = "http://127.0.0.1:8099"
URL_INTERFAZ = "http://127.0.0.1:8080"
HOST_INTERNO_API = "api"
PREGUNTA_DEMO = "¿Cuántas unidades tenemos de DEMO-001?"
HOSTS_LOCALES = {"localhost", "127.0.0.1", "0.0.0.0", "::1", "[::1]", "host.docker.internal"}
ENTORNO_AISLADO = "ENTORNO=pruebas\nGEMINI_API_KEY=\n"
VARIABLES_EXCLUIDAS = ("GEMINI_API_KEY", "ENTORNO", "API_URL", "COMPOSE_FILE", "COMPOSE_PROJECT_NAME",
                       "COMPOSE_PROFILES", "COMPOSE_ENV_FILES")
ESPERA_ARRANQUE = 180
TODOS = ("STK-1", "STK-2", "STK-3", "STK-4", "STK-5", "STK-6", "STK-7")

Docker = Callable[..., subprocess.CompletedProcess]
Http = Callable[..., tuple[int, Any]]


class EntornoNoDisponible(RuntimeError):
    """El entorno impide verificar (no es un fallo de la composición)."""


@dataclass
class Resultado:
    id: str
    descripcion: str
    ok: bool
    detalle: str


@dataclass
class Informe:
    resultados: list[Resultado] = field(default_factory=list)
    casos: list[CasoHttp] = field(default_factory=list)
    evidencia_stk5: list[str] = field(default_factory=list)
    lineas_log: int = 0
    trazas_log: int = 0
    limpieza_ok: bool = True


# --- Reglas estáticas de compose.yaml (sobre "docker compose config --format json") -----------

def _entorno(servicio: dict) -> dict[str, str]:
    valor = servicio.get("environment") or {}
    if isinstance(valor, list):
        return {k: v for k, _, v in (x.partition("=") for x in valor)}
    return {k: "" if v is None else str(v) for k, v in valor.items()}


def _puertos(servicio: dict) -> list[tuple[str, str, str]]:
    """[(host_ip, publicado, destino)] aceptando la forma normalizada (dict) o corta (texto)."""
    salida = []
    for p in servicio.get("ports") or []:
        if isinstance(p, dict):
            salida.append((p.get("host_ip") or "", str(p.get("published") or ""), str(p.get("target") or "")))
        else:
            partes = str(p).split("/")[0].split(":")
            if len(partes) == 3:
                salida.append((partes[0], partes[1], partes[2]))
            elif len(partes) == 2:
                salida.append(("", partes[0], partes[1]))
            else:
                salida.append(("", "", partes[0]))
    return salida


def _condicion(servicio: dict, dependencia: str) -> str | None:
    dep = servicio.get("depends_on")
    if isinstance(dep, dict) and dependencia in dep:
        return (dep[dependencia] or {}).get("condition", "service_started")
    if isinstance(dep, list) and dependencia in dep:
        return "service_started"
    return None


def problemas_imagen(nombre: str, imagen: str | None) -> list[str]:
    if not imagen:
        return [f"{nombre}: sin 'image' con nombre y versión explícitos"]
    if "@sha256:" in imagen:
        return []
    final = imagen.rsplit("/", 1)[-1]
    if ":" not in final:
        return [f"{nombre}: la imagen '{imagen}' no tiene etiqueta (equivale a latest)"]
    etiqueta = final.split(":", 1)[1]
    if etiqueta.lower() == "latest" or not re.search(r"\d", etiqueta):
        return [f"{nombre}: la imagen '{imagen}' no tiene una versión explícita (usa '{etiqueta}')"]
    return []


def validar_compose(config: dict) -> list[str]:
    """Problemas de la configuración resultante de Compose (lista vacía si cumple)."""
    problemas = []
    if config.get("name") != PROYECTO:
        problemas.append(f"el nombre del proyecto es '{config.get('name')}', se esperaba '{PROYECTO}'")
    servicios = config.get("services") or {}
    if len(servicios) < 2:
        problemas.append(f"la composición tiene {len(servicios)} servicio(s); se requieren al menos 2")
    for nombre in PUERTOS:
        if nombre not in servicios:
            problemas.append(f"falta el servicio '{nombre}'")
    for nombre, servicio in servicios.items():
        problemas += problemas_imagen(nombre, servicio.get("image"))
        if not servicio.get("build"):
            problemas.append(f"{nombre}: sin 'build' (Dockerfile propio)")
        salud = servicio.get("healthcheck") or {}
        prueba = salud.get("test") or []
        if not salud or salud.get("disable") or not prueba or str(prueba[0]).upper() == "NONE":
            problemas.append(f"{nombre}: sin healthcheck activo")
        usuario = str(servicio.get("user") or "")
        if usuario.split(":")[0] in ("root", "0"):
            problemas.append(f"{nombre}: 'user' es root")
        for variable, valor in _entorno(servicio).items():
            if NOMBRE_SECRETO.search(variable) and valor.strip():
                problemas.append(f"{nombre}: la variable de credencial {variable} tiene un valor en la configuración")
        if nombre in PUERTOS:
            publicado, destino = PUERTOS[nombre]
            puertos = _puertos(servicio)
            if ("127.0.0.1", str(publicado), str(destino)) not in puertos:
                tiene = ", ".join(f"{h or '*'}:{p}->{d}" for h, p, d in puertos) or "ninguno"
                problemas.append(f"{nombre}: debe publicar 127.0.0.1:{publicado}->{destino} (tiene {tiene})")
            for host, p, d in puertos:
                if host != "127.0.0.1":
                    problemas.append(f"{nombre}: el puerto {p}->{d} se publica en '{host or 'todas las interfaces'}'")
    interfaz = servicios.get("interfaz")
    if interfaz is not None:
        condicion = _condicion(interfaz, "api")
        if condicion is None:
            problemas.append("interfaz: falta depends_on: api")
        elif condicion != "service_healthy":
            problemas.append(f"interfaz: depends_on api usa condition '{condicion}', se requiere service_healthy")
        api_url = _entorno(interfaz).get("API_URL", "")
        host = urlsplit(api_url).hostname if api_url else None
        if not api_url:
            problemas.append("interfaz: falta API_URL")
        elif host in HOSTS_LOCALES:
            problemas.append(f"interfaz: API_URL usa '{host}', que dentro del contenedor es el propio contenedor; "
                             f"debe usar el hostname interno '{HOST_INTERNO_API}'")
        elif host != HOST_INTERNO_API:
            problemas.append(f"interfaz: API_URL usa el host '{host}', se esperaba '{HOST_INTERNO_API}'")
    return problemas


# --- Adaptadores reales -------------------------------------------------------------------------

def entorno_proceso() -> dict[str, str]:
    return {k: v for k, v in os.environ.items() if k not in VARIABLES_EXCLUIDAS}


def correr_docker(*args: str, timeout: float = 120) -> subprocess.CompletedProcess:
    return subprocess.run(["docker", *args], capture_output=True, text=True, encoding="utf-8", errors="replace",
                          timeout=timeout, cwd=RAIZ, env=entorno_proceso())


def peticion_http(metodo: str, url: str, json_: Any = None, timeout: float = 10.0) -> tuple[int, Any]:
    import httpx2

    r = httpx2.request(metodo, url, json=json_, timeout=timeout)
    try:
        return r.status_code, r.json()
    except ValueError:
        return r.status_code, r.text


def _lineas_json(texto: str) -> list[dict]:
    texto = texto.strip()
    if not texto:
        return []
    if texto.startswith("["):
        return json.loads(texto)
    return [json.loads(linea) for linea in texto.splitlines() if linea.strip()]


# --- Verificador ----------------------------------------------------------------------------------

class VerificadorStack:
    def __init__(self, *, docker: Docker = correr_docker, http: Http = peticion_http,
                 puerto_libre: Callable[[int], bool] = puerto_libre,
                 casos_http: Callable[[str], tuple[list[CasoHttp], list[str]]] = ejecutar_casos_http,
                 elegir: Callable[[list[str]], str] = random.choice,
                 dormir: Callable[[float], None] = time.sleep, archivo_env: Path | None = None):
        self.docker, self.http, self.puerto_libre, self.casos_http = docker, http, puerto_libre, casos_http
        self.elegir, self.dormir = elegir, dormir
        self.archivo_env = archivo_env
        self.contenedores: dict[str, str] = {}

    def compose(self, *args: str, timeout: float = 120) -> subprocess.CompletedProcess:
        base = ["compose", "-f", str(COMPOSE), "-p", PROYECTO]
        if self.archivo_env:
            base += ["--env-file", str(self.archivo_env)]
        return self.docker(*base, *args, timeout=timeout)

    # Entorno -----------------------------------------------------------------------------------
    def comprobar_entorno(self) -> str:
        try:
            r = self.docker("info", "--format", "{{.ServerVersion}}", timeout=30)
        except FileNotFoundError:
            raise EntornoNoDisponible("Docker no está instalado (no se encuentra el comando docker)") from None
        except subprocess.TimeoutExpired:
            raise EntornoNoDisponible("el motor Docker no respondió a tiempo") from None
        if r.returncode != 0:
            raise EntornoNoDisponible("el motor Docker está detenido o no responde (¿Docker Desktop iniciado?)")
        v = self.docker("compose", "version", "--short")
        if v.returncode != 0:
            raise EntornoNoDisponible("Docker Compose v2 no está disponible ('docker compose version' falla)")
        return f"motor {r.stdout.strip()}, Compose {v.stdout.strip()}"

    def contenedores_del_proyecto(self) -> list[str]:
        r = self.docker("ps", "-a", "-q", "--filter", f"label=com.docker.compose.project={PROYECTO}")
        return [x for x in r.stdout.split() if x]

    # STK-1 ---------------------------------------------------------------------------------------
    def stk1(self) -> Resultado:
        desc = "compose.yaml válido"
        if not COMPOSE.is_file():
            return Resultado("STK-1", desc, False, "no existe compose.yaml")
        r = self.compose("config", "--quiet")
        if r.returncode != 0:
            return Resultado("STK-1", desc, False, f"docker compose config falla: {(r.stderr or '').strip()[:200]}")
        j = self.compose("config", "--format", "json")
        try:
            config = json.loads(j.stdout)
        except ValueError:
            return Resultado("STK-1", desc, False, "no se pudo leer la configuración resultante en JSON")
        problemas = validar_compose(config)
        if problemas:
            return Resultado("STK-1", desc, False, "; ".join(problemas))
        servicios = config["services"]
        imagenes = ", ".join(f"{n}={s['image']}" for n, s in servicios.items())
        return Resultado("STK-1", desc, True,
                         f"config --quiet OK; {len(servicios)} servicios ({imagenes}); interfaz depends_on api "
                         f"service_healthy; API_URL -> {HOST_INTERNO_API}:8000; puertos 127.0.0.1:8099 y 127.0.0.1:8080")

    # STK-2 ---------------------------------------------------------------------------------------
    def stk2(self) -> Resultado:
        desc = "Los servicios arrancan"
        ocupados = [p for p, _ in PUERTOS.values() if not self.puerto_libre(p)]
        if ocupados:
            return Resultado("STK-2", desc, False,
                             f"puerto(s) ocupado(s) en 127.0.0.1: {', '.join(map(str, ocupados))}; no se arrancó nada "
                             "y no se detuvo ningún proceso ajeno")
        ayuda = self.compose("up", "--help")
        espera = "--wait" in (ayuda.stdout or "")
        args = ["up", "-d", "--build"] + (["--wait", "--wait-timeout", str(ESPERA_ARRANQUE)] if espera else [])
        r = self.compose(*args, timeout=ESPERA_ARRANQUE + 420)
        if r.returncode != 0:
            ultima = next((x for x in reversed((r.stderr or "").strip().splitlines()) if x.strip()), "sin detalle")
            return Resultado("STK-2", desc, False, f"docker compose {' '.join(args)} falló: {ultima[:200]}")
        ps = self.compose("ps", "-a", "--format", "json")
        try:
            filas = _lineas_json(ps.stdout)
        except ValueError:
            return Resultado("STK-2", desc, False, "no se pudo leer 'docker compose ps'")
        estados = {f.get("Service"): f.get("State") for f in filas}
        self.contenedores = {f.get("Service"): f.get("ID") for f in filas}
        faltan = [s for s in PUERTOS if estados.get(s) != "running"]
        if faltan:
            return Resultado("STK-2", desc, False, f"no están en ejecución: {', '.join(faltan)} (estados {estados})")
        return Resultado("STK-2", desc, True, f"docker compose {' '.join(args)} -> código 0; "
                                              + ", ".join(f"{s}=running" for s in PUERTOS))

    # STK-3 ---------------------------------------------------------------------------------------
    def stk3(self) -> Resultado:
        desc = "Servicios saludables y sin root"
        detalles, problemas = [], []
        for servicio in PUERTOS:
            cid = self.contenedores.get(servicio, "")
            r = self.docker("inspect", "--format", "{{json .State.Health}}", cid)
            texto = r.stdout.strip()
            if r.returncode != 0 or texto in ("", "null", "<no value>"):
                problemas.append(f"{servicio}: sin estado de salud")
                continue
            try:
                estado = json.loads(texto).get("Status")
            except ValueError:
                estado = "ilegible"
            if estado != "healthy":
                problemas.append(f"{servicio}: {estado}")
            s = self.docker("exec", cid, "cat", "/proc/1/status")
            uid = next((linea.split()[1] for linea in s.stdout.splitlines() if linea.startswith("Uid:")), None)
            if uid is None:
                problemas.append(f"{servicio}: no se pudo leer el UID del PID 1")
            elif uid == "0":
                problemas.append(f"{servicio}: PID 1 con UID 0 (root)")
            detalles.append(f"{servicio}={estado} UID {uid}")
        if problemas:
            return Resultado("STK-3", desc, False, "; ".join(problemas))
        return Resultado("STK-3", desc, True, ", ".join(detalles))

    # STK-4 ---------------------------------------------------------------------------------------
    def stk4(self) -> Resultado:
        desc = "La API responde"
        try:
            estado, cuerpo = self.http("GET", f"{URL_API}/salud")
        except Exception as exc:  # noqa: BLE001
            return Resultado("STK-4", desc, False, f"GET {URL_API}/salud sin respuesta ({type(exc).__name__})")
        if estado != 200 or not isinstance(cuerpo, dict) or cuerpo.get("servicio") != "StockIA":
            return Resultado("STK-4", desc, False, f"GET {URL_API}/salud -> HTTP {estado}, no es StockIA")
        if cuerpo.get("modelo") != "sin clave":
            return Resultado("STK-4", desc, False,
                             f"/salud informa modelo '{cuerpo.get('modelo')}' con la configuración aislada sin clave")
        return Resultado("STK-4", desc, True,
                         f"GET {URL_API}/salud -> 200 (StockIA {cuerpo.get('version')}, modo {cuerpo.get('modo')}, "
                         f"entorno {cuerpo.get('entorno')}, modelo {cuerpo.get('modelo')})")

    # STK-5 ---------------------------------------------------------------------------------------
    def _accesos_api(self) -> int:
        r = self.compose("logs", "--no-log-prefix", "api")
        return sum("POST /consulta" in linea for linea in r.stdout.splitlines())

    def stk5(self, informe: Informe) -> Resultado:
        desc = "La interfaz se comunica con la API"
        ev = informe.evidencia_stk5
        try:
            estado, pagina = self.http("GET", f"{URL_INTERFAZ}/")
            if estado != 200 or 'id="formulario"' not in str(pagina):
                return Resultado("STK-5", desc, False, f"GET {URL_INTERFAZ}/ -> HTTP {estado} sin formulario")
            ev.append(f"GET {URL_INTERFAZ}/ -> 200 con formulario")
            estado, salud = self.http("GET", f"{URL_INTERFAZ}/salud")
            if estado != 200 or not isinstance(salud, dict) or salud.get("servicio") != "StockIA-interfaz":
                return Resultado("STK-5", desc, False, f"GET {URL_INTERFAZ}/salud -> HTTP {estado}")
            antes = self._accesos_api()

            estado, demo = self.http("POST", f"{URL_INTERFAZ}/api/consulta", {"pregunta": PREGUNTA_DEMO})
            if not (estado == 200 and isinstance(demo, dict) and demo.get("estado") == "respondida"
                    and (demo.get("producto") or {}).get("sku") == "DEMO-001" and demo.get("cantidad") == 12):
                return Resultado("STK-5", desc, False,
                                 f"la pregunta de demostración vía interfaz devolvió HTTP {estado} sin DEMO-001/12")
            ev.append(f"POST {URL_INTERFAZ}/api/consulta '{PREGUNTA_DEMO}' -> 200 respondida DEMO-001 cantidad 12")

            sku = self.elegir([f"DEMO-{n:03d}" for n in range(2, 21)])
            estado_i, via = self.http("POST", f"{URL_INTERFAZ}/api/consulta",
                                      {"pregunta": f"¿Cuántas unidades hay del SKU {sku}?"})
            estado_a, directo = self.http("GET", f"{URL_API}/productos/{sku}")
            esperado = directo.get("cantidad") if isinstance(directo, dict) else None
            obtenido = via.get("cantidad") if isinstance(via, dict) else None
            sku_via = (via.get("producto") or {}).get("sku") if isinstance(via, dict) else None
            if estado_i != 200 or estado_a != 200 or sku_via != sku or obtenido != esperado:
                return Resultado("STK-5", desc, False,
                                 f"SKU aleatorio {sku}: interfaz -> HTTP {estado_i} sku {sku_via} cantidad {obtenido}; "
                                 f"API directa -> HTTP {estado_a} cantidad {esperado} (¿respuesta fija sin consultar la API?)")
            ev.append(f"SKU aleatorio {sku}: interfaz cantidad {obtenido} = API directa cantidad {esperado}")

            trazas = {demo.get("trace_id"), via.get("trace_id")}
            if None in trazas or len(trazas) != 2:
                return Resultado("STK-5", desc, False, "las respuestas vía interfaz no traen trace_id distintos")
            ev.append("trace_id distintos en cada consulta (generados por la API)")

            estado, abst = self.http("POST", f"{URL_INTERFAZ}/api/consulta", {"pregunta": "¿Tienen repuestos?"})
            if estado != 200 or not isinstance(abst, dict) or abst.get("estado") != "abstencion" or abst.get("cantidad") is not None:
                return Resultado("STK-5", desc, False, f"la abstención vía interfaz devolvió HTTP {estado}")
            estado, err = self.http("POST", f"{URL_INTERFAZ}/api/consulta", {"pregunta": "ab"})
            if estado != 422 or not isinstance(err, dict) or err.get("codigo") != "entrada_invalida":
                return Resultado("STK-5", desc, False, f"el error 422 de la API no se reenvió de forma controlada (HTTP {estado})")
            ev.append("abstención (200, cantidad null) y error de la API (422 entrada_invalida) reenviados")
        except Exception as exc:  # noqa: BLE001
            return Resultado("STK-5", desc, False, f"error de conexión con la interfaz ({type(exc).__name__})")

        despues = self._accesos_api()
        if despues - antes < 4:
            return Resultado("STK-5", desc, False,
                             f"el registro de la API muestra {despues - antes} POST /consulta nuevos (se esperaban 4)")
        ev.append(f"registro de acceso de la API: {despues - antes} POST /consulta nuevos durante STK-5")

        cid = self.contenedores.get("interfaz", "")
        r = self.docker("exec", cid, "python", "-c",
                        "import urllib.request as u; print(u.urlopen('http://api:8000/salud', timeout=3).status)")
        if r.returncode != 0 or r.stdout.strip() != "200":
            return Resultado("STK-5", desc, False, "desde el contenedor interfaz, http://api:8000/salud no responde")
        ev.append("desde el contenedor interfaz: http://api:8000/salud -> 200 (DNS interno de Compose)")
        return Resultado("STK-5", desc, True, f"{len(ev)} evidencias; consulta real interfaz -> api comprobada")

    # STK-6 ---------------------------------------------------------------------------------------
    def stk6(self, informe: Informe) -> Resultado:
        desc = "Casos de casos.py por HTTP real"
        try:
            informe.casos, cobertura = self.casos_http(URL_API)
        except Exception as exc:  # noqa: BLE001
            return Resultado("STK-6", desc, False, f"no se pudieron ejecutar los casos ({type(exc).__name__})")
        total = len(informe.casos)
        fallidos = [c.id for c in informe.casos if not c.ok]
        if total == 0 or total != len(CASOS):
            return Resultado("STK-6", desc, False, f"se ejecutaron {total} de {len(CASOS)} casos")
        if fallidos or cobertura:
            detalle = f"{total - len(fallidos)} de {total} PASA"
            detalle += f"; fallan {', '.join(fallidos)}" if fallidos else ""
            detalle += f"; cobertura: {'; '.join(cobertura)}" if cobertura else ""
            return Resultado("STK-6", desc, False, detalle)
        return Resultado("STK-6", desc, True, f"{total} de {total} casos PASA contra {URL_API}; cobertura mínima OK")

    # STK-7 ---------------------------------------------------------------------------------------
    def stk7(self) -> Resultado:
        desc = "Apagado sin contenedores activos"
        r = self.compose("down", "--remove-orphans", timeout=180)
        quedan = self.contenedores_del_proyecto()
        if r.returncode != 0 or quedan:
            return Resultado("STK-7", desc, False,
                             f"docker compose down -> código {r.returncode}; quedan {len(quedan)} contenedor(es) del proyecto")
        return Resultado("STK-7", desc, True,
                         f"docker compose down -> código 0; 0 contenedores del proyecto '{PROYECTO}' "
                         "(sin -v ni --rmi: imágenes y volúmenes intactos)")

    # Ciclo completo --------------------------------------------------------------------------------
    def ejecutar(self) -> Informe:
        informe = Informe()
        informe.resultados.append(self.stk1())
        if not informe.resultados[0].ok:
            return informe
        if self.contenedores_del_proyecto():
            raise EntornoNoDisponible(f"ya existen contenedores del proyecto '{PROYECTO}'; detén tu composición con "
                                      "'docker compose down' antes de verificar (no se toca nada)")
        arranque = self.stk2()
        informe.resultados.append(arranque)
        if not arranque.ok and arranque.detalle.startswith("puerto"):
            return informe  # no se arrancó nada: no hay nada que limpiar
        try:
            if arranque.ok:
                informe.resultados.append(self.stk3())
                informe.resultados.append(self.stk4())
                informe.resultados.append(self.stk5(informe))
                informe.resultados.append(self.stk6(informe))
                logs = self.compose("logs", "--no-log-prefix")
                lineas = (logs.stdout + logs.stderr).splitlines()
                informe.lineas_log = len(lineas)
                informe.trazas_log = sum("Traceback" in x for x in lineas)
        finally:
            cierre = self.stk7()
            informe.limpieza_ok = cierre.ok
            informe.resultados.append(cierre)
        return informe


def aprobado(informe: Informe) -> bool:
    return {r.id for r in informe.resultados if r.ok} == set(TODOS)


def imprimir(informe: Informe) -> None:
    vistos = {r.id for r in informe.resultados}
    for r in informe.resultados:
        print(f"  [{'PASA ' if r.ok else 'FALLA'}] {r.id} {r.descripcion}: {r.detalle}")
    for faltante in (i for i in TODOS if i not in vistos):
        print(f"  [FALLA] {faltante} no ejecutado (falló un paso previo)")
    if informe.evidencia_stk5:
        print("\nEvidencia STK-5 (interfaz -> api):")
        for e in informe.evidencia_stk5:
            print(f"    - {e}")
    if informe.casos:
        print(f"\nCasos HTTP reutilizados de casos.py: {len(informe.casos)}")
        for c in informe.casos:
            print(f"    {'PASA ' if c.ok else 'FALLA'} {c.id}  esperado={c.esperado} obtenido={c.obtenido}")
    if informe.lineas_log:
        print(f"\nLogs de la composición: {informe.lineas_log} líneas; trazas de excepción: {informe.trazas_log} "
              "(no se imprimen los logs)")


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    print("VERIFICACIÓN DE LA COMPOSICIÓN — StockIA (Bloque 38)")
    with tempfile.TemporaryDirectory(prefix="stockia-stack-") as tmp:
        archivo_env = Path(tmp) / "aislado.env"
        archivo_env.write_text(ENTORNO_AISLADO, encoding="utf-8")
        verificador = VerificadorStack(archivo_env=archivo_env)
        try:
            version = verificador.comprobar_entorno()
            print(f"Docker: {version} · proyecto '{PROYECTO}' · API {URL_API} · interfaz {URL_INTERFAZ}")
            print("Configuración aislada: --env-file temporal (ENTORNO=pruebas, GEMINI_API_KEY vacía); "
                  "el .env del usuario no se usa.\n")
            informe = verificador.ejecutar()
        except EntornoNoDisponible as exc:
            print(f"ENTORNO NO DISPONIBLE: {exc}")
            print("RESULTADO: no verificado (no es un fallo de la composición ni un aprobado).")
            return 2
    imprimir(informe)
    total = sum(r.ok for r in informe.resultados)
    print(f"\nControles: {total} de {len(TODOS)} PASA.")
    if aprobado(informe):
        print("RESULTADO: la composición cumple STK-1 a STK-7 y se apagó sin dejar contenedores.")
        return 0
    fallidos = [i for i in TODOS if i not in {r.id for r in informe.resultados if r.ok}]
    print(f"RESULTADO: FALLA ({', '.join(fallidos)})")
    return 1


if __name__ == "__main__":
    sys.exit(main())
