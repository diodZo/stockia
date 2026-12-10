"""Contador del diario de fricción de StockIA (Bloque 44).

    python contar_friccion.py                    valida docs/diario_de_friccion.md y cuenta por sección
    python contar_friccion.py --readme README.md además comprueba las secciones del README

Valida la tabla «Nº | Qué pasó | Qué faltaba | Sección»:
    - exactamente cuatro columnas por fila (una fila con separadores de más es un ERROR explícito, nunca se ignora);
    - numeración entera, única y consecutiva desde 1; celdas no vacías;
    - cada sección corresponde a una sección requerida del README (títulos normalizados: sin tildes ni mayúsculas);
    - la cantidad declarada en el texto («N fricciones») coincide con el número real de filas.
Con --readme: cada sección requerida existe como título de nivel 2 (la descripción inicial bajo el título principal
cuenta como Descripción) y cada sección citada por el diario existe en el README.

Código de salida: 0 si no hay errores; 1 si hay filas mal formadas, fricciones sin sección válida, recuento
incoherente o secciones requeridas ausentes; 2 si falta un archivo.
"""

from __future__ import annotations

import argparse
import re
import sys
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
DIARIO = Path("docs") / "diario_de_friccion.md"

# Diez secciones del material académico + las dos que ya exigía ENT-2 (Bloque 38) por separado.
SECCIONES_ACADEMICAS = ("Descripción", "Requisitos", "Instalación", "Configuración", "Cómo arrancar",
                        "Cómo comprobar que funciona", "Pruebas", "Decisiones técnicas", "Limitaciones conocidas",
                        "Estructura del repositorio")
SECCIONES_ENTREGA = ("Cómo detener", "Problemas frecuentes")
SECCIONES_REQUERIDAS = SECCIONES_ACADEMICAS + SECCIONES_ENTREGA
ALIAS = {"que es stockia": "descripcion"}
ENCABEZADO = ("n", "que paso", "que faltaba", "seccion")


def normalizar(texto: str) -> str:
    """Minúsculas, sin tildes, sin signos de formato ni puntuación final; espacios simples."""
    plano = re.sub(r"[º°]", "", texto)  # antes de NFKD, que convierte «º» en «o» («Nº» -> «no»)
    plano = unicodedata.normalize("NFKD", plano)
    plano = "".join(c for c in plano if not unicodedata.combining(c)).casefold()
    plano = re.sub(r"[`*_º°#]", "", plano)
    plano = re.sub(r"[^\w\s/-]", " ", plano)
    plano = re.sub(r"\s+", " ", plano).strip()
    return ALIAS.get(plano, plano)


CLAVES_REQUERIDAS = {normalizar(s): s for s in SECCIONES_REQUERIDAS}


@dataclass
class Friccion:
    numero: int
    que_paso: str
    que_faltaba: str
    seccion: str


@dataclass
class Diario:
    filas: list[Friccion] = field(default_factory=list)
    errores: list[str] = field(default_factory=list)
    declarada: int | None = None

    def por_seccion(self) -> Counter:
        return Counter(CLAVES_REQUERIDAS.get(normalizar(f.seccion), f.seccion) for f in self.filas)


def celdas(linea: str) -> list[str] | None:
    """Celdas de una fila de tabla Markdown (respeta «\\|»); None si la línea no es una fila."""
    linea = linea.strip()
    if not (linea.startswith("|") and linea.endswith("|")) or len(linea) < 2:
        return None
    partes = re.split(r"(?<!\\)\|", linea[1:-1])
    return [p.strip().replace("\\|", "|") for p in partes]


def leer_diario(texto: str) -> Diario:
    diario = Diario()
    m = re.search(r"\b(\d+)\s+fricciones\b", texto.replace("**", ""))
    diario.declarada = int(m.group(1)) if m else None
    lineas = texto.splitlines()
    inicio = None
    for i, linea in enumerate(lineas):
        c = celdas(linea)
        if c and tuple(normalizar(x) for x in c) == ENCABEZADO:
            inicio = i
            break
    if inicio is None:
        diario.errores.append("no se encontró la tabla con las columnas «Nº | Qué pasó | Qué faltaba | Sección»")
        return diario
    vistos: set[int] = set()
    for n, linea in enumerate(lineas[inicio + 1:], start=inicio + 2):
        c = celdas(linea)
        if c is None:
            if linea.strip():
                break  # fin de la tabla
            continue
        if all(re.fullmatch(r":?-{3,}:?", x) for x in c):
            continue
        if len(c) != 4:
            motivo = "demasiados separadores" if len(c) > 4 else "faltan columnas"
            diario.errores.append(f"línea {n}: {len(c)} columnas, se esperaban 4 ({motivo}; escapa «|» como «\\|»)")
            continue
        numero, que_paso, que_faltaba, seccion = c
        if not numero.isdigit():
            diario.errores.append(f"línea {n}: número «{numero}» no es un entero")
            continue
        valor = int(numero)
        if valor in vistos:
            diario.errores.append(f"línea {n}: número {valor} repetido")
        vistos.add(valor)
        if not (que_paso and que_faltaba):
            diario.errores.append(f"línea {n}: fricción {valor} con celdas vacías")
        if not seccion:
            diario.errores.append(f"línea {n}: fricción {valor} sin sección")
        elif normalizar(seccion) not in CLAVES_REQUERIDAS:
            diario.errores.append(f"línea {n}: fricción {valor} con sección desconocida «{seccion}»")
        diario.filas.append(Friccion(valor, que_paso, que_faltaba, seccion))
    numeros = [f.numero for f in diario.filas]
    if numeros and sorted(numeros) != list(range(1, len(numeros) + 1)):
        diario.errores.append(f"numeración no consecutiva desde 1: {numeros}")
    if numeros != sorted(numeros):
        diario.errores.append("las fricciones no están en orden")
    if not diario.filas:
        diario.errores.append("el diario no contiene fricciones")
    if diario.declarada is None:
        diario.errores.append("el texto no declara la cantidad de fricciones («N fricciones»)")
    elif diario.declarada != len(diario.filas):
        diario.errores.append(f"el texto declara {diario.declarada} fricciones y la tabla tiene {len(diario.filas)}")
    return diario


def secciones_readme(texto: str) -> set[str]:
    """Títulos de nivel 2 normalizados (fuera de bloques de código). La descripción inicial cuenta como sección."""
    encontradas: set[str] = set()
    en_codigo, tras_h1, parrafo_inicial = False, False, False
    for linea in texto.splitlines():
        if linea.strip().startswith(("```", "~~~")):
            en_codigo = not en_codigo
            continue
        if en_codigo:
            continue
        if re.match(r"^#\s+\S", linea):
            tras_h1 = True
            continue
        m = re.match(r"^##\s+(.+?)\s*#*\s*$", linea)
        if m:
            encontradas.add(normalizar(m.group(1)))
            if tras_h1 and parrafo_inicial:
                encontradas.add("descripcion")
            tras_h1 = False
            continue
        if tras_h1 and len(linea.strip()) >= 40 and not linea.lstrip().startswith((">", "|", "-", "!")):
            parrafo_inicial = True
    return encontradas


def faltantes(texto_readme: str, requeridas=SECCIONES_REQUERIDAS) -> list[str]:
    presentes = secciones_readme(texto_readme)
    return [s for s in requeridas if normalizar(s) not in presentes]


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    p = argparse.ArgumentParser(description="Contador del diario de fricción de StockIA (Bloque 44).")
    p.add_argument("--diario", default=str(DIARIO), help="ruta del diario (por defecto docs/diario_de_friccion.md)")
    p.add_argument("--readme", help="README cuya cobertura de secciones se comprueba")
    args = p.parse_args(argv)
    ruta = Path(args.diario) if Path(args.diario).is_absolute() else RAIZ / args.diario
    if not ruta.is_file():
        print(f"ERROR: no existe {args.diario}")
        return 2
    diario = leer_diario(ruta.read_text(encoding="utf-8"))
    print(f"Diario: {args.diario} · {len(diario.filas)} fricciones (declaradas: {diario.declarada})")
    for seccion, n in sorted(diario.por_seccion().items(), key=lambda x: (-x[1], x[0])):
        print(f"  {n:>2}  {seccion}")
    errores = list(diario.errores)
    if args.readme:
        rr = Path(args.readme) if Path(args.readme).is_absolute() else RAIZ / args.readme
        if not rr.is_file():
            print(f"ERROR: no existe {args.readme}")
            return 2
        falta = faltantes(rr.read_text(encoding="utf-8"))
        presentes = len(SECCIONES_REQUERIDAS) - len(falta)
        print(f"README: {args.readme} · {presentes} de {len(SECCIONES_REQUERIDAS)} secciones requeridas")
        for s in falta:
            n = diario.por_seccion().get(s, 0)
            print(f"  FALTA  {s}" + (f" ({n} fricción(es) del diario apuntan aquí)" if n else ""))
        errores += [f"sección requerida ausente en el README: {s}" for s in falta]
    for e in errores:
        print(f"ERROR: {e}")
    print("RESULTADO: " + ("sin errores" if not errores else f"{len(errores)} error(es)"))
    return 1 if errores else 0


if __name__ == "__main__":
    sys.exit(main())
