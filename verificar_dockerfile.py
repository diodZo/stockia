"""Verificador estático del Dockerfile y del .dockerignore de StockIA (Bloque 37).

Inspecciona los archivos SIN construir la imagen y aplica siete reglas:

    DF-1  Imagen base con versión fija (ni "latest" ni etiqueta ausente).
    DF-2  Dependencias instaladas antes de copiar el código.
    DF-3  Uvicorn escucha en 0.0.0.0 (CMD/ENTRYPOINT final).
    DF-4  La última instrucción USER de la etapa final es una cuenta sin privilegios.
    DF-5  Sin secretos en ENV ni ARG (nombres de credencial o valores con formato de clave).
    DF-6  .dockerignore (nombre exacto) excluye .env, .git y .venv; el Dockerfile no los copia.
    DF-7  HEALTHCHECK real declarado (no comentado, no NONE, consulta /salud).

Las instrucciones se leen como lo hace Docker: se descartan los comentarios (también dentro de
una continuación con "\\"), se unen las líneas continuadas y solo cuenta la etapa final de una
construcción multietapa para DF-2, DF-3, DF-4 y DF-7. Un "USER app" o un "HEALTHCHECK" comentado
no cuentan, y "0.0.0.0" en un comentario tampoco.

Límite: es una validación SINTÁCTICA. No demuestra la ausencia absoluta de secretos (un secreto
puede llegar por otros caminos: un archivo copiado, un RUN que lo descarga, una variable con un
nombre inocente). La garantía real se obtiene inspeccionando la imagen construida
(verificar_imagen.py) y revisando el código.

Uso:
    .\\.venv\\Scripts\\python.exe verificar_dockerfile.py [--dockerfile RUTA] [--dockerignore RUTA]

Código de salida: 0 solo si las siete reglas PASAN; 1 si alguna FALLA; 2 si falta el Dockerfile.
"""

from __future__ import annotations

import argparse
import json
import re
import shlex
import sys
from dataclasses import dataclass
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
DOCKERFILE = RAIZ / "Dockerfile"
DOCKERIGNORE = RAIZ / ".dockerignore"

# Rutas que .dockerignore debe excluir del contexto (DF-6). servicio/.env cubre un secreto
# anidado dentro del único directorio que se copia a la imagen.
EXCLUSIONES_OBLIGATORIAS = (".env", ".env.produccion", "servicio/.env", ".git", ".git/config", ".venv")
PROHIBIDOS_EN_COPY = (".env", ".git", ".venv")

NOMBRE_SECRETO = re.compile(
    r"(api[_-]?key|secret|token|passw(or)?d|pwd|credential|private[_-]?key|access[_-]?key|auth)", re.I
)
VALOR_SECRETO = re.compile(
    r"(AIza[0-9A-Za-z_\-]{20,}"            # claves de Google / Gemini
    r"|sk-[A-Za-z0-9_\-]{20,}"             # claves estilo OpenAI/Anthropic
    r"|gh[pousr]_[A-Za-z0-9]{20,}"         # tokens de GitHub
    r"|AKIA[0-9A-Z]{16}"                   # claves de acceso AWS
    r"|-----BEGIN [A-Z ]*PRIVATE KEY-----)"
)
USUARIOS_ROOT = {"root", "0"}
INSTALACION = re.compile(r"\b(pip3?|python3?\s+-m\s+pip|uv\s+pip)\s+install\b.*?-r\s+(\S+)", re.I | re.S)


@dataclass
class Instruccion:
    linea: int
    nombre: str
    argumentos: str


@dataclass
class Resultado:
    id: str
    descripcion: str
    ok: bool
    detalle: str


# --- Lectura del Dockerfile -------------------------------------------------------------

def leer_instrucciones(texto: str) -> list[Instruccion]:
    """Devuelve las instrucciones reales: sin comentarios y con las continuaciones unidas."""
    instrucciones: list[Instruccion] = []
    partes: list[str] = []
    inicio = 0
    for numero, cruda in enumerate(texto.splitlines(), start=1):
        linea = cruda.strip()
        if linea.startswith("#"):
            continue  # comentario o directiva: Docker lo ignora, también dentro de una continuación
        if not linea and not partes:
            continue
        if not partes:
            inicio = numero
        if linea.endswith("\\"):
            partes.append(linea[:-1].strip())
            continue
        partes.append(linea)
        completa = " ".join(p for p in partes if p)
        partes = []
        if completa:
            nombre, _, argumentos = completa.partition(" ")
            instrucciones.append(Instruccion(inicio, nombre.upper(), argumentos.strip()))
    if partes:  # continuación sin cierre al final del archivo
        completa = " ".join(p for p in partes if p)
        nombre, _, argumentos = completa.partition(" ")
        instrucciones.append(Instruccion(inicio, nombre.upper(), argumentos.strip()))
    return instrucciones


def etapa_final(instrucciones: list[Instruccion]) -> list[Instruccion]:
    indices = [i for i, ins in enumerate(instrucciones) if ins.nombre == "FROM"]
    return instrucciones[indices[-1]:] if indices else instrucciones


def comando(argumentos: str) -> list[str]:
    """Convierte la forma exec (JSON) o la forma shell en una lista de palabras."""
    texto = argumentos.strip()
    if texto.startswith("["):
        try:
            valor = json.loads(texto)
            if isinstance(valor, list):
                return [str(v) for v in valor]
        except ValueError:
            pass
    try:
        return shlex.split(texto)
    except ValueError:
        return texto.split()


def _sin_opciones(argumentos: str) -> list[str]:
    return [t for t in comando(argumentos) if not t.startswith("--")]


def _ultima(instrucciones: list[Instruccion], *nombres: str) -> Instruccion | None:
    candidatas = [i for i in instrucciones if i.nombre in nombres]
    return candidatas[-1] if candidatas else None


# --- Reglas DF -----------------------------------------------------------------------------

def df1_imagen_base(instrucciones: list[Instruccion]) -> Resultado:
    desc = "Imagen base con versión fija"
    froms = [i for i in instrucciones if i.nombre == "FROM"]
    if not froms:
        return Resultado("DF-1", desc, False, "no hay instrucción FROM")
    alias: set[str] = set()
    problemas, imagenes = [], []
    for ins in froms:
        palabras = _sin_opciones(ins.argumentos)
        if not palabras:
            problemas.append(f"línea {ins.linea}: FROM sin imagen")
            continue
        imagen = palabras[0]
        etapa_previa = imagen.lower() in alias
        if len(palabras) >= 3 and palabras[1].upper() == "AS":
            alias.add(palabras[2].lower())
        if etapa_previa:
            continue  # FROM de una etapa anterior de esta misma construcción
        imagenes.append(imagen)
        if "$" in imagen:
            problemas.append(f"línea {ins.linea}: '{imagen}' usa una variable; no se puede comprobar la versión")
            continue
        if "@sha256:" in imagen:
            continue  # fijada por digest
        nombre = imagen.rsplit("/", 1)[-1]
        if ":" not in nombre:
            problemas.append(f"línea {ins.linea}: '{imagen}' no declara etiqueta (equivale a latest)")
            continue
        etiqueta = nombre.split(":", 1)[1]
        if etiqueta.lower() == "latest" or "latest" in etiqueta.lower().split("-"):
            problemas.append(f"línea {ins.linea}: '{imagen}' usa la etiqueta latest")
        elif not re.search(r"\d", etiqueta):
            problemas.append(f"línea {ins.linea}: la etiqueta '{etiqueta}' no contiene una versión")
    if problemas:
        return Resultado("DF-1", desc, False, "; ".join(problemas))
    return Resultado("DF-1", desc, True, ", ".join(imagenes))


def _fuentes_copy(ins: Instruccion) -> list[str]:
    palabras = _sin_opciones(ins.argumentos)
    return palabras[:-1] if len(palabras) > 1 else palabras


def df2_orden_capas(instrucciones: list[Instruccion]) -> Resultado:
    desc = "Dependencias instaladas antes de copiar el código"
    etapa = etapa_final(instrucciones)
    instalacion = next(
        (k for k, ins in enumerate(etapa) if ins.nombre == "RUN" and INSTALACION.search(ins.argumentos)), None
    )
    if instalacion is None:
        return Resultado("DF-2", desc, False, "no hay 'pip install -r <requirements>' en la etapa final")
    archivo = Path(INSTALACION.search(etapa[instalacion].argumentos).group(2)).name
    copias_previas = [ins for ins in etapa[:instalacion] if ins.nombre in ("COPY", "ADD")]
    trae_requisitos = False
    for ins in copias_previas:
        fuentes = _fuentes_copy(ins)
        ajenas = [f for f in fuentes if Path(f).name != archivo]
        if ajenas:
            return Resultado("DF-2", desc, False,
                             f"línea {ins.linea}: copia {', '.join(ajenas)} antes de instalar dependencias "
                             "(cada cambio de código invalidaría la capa de pip)")
        trae_requisitos = True
    if not trae_requisitos:
        return Resultado("DF-2", desc, False, f"{archivo} no se copia antes de 'pip install'")
    codigo = [ins for ins in etapa[instalacion + 1:] if ins.nombre in ("COPY", "ADD")]
    if not codigo:
        return Resultado("DF-2", desc, False, "no se copia código después de instalar dependencias")
    return Resultado("DF-2", desc, True,
                     f"COPY {archivo} -> pip install (línea {etapa[instalacion].linea}) -> "
                     f"COPY {' '.join(_fuentes_copy(codigo[0]))} (línea {codigo[0].linea})")


def _host(palabras: list[str]) -> str | None:
    for k, p in enumerate(palabras):
        if p == "--host" and k + 1 < len(palabras):
            return palabras[k + 1]
        if p.startswith("--host="):
            return p.split("=", 1)[1]
    return None


def df3_host(instrucciones: list[Instruccion]) -> Resultado:
    desc = "Uvicorn escucha en 0.0.0.0"
    etapa = etapa_final(instrucciones)
    final = _ultima(etapa, "CMD")
    entrada = _ultima(etapa, "ENTRYPOINT")
    palabras = (comando(entrada.argumentos) if entrada else []) + (comando(final.argumentos) if final else [])
    if not palabras:
        return Resultado("DF-3", desc, False, "no hay CMD ni ENTRYPOINT")
    if not any("uvicorn" in p for p in palabras):
        return Resultado("DF-3", desc, False, "el comando de arranque no ejecuta uvicorn")
    host = _host(palabras)
    if host != "0.0.0.0":
        return Resultado("DF-3", desc, False,
                         f"--host es {host or 'ausente (uvicorn usaría 127.0.0.1)'}; desde fuera del contenedor no respondería")
    return Resultado("DF-3", desc, True, " ".join(palabras))


def df4_usuario(instrucciones: list[Instruccion]) -> Resultado:
    desc = "Usuario sin privilegios"
    ultimo = _ultima(etapa_final(instrucciones), "USER")
    if ultimo is None:
        return Resultado("DF-4", desc, False, "no hay instrucción USER: el proceso correría como root")
    usuario = ultimo.argumentos.split()[0].split(":")[0] if ultimo.argumentos else ""
    if not usuario or "$" in usuario:
        return Resultado("DF-4", desc, False, f"línea {ultimo.linea}: USER '{ultimo.argumentos}' no se puede comprobar")
    if usuario.lower() in USUARIOS_ROOT:
        return Resultado("DF-4", desc, False, f"línea {ultimo.linea}: la última instrucción USER es {usuario}")
    return Resultado("DF-4", desc, True, f"USER {usuario} (línea {ultimo.linea})")


def _variables(ins: Instruccion) -> list[tuple[str, str]]:
    palabras = comando(ins.argumentos)
    if ins.nombre == "ENV" and palabras and "=" not in palabras[0]:
        return [(palabras[0], " ".join(palabras[1:]))]  # forma antigua: ENV CLAVE valor
    pares = []
    for p in palabras:
        nombre, _, valor = p.partition("=")
        pares.append((nombre, valor))
    return pares


def df5_secretos(instrucciones: list[Instruccion]) -> Resultado:
    desc = "Sin secretos en ENV ni ARG"
    problemas = []
    for ins in instrucciones:
        if ins.nombre in ("ENV", "ARG"):
            for nombre, valor in _variables(ins):
                if NOMBRE_SECRETO.search(nombre):
                    problemas.append(f"línea {ins.linea}: {ins.nombre} {nombre} tiene nombre de credencial")
                elif VALOR_SECRETO.search(valor):
                    problemas.append(f"línea {ins.linea}: {ins.nombre} {nombre} contiene un valor con formato de clave")
        elif VALOR_SECRETO.search(ins.argumentos):
            problemas.append(f"línea {ins.linea}: {ins.nombre} contiene un literal con formato de clave")
    if problemas:
        return Resultado("DF-5", desc, False, "; ".join(problemas))
    variables = sum(len(_variables(i)) for i in instrucciones if i.nombre in ("ENV", "ARG"))
    return Resultado("DF-5", desc, True,
                     f"{variables} variables ENV/ARG revisadas, ninguna con nombre o valor de credencial "
                     "(comprobación sintáctica)")


# --- .dockerignore ---------------------------------------------------------------------------

def _patron_a_regex(patron: str) -> re.Pattern[str]:
    salida, k = [], 0
    while k < len(patron):
        c = patron[k]
        if patron.startswith("**", k):
            salida.append(".*")
            k += 2
            if k < len(patron) and patron[k] == "/":
                k += 1
                salida[-1] = "(.*/)?"
            continue
        salida.append({"*": "[^/]*", "?": "[^/]"}.get(c, re.escape(c)))
        k += 1
    return re.compile("^" + "".join(salida) + "$")


def leer_dockerignore(texto: str) -> list[tuple[bool, re.Pattern[str]]]:
    reglas = []
    for cruda in texto.splitlines():
        linea = cruda.strip()
        if not linea or linea.startswith("#"):
            continue
        negada = linea.startswith("!")
        patron = linea[1:].strip() if negada else linea
        patron = patron.strip("/").removeprefix("./")
        if patron:
            reglas.append((negada, _patron_a_regex(patron)))
    return reglas


def excluida(ruta: str, reglas: list[tuple[bool, re.Pattern[str]]]) -> bool:
    """Semántica de Docker: la última regla que coincide gana; excluir un directorio excluye su contenido."""
    partes = ruta.split("/")
    candidatas = ["/".join(partes[: n + 1]) for n in range(len(partes))]
    resultado = False
    for negada, regex in reglas:
        if any(regex.match(c) for c in candidatas):
            resultado = not negada
    return resultado


def df6_dockerignore(instrucciones: list[Instruccion], texto_ignore: str | None, nota: str = "") -> Resultado:
    desc = "Archivos sensibles excluidos (.dockerignore)"
    if texto_ignore is None:
        return Resultado("DF-6", desc, False, "no existe .dockerignore" + (f" ({nota})" if nota else ""))
    reglas = leer_dockerignore(texto_ignore)
    faltan = [r for r in EXCLUSIONES_OBLIGATORIAS if not excluida(r, reglas)]
    problemas = [f"no excluye {', '.join(faltan)}"] if faltan else []
    for ins in instrucciones:
        if ins.nombre in ("COPY", "ADD"):
            for fuente in _fuentes_copy(ins):
                base = fuente.strip("/").removeprefix("./").split("/")[0]
                if base in PROHIBIDOS_EN_COPY or base.startswith(".env"):
                    problemas.append(f"línea {ins.linea}: {ins.nombre} copia explícitamente {fuente}")
    if problemas:
        return Resultado("DF-6", desc, False, "; ".join(problemas))
    return Resultado("DF-6", desc, True, f"excluye {', '.join(EXCLUSIONES_OBLIGATORIAS)} ({len(reglas)} reglas)")


def df7_healthcheck(instrucciones: list[Instruccion]) -> Resultado:
    desc = "HEALTHCHECK declarado"
    ultimo = _ultima(etapa_final(instrucciones), "HEALTHCHECK")
    if ultimo is None:
        return Resultado("DF-7", desc, False, "no hay instrucción HEALTHCHECK activa")
    texto = ultimo.argumentos
    palabras = texto.split()
    resto = [p for p in palabras if not p.startswith("--")]
    if not resto or resto[0].upper() == "NONE":
        return Resultado("DF-7", desc, False, f"línea {ultimo.linea}: HEALTHCHECK NONE desactiva la comprobación")
    if resto[0].upper() != "CMD":
        return Resultado("DF-7", desc, False, f"línea {ultimo.linea}: HEALTHCHECK sin CMD")
    orden = texto[texto.upper().index("CMD") + 3:].strip()
    if not comando(orden):
        return Resultado("DF-7", desc, False, f"línea {ultimo.linea}: HEALTHCHECK CMD vacío")
    if "/salud" not in orden:
        return Resultado("DF-7", desc, False, f"línea {ultimo.linea}: el HEALTHCHECK no consulta /salud del servicio")
    return Resultado("DF-7", desc, True, f"línea {ultimo.linea}: consulta /salud")


# --- Ejecución ------------------------------------------------------------------------------

def verificar(texto_dockerfile: str, texto_dockerignore: str | None, nota_ignore: str = "") -> list[Resultado]:
    ins = leer_instrucciones(texto_dockerfile)
    return [
        df1_imagen_base(ins),
        df2_orden_capas(ins),
        df3_host(ins),
        df4_usuario(ins),
        df5_secretos(ins),
        df6_dockerignore(ins, texto_dockerignore, nota_ignore),
        df7_healthcheck(ins),
    ]


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="Verificación estática del Dockerfile de StockIA (DF-1 a DF-7).")
    # Bloque 38: la ruta también se acepta como argumento posicional (verificar_dockerfile.py interfaz/Dockerfile).
    parser.add_argument("ruta", nargs="?", type=Path, default=None, help="Dockerfile a verificar (equivale a --dockerfile)")
    parser.add_argument("--dockerfile", type=Path, default=None)
    parser.add_argument("--dockerignore", type=Path, default=None,
                        help="por defecto, .dockerignore junto al Dockerfile")
    args = parser.parse_args(argv)
    if args.ruta and args.dockerfile and args.ruta != args.dockerfile:
        parser.error("indica el Dockerfile una sola vez (posicional o --dockerfile)")
    args.dockerfile = args.ruta or args.dockerfile or DOCKERFILE
    dockerignore = args.dockerignore or args.dockerfile.parent / ".dockerignore"

    print("VERIFICACIÓN ESTÁTICA DEL DOCKERFILE — StockIA (Bloque 37)")
    if not args.dockerfile.is_file():
        print(f"ERROR: no existe {args.dockerfile}")
        return 2
    nota = ""
    if not dockerignore.is_file():
        alternativa = dockerignore.with_name(dockerignore.name + ".txt")
        if alternativa.is_file():
            nota = f"existe {alternativa.name}: Docker solo lee el nombre exacto .dockerignore"
    texto_ignore = dockerignore.read_text(encoding="utf-8") if dockerignore.is_file() else None
    resultados = verificar(args.dockerfile.read_text(encoding="utf-8"), texto_ignore, nota)
    print(f"Dockerfile: {args.dockerfile.as_posix()} · contexto: {dockerignore.as_posix()}\n")
    for r in resultados:
        print(f"  [{'PASA ' if r.ok else 'FALLA'}] {r.id} {r.descripcion}: {r.detalle}")
    aprobadas = sum(r.ok for r in resultados)
    print(f"\nReglas: {aprobadas} de {len(resultados)} PASA.")
    print("Nota: validación sintáctica; no demuestra la ausencia absoluta de secretos ni que la imagen "
          "funcione. Para eso: docker build + verificar_imagen.py.")
    if aprobadas == len(resultados):
        print("RESULTADO: el Dockerfile cumple DF-1 a DF-7.")
        return 0
    print(f"RESULTADO: FALLA ({', '.join(r.id for r in resultados if not r.ok)})")
    return 1


if __name__ == "__main__":
    sys.exit(main())
