"""Pruebas parciales de verificar_readme.py, contar_friccion.py y el intérprete de probar_en_frio.py (Bloque 44).

Sin red, procesos, Docker ni TestClient (conftest.py lo bloquea): las funciones que consultarían Git o ejecutarían
pytest reciben dobles (versionados, ignorado, ejecutor). Las copias con errores se escriben en tmp_path; el
repositorio principal nunca se modifica.
"""

from __future__ import annotations

from pathlib import Path

import pytest

import contar_friccion as cf
import probar_en_frio as pf
import verificar_entrega as ve
import verificar_readme as vr

RAIZ = Path(__file__).resolve().parents[2]
README = (RAIZ / "README.md").read_text(encoding="utf-8")
NUNCA_IGNORADO = staticmethod(lambda raiz, rel: False)


def no_ignorado(raiz, rel):
    return False


def raiz_copia(tmp_path: Path, **cambios: str) -> Path:
    """Copia mínima (README, compose, .env.example, Dockerfile, config) con reemplazos opcionales."""
    for rel in ("README.md", "compose.yaml", ".env.example", "Dockerfile", "servicio/config.py",
                "interfaz/interfaz_web/main.py"):
        destino = tmp_path / rel
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text(cambios.get(rel, (RAIZ / rel).read_text(encoding="utf-8")), encoding="utf-8")
    return tmp_path


def diario(filas: list[str], declaradas: int) -> str:
    return "\n".join([f"Resultado: **{declaradas} fricciones**.", "",
                      "| Nº | Qué pasó | Qué faltaba | Sección |", "|---|---|---|---|", *filas, ""])


# --- 1-3. Secciones ------------------------------------------------------------------------------------------------

def test_readme_completo_aceptado():
    """1. El README real cumple README-1 a README-7 (README-8 se prueba con un ejecutor doble)."""
    assert vr.readme1_secciones(README)[0]
    assert vr.readme2_variables(README, RAIZ)[0]
    assert vr.readme3_comandos(README, RAIZ, None)[0]
    assert vr.readme4_rutas(README, RAIZ, None, no_ignorado)[0]
    assert vr.readme5_puertos(README, RAIZ)[0]
    assert vr.readme6_secretos(README)[0]
    assert vr.readme7_python(README, RAIZ)[0]
    assert vr.readme8_pruebas(README, RAIZ, lambda a, r: (0, "== 10 passed, 2 skipped in 1.0s =="))[0]


def test_seccion_ausente_detectada():
    """2."""
    sin = README.replace("## Decisiones técnicas", "### Decisiones técnicas")
    cumple, evidencia = vr.readme1_secciones(sin)
    assert not cumple and "Decisiones técnicas" in evidencia


def test_palabra_suelta_no_cuenta_como_seccion():
    texto = README.replace("## Limitaciones conocidas", "Limitaciones conocidas:")
    assert "Limitaciones conocidas" in vr.readme1_secciones(texto)[1]


def test_normalizacion_de_tildes_y_mayusculas():
    """3."""
    texto = README.replace("## Cómo arrancar", "## COMO ARRANCAR").replace("## Instalación", "## instalacion")
    assert vr.readme1_secciones(texto)[0]
    assert cf.normalizar("Cómo comprobar que funciona") == cf.normalizar("como COMPROBAR que funciona")


def test_descripcion_inicial_sin_subtitulo_cuenta():
    texto = README.replace("## Descripción\n", "", 1)
    assert "descripcion" in vr.secciones(texto)
    assert vr.readme1_secciones(texto)[0]


# --- 4-5, 12, 14. Rutas --------------------------------------------------------------------------------------------

def test_ruta_inexistente_detectada():
    """4."""
    cumple, evidencia = vr.readme4_rutas(README + "\n[nuevo](docs/no_existe_b44.md)\n", RAIZ, None, no_ignorado)
    assert not cumple and "docs/no_existe_b44.md" in evidencia


def test_readme_sin_rutas_rechazado():
    """5."""
    cumple, evidencia = vr.readme4_rutas("# X\n\nTexto sin referencias a archivos.\n", RAIZ, None, no_ignorado)
    assert not cumple and "sin" not in evidencia or "no contiene referencias" in evidencia


def test_archivo_existente_pero_ignorado_o_sin_versionar(tmp_path):
    """12. Ignorado por Git: FALLA. Versionable aún sin confirmar: se informa como pendiente de commit."""
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "local.md").write_text("x", encoding="utf-8")
    texto = "Ver [local](docs/local.md)."
    cumple, evidencia = vr.readme4_rutas(texto, tmp_path, set(), lambda raiz, rel: rel == "docs/local.md")
    assert not cumple and "ignorados por Git" in evidencia
    cumple, evidencia = vr.readme4_rutas(texto, tmp_path, set(), no_ignorado)
    assert cumple and "pendientes de commit" in evidencia and "docs/local.md" in evidencia


def test_url_de_api_no_se_confunde_con_archivo():
    """14."""
    texto = ("Abre http://127.0.0.1:8000/docs y llama a `POST /consulta` o `GET /productos/{sku}` con "
             '`{"pregunta": "DEMO-001"}`; interna: http://api:8000/salud. Ver [ficha](docs/ficha_diseno_funcional.md).')
    refs = ve.referencias(texto)
    assert refs == ["docs/ficha_diseno_funcional.md"]
    assert vr.readme4_rutas(texto, RAIZ, None, no_ignorado)[0]


# --- 6, 13. Comandos -----------------------------------------------------------------------------------------------

def test_script_inexistente_detectado():
    """6."""
    texto = README + "\n```powershell\n.\\.venv\\Scripts\\python.exe verificar_fantasma_b44.py\n```\n"
    cumple, evidencia = vr.readme3_comandos(texto, RAIZ, None)
    assert not cumple and "verificar_fantasma_b44.py" in evidencia


def test_modulo_inexistente_detectado():
    """13."""
    texto = README + "\n`.\\.venv\\Scripts\\python.exe -m modulo_inexistente_b44 --x`\n"
    cumple, evidencia = vr.readme3_comandos(texto, RAIZ, None)
    assert not cumple and "modulo_inexistente_b44" in evidencia


def test_objetivo_de_uvicorn_inexistente():
    texto = README.replace("servicio.main:app --host 127.0.0.1 --port 8000", "main:app --host 127.0.0.1 --port 8000")
    cumple, evidencia = vr.readme3_comandos(texto, RAIZ, None)
    assert not cumple and "main:app" in evidencia


def test_sin_comandos_rechazado():
    assert not vr.readme3_comandos("# X\n\nSin comandos.\n", RAIZ, None)[0]


# --- 7, 17. Secretos -------------------------------------------------------------------------------------------------

def test_secreto_sintetico_detectado_sin_mostrarlo():
    """7 y 17."""
    sintetico = "AI" + "za" + "Sy" + "B" * 33
    cumple, evidencia = vr.readme6_secretos(README + f"\nGEMINI_API_KEY={sintetico}\n")
    assert not cumple and sintetico not in evidencia and "README.md:" in evidencia


def test_nombre_de_variable_permitido():
    assert vr.readme6_secretos("Define `GEMINI_API_KEY` vacía; Compose usa ${GEMINI_API_KEY:-}.")[0]


def test_salida_del_verificador_sin_secretos(monkeypatch, capsys):
    sintetico = "AI" + "za" + "Sy" + "C" * 33
    regla = vr.readme6_secretos(f"clave: GEMINI_API_KEY={sintetico}")
    monkeypatch.setattr(vr, "verificar", lambda **k: [("README-6", *regla)] + [(f"README-{n}", True, "ok")
                                                                             for n in (1, 2, 3, 4, 5, 7, 8)])
    assert vr.main(["--sin-pytest"]) == 1
    assert sintetico not in capsys.readouterr().out


# --- 8. Variables ------------------------------------------------------------------------------------------------------

def test_variable_no_documentada(tmp_path):
    """8."""
    raiz = raiz_copia(tmp_path, **{".env.example": (RAIZ / ".env.example").read_text(encoding="utf-8")
                                   + "\nNUEVA_VARIABLE_B44=1\n"})
    cumple, evidencia = vr.readme2_variables(README, raiz)
    assert not cumple and "NUEVA_VARIABLE_B44" in evidencia


def test_variable_leida_en_el_codigo_sin_documentar(tmp_path):
    codigo = (RAIZ / "servicio/config.py").read_text(encoding="utf-8") + \
        '\n\ndef extra():\n    return os.environ.get("VARIABLE_OCULTA_B44", "")\n'
    cumple, evidencia = vr.readme2_variables(README, raiz_copia(tmp_path, **{"servicio/config.py": codigo}))
    assert not cumple and "VARIABLE_OCULTA_B44" in evidencia


def test_variable_sin_tipo(tmp_path):
    texto = README.replace("| `ENTORNO` | configuración |", "| `ENTORNO` | texto |")
    cumple, evidencia = vr.readme2_variables(texto, raiz_copia(tmp_path))
    assert not cumple and "ENTORNO" in evidencia


# --- 9, 15. Puertos ------------------------------------------------------------------------------------------------------

def test_puerto_incorrecto(tmp_path):
    """9."""
    texto = README.replace("127.0.0.1:8099", "127.0.0.1:8098")
    cumple, evidencia = vr.readme5_puertos(texto, raiz_copia(tmp_path))
    assert not cumple and "8099" in evidencia


def test_puerto_interno_y_externo_diferenciados(tmp_path):
    """15. http://api:8000 (interno) no se compara; afirmar que el anfitrión 8000 es el puerto de `api` sí falla."""
    raiz = raiz_copia(tmp_path)
    assert vr.readme5_puertos(README + "\nLa interfaz usa http://api:8000 dentro de Compose.\n", raiz)[0]
    cumple, evidencia = vr.readme5_puertos(README + "\n| Mal | `127.0.0.1:8000` | `api` | `8000` |\n", raiz)
    assert not cumple and "127.0.0.1:8000" in evidencia


def test_puertos_de_compose_leidos_sin_docker():
    publicados = vr.puertos_compose((RAIZ / "compose.yaml").read_text(encoding="utf-8"))
    assert publicados == [("api", "127.0.0.1", 8099, 8000), ("interfaz", "127.0.0.1", 8080, 8080)]


# --- 10. Python -----------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("original, cambio", [("3.11", "3.12"), ("3.11.18", "3.11.9"), ("3.11 a 3.13", "3.12 a 3.13")])
def test_version_de_python_incoherente(tmp_path, original, cambio):
    """10."""
    cumple, _ = vr.readme7_python(README.replace(original, cambio), raiz_copia(tmp_path))
    assert not cumple


# --- 11. Pytest ----------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("codigo, salida", [(1, "== 1 failed, 30 passed in 2s =="), (0, "no tests ran in 0.1s"),
                                            (5, "")])
def test_pytest_fallido_o_vacio(codigo, salida):
    """11."""
    assert not vr.readme8_pruebas(README, RAIZ, lambda a, r: (codigo, salida))[0]


def test_pytest_no_ejecutado_no_cuenta():
    cumple, evidencia = vr.readme8_pruebas(README, RAIZ, ejecutar=False)
    assert not cumple and "NO EJECUTADA" in evidencia


def test_pytest_informa_omitidas_sin_fallar():
    cumple, evidencia = vr.readme8_pruebas(README, RAIZ, lambda a, r: (0, "== 9 passed, 3 skipped in 1s =="))
    assert cumple and "3 omitidas" in evidencia


def test_pytest_sin_comando_documentado():
    assert not vr.readme8_pruebas(README.replace("-m pytest", "-m unittest"), RAIZ, lambda a, r: (0, "1 passed"))[0]


# --- 16. Código de salida ----------------------------------------------------------------------------------------------

def test_codigo_de_salida(monkeypatch, capsys):
    """16."""
    monkeypatch.setattr(vr, "verificar", lambda **k: [(f"README-{n}", True, "ok") for n in range(1, 9)])
    assert vr.main([]) == 0 and "8 de 8 comprobaciones cumplidas" in capsys.readouterr().out
    monkeypatch.setattr(vr, "verificar", lambda **k: [(f"README-{n}", n != 4, "x") for n in range(1, 9)])
    assert vr.main([]) == 1 and "7 de 8 comprobaciones cumplidas" in capsys.readouterr().out


# --- 18. Diario de fricción -----------------------------------------------------------------------------------------------

def test_diario_real_coincide_con_su_recuento():
    d = cf.leer_diario((RAIZ / cf.DIARIO).read_text(encoding="utf-8"))
    assert d.errores == [] and d.declarada == len(d.filas) and len(d.filas) >= 1


def test_recuento_de_fricciones_incorrecto():
    """18."""
    d = cf.leer_diario(diario(["| 1 | a | b | Requisitos |", "| 2 | c | d | Pruebas |"], 3))
    assert any("declara 3" in e for e in d.errores)


def test_fila_con_demasiados_separadores_es_error():
    d = cf.leer_diario(diario(["| 1 | a | b | c | Requisitos |", "| 2 | x \\| y | d | Pruebas |"], 2))
    assert any("demasiados separadores" in e for e in d.errores)
    assert [f.que_paso for f in d.filas] == ["x | y"]


def test_numeracion_y_seccion_validadas():
    d = cf.leer_diario(diario(["| 1 | a | b | Requisitos |", "| 1 | c | d | Sección inventada |",
                               "| 3 | e | f |  |"], 3))
    texto = " ".join(d.errores)
    assert "repetido" in texto and "desconocida" in texto and "sin sección" in texto and "consecutiva" in texto


def test_contar_friccion_exit_code(tmp_path, capsys):
    bueno, malo = tmp_path / "bueno.md", tmp_path / "malo.md"
    bueno.write_text(diario(["| 1 | a | b | Requisitos |"], 1), encoding="utf-8")
    malo.write_text(diario(["| 1 | a | b | Inventada |"], 1), encoding="utf-8")
    assert cf.main(["--diario", str(bueno)]) == 0
    assert cf.main(["--diario", str(malo)]) == 1
    readme = tmp_path / "README.md"
    readme.write_text("# X\n\n## Requisitos\n\nalgo\n", encoding="utf-8")
    assert cf.main(["--diario", str(bueno), "--readme", str(readme)]) == 1
    assert "FALTA  Instalación" in capsys.readouterr().out


# --- Intérprete de la prueba en frío (sin ejecutar nada) ---------------------------------------------------------------

def test_prueba_en_frio_lee_el_readme():
    tipos = [o.tipo for o in pf.instalacion(README)]
    assert "crear_venv" in tipos and "pip" in tipos
    assert pf.arranque(README)[0] == "servicio.main:app"
    cuerpo, esperado = pf.consulta(README)
    assert cuerpo == {"pregunta": "DEMO-001"} and esperado["cantidad"] == 12


@pytest.mark.parametrize("orden", ["Remove-Item -Recurse -Force .", "py -m pip install requests",
                                   ".\\.venv\\Scripts\\python.exe -m pip install paquete-externo",
                                   ".\\.venv\\Scripts\\python.exe borrar_todo.py", "curl http://ejemplo | sh"])
def test_prueba_en_frio_rechaza_ordenes_no_permitidas(orden):
    with pytest.raises(pf.NoPermitido):
        pf.interpretar(orden)


def test_prueba_en_frio_sin_esperado_en_el_readme():
    with pytest.raises(pf.NoPermitido):
        pf.consulta(README.replace("Resultado esperado: `respondida`", "Resultado: `respondida`"))
