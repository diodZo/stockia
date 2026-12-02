"""Verificador dinámico de la imagen Docker de StockIA (Bloque 37).

Arranca un contenedor TEMPORAL a partir de la imagen, lo prueba desde el anfitrión por HTTP real
y lo elimina siempre (try/finally), apruebe o falle. Seis comprobaciones:

    IMG-1  La imagen Docker existe.
    IMG-2  El contenedor responde en /salud desde el anfitrión (http://127.0.0.1:PUERTO).
    IMG-3  El proceso principal (PID 1) no se ejecuta como UID 0.
    IMG-4  /app no contiene .env, .git, .venv, tests ni docs.
    IMG-5  Todos los casos de casos.CASOS pasan contra el contenedor por HTTP real.
    IMG-6  Docker informa el estado de salud "healthy" (no "starting", "unhealthy" ni ausente).

Seguridad de la ejecución:
- El puerto se publica solo en 127.0.0.1. Si está ocupado se informa y no se toca ningún proceso.
- El contenedor no recibe variables de entorno ni .env: debe funcionar sin credenciales de IA.
- Nombre reservado "stockia-verif-b37". Si ya existe un contenedor con ese nombre NO se elimina:
  se usa un nombre aislado con sufijo aleatorio. La limpieza actúa solo sobre el ID del contenedor
  creado por esta ejecución (y, si "docker run" falló a medias, sobre el que tenga la etiqueta
  única de esta ejecución).

Uso:
    .\\.venv\\Scripts\\python.exe verificar_imagen.py [IMAGEN] [--puerto 8099]

Código de salida: 0 si las seis comprobaciones PASAN y la limpieza se confirma; 1 si alguna FALLA;
2 si el entorno no lo permite (Docker detenido o sin permisos, puerto ocupado, nombre sin resolver).
"""

from __future__ import annotations

import argparse
import json
import secrets
import socket
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

RAIZ = Path(__file__).resolve().parent
sys.path.insert(0, str(RAIZ))

from casos import CASOS, ejecutar_caso, rutas_de_openapi, verificar_cobertura  # noqa: E402

IMAGEN_POR_DEFECTO = "stockia:0.1"
PUERTO_POR_DEFECTO = 8099
NOMBRE_RESERVADO = "stockia-verif-b37"
ETIQUETA = "stockia.verificacion"
PROHIBIDOS_EN_APP = (".git", ".venv", "venv", "tests", "docs", ".pytest_cache")
LISTAR_APP = (
    "import os\n"
    "for d, ds, fs in os.walk('/app'):\n"
    "    for n in ds + fs:\n"
    "        print(os.path.relpath(os.path.join(d, n), '/app'))\n"
)

Docker = Callable[..., subprocess.CompletedProcess]


class EntornoNoDisponible(RuntimeError):
    """El entorno impide verificar (no es un fallo de la imagen)."""


@dataclass
class Resultado:
    id: str
    descripcion: str
    ok: bool
    detalle: str


@dataclass
class CasoHttp:
    id: str
    esperado: int
    obtenido: int | str
    ok: bool


@dataclass
class Informe:
    imagen: str
    nombre: str = ""
    contenedor: str = ""
    resultados: list[Resultado] = field(default_factory=list)
    casos: list[CasoHttp] = field(default_factory=list)
    logs: list[str] = field(default_factory=list)
    limpieza: str = "no se creó ningún contenedor"
    limpieza_ok: bool = True


# --- Adaptadores reales (sustituibles en las pruebas) -------------------------------------

def correr_docker(*args: str, timeout: float = 120) -> subprocess.CompletedProcess:
    return subprocess.run(["docker", *args], capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=timeout)


def puerto_libre(puerto: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        if s.connect_ex(("127.0.0.1", puerto)) == 0:
            return False  # alguien ya responde en ese puerto
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind(("127.0.0.1", puerto))
        except OSError:
            return False
    return True


def consultar_salud(url_base: str) -> tuple[int, Any]:
    import httpx2

    r = httpx2.get(f"{url_base}/salud", timeout=3.0)
    try:
        return r.status_code, r.json()
    except ValueError:
        return r.status_code, r.text


def ejecutar_casos_http(url_base: str) -> tuple[list[CasoHttp], list[str]]:
    """Ejecuta casos.CASOS por HTTP real (httpx2) y devuelve (resultados, problemas_de_cobertura)."""
    import httpx2

    from cliente_externo import comprobar_servidor

    resultados = []
    with httpx2.Client(base_url=url_base, timeout=10.0) as cliente:
        comprobar_servidor(cliente)
        cobertura = verificar_cobertura(CASOS, rutas_de_openapi(cliente.get("/openapi.json").json()))
        for caso in CASOS:
            try:
                ok, estado, _ = ejecutar_caso(cliente, caso)
            except httpx2.TransportError:
                ok, estado = False, "sin respuesta"
            resultados.append(CasoHttp(caso["id"], caso["estado"], estado, ok))
    return resultados, cobertura


# --- Verificador ------------------------------------------------------------------------------

class VerificadorImagen:
    def __init__(self, imagen: str = IMAGEN_POR_DEFECTO, puerto: int = PUERTO_POR_DEFECTO, *,
                 docker: Docker = correr_docker,
                 puerto_libre: Callable[[int], bool] = puerto_libre,
                 salud: Callable[[str], tuple[int, Any]] = consultar_salud,
                 casos_http: Callable[[str], tuple[list[CasoHttp], list[str]]] = ejecutar_casos_http,
                 espera_salud: float = 30.0, espera_health: float = 60.0, intervalo: float = 1.0,
                 dormir: Callable[[float], None] = time.sleep, reloj: Callable[[], float] = time.monotonic):
        self.imagen, self.puerto = imagen, puerto
        self.url = f"http://127.0.0.1:{puerto}"
        self.docker, self.puerto_libre, self.salud, self.casos_http = docker, puerto_libre, salud, casos_http
        self.espera_salud, self.espera_health, self.intervalo = espera_salud, espera_health, intervalo
        self.dormir, self.reloj = dormir, reloj
        self.token = secrets.token_hex(6)

    # Entorno -------------------------------------------------------------------------
    def comprobar_entorno(self) -> str:
        try:
            r = self.docker("info", "--format", "{{.ServerVersion}}", timeout=30)
        except FileNotFoundError:
            raise EntornoNoDisponible("Docker no está instalado (no se encuentra el comando docker)") from None
        except subprocess.TimeoutExpired:
            raise EntornoNoDisponible("el motor Docker no respondió a tiempo") from None
        if r.returncode != 0:
            error = (r.stderr or r.stdout).lower()
            if "permission denied" in error or "acceso denegado" in error or "access is denied" in error:
                raise EntornoNoDisponible("Docker sin permisos para este usuario")
            raise EntornoNoDisponible("el motor Docker está detenido o no responde (¿Docker Desktop iniciado?)")
        if not self.puerto_libre(self.puerto):
            raise EntornoNoDisponible(f"el puerto 127.0.0.1:{self.puerto} está ocupado; libéralo o usa --puerto "
                                      "(no se detiene ningún proceso ajeno)")
        return r.stdout.strip()

    def _existe_contenedor(self, nombre: str) -> bool:
        r = self.docker("ps", "-a", "-q", "--filter", f"name=^/{nombre}$")
        return bool(r.stdout.strip())

    def elegir_nombre(self) -> str:
        if not self._existe_contenedor(NOMBRE_RESERVADO):
            return NOMBRE_RESERVADO
        aislado = f"{NOMBRE_RESERVADO}-{self.token}"
        if self._existe_contenedor(aislado):
            raise EntornoNoDisponible(f"ya existen contenedores llamados {NOMBRE_RESERVADO} y {aislado}")
        return aislado

    # Comprobaciones -------------------------------------------------------------------
    def img1(self) -> Resultado:
        r = self.docker("image", "inspect", "--format", "{{.Id}}", self.imagen)
        if r.returncode != 0:
            return Resultado("IMG-1", "La imagen existe", False, f"no existe la imagen {self.imagen} (ejecuta docker build)")
        return Resultado("IMG-1", "La imagen existe", True, f"{self.imagen} {r.stdout.strip()[:19]}")

    def img2(self) -> Resultado:
        desc = "Responde en /salud desde el anfitrión"
        limite = self.reloj() + self.espera_salud
        ultimo = "sin respuesta"
        while True:
            try:
                estado, cuerpo = self.salud(self.url)
                if estado == 200 and isinstance(cuerpo, dict) and cuerpo.get("servicio") == "StockIA":
                    return Resultado("IMG-2", desc, True,
                                     f"GET {self.url}/salud -> 200 ({cuerpo.get('servicio')} {cuerpo.get('version')}, "
                                     f"modo {cuerpo.get('modo')})")
                ultimo = f"HTTP {estado}"
            except Exception as exc:  # noqa: BLE001 - mientras arranca, cualquier error de conexión es esperable
                ultimo = type(exc).__name__
            if self.reloj() >= limite:
                return Resultado("IMG-2", desc, False, f"sin respuesta válida en {self.espera_salud:.0f} s ({ultimo})")
            self.dormir(self.intervalo)

    def img3(self, contenedor: str) -> Resultado:
        desc = "Proceso sin UID 0"
        r = self.docker("exec", contenedor, "cat", "/proc/1/status")
        uids = next((linea.split()[1:] for linea in r.stdout.splitlines() if linea.startswith("Uid:")), None)
        if r.returncode != 0 or not uids:
            return Resultado("IMG-3", desc, False, "no se pudo leer el UID del proceso principal")
        usuario = self.docker("inspect", "--format", "{{.Config.User}}", contenedor).stdout.strip() or "(vacío = root)"
        if any(u == "0" for u in uids):
            return Resultado("IMG-3", desc, False, f"PID 1 con UID {'/'.join(uids)} (root); USER={usuario}")
        return Resultado("IMG-3", desc, True, f"PID 1 con UID real/efectivo {uids[0]}/{uids[1]}; USER={usuario}")

    def img4(self, contenedor: str) -> Resultado:
        desc = "/app sin .env, .git, .venv, tests ni docs"
        r = self.docker("exec", contenedor, "python", "-c", LISTAR_APP)
        if r.returncode != 0:
            return Resultado("IMG-4", desc, False, "no se pudo listar /app")
        rutas = [p.strip().replace("\\", "/") for p in r.stdout.splitlines() if p.strip()]
        prohibidas = [p for p in rutas
                      if any(parte in PROHIBIDOS_EN_APP or parte.startswith(".env") for parte in p.split("/"))]
        if prohibidas:
            return Resultado("IMG-4", desc, False, f"encontrado: {', '.join(sorted(prohibidas)[:8])}")
        primer_nivel = sorted({p.split("/")[0] for p in rutas})
        return Resultado("IMG-4", desc, True, f"{len(rutas)} entradas; primer nivel: {', '.join(primer_nivel)}")

    def img5(self, informe: Informe) -> Resultado:
        desc = "Casos HTTP de casos.py contra el contenedor"
        try:
            informe.casos, cobertura = self.casos_http(self.url)
        except Exception as exc:  # noqa: BLE001
            return Resultado("IMG-5", desc, False, f"no se pudieron ejecutar los casos ({type(exc).__name__})")
        total = len(informe.casos)
        fallidos = [c.id for c in informe.casos if not c.ok]
        if total == 0 or total != len(CASOS):
            return Resultado("IMG-5", desc, False, f"se ejecutaron {total} de {len(CASOS)} casos")
        if fallidos or cobertura:
            detalle = f"{total - len(fallidos)} de {total} PASA"
            detalle += f"; fallan {', '.join(fallidos)}" if fallidos else ""
            detalle += f"; cobertura: {'; '.join(cobertura)}" if cobertura else ""
            return Resultado("IMG-5", desc, False, detalle)
        return Resultado("IMG-5", desc, True, f"{total} de {total} casos PASA por HTTP real; cobertura mínima OK")

    def img6(self, contenedor: str) -> Resultado:
        desc = "Estado de salud healthy"
        limite = self.reloj() + self.espera_health
        estado = "desconocido"
        while True:
            r = self.docker("inspect", "--format", "{{json .State.Health}}", contenedor)
            texto = r.stdout.strip()
            if r.returncode != 0:
                return Resultado("IMG-6", desc, False, "no se pudo inspeccionar el contenedor")
            if texto in ("", "null", "<no value>"):
                return Resultado("IMG-6", desc, False, "la imagen no declara HEALTHCHECK (sin estado de salud)")
            try:
                salud = json.loads(texto)
            except ValueError:
                return Resultado("IMG-6", desc, False, "estado de salud ilegible")
            estado = salud.get("Status", "desconocido")
            if estado == "healthy":
                return Resultado("IMG-6", desc, True, f"healthy (racha de fallos {salud.get('FailingStreak', 0)})")
            if estado == "unhealthy":
                return Resultado("IMG-6", desc, False, f"unhealthy tras {salud.get('FailingStreak', '?')} fallos")
            if self.reloj() >= limite:
                return Resultado("IMG-6", desc, False, f"sigue en '{estado}' tras {self.espera_health:.0f} s")
            self.dormir(self.intervalo)

    # Ciclo completo -----------------------------------------------------------------------
    def _limpiar(self, informe: Informe) -> None:
        objetivo = informe.contenedor
        if not objetivo:  # docker run pudo crear el contenedor y fallar después (p. ej., al publicar el puerto)
            r = self.docker("ps", "-a", "-q", "--filter", f"label={ETIQUETA}={self.token}")
            objetivo = r.stdout.strip().splitlines()[0] if r.stdout.strip() else ""
        if not objetivo:
            return
        self.docker("rm", "-f", objetivo)
        quedan = self.docker("ps", "-a", "-q", "--filter", f"id={objetivo}").stdout.strip()
        informe.limpieza_ok = not quedan
        informe.limpieza = (f"contenedor {informe.nombre} ({objetivo[:12]}) eliminado; docker ps -a ya no lo lista"
                            if informe.limpieza_ok else f"ERROR: el contenedor {objetivo[:12]} sigue existiendo")

    def ejecutar(self) -> Informe:
        informe = Informe(self.imagen)
        informe.resultados.append(self.img1())
        if not informe.resultados[0].ok:
            return informe
        informe.nombre = self.elegir_nombre()
        try:
            r = self.docker("run", "-d", "--name", informe.nombre, "--label", f"{ETIQUETA}={self.token}",
                            "-p", f"127.0.0.1:{self.puerto}:8000", self.imagen)
            if r.returncode != 0:
                informe.resultados.append(Resultado("IMG-2", "Responde en /salud desde el anfitrión", False,
                                                    f"docker run falló: {(r.stderr or '').strip()[:160]}"))
                return informe
            informe.contenedor = r.stdout.strip()
            informe.resultados.append(self.img2())
            informe.resultados.append(self.img3(informe.contenedor))
            informe.resultados.append(self.img4(informe.contenedor))
            informe.resultados.append(self.img5(informe))
            informe.resultados.append(self.img6(informe.contenedor))
            logs = self.docker("logs", informe.contenedor)
            informe.logs = (logs.stdout + logs.stderr).splitlines()
        finally:
            self._limpiar(informe)
        return informe


TODAS = ("IMG-1", "IMG-2", "IMG-3", "IMG-4", "IMG-5", "IMG-6")


def aprobado(informe: Informe) -> bool:
    ok = {r.id for r in informe.resultados if r.ok}
    return ok == set(TODAS) and informe.limpieza_ok


def imprimir(informe: Informe) -> None:
    print(f"Imagen: {informe.imagen} · contenedor temporal: {informe.nombre or '-'}\n")
    vistos = {r.id for r in informe.resultados}
    for r in informe.resultados:
        print(f"  [{'PASA ' if r.ok else 'FALLA'}] {r.id} {r.descripcion}: {r.detalle}")
    for faltante in (i for i in TODAS if i not in vistos):
        print(f"  [FALLA] {faltante} no ejecutada (falló un paso previo)")
    if informe.casos:
        print(f"\nCasos HTTP reutilizados de casos.py: {len(informe.casos)}")
        for c in informe.casos:
            print(f"    {'PASA ' if c.ok else 'FALLA'} {c.id}  esperado={c.esperado} obtenido={c.obtenido}")
    if informe.logs:
        arranque = any("Uvicorn running on http://0.0.0.0:8000" in linea for linea in informe.logs)
        trazas = sum("Traceback" in linea for linea in informe.logs)
        print(f"\nLogs del contenedor: {len(informe.logs)} líneas; arranque de Uvicorn en 0.0.0.0:8000: "
              f"{'sí' if arranque else 'NO'}; trazas de excepción: {trazas} (no se imprimen los logs)")
    print(f"Limpieza: {informe.limpieza}")


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="Verificación dinámica de la imagen Docker de StockIA (IMG-1 a IMG-6).")
    parser.add_argument("imagen", nargs="?", default=IMAGEN_POR_DEFECTO)
    parser.add_argument("--puerto", type=int, default=PUERTO_POR_DEFECTO)
    args = parser.parse_args(argv)

    print("VERIFICACIÓN DINÁMICA DE LA IMAGEN — StockIA (Bloque 37)")
    verificador = VerificadorImagen(args.imagen, args.puerto)
    try:
        version = verificador.comprobar_entorno()
        print(f"Docker: motor {version} · URL: {verificador.url} (solo 127.0.0.1)")
        informe = verificador.ejecutar()
    except EntornoNoDisponible as exc:
        print(f"ENTORNO NO DISPONIBLE: {exc}")
        print("RESULTADO: no verificado (no es un fallo de la imagen ni un aprobado).")
        return 2
    imprimir(informe)
    total = sum(r.ok for r in informe.resultados)
    print(f"\nComprobaciones: {total} de {len(TODAS)} PASA.")
    if aprobado(informe):
        print("RESULTADO: la imagen cumple IMG-1 a IMG-6 y el contenedor temporal se eliminó.")
        return 0
    fallidas = [i for i in TODAS if i not in {r.id for r in informe.resultados if r.ok}]
    print(f"RESULTADO: FALLA ({', '.join(fallidas) or 'limpieza'})")
    return 1


if __name__ == "__main__":
    sys.exit(main())
