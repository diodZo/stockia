"""Verificador del registro de ejecución de StockIA (Bloque 41).

    REG-1  Estructura: el archivo existe, tiene exactamente un par de marcas AUTO en orden y las tres secciones
           manuales ("Qué se observó", "Qué no se probó", "Siguiente paso") FUERA de la zona automática.
    REG-2  Secciones manuales: sin [COMPLETAR], al menos 40 caracteres útiles y 5 palabras de contenido distintas cada una,
           sin frases genéricas triviales y distintas entre sí.
    REG-3  Commit vigente: el registro es DEFINITIVO, identifica un commit que existe; desde ese commit solo
           cambiaron archivos de evidencia (docs/registro_ejecucion.md, docs/evidencias_b41/); no hay cambios
           de código sin confirmar; y las imágenes ejecutadas contenían el código de ese commit.
    REG-4  Coherencia de cifras: evidencia JSON con el sha256 registrado; total y filas = escenarios.py (mismos ids,
           mismo orden); cada fila coincide con la evidencia; ningún FALLA presentado como PASA; "N de M" coherente;
           pytest ejecutado sin fallos ni errores y con las omisiones contadas como omitidas; bitácora coherente.
    REG-5  Respaldos declarados: el motor de la tabla de componentes es el que informó /salud (simulado no es
           respaldo ni real); si hubo respaldo, "Qué no se probó" lo declara; siempre explica que el modelo real
           (Gemini) no se probó y la fila de Gemini figura como incompleta.
    REG-6  Sin secretos: detector del Bloque 38 (buscar_secretos.buscar_en_texto) sobre el registro y su evidencia;
           .env no versionado (SEC-3); el valor de GEMINI_API_KEY del entorno, si existe, no aparece.
           Límite: búsqueda por patrones; no demuestra la ausencia absoluta de secretos.

Uso:
    .\\.venv\\Scripts\\python.exe verificar_registro.py [--registro RUTA] [--raiz RUTA]

Código de salida: 0 solo si REG-1 a REG-6 PASAN; 1 en cualquier otro caso.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import re
import subprocess
import sys
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Any

RAIZ = Path(__file__).resolve().parent
sys.path.insert(0, str(RAIZ))

import registrar_ejecucion as reg  # noqa: E402

PASA, FALLA = "PASA", "FALLA"
MIN_CARACTERES = 40
MIN_PALABRAS = 5  # palabras de contenido distintas (sin palabras vacías ni de relleno)
# Palabras que no aportan contenido verificable: artículos, conectores y relleno genérico ("todo bien", "funciona").
RELLENO = {"que", "los", "las", "del", "con", "por", "para", "una", "uno", "unos", "unas", "sin", "como", "pero",
           "esta", "estan", "este", "esto", "son", "fue", "han", "hay", "muy", "mas", "tambien", "todo", "todos",
           "toda", "todas", "bien", "funciona", "funcionan", "funciono", "correctamente", "correcto", "observo",
           "observa", "observaron", "probo", "nada", "problema", "problemas", "ninguno", "ninguna", "normal",
           "normalmente", "esperado", "general", "cosas", "algo", "etc"}
GENERICAS = {"todo bien", "todo funciona", "sin observaciones", "nada", "nada que agregar", "ninguno", "ninguna",
             "n/a", "na", "ok", "funciona", "pendiente", "por definir", "lorem ipsum", "sin comentarios",
             "todo ok", "se probo todo", "no aplica", "continuar", "seguir trabajando"}


@dataclass
class Resultado:
    id: str
    descripcion: str
    estado: str
    detalle: str


# --- Lectura del documento -----------------------------------------------------------------------------

def zona_auto(texto: str) -> str | None:
    if texto.count(reg.INICIO) != 1 or texto.count(reg.FIN) != 1:
        return None
    i, f = texto.index(reg.INICIO), texto.index(reg.FIN)
    return texto[i + len(reg.INICIO):f] if i < f else None


def fuera_de_auto(texto: str) -> str:
    if zona_auto(texto) is None:
        return texto
    return texto[:texto.index(reg.INICIO)] + texto[texto.index(reg.FIN) + len(reg.FIN):]


def secciones(texto: str) -> dict[str, str]:
    """Contenido de cada sección manual (## Título) fuera de la zona automática."""
    salida, actual, lineas = {}, None, []
    for linea in fuera_de_auto(texto).splitlines():
        m = re.match(r"^##\s+(.+?)\s*$", linea)
        if m:
            if actual:
                salida[actual] = "\n".join(lineas).strip()
            actual, lineas = m.group(1), []
        elif actual:
            lineas.append(linea)
    if actual:
        salida[actual] = "\n".join(lineas).strip()
    return salida


def _celdas(linea: str) -> list[str]:
    partes = re.split(r"(?<!\\)\|", linea.strip())
    return [c.strip().replace("\\|", "|") for c in partes[1:-1]]


def tabla(zona: str, encabezado0: str) -> list[list[str]]:
    lineas = zona.splitlines()
    for k, linea in enumerate(lineas):
        if linea.strip().startswith("|") and _celdas(linea)[:1] == [encabezado0]:
            filas = []
            for siguiente in lineas[k + 2:]:
                if not siguiente.strip().startswith("|"):
                    break
                filas.append(_celdas(siguiente))
            return filas
    return []


def datos_clave(zona: str) -> dict[str, str]:
    return {f[0]: f[1] for f in tabla(zona, "Dato") if len(f) >= 2}


def estado_registro(zona: str) -> str | None:
    m = re.search(r"\*\*Estado del registro: ([A-Z ]+)\*\*", zona)
    return m.group(1).strip() if m else None


def leer_evidencia(raiz: Path, zona: str) -> tuple[dict | None, str, str | None]:
    """(datos, ruta, sha256 registrado). datos es None si falta o no es JSON."""
    m = re.search(r"`([^`]+)` \(sha256 `([0-9a-f]{64})`\)", datos_clave(zona).get("Evidencia JSON", ""))
    if not m:
        return None, "", None
    ruta = Path(m.group(1))
    ruta = ruta if ruta.is_absolute() else raiz / ruta
    try:
        bruto = ruta.read_bytes()
        return json.loads(bruto.decode("utf-8")) | {"_sha256": hashlib.sha256(bruto).hexdigest()}, m.group(1), m.group(2)
    except (OSError, ValueError):
        return None, m.group(1), m.group(2)


def git(raiz: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=raiz, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=60)


# --- REG-1 ---------------------------------------------------------------------------------------------

def reg1(ruta: Path, texto: str | None) -> Resultado:
    desc = "Estructura"
    if texto is None:
        return Resultado("REG-1", desc, FALLA, f"no existe {ruta.as_posix()}")
    problemas = []
    if texto.count(reg.INICIO) != 1 or texto.count(reg.FIN) != 1:
        problemas.append(f"marcas AUTO: {texto.count(reg.INICIO)} de inicio y {texto.count(reg.FIN)} de fin (se exige 1 y 1)")
    elif zona_auto(texto) is None:
        problemas.append("la marca AUTO:FIN aparece antes que AUTO:INICIO")
    elif not zona_auto(texto).strip():
        problemas.append("la zona automática está vacía")
    encontradas = secciones(texto)
    for s in reg.SECCIONES:
        if s not in encontradas:
            dentro = zona_auto(texto) and f"## {s}" in zona_auto(texto)
            problemas.append(f"falta la sección manual '## {s}'" + (" (está dentro de la zona automática)" if dentro else ""))
    if problemas:
        return Resultado("REG-1", desc, FALLA, "; ".join(problemas))
    return Resultado("REG-1", desc, PASA, "un par de marcas AUTO en orden y las 3 secciones manuales fuera de la zona")


# --- REG-2 ---------------------------------------------------------------------------------------------

def _normal(texto: str) -> str:
    sin_tildes = "".join(c for c in unicodedata.normalize("NFD", texto.lower()) if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", re.sub(r"[^\w/ ]+", " ", sin_tildes)).strip()


def problemas_seccion(nombre: str, contenido: str) -> list[str]:
    if reg.MARCA_PENDIENTE in contenido:
        return [f"'{nombre}' conserva la marca {reg.MARCA_PENDIENTE}"]
    util = re.sub(r"[\s#>*_`|\-]+", "", contenido)
    normal = _normal(contenido)
    palabras = {p for p in normal.split() if len(p) >= 3 and p not in RELLENO}
    problemas = []
    if len(util) < MIN_CARACTERES:
        problemas.append(f"'{nombre}' tiene {len(util)} caracteres útiles (mínimo {MIN_CARACTERES})")
    if normal in GENERICAS or normal.rstrip(".") in GENERICAS:
        problemas.append(f"'{nombre}' es una frase genérica")
    elif len(palabras) < MIN_PALABRAS:
        problemas.append(f"'{nombre}' tiene {len(palabras)} palabras de contenido distintas (mínimo {MIN_PALABRAS}); "
                         "parece un texto genérico")
    return problemas


def reg2(texto: str | None) -> Resultado:
    desc = "Secciones manuales"
    if texto is None:
        return Resultado("REG-2", desc, FALLA, "no hay registro")
    encontradas = secciones(texto)
    problemas = []
    for s in reg.SECCIONES:
        if s not in encontradas:
            problemas.append(f"falta '{s}'")
        else:
            problemas += problemas_seccion(s, encontradas[s])
    contenidos = [_normal(encontradas.get(s, "")) for s in reg.SECCIONES]
    if all(contenidos) and len(set(contenidos)) < len(contenidos):
        problemas.append("dos secciones manuales tienen el mismo texto")
    if problemas:
        return Resultado("REG-2", desc, FALLA, "; ".join(problemas))
    largos = {s: len(re.sub(r"\W", "", encontradas[s])) for s in reg.SECCIONES}
    return Resultado("REG-2", desc, PASA, "3 secciones completas: " + ", ".join(f"{s} {n} car." for s, n in largos.items()))


# --- REG-3 ---------------------------------------------------------------------------------------------

def reg3(raiz: Path, texto: str | None, evidencia: dict | None) -> Resultado:
    desc = "Commit vigente"
    zona = zona_auto(texto or "")
    if zona is None:
        return Resultado("REG-3", desc, FALLA, "registro sin zona automática")
    problemas = []
    estado = estado_registro(zona)
    if estado != reg.DEFINITIVO:
        problemas.append(f"el registro es {estado or 'de estado desconocido'}, no {reg.DEFINITIVO}")
    m = re.search(r"`([0-9a-f]{40})`", datos_clave(zona).get("Commit", ""))
    if not m:
        return Resultado("REG-3", desc, FALLA, "; ".join(problemas + ["el registro no identifica un commit completo"]))
    commit = m.group(1)
    if evidencia is None or (evidencia.get("git") or {}).get("commit") != commit:
        problemas.append("la evidencia JSON no registra el mismo commit")
    elif evidencia["git"].get("codigo_pendiente"):
        problemas.append(f"la ejecución se hizo con {len(evidencia['git']['codigo_pendiente'])} cambio(s) de código sin confirmar")
    if evidencia is not None:
        for srv in (evidencia.get("docker") or {}).get("servicios", []):
            if srv.get("codigo") != "coincide con el commit" or not srv.get("imagen_vigente"):
                problemas.append(f"imagen de {srv.get('servicio')}: {srv.get('codigo')}"
                                 + ("" if srv.get("imagen_vigente") else ", no es la imagen vigente de su etiqueta"))
        if not (evidencia.get("docker") or {}).get("servicios"):
            problemas.append("la evidencia no registra servicios de Docker")
    try:
        if git(raiz, "cat-file", "-e", f"{commit}^{{commit}}").returncode != 0:
            problemas.append(f"el commit {commit[:7]} no existe en este repositorio")
        else:
            cabeza = git(raiz, "rev-parse", "HEAD").stdout.strip()
            if cabeza != commit:
                cambiados = [p for p in git(raiz, "diff", "--name-only", commit, "HEAD").stdout.splitlines() if p]
                codigo = [p for p in cambiados if not reg.es_evidencia(p)]
                if codigo:
                    problemas.append(f"desde {commit[:7]} cambió código: {', '.join(codigo[:5])}"
                                     + (f" (+{len(codigo) - 5})" if len(codigo) > 5 else ""))
            pendientes = [p for p in reg.cambios_git(raiz) if not reg.es_evidencia(p)]
            if pendientes:
                problemas.append(f"cambios de código sin confirmar: {', '.join(pendientes[:5])}"
                                 + (f" (+{len(pendientes) - 5})" if len(pendientes) > 5 else ""))
    except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
        problemas.append(f"no se pudo consultar Git ({type(exc).__name__})")
    if problemas:
        return Resultado("REG-3", desc, FALLA, "; ".join(problemas))
    return Resultado("REG-3", desc, PASA, f"commit {commit[:7]} vigente (solo evidencia posterior); imágenes con su código")


# --- REG-4 ---------------------------------------------------------------------------------------------

def cargar_escenarios(raiz: Path) -> list[dict]:
    spec = importlib.util.spec_from_file_location("escenarios_registro", raiz / "escenarios.py")
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return list(modulo.ESCENARIOS)


def _texto(valor: Any) -> str:
    return reg._celda(valor)


def reg4(raiz: Path, texto: str | None, evidencia: dict | None, sha_registrado: str | None) -> Resultado:
    desc = "Coherencia de cifras"
    zona = zona_auto(texto or "")
    if zona is None:
        return Resultado("REG-4", desc, FALLA, "registro sin zona automática")
    if evidencia is None:
        return Resultado("REG-4", desc, FALLA, "no se encontró la evidencia JSON citada en el registro")
    problemas = []
    if evidencia["_sha256"] != sha_registrado:
        problemas.append("el sha256 de la evidencia JSON no coincide con el registrado (evidencia alterada)")
    try:
        definidos = cargar_escenarios(raiz)
    except Exception as exc:  # noqa: BLE001
        return Resultado("REG-4", desc, FALLA, f"no se pudo leer escenarios.py ({type(exc).__name__})")
    ids = [e["id"] for e in definidos]
    claves = datos_clave(zona)
    filas = tabla(zona, "Escenario")
    corridas = (evidencia.get("escenarios") or {}).get("corridas") or []
    corrida = corridas[0] if corridas else []
    if claves.get("Total de escenarios en escenarios.py") != str(len(ids)):
        problemas.append(f"total registrado {claves.get('Total de escenarios en escenarios.py')}, escenarios.py tiene {len(ids)}")
    if [f[0] for f in filas] != ids:
        problemas.append(f"la tabla tiene {len(filas)} filas; no coinciden con los {len(ids)} escenarios de escenarios.py en orden")
    if [r["id"] for r in corrida] != ids:
        problemas.append("la evidencia no contiene exactamente los escenarios de escenarios.py")
    for fila, r in zip(filas, corrida):
        esperado = [r["id"], r["categoria"], r["http"], r["estado"], r["sku"], r["cantidad"], r["fuente"], r["origen"],
                    "PASA" if r["ok"] else "FALLA"]
        if fila != [_texto(v) for v in esperado]:
            problemas.append(f"{fila[0] if fila else '?'}: la fila no coincide con la evidencia")
    aprobados_tabla = sum(f[-1] == "PASA" for f in filas)
    aprobados_ev = sum(bool(r["ok"]) for r in corrida)
    if claves.get("Escenarios aprobados") != f"{aprobados_ev} de {len(corrida)}" or aprobados_tabla != aprobados_ev:
        problemas.append(f"aprobados: resumen '{claves.get('Escenarios aprobados')}', tabla {aprobados_tabla}, evidencia {aprobados_ev}")
    if aprobados_ev != len(ids) or any(not r["ok"] for c in corridas for r in c):
        problemas.append(f"no todos los escenarios pasaron ({aprobados_ev} de {len(ids)})")
    py = evidencia.get("pytest") or {}
    pytest_evidencia = reg.formato_pytest(py) if "ejecutado" in py else None
    if pytest_evidencia is None or claves.get("Pytest") != pytest_evidencia:
        problemas.append(f"pytest: el registro dice '{claves.get('Pytest')}' y la evidencia '{pytest_evidencia or '-'}'")
    if not py.get("ejecutado"):
        problemas.append("pytest no se ejecutó: la ausencia de pruebas no es aprobación")
    else:
        if py.get("codigo") != 0 or py.get("fallidas") or py.get("errores") or not py.get("aprobadas"):
            problemas.append(f"pytest no aprobado ({reg.formato_pytest(py)})")
        if len(py.get("omisiones") or []) != py.get("omitidas"):
            problemas.append(f"pytest: {py.get('omitidas')} omitidas pero {len(py.get('omisiones') or [])} motivos registrados")
        reales = sum("modelo real" in o["motivo"].lower() for o in py.get("omisiones") or [])
        if reales != py.get("omisiones_modelo_real") or \
                claves.get("Omisiones del modelo real", "").split(" ")[0] != str(reales):
            problemas.append("las omisiones del modelo real no coinciden (¿contadas como aprobadas?)")
    bit = reg.contar_bitacora(raiz)
    for clave, campo in (("Iteraciones en la bitácora", "iteraciones"), ("Ajustes conservados", "conservadas")):
        if claves.get(clave) != str(bit[campo]) or str((evidencia.get("bitacora") or {}).get(campo)) != str(bit[campo]):
            problemas.append(f"{clave}: registro {claves.get(clave)}, bitácora actual {bit[campo]}")
    if problemas:
        return Resultado("REG-4", desc, FALLA, "; ".join(problemas[:8]) + (f" (+{len(problemas) - 8})" if len(problemas) > 8 else ""))
    return Resultado("REG-4", desc, PASA, f"{aprobados_ev} de {len(ids)} escenarios; {reg.formato_pytest(py)}; "
                                          f"bitácora {bit['iteraciones']} iteraciones, {bit['conservadas']} conservadas")


# --- REG-5 ---------------------------------------------------------------------------------------------

def reg5(texto: str | None, evidencia: dict | None) -> Resultado:
    desc = "Respaldos declarados"
    zona = zona_auto(texto or "")
    if zona is None or evidencia is None:
        return Resultado("REG-5", desc, FALLA, "registro o evidencia ausentes")
    problemas = []
    motor = ((evidencia.get("salud") or {}).get("motor") or {})
    activo = motor.get("activo")
    componentes = {f[0]: f for f in tabla(zona, "Componente")}
    fila_motor = componentes.get("Motor de interpretación")
    if fila_motor is None or len(fila_motor) < 3:
        problemas.append("la tabla de componentes no incluye el motor de interpretación")
    elif fila_motor[2] != activo:
        problemas.append(f"el registro declara el motor '{fila_motor[2]}' pero /salud informó '{activo}'")
    if activo not in ("simulado", "respaldo"):
        problemas.append(f"motor activo '{activo}': no existe integración real verificada que lo respalde")
    gemini = componentes.get("Modelo Gemini")
    if gemini is None or len(gemini) < 3 or gemini[2] != "incompleto":
        problemas.append("la fila 'Modelo Gemini' falta o no figura como incompleta")
    no_probado = _normal(secciones(texto or "").get("Qué no se probó", ""))
    if not re.search(r"\b(gemini|modelo real)\b", no_probado):
        problemas.append("'Qué no se probó' no explica que el modelo real (Gemini) no se probó")
    if activo == "respaldo" and "respaldo" not in no_probado:
        problemas.append("se usó el respaldo y 'Qué no se probó' no lo declara")
    if problemas:
        return Resultado("REG-5", desc, FALLA, "; ".join(problemas))
    return Resultado("REG-5", desc, PASA, f"motor '{activo}' declarado igual que en /salud; Gemini incompleto y "
                                          "declarado como no probado" + ("; respaldo declarado" if activo == "respaldo" else ""))


# --- REG-6 ---------------------------------------------------------------------------------------------

def reg6(raiz: Path, ruta: Path, texto: str | None, ruta_evidencia: str) -> Resultado:
    desc = "Sin secretos"
    from buscar_secretos import sec3

    if texto is None:
        return Resultado("REG-6", desc, FALLA, "no hay registro")
    problemas = [f"registro: {h}" for h in reg.secretos_en(ruta.name, texto)]
    ev = Path(ruta_evidencia) if ruta_evidencia else None
    ev = ev if ev is None or ev.is_absolute() else raiz / ev
    if ev is not None and ev.is_file():
        problemas += [f"evidencia: {h}" for h in reg.secretos_en(ev.name, ev.read_text(encoding="utf-8"))]
    clave = os.environ.get("GEMINI_API_KEY", "").strip()
    if clave and (clave in texto or (ev is not None and ev.is_file() and clave in ev.read_text(encoding="utf-8"))):
        problemas.append("el valor de GEMINI_API_KEY del entorno aparece en el registro o su evidencia")
    s3 = sec3(raiz)
    if s3.estado != PASA:
        problemas.append(f"SEC-3: {s3.detalle}")
    if problemas:
        return Resultado("REG-6", desc, FALLA, "; ".join(problemas))
    return Resultado("REG-6", desc, PASA, "0 hallazgos del detector del Bloque 38 en registro y evidencia; "
                                          f"{s3.detalle} (límite: detección por patrones)")


# --- Programa ------------------------------------------------------------------------------------------

def verificar(raiz: Path = RAIZ, registro: Path = reg.REGISTRO) -> list[Resultado]:
    ruta = registro if registro.is_absolute() else raiz / registro
    texto = ruta.read_text(encoding="utf-8") if ruta.is_file() else None
    zona = zona_auto(texto or "") or ""
    evidencia, ruta_ev, sha = leer_evidencia(raiz, zona)
    return [reg1(ruta, texto), reg2(texto), reg3(raiz, texto, evidencia), reg4(raiz, texto, evidencia, sha),
            reg5(texto, evidencia), reg6(raiz, ruta, texto, ruta_ev)]


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="Verifica el registro de ejecución (REG-1 a REG-6).")
    parser.add_argument("--registro", type=Path, default=reg.REGISTRO)
    parser.add_argument("--raiz", type=Path, default=RAIZ)
    args = parser.parse_args(argv)
    print(f"VERIFICACIÓN DEL REGISTRO — StockIA (Bloque 41) · {args.registro.as_posix()}\n")
    resultados = verificar(args.raiz.resolve(), args.registro)
    for r in resultados:
        print(f"  [{r.estado}] {r.id} {r.descripcion}: {r.detalle}")
    ok = all(r.estado == PASA for r in resultados)
    print(f"\nRESULTADO: {'las seis reglas PASAN' if ok else 'alguna regla FALLA'}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
