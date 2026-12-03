"""Escenarios de configuración de StockIA con Docker real (Bloque 38, fase 6).

    A  Sin clave: los dos servicios arrancan, /salud dice "sin clave", la interfaz consulta el
       inventario DEMO y la imagen no contiene bibliotecas de Gemini.
    B  Clave SINTÉTICA: /salud dice "configurado", no revela el valor (ni en /salud, ni en las
       respuestas, ni en los logs) y la interfaz sigue en MODO DEMO. No se contacta con Google.
       Se deja constancia de la limitación: el valor SÍ es visible con "docker inspect".
    C  Variable ausente: un contenedor de la API sin GEMINI_API_KEY en su entorno arranca y
       responde consultas del inventario ficticio.
    D  Valor modificado: cambiar el archivo de entorno no cambia un contenedor ya creado (ni con
       "docker compose restart"); hay que recrear SOLO el servicio api para que lo tome.
    E  Filtración intencional: una imagen aislada con un secreto sintético en ENV y en su
       historial es detectada por SEC-5; luego se elimina y SEC-5 vuelve a pasar con las imágenes reales.

Seguridad:
- Ninguna clave real. El valor sintético se genera al azar en cada ejecución y nunca se imprime.
- Los archivos de entorno son TEMPORALES (--env-file): el .env del usuario no se lee ni se modifica.
- Solo se crean y eliminan objetos propios: el proyecto Compose "stockia", un contenedor
  "stockia-escenario-c-<azar>" y una imagen "stockia-prueba/fuga:b38-<azar>". Todo en try/finally.
- Requiere las imágenes construidas (docker compose build) y los puertos 8099 y 8080 libres.

Uso:
    .\\.venv\\Scripts\\python.exe verificar_escenarios.py

Código de salida: 0 si los cinco escenarios se comportan como se espera; 1 si alguno no; 2 si el
entorno no lo permite.
"""

from __future__ import annotations

import secrets
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
sys.path.insert(0, str(RAIZ))

import buscar_secretos as bs  # noqa: E402
import verificar_stack as vst  # noqa: E402

IMAGEN_API = "stockia/api:0.2"
IMAGEN_INTERFAZ = "stockia/interfaz:0.1"
PREGUNTA = vst.PREGUNTA_DEMO


@dataclass
class Escenario:
    id: str
    descripcion: str
    ok: bool
    evidencia: list[str]


class Fallo(Exception):
    pass


def docker(*args: str, timeout: float = 300) -> subprocess.CompletedProcess:
    return vst.correr_docker(*args, timeout=timeout)


def compose(archivo_env: Path, *args: str, timeout: float = 600) -> subprocess.CompletedProcess:
    return docker("compose", "-f", str(vst.COMPOSE), "-p", vst.PROYECTO, "--env-file", str(archivo_env), *args,
                  timeout=timeout)


def exigir(condicion: bool, mensaje: str) -> None:
    if not condicion:
        raise Fallo(mensaje)


def salud_api(intentos: int = 30) -> dict:
    for _ in range(intentos):
        try:
            estado, cuerpo = vst.peticion_http("GET", f"{vst.URL_API}/salud", timeout=3)
            if estado == 200 and isinstance(cuerpo, dict):
                return cuerpo
        except Exception:  # noqa: BLE001 - arrancando
            pass
        time.sleep(1)
    raise Fallo("la API no respondió en /salud")


def consulta_interfaz() -> tuple[int, dict, str]:
    import httpx2

    r = httpx2.post(f"{vst.URL_INTERFAZ}/api/consulta", json={"pregunta": PREGUNTA}, timeout=10)
    return r.status_code, r.json(), r.text


def logs_proyecto(archivo_env: Path) -> str:
    r = compose(archivo_env, "logs", "--no-log-prefix")
    return r.stdout + r.stderr


def env_de(contenedor: str) -> list[str]:
    """Nombres (no valores) de las variables del contenedor."""
    r = docker("inspect", "--format", "{{json .Config.Env}}", contenedor)
    import json

    return [e.split("=", 1)[0] for e in json.loads(r.stdout or "[]")]


def contenedor_api(archivo_env: Path) -> str:
    return compose(archivo_env, "ps", "-q", "api").stdout.strip()


# --- Escenarios ---------------------------------------------------------------------------------

def escenario_a(env: Path, ev: list[str]) -> None:
    env.write_text("ENTORNO=demo\nGEMINI_API_KEY=\n", encoding="utf-8")
    r = compose(env, "up", "-d", "--wait", "--wait-timeout", "180")
    exigir(r.returncode == 0, "docker compose up falló sin clave")
    ev.append("docker compose up -d --wait -> código 0 (api e interfaz healthy)")
    s = salud_api()
    exigir(s.get("modelo") == "sin clave", f"/salud informa '{s.get('modelo')}'")
    ev.append(f"/salud: modelo '{s['modelo']}', entorno '{s['entorno']}', modo {s['modo']}")
    estado, cuerpo, _ = consulta_interfaz()
    exigir(estado == 200 and cuerpo.get("cantidad") == 12 and cuerpo.get("fuente") == "inventario_simulado",
           "la interfaz no devolvió DEMO-001 con 12 unidades")
    ev.append(f"interfaz '{PREGUNTA}' -> 200, cantidad 12, fuente inventario_simulado")
    g = docker("exec", contenedor_api(env), "python", "-c",
               # find_spec('google.genai') lanzaría ModuleNotFoundError si falta 'google': basta el paquete raíz.
               "import importlib.util as u; print(u.find_spec('google') is not None)")
    exigir(g.stdout.strip() == "False", "la imagen de la API contiene bibliotecas de Google")
    ev.append("la imagen de la API no tiene el paquete 'google' (sin cliente de Gemini posible)")


def escenario_b(env: Path, ev: list[str], sintetica: str) -> None:
    env.write_text(f"ENTORNO=pruebas\nGEMINI_API_KEY={sintetica}\n", encoding="utf-8")
    r = compose(env, "up", "-d", "--wait", "--wait-timeout", "180")
    exigir(r.returncode == 0, "docker compose up falló con clave sintética")
    s = salud_api()
    exigir(s.get("modelo") == "configurado", f"/salud informa '{s.get('modelo')}'")
    ev.append(f"/salud: modelo '{s['modelo']}' (solo indica que la variable existe; no se valida)")
    estado, cuerpo, texto = consulta_interfaz()
    exigir(estado == 200 and cuerpo.get("fuente") == "inventario_simulado", "la interfaz dejó de funcionar en DEMO")
    ev.append("la interfaz sigue respondiendo en MODO DEMO (fuente inventario_simulado)")
    import json

    publicos = json.dumps(s) + texto + logs_proyecto(env)
    exigir(sintetica not in publicos and sintetica[:12] not in publicos, "el valor sintético aparece en una salida")
    ev.append("el valor sintético no aparece en /salud, en la respuesta de la interfaz ni en los logs")
    inspeccion = docker("inspect", contenedor_api(env)).stdout
    visible = sintetica in inspeccion
    ev.append(f"LIMITACIÓN documentada: 'docker inspect' del contenedor {'SÍ muestra' if visible else 'no muestra'} "
              "el valor (no se imprime aquí)")
    exigir(visible, "se esperaba comprobar la limitación de docker inspect")


def escenario_c(ev: list[str]) -> None:
    nombre = f"stockia-escenario-c-{secrets.token_hex(4)}"
    r = docker("run", "-d", "--name", nombre, "--label", "stockia.verificacion=escenario-c",
               "-p", "127.0.0.1:8099:8000", IMAGEN_API)
    exigir(r.returncode == 0, f"docker run falló: {(r.stderr or '').strip()[:120]}")
    cid = r.stdout.strip()
    try:
        exigir("GEMINI_API_KEY" not in env_de(cid), "el contenedor tiene GEMINI_API_KEY en su entorno")
        ev.append("contenedor de la API creado con 'docker run' sin -e ni --env-file: GEMINI_API_KEY ausente")
        s = salud_api()
        exigir(s.get("modelo") == "sin clave" and s.get("entorno") == "desarrollo", "salud inesperada")
        ev.append(f"/salud: modelo '{s['modelo']}', entorno '{s['entorno']}' (valor por defecto)")
        estado, cuerpo = vst.peticion_http("POST", f"{vst.URL_API}/consulta", {"pregunta": PREGUNTA})
        exigir(estado == 200 and cuerpo.get("cantidad") == 12, "la consulta DEMO falló sin la variable")
        ev.append("POST /consulta DEMO-001 -> 200, cantidad 12")
    finally:
        docker("rm", "-f", cid)
    exigir(not docker("ps", "-a", "-q", "--filter", f"id={cid}").stdout.strip(), "el contenedor C no se eliminó")
    ev.append(f"contenedor {nombre} eliminado")


def escenario_d(env: Path, ev: list[str], sintetica: str) -> None:
    env.write_text("ENTORNO=pruebas\nGEMINI_API_KEY=\n", encoding="utf-8")
    exigir(compose(env, "up", "-d", "--wait", "--wait-timeout", "180").returncode == 0, "arranque inicial falló")
    id_inicial = contenedor_api(env)
    exigir(salud_api().get("modelo") == "sin clave", "estado inicial inesperado")
    ev.append("inicio: /salud 'sin clave'")

    env.write_text(f"ENTORNO=pruebas\nGEMINI_API_KEY={sintetica}\n", encoding="utf-8")
    exigir(salud_api().get("modelo") == "sin clave", "el contenedor cambió sin recrearse")
    ev.append("archivo de entorno modificado (clave sintética): el contenedor sigue 'sin clave'")

    exigir(compose(env, "restart", "api").returncode == 0, "docker compose restart falló")
    time.sleep(2)
    exigir(salud_api().get("modelo") == "sin clave", "restart aplicó el cambio (no se esperaba)")
    exigir(contenedor_api(env) == id_inicial, "restart cambió el contenedor")
    ev.append("docker compose restart api: mismo contenedor, sigue 'sin clave' (restart no relee el entorno)")

    r = compose(env, "up", "-d", "--no-deps", "--force-recreate", "--wait", "--wait-timeout", "180", "api")
    exigir(r.returncode == 0, "la recreación de api falló")
    exigir(contenedor_api(env) != id_inicial, "el contenedor no se recreó")
    exigir(salud_api().get("modelo") == "configurado", "tras recrear no se tomó el nuevo valor")
    ev.append("docker compose up -d --no-deps --force-recreate api: contenedor NUEVO, /salud 'configurado'")
    estado, cuerpo, _ = consulta_interfaz()
    exigir(estado == 200 and cuerpo.get("cantidad") == 12, "la interfaz no alcanza la API recreada")
    ev.append("la interfaz (no recreada) sigue consultando la API recreada por el nombre 'api'")


def escenario_e(ev: list[str], sintetica: str) -> None:
    etiqueta = f"stockia-prueba/fuga:b38-{secrets.token_hex(4)}"
    with tempfile.TemporaryDirectory(prefix="stockia-fuga-") as tmp:
        Path(tmp, "Dockerfile").write_text(
            f"FROM {IMAGEN_API}\nARG GEMINI_API_KEY\nENV GEMINI_API_KEY=$GEMINI_API_KEY\n", encoding="utf-8")
        r = docker("build", "-q", "--build-arg", f"GEMINI_API_KEY={sintetica}", "-t", etiqueta, tmp, timeout=600)
    exigir(r.returncode == 0, "no se pudo construir la variante con fuga")
    try:
        fuga = bs.sec5([etiqueta])
        exigir(fuga.estado == bs.FALLA, f"SEC-5 no detectó la fuga ({fuga.estado})")
        origenes = sorted({h.ubicacion.rsplit(":", 1)[-1].split("[")[0] for h in fuga.hallazgos})
        ev.append(f"variante {etiqueta}: SEC-5 FALLA con {len(fuga.hallazgos)} hallazgo(s) en {', '.join(origenes)}")
    finally:
        docker("image", "rm", "-f", etiqueta)
    exigir(not docker("images", "-q", etiqueta).stdout.strip(), "la variante no se eliminó")
    ev.append("variante eliminada (docker images ya no la lista)")
    limpio = bs.sec5([IMAGEN_API, IMAGEN_INTERFAZ])
    exigir(limpio.estado == bs.PASA, f"SEC-5 sobre las imágenes reales: {limpio.estado}")
    ev.append(f"entorno restaurado: SEC-5 PASA sobre {IMAGEN_API} y {IMAGEN_INTERFAZ}")


# --- Ejecución -------------------------------------------------------------------------------

def preparar() -> str | None:
    if bs.docker_disponible(bs.ejecutar):
        return "el motor Docker no está disponible"
    for imagen in (IMAGEN_API, IMAGEN_INTERFAZ):
        if docker("image", "inspect", imagen).returncode != 0:
            return f"falta la imagen {imagen} (ejecuta 'docker compose build')"
    ocupados = [p for p, _ in vst.PUERTOS.values() if not vst.puerto_libre(p)]
    if ocupados:
        return f"puertos ocupados: {', '.join(map(str, ocupados))}"
    if docker("ps", "-a", "-q", "--filter", f"label=com.docker.compose.project={vst.PROYECTO}").stdout.strip():
        return f"ya existe una composición '{vst.PROYECTO}'; detenla con 'docker compose down'"
    return None


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    print("ESCENARIOS DE CONFIGURACIÓN — StockIA (Bloque 38)")
    motivo = preparar()
    if motivo:
        print(f"ENTORNO NO DISPONIBLE: {motivo}")
        return 2
    sintetica = "sintetica-b38-" + secrets.token_hex(12)  # nunca se imprime
    print("Valor sintético generado al azar para esta ejecución (no se muestra). Ninguna clave real.\n")
    resultados: list[Escenario] = []
    with tempfile.TemporaryDirectory(prefix="stockia-escenarios-") as tmp:
        env = Path(tmp) / "escenario.env"
        env.write_text("", encoding="utf-8")
        pasos = [
            ("A", "Sin clave", lambda ev: escenario_a(env, ev), True),
            ("B", "Clave sintética", lambda ev: escenario_b(env, ev, sintetica), True),
            ("C", "Variable ausente", escenario_c, False),
            ("D", "Valor modificado", lambda ev: escenario_d(env, ev, sintetica), True),
            ("E", "Filtración intencional", lambda ev: escenario_e(ev, sintetica), False),
        ]
        for ident, desc, funcion, usa_compose in pasos:
            ev: list[str] = []
            try:
                funcion(ev)
                ok = True
            except Fallo as exc:
                ok = False
                ev.append(f"FALLO: {exc}")
            finally:
                if usa_compose:
                    compose(env, "down", "--remove-orphans")
            quedan = docker("ps", "-a", "-q", "--filter", f"label=com.docker.compose.project={vst.PROYECTO}").stdout.strip()
            if quedan:
                ok = False
                ev.append("FALLO: quedaron contenedores del proyecto")
            resultados.append(Escenario(ident, desc, ok, ev))
    for r in resultados:
        print(f"  [{'PASA ' if r.ok else 'FALLA'}] Escenario {r.id} — {r.descripcion}")
        for e in r.evidencia:
            print(f"      - {e}")
    ajenos = docker("ps", "-a", "--format", "{{.Names}}").stdout.split()
    print(f"\nContenedores presentes al terminar: {len(ajenos)} (ninguno del proyecto '{vst.PROYECTO}' ni de los escenarios)"
          if not any(n.startswith(("stockia-", "stockia_")) for n in ajenos) else "\nAVISO: quedan contenedores stockia")
    total = sum(r.ok for r in resultados)
    print(f"Escenarios: {total} de {len(resultados)} PASA.")
    return 0 if total == len(resultados) else 1


if __name__ == "__main__":
    sys.exit(main())
