"""Pruebas parciales de la transferencia (Bloque 45): registrar_transferencia.py y verificar_transferencia.py.

Las sesiones de estas pruebas son DOBLES sintéticos para comprobar el verificador; no representan ninguna sesión real
y nunca se copian a transferencia.py. Los commits y archivos se leen con un lector falso (sin git ni procesos).
"""

from __future__ import annotations

import copy

import pytest

import registrar_transferencia as rt
import transferencia as tr
import verificar_transferencia as vt
from servicio import config  # noqa: F401  (vincula las pruebas al código de StockIA)

COMMIT = "abc1234"
ARREGLO = "Si el puerto 8000 está ocupado, usa --port 8001."


def sesion_doble():
    """Sesión sintética de prueba: dos pasadas; la segunda cumple la meta."""
    return {
        "participante": "P-01", "independiente": True, "autorizacion": True,
        "condiciones": "Windows 11, Python 3.12, sin Docker",
        "pasadas": [
            {"numero": 1, "participante": "P-01", "commit": COMMIT, "fecha": "2027-01-10", "tipo": "humana",
             "ejecutada": True, "minutos_primera_respuesta": 41, "preguntas": 1,
             "tareas_completadas": ["TAR-1", "TAR-2"], "sin_hallazgos": False},
            {"numero": 2, "participante": "P-01", "commit": "def5678", "fecha": "2027-01-12", "tipo": "humana",
             "ejecutada": True, "minutos_primera_respuesta": 18, "preguntas": 0,
             "tareas_completadas": ["TAR-1", "TAR-2", "TAR-3", "TAR-4", "TAR-5"], "sin_hallazgos": True},
        ],
        "observaciones": [
            {"id": "T-01", "pasada": 1, "tarea": "TAR-1", "momento": "min 07",
             "descripcion": "El puerto 8000 estaba ocupado y no sabía cómo cambiarlo", "causa": "documentacion",
             "pregunta": True, "accion": "Se agregó el puerto alternativo al README", "referencia": None,
             "estado": "resuelta", "evidencia": {"commit": COMMIT, "archivo": "README.md", "contiene": ARREGLO}},
            {"id": "T-02", "pasada": 1, "tarea": "TAR-5", "momento": "min 25",
             "descripcion": "Preguntó por la compatibilidad de un repuesto con su moto", "causa": "producto",
             "pregunta": False, "accion": "Se registró como limitación", "referencia": "LIM-01",
             "estado": "no_aplica", "evidencia": None},
        ],
    }


def lector_falso(commit, archivo):
    return f"README\n{ARREGLO}\n" if (commit, archivo) == (COMMIT, "README.md") else None


@pytest.fixture
def raiz(tmp_path):
    (tmp_path / "docs").mkdir()
    (tmp_path / "README.md").write_text(f"README\n{ARREGLO}\n", encoding="utf-8")
    (tmp_path / "docs" / "limitaciones.md").write_text("| LIM-01 | x | y | z | w | v |\n", encoding="utf-8")
    return tmp_path


def escribir_registro(raiz, sesion):
    (raiz / rt.DOCUMENTO).write_text(rt.generar(sesion=sesion), encoding="utf-8", newline="\n")


def reglas(raiz, sesion):
    return {rid: (v, d) for rid, v, d in vt.verificar(sesion=sesion, raiz=raiz, lector=lector_falso)}


def veredictos(raiz, sesion, escribir=True):
    if escribir:
        escribir_registro(raiz, sesion)
    return {rid: v for rid, (v, _) in reglas(raiz, sesion).items()}


# --- Contrato ---------------------------------------------------------------------------------------------------------

def test_contrato_sin_sesion_queda_pendiente(raiz):
    escribir_registro(raiz, None)
    r = vt.verificar(sesion=None, raiz=raiz)
    assert [v for _, v, _ in r] == ["PASA", "PENDIENTE", "PENDIENTE", "PENDIENTE", "PENDIENTE", "PASA"]
    assert vt.estado(r) == (rt.ESTADO_PENDIENTE, 2)  # nunca código 0 sin sesión humana


def test_contrato_documento_sin_sesion_no_inventa_resultados():
    texto = rt.generar(sesion=None)
    assert rt.ESTADO_PENDIENTE in texto and "Ninguna pasada humana registrada." in texto
    assert "No se ha realizado ninguna sesión con una persona independiente" in texto
    assert "minutos_primera_respuesta" in texto  # solo en la plantilla vacía


def test_contrato_sesion_doble_completa_pasa(raiz):
    escribir_registro(raiz, sesion_doble())
    r = vt.verificar(sesion=sesion_doble(), raiz=raiz, lector=lector_falso)
    assert [v for _, v, _ in r] == ["PASA"] * 6 and vt.estado(r)[1] == 0


def test_repositorio_no_contiene_sesion_inventada():
    # Mientras no exista una sesión humana real, SESION es None y ningún ensayo se presenta como pasada.
    assert tr.SESION is None or all(p["tipo"] == "humana" for p in tr.SESION["pasadas"])
    assert all(e["tipo"] == "ensayo automatizado" for e in tr.ENSAYOS_AUTOMATIZADOS)


# --- TRA-1 --------------------------------------------------------------------------------------------------------

def test_observacion_sin_clasificacion(raiz):
    s = sesion_doble()
    s["observaciones"][0]["causa"] = ""
    assert veredictos(raiz, s)["TRA-1"] == "FALLA"
    assert "T-01: sin clasificación válida" in reglas(raiz, s)["TRA-1"][1]


def test_ensayo_automatizado_no_es_pasada(raiz):
    s = sesion_doble()
    s["pasadas"][1]["tipo"] = "ensayo automatizado"
    assert "un ensayo automatizado no es una pasada" in reglas(raiz, s)["TRA-1"][1]


def test_pasada_sin_observaciones_debe_declararlo(raiz):
    s = sesion_doble()
    s["pasadas"][1]["sin_hallazgos"] = None
    assert "sin declarar explícitamente que no hubo hallazgos" in reglas(raiz, s)["TRA-1"][1]
    s = sesion_doble()
    s["pasadas"][0]["sin_hallazgos"] = True
    assert "declara que no hubo hallazgos pero tiene observaciones" in reglas(raiz, s)["TRA-1"][1]


def test_participante_no_independiente_o_sin_autorizacion(raiz):
    s = sesion_doble()
    s["independiente"], s["autorizacion"] = False, None
    detalle = reglas(raiz, s)["TRA-1"][1]
    assert "persona independiente" in detalle and "autorización" in detalle


@pytest.mark.parametrize("dato, tipo", [("contacto.persona@correo.cl", "correo"), ("+56 9 8765 4321", "teléfono"),
                                        ("12.345.678-5", "RUT"), ("C:\\Users\\persona\\stockia", "ruta de usuario")])
def test_datos_personales_en_evidencia(raiz, dato, tipo):
    s = sesion_doble()
    s["observaciones"][0]["descripcion"] = f"Obstáculo registrado con {dato}"
    detalle = reglas(raiz, s)["TRA-1"][1]
    assert f"datos personales ({tipo})" in detalle and dato not in detalle


def test_fechas_y_commits_no_son_datos_personales():
    assert vt.datos_personales(["2027-01-10", "abc1234", "min 07", "Python 3.12"]) == []


# --- TRA-2 y TRA-3 ------------------------------------------------------------------------------------------------

def test_duracion_mayor_de_30_minutos(raiz):
    s = sesion_doble()
    s["pasadas"][1]["minutos_primera_respuesta"] = 31
    assert "31 minutos (meta ≤ 30)" in reglas(raiz, s)["TRA-2"][1]


def test_pasada_no_ejecutada_no_se_aprueba(raiz):
    s = sesion_doble()
    s["pasadas"][1].update(ejecutada=False, minutos_primera_respuesta=None)
    assert "no se ejecutó: no se puede aprobar" in reglas(raiz, s)["TRA-2"][1]


def test_meta_exige_cero_preguntas_y_primera_respuesta(raiz):
    s = sesion_doble()
    s["pasadas"][1]["tareas_completadas"] = ["TAR-1"]
    assert "no completó la primera respuesta funcional" in reglas(raiz, s)["TRA-2"][1]
    s = sesion_doble()  # la meta la mide la ÚLTIMA pasada (aquí la primera, de 41 minutos y 1 pregunta)
    s["pasadas"] = s["pasadas"][:1]
    detalle = reglas(raiz, s)["TRA-2"][1]
    assert "41 minutos" in detalle and "1 preguntas al autor" in detalle


def test_preguntas_de_transferencia_incoherentes(raiz):
    s = sesion_doble()
    s["pasadas"][0]["preguntas"] = 0
    assert "declara 0 preguntas y hay 1 observaciones de pregunta" in reglas(raiz, s)["TRA-3"][1]


# --- TRA-4 y TRA-5 ------------------------------------------------------------------------------------------------

def test_documento_marcado_como_corregido_sin_evidencia(raiz):
    s = sesion_doble()
    s["observaciones"][0]["evidencia"] = None
    assert "resuelta sin evidencia verificable" in reglas(raiz, s)["TRA-4"][1]
    s["observaciones"][0]["evidencia"] = {"commit": COMMIT, "archivo": "README.md", "contiene": "arreglado"}
    assert "no contiene el arreglo declarado" in reglas(raiz, s)["TRA-4"][1]
    s["observaciones"][0]["evidencia"] = {"commit": "fff9999", "archivo": "README.md", "contiene": ARREGLO}
    assert "no existen" in reglas(raiz, s)["TRA-4"][1]


def test_arreglo_revertido(raiz):
    (raiz / "README.md").write_text("README sin el arreglo\n", encoding="utf-8")
    assert "revertido" in reglas(raiz, sesion_doble())["TRA-4"][1]


def test_producto_con_limitacion_no_registrada(raiz):
    s = sesion_doble()
    s["observaciones"][1]["referencia"] = "LIM-42"
    assert "LIM-42 no está registrada" in reglas(raiz, s)["TRA-5"][1]
    s["observaciones"][1]["referencia"] = None
    assert "sin limitación LIM-NN" in reglas(raiz, s)["TRA-5"][1]


# --- TRA-6 y archivos ---------------------------------------------------------------------------------------------

def test_huella_de_transferencia_desactualizada(raiz):
    escribir_registro(raiz, sesion_doble())
    s = sesion_doble()
    s["pasadas"][1]["minutos_primera_respuesta"] = 17  # dato cambiado sin regenerar el registro
    assert "huella desactualizada" in reglas(raiz, s)["TRA-6"][1]


def test_registro_editado_a_mano(raiz):
    s = sesion_doble()
    escribir_registro(raiz, s)
    ruta = raiz / rt.DOCUMENTO
    ruta.write_text(ruta.read_text(encoding="utf-8").replace("| 18 |", "| 12 |"), encoding="utf-8")
    assert "editado a mano" in reglas(raiz, s)["TRA-6"][1]


def test_verificador_sin_archivos(tmp_path):
    r = {rid: (v, d) for rid, v, d in vt.verificar(sesion=sesion_doble(), raiz=tmp_path, lector=lector_falso)}
    assert r["TRA-6"][0] == "FALLA" and "no existe docs/prueba_transferencia.md" in r["TRA-6"][1]
    assert r["TRA-5"][0] == "FALLA" and r["TRA-4"][0] == "FALLA"  # sin limitaciones.md ni README actual


def test_lector_de_commits_rechaza_rutas_peligrosas():
    assert vt.leer_en_commit("abc1234", "../fuera.txt") is None
    assert vt.leer_en_commit("HEAD; rm -rf", "README.md") is None


def test_huella_estable_y_sensible():
    s = sesion_doble()
    assert rt.huella(sesion=s) == rt.huella(sesion=copy.deepcopy(s))
    s["observaciones"][0]["momento"] = "min 08"
    assert rt.huella(sesion=s) != rt.huella(sesion=sesion_doble())
