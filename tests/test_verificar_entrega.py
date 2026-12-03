"""Pruebas del verificador de entrega (Bloque 38, verificar_entrega.py).

El registro de verificación cruzada "completo" de estas pruebas es un DATO DE PRUEBA sintético:
no representa ninguna revisión real y nunca se escribe en docs/.
"""

import copy
import subprocess
import sys
import unittest
from datetime import date
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "tests"))

import buscar_secretos as bs  # noqa: E402
import verificar_entrega as ve  # noqa: E402
from test_verificar_stack import CONFIG  # noqa: E402

README = (RAIZ / "README.md").read_text(encoding="utf-8")
ENV_EXAMPLE = (RAIZ / ".env.example").read_text(encoding="utf-8")
COMPOSE = (RAIZ / "compose.yaml").read_text(encoding="utf-8")
HOY = date(2026, 12, 10)

REGISTRO_SINTETICO = """# Verificación cruzada (dato de prueba)

## Datos de la revisión

- Revisor: Persona Ficticia de Prueba
- Tipo de revisión: revisión cruzada
- Repositorio revisado: https://github.com/diodZo/stockia
- Commit revisado: 0123456789abcdef0123456789abcdef01234567
- Fecha de revisión: 2026-12-09
- Fecha del último cambio revisado: 2026-12-03
- Entorno del revisor: Windows 11, Docker 28.3.2, Compose v2.38.2
- Declaración: seguí únicamente el README, sin abrir el código.

## Resultados por criterio

| Criterio | Descripción | Resultado | Evidencia reproducible |
|---|---|---|---|
| VC-1 | Clon limpio | PASA | git clone en carpeta vacía; commit 0123456 |
| VC-2 | Configuración | PASA | .env creado con Copy-Item; variables explicadas |
| VC-3 | Arranque | PASA | docker compose up -d --build -> código 0 |
| VC-4 | Salud | PASA | docker compose ps: ambos (healthy) |
| VC-5 | Comportamiento | PASA | interfaz DEMO-001 -> 12 unidades; STK 7 de 7 |
| VC-6 | Secretos y apagado | PASA | buscar_secretos 5 de 5; compose down sin restos |

## Hallazgos

- Hallazgo 1 (VC-2): el README no decía cómo copiar .env en Git Bash.
  Decisión: aceptado. Cambio: se añadió el comando cp -n.

## Decisión del responsable

- Decisión: entregar
- Justificación: todos los criterios pasan y el hallazgo se corrigió.
"""


def git_ignora(rel):
    return subprocess.run(["git", "check-ignore", "-q", "--no-index", rel], cwd=RAIZ).returncode == 0


VERSIONABLES = bs.archivos_versionables(RAIZ)


class TestEnt1(unittest.TestCase):
    def test_configuracion_correcta(self):
        config = copy.deepcopy(CONFIG)
        for nombre, contexto in (("api", RAIZ), ("interfaz", RAIZ / "interfaz")):
            config["services"][nombre]["build"]["context"] = str(contexto)
        self.assertEqual(ve.ent1(config, RAIZ).estado, ve.PASA)

    def test_imagen_latest(self):
        config = copy.deepcopy(CONFIG)
        config["services"]["interfaz"]["image"] = "stockia/interfaz:latest"
        self.assertEqual(ve.ent1(config, RAIZ).estado, ve.FALLA)

    def test_sin_dependencia(self):
        config = copy.deepcopy(CONFIG)
        del config["services"]["interfaz"]["depends_on"]
        r = ve.ent1(config, RAIZ)
        self.assertEqual(r.estado, ve.FALLA)
        self.assertIn("depends_on", r.detalle)

    def test_compose_ilegible(self):
        self.assertEqual(ve.ent1(None, RAIZ, "docker compose config falla").estado, ve.FALLA)


class TestEnt2(unittest.TestCase):
    def test_readme_real(self):
        self.assertEqual(ve.ent2(README).estado, ve.PASA)

    def test_falta_una_seccion(self):
        r = ve.ent2(README.replace("## Cómo detener", "## Para parar"))
        self.assertEqual(r.estado, ve.FALLA)
        self.assertIn("Cómo detener", r.detalle)

    def test_titulo_no_exacto(self):
        self.assertEqual(ve.ent2(README.replace("## Requisitos\n", "## Requisitos previos\n")).estado, ve.FALLA)

    def test_seccion_vacia(self):
        texto = "\n".join(f"## {s}\n\nContenido suficiente para explicar este paso con detalle." for s in ve.SECCIONES)
        self.assertEqual(ve.ent2(texto).estado, ve.PASA)
        vacia = texto.replace("## Cómo detener\n\nContenido suficiente para explicar este paso con detalle.",
                              "## Cómo detener\n")
        self.assertEqual(ve.ent2(vacia).estado, ve.FALLA)

    def test_titulo_dentro_de_bloque_de_codigo_no_cuenta(self):
        texto = "```text\n" + "\n".join(f"## {s}" for s in ve.SECCIONES) + "\n```\n"
        self.assertEqual(ve.ent2(texto).estado, ve.FALLA)


class TestEnt3(unittest.TestCase):
    def test_archivos_reales(self):
        self.assertEqual(ve.ent3(README, ENV_EXAMPLE, COMPOSE).estado, ve.PASA)

    def test_variable_sin_documentar(self):
        r = ve.ent3(README, ENV_EXAMPLE + "NUEVA_VARIABLE=1\n", COMPOSE)
        self.assertEqual(r.estado, ve.FALLA)
        self.assertIn("NUEVA_VARIABLE", r.detalle)

    def test_variable_de_compose_no_declarada(self):
        r = ve.ent3(README, ENV_EXAMPLE, COMPOSE + "\n# ${OTRA_VARIABLE:-x}\n")
        self.assertEqual(r.estado, ve.FALLA)

    def test_sin_env_example(self):
        self.assertEqual(ve.ent3(README, None, COMPOSE).estado, ve.FALLA)


class TestEnt4(unittest.TestCase):
    def test_readme_real(self):
        r = ve.ent4(README, RAIZ, VERSIONABLES, git_ignora)
        self.assertEqual(r.estado, ve.PASA, r.detalle)

    def test_detecta_referencias(self):
        refs = ve.referencias(README)
        for esperado in ("compose.yaml", ".env.example", "buscar_secretos.py", "verificar_stack.py",
                         "verificar_entrega.py", "interfaz/Dockerfile", "docs/verificacion_cruzada.md"):
            self.assertIn(esperado, refs)
        self.assertNotIn("openapi.json", refs)  # parte de una URL, no un archivo del repositorio

    def test_archivo_inexistente(self):
        r = ve.ent4(README + "\nEjecuta `verificar_inexistente.py`.\n", RAIZ, VERSIONABLES, git_ignora)
        self.assertEqual(r.estado, ve.FALLA)
        self.assertIn("verificar_inexistente.py", r.detalle)

    def test_enlace_inexistente(self):
        r = ve.ent4(README + "\n[guía](docs/no_existe.md)\n", RAIZ, VERSIONABLES, git_ignora)
        self.assertEqual(r.estado, ve.FALLA)

    def test_archivo_ignorado_por_git(self):
        r = ve.ent4("Usa `README.md`.", RAIZ, VERSIONABLES, lambda rel: True)
        self.assertEqual(r.estado, ve.FALLA)
        self.assertIn("ignorados", r.detalle)


class TestEnt5(unittest.TestCase):
    def test_puertos_documentados(self):
        self.assertEqual(ve.ent5(README, CONFIG).estado, ve.PASA)

    def test_puerto_sin_documentar(self):
        config = copy.deepcopy(CONFIG)
        config["services"]["interfaz"]["ports"][0]["published"] = "9091"
        r = ve.ent5(README, config)
        self.assertEqual(r.estado, ve.FALLA)
        self.assertIn("127.0.0.1:9091", r.detalle)


class TestEnt6(unittest.TestCase):
    def test_registro_real_esta_pendiente(self):
        r = ve.ent6((RAIZ / ve.REGISTRO).read_text(encoding="utf-8"), HOY)
        self.assertEqual(r.estado, ve.PENDIENTE)

    def test_registro_ausente(self):
        self.assertEqual(ve.ent6(None, HOY).estado, ve.FALLA)

    def test_registro_completo_sintetico(self):
        r = ve.ent6(REGISTRO_SINTETICO, HOY)
        self.assertEqual(r.estado, ve.PASA, r.detalle)
        self.assertIn("formato", r.detalle)

    def test_sin_hallazgos_declarado(self):
        texto = REGISTRO_SINTETICO.replace(
            "- Hallazgo 1 (VC-2): el README no decía cómo copiar .env en Git Bash.\n"
            "  Decisión: aceptado. Cambio: se añadió el comando cp -n.\n", "Sin hallazgos.\n")
        self.assertEqual(ve.ent6(texto, HOY).estado, ve.PASA)

    def casos_invalidos(self):
        r = REGISTRO_SINTETICO
        return {
            "sin revisor": r.replace("Persona Ficticia de Prueba", ""),
            "tipo inválido": r.replace("revisión cruzada\n", "revisión informal\n"),
            "sin repositorio": r.replace("https://github.com/diodZo/stockia", "-"),
            "sin commit": r.replace("0123456789abcdef0123456789abcdef01234567", "ninguno"),
            "fecha futura": r.replace("Fecha de revisión: 2026-12-09", "Fecha de revisión: 2027-01-01"),
            "fecha inválida": r.replace("2026-12-09", "ayer"),
            "revisión antes del cambio": r.replace("2026-12-03", "2026-12-10"),
            "sin declaración": r.replace("seguí únicamente el README, sin abrir el código.", "todo bien"),
            "VC sin resultado": r.replace("| VC-3 | Arranque | PASA |", "| VC-3 | Arranque | OK |"),
            "VC sin evidencia": r.replace("docker compose ps: ambos (healthy)", "-"),
            "falta VC-6": "\n".join(x for x in r.splitlines() if not x.startswith("| VC-6")),
            "hallazgo sin criterio": r.replace("Hallazgo 1 (VC-2):", "Hallazgo 1:"),
            "hallazgo sin decisión": r.replace("  Decisión: aceptado. Cambio: se añadió el comando cp -n.\n", ""),
            "aceptado sin cambio": r.replace("aceptado. Cambio:", "aceptado. Justificación:"),
            "sección de hallazgos vacía": r.replace(
                "- Hallazgo 1 (VC-2): el README no decía cómo copiar .env en Git Bash.\n"
                "  Decisión: aceptado. Cambio: se añadió el comando cp -n.\n", ""),
            "sin decisión final": r.replace("- Decisión: entregar", "- Decisión: "),
            "sin justificación": r.replace("todos los criterios pasan y el hallazgo se corrigió.", ""),
            "entregar con FALLA": r.replace("| VC-4 | Salud | PASA |", "| VC-4 | Salud | FALLA |"),
        }

    def test_registros_incompletos_o_inconsistentes_fallan(self):
        for nombre, texto in self.casos_invalidos().items():
            with self.subTest(nombre):
                self.assertEqual(ve.ent6(texto, HOY).estado, ve.FALLA, nombre)

    def test_criterio_en_falla_con_decision_de_corregir(self):
        texto = REGISTRO_SINTETICO.replace("| VC-4 | Salud | PASA |", "| VC-4 | Salud | FALLA |").replace(
            "- Decisión: entregar", "- Decisión: corregir y repetir la verificación")
        r = ve.ent6(texto, HOY)
        self.assertEqual(r.estado, ve.FALLA)
        self.assertIn("VC-4", r.detalle)

    def test_autorrevision_diferida(self):
        base = REGISTRO_SINTETICO.replace("revisión cruzada\n", "autorrevisión diferida\n")
        mismo_dia = base.replace("2026-12-03", "2026-12-09")
        self.assertEqual(ve.ent6(mismo_dia, HOY).estado, ve.FALLA)
        sin_aviso = base
        self.assertEqual(ve.ent6(sin_aviso, HOY).estado, ve.FALLA)
        con_aviso = base + "\nAviso al evaluador: esta autorrevisión no reemplaza la mirada de otra persona.\n"
        self.assertEqual(ve.ent6(con_aviso, HOY).estado, ve.PASA)

    def test_una_marca_pendiente_basta(self):
        self.assertEqual(ve.ent6(REGISTRO_SINTETICO + "\nNota: PENDIENTE\n", HOY).estado, ve.PENDIENTE)


class TestEnt7YCodigo(unittest.TestCase):
    def sec(self, *estados):
        return [bs.Resultado(f"SEC-{k}", "x", e, "detalle") for k, e in enumerate(estados, start=1)]

    def test_secretos(self):
        self.assertEqual(ve.ent7(self.sec(*[bs.PASA] * 5)).estado, ve.PASA)
        self.assertEqual(ve.ent7(self.sec(bs.FALLA, *[bs.PASA] * 4)).estado, ve.FALLA)
        self.assertEqual(ve.ent7(self.sec(*[bs.PASA] * 4, bs.NO_EJECUTADA)).estado, ve.FALLA)

    def test_codigo_de_salida(self):
        r = lambda e: ve.Resultado("X", "x", e, "")  # noqa: E731
        self.assertEqual(ve.codigo_salida([r(ve.PASA)] * 7), 0)
        self.assertEqual(ve.codigo_salida([r(ve.PASA)] * 6 + [r(ve.PENDIENTE)]), 2)
        self.assertEqual(ve.codigo_salida([r(ve.FALLA), r(ve.PENDIENTE)]), 1)


if __name__ == "__main__":
    unittest.main()
