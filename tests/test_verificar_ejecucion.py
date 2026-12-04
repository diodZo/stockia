"""Pruebas negativas de verificar_ejecucion.py y ejecutar_escenarios.py (Bloque 40).

Sin Docker ni red: los servicios y las corridas se sustituyen por dobles; la bitácora y la evidencia se
escriben en proyectos temporales. Los datos son sintéticos (escenarios DEMO de la ficha).
"""

import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

import ejecutar_escenarios as ee  # noqa: E402
import verificar_ejecucion as ve  # noqa: E402
from escenarios import ESCENARIOS  # noqa: E402

FICHA = ve.productos_ficha()
EJECUTOR = (RAIZ / "ejecutar_escenarios.py").read_text(encoding="utf-8")
CABECERA = "| " + " | ".join(ve.COLUMNAS) + " |\n|" + "---|" * 7 + "\n"
FILAS = [("1", "E-02 400", "Límite del proxy", "500 -> 10000", "16 de 19", "17 de 19", "conservar"),
         ("2", "V-04 abstención", "Umbral", "2 -> 1", "17 de 19", "16 de 19", "descartar")]


def resultado(esc, ok=True, **cambios):
    esp = esc.get("esperado", {})
    base = dict(id=esc["id"], categoria=esc["categoria"], ok=ok, http=esc["estado"], estado=esp.get("estado"),
                sku=esp.get("sku"), cantidad=esp.get("cantidad"), fuente=(esc.get("fuentes") or [None])[0],
                origen="api", duracion_ms=5.0, trace_id="t")
    base.update(cambios)
    return ee.Resultado(**base)


def corrida(fallidos=(), **cambios_por_id):
    return [resultado(e, ok=e["id"] not in fallidos, **cambios_por_id.get(e["id"], {})) for e in ESCENARIOS]


class Proyecto:
    """Bitácora y evidencia temporales; el ejecutor es el real (para el análisis estático)."""

    def __init__(self, filas=FILAS, evidencias=None):
        self._tmp = tempfile.TemporaryDirectory()
        self.raiz = Path(self._tmp.name)
        (self.raiz / "docs" / "evidencias_b40").mkdir(parents=True)
        self.bitacora(filas)
        self.evidencia("linea_base_interfaz", 16)
        for n, aprobados in (evidencias or {"1": 17, "2": 16}).items():
            self.evidencia(f"iteracion_{n}", aprobados)
        (self.raiz / "ejecutar_escenarios.py").write_text(EJECUTOR, encoding="utf-8")

    def bitacora(self, filas, cabecera=CABECERA):
        texto = "# Bitácora\n\n" + cabecera + "".join("| " + " | ".join(f) + " |\n" for f in filas)
        (self.raiz / ve.BITACORA).write_text(texto, encoding="utf-8")

    def evidencia(self, nombre, aprobados, total=19):
        datos = {"corridas": [[{"ok": k < aprobados} for k in range(total)]]}
        (self.raiz / ve.EVIDENCIAS / f"{nombre}.json").write_text(json.dumps(datos), encoding="utf-8")

    def cerrar(self):
        self._tmp.cleanup()


def salud_ok(url):
    if url.endswith(":8099/salud"):
        return 200, {"estado": "ok", "servicio": "StockIA"}
    if url.endswith(":8080/salud"):
        return 200, {"estado": "ok", "servicio": "StockIA-interfaz"}
    return 200, '<form id="formulario">'


def ejecutar_fijo(primera, segunda=None, api=None):
    llamadas = {"interfaz": [primera, segunda or primera], "api": [api or primera]}
    return lambda destino: llamadas[destino].pop(0)


class Base(unittest.TestCase):
    def setUp(self):
        self.p = Proyecto()
        self.addCleanup(self.p.cerrar)

    def verificar(self, escenarios=None, primera=None, segunda=None, api=None, http=salud_ok):
        primera = primera if primera is not None else corrida(fallidos=("E-03", "V-04"))
        return {r.id: r for r in ve.verificar(self.p.raiz, escenarios=escenarios if escenarios is not None else ESCENARIOS,
                                              ficha=FICHA, ejecutar=ejecutar_fijo(primera, segunda, api), http=http)}


# --- EJE-1 ------------------------------------------------------------------------------------------------------

class TestEje1(unittest.TestCase):
    def problemas(self, escenarios):
        return " ".join(ve.problemas_escenarios(escenarios, FICHA))

    def test_conjunto_real_valido(self):
        self.assertEqual(ve.problemas_escenarios(ESCENARIOS, FICHA), [])

    def test_1_escenarios_duplicados(self):
        dup = copy.deepcopy(ESCENARIOS)
        dup[1]["id"] = dup[0]["id"]
        self.assertIn("repetidos: F-01", self.problemas(dup))

    def test_2_menos_de_diez(self):
        self.assertIn("9 escenarios (mínimo 10)", self.problemas(copy.deepcopy(ESCENARIOS[-9:])))

    def test_3_4_5_categorias_obligatorias(self):
        for categoria in ("control", "fuera de alcance", "error esperado"):
            with self.subTest(categoria=categoria):
                sin = [e for e in copy.deepcopy(ESCENARIOS) if e["categoria"] != categoria]
                self.assertIn(f"falta la categoría '{categoria}'", self.problemas(sin))

    def test_menos_de_cuatro_categorias(self):
        pocos = [e for e in copy.deepcopy(ESCENARIOS) if e["categoria"] in ("control", "error esperado", "fuera de alcance")]
        self.assertIn("3 categorías", self.problemas(pocos))

    def test_17_error_esperado_con_400(self):
        malo = copy.deepcopy(ESCENARIOS)
        next(e for e in malo if e["id"] == "E-02")["estado"] = 400
        self.assertIn("E-02: un error de entrada debe esperar HTTP 422", self.problemas(malo))

    def test_14_expectativa_con_cantidad_inventada(self):
        malo = copy.deepcopy(ESCENARIOS)
        f01 = next(e for e in malo if e["id"] == "F-01")
        f01["esperado"]["cantidad"] = 13
        self.assertIn("no coincide con la ficha", self.problemas(malo))
        k03 = next(e for e in malo if e["id"] == "K-03")
        k03["esperado"] = {"estado": "abstencion", "sku": None, "cantidad": 5}
        self.assertIn("K-03: una abstencion no puede esperar producto ni cantidad", self.problemas(malo))

    def test_13_respondida_sin_fuente_esperada(self):
        malo = copy.deepcopy(ESCENARIOS)
        del next(e for e in malo if e["id"] == "F-01")["fuentes"]
        self.assertIn("debe declarar su fuente", self.problemas(malo))

    def test_clave_obligatoria_ausente_y_controles(self):
        malo = [e for e in copy.deepcopy(ESCENARIOS) if e["id"] != "K-02"]
        del malo[0]["contiene"]
        texto = self.problemas(malo)
        self.assertIn("faltan claves contiene", texto)
        self.assertIn("DEMO-002", texto)


# --- EJE-2 ------------------------------------------------------------------------------------------------------

class TestEje2(Base):
    def test_bitacora_valida(self):
        r, filas = ve.eje2(self.p.raiz)
        self.assertEqual(r.estado, ve.PASA, r.detalle)
        self.assertEqual(len(filas), 2)

    def test_6_bitacora_incompleta(self):
        self.p.bitacora([FILAS[0], ("2", "V-04", "", "2 -> 1", "17 de 19", "16 de 19", "descartar")])
        self.assertIn("celdas vacías", ve.eje2(self.p.raiz)[0].detalle)
        self.p.bitacora(FILAS, cabecera="| Iteración | Qué falló | Cambio | Antes | Después | Decisión |\n|---|---|---|---|---|---|\n")
        self.assertIn("exactamente las 7 columnas", ve.eje2(self.p.raiz)[0].detalle)
        (self.p.raiz / ve.BITACORA).unlink()
        self.assertIn("no existe", ve.eje2(self.p.raiz)[0].detalle)

    def test_7_decision_invalida(self):
        self.p.bitacora([FILAS[0], FILAS[1][:6] + ("mantener",)])
        self.assertIn("'mantener' no es conservar ni descartar", ve.eje2(self.p.raiz)[0].detalle)

    def test_8_menos_de_dos_iteraciones(self):
        self.p.bitacora(FILAS[:1])
        self.assertIn("1 iteraciones (mínimo 2)", ve.eje2(self.p.raiz)[0].detalle)

    def test_9_ninguna_mejora_conservada(self):
        self.p.bitacora([FILAS[0][:6] + ("descartar",), FILAS[1]])
        self.p.evidencia("iteracion_2", 16)
        detalle = ve.eje2(self.p.raiz)[0].detalle
        self.assertIn("ninguna iteración conservada mejora", detalle)

    def test_mejora_solo_por_cambiar_expectativas(self):
        self.p.bitacora([("1", "E-02", "Expectativa del escenario", "400 en vez de 422", "16 de 19", "17 de 19", "conservar"),
                         FILAS[1]])
        self.assertIn("solo cambian expectativas", ve.eje2(self.p.raiz)[0].detalle)

    def test_formato_n_de_m(self):
        self.p.bitacora([FILAS[0][:5] + ("17/19",) + FILAS[0][6:], FILAS[1]])
        self.assertIn("formato 'N de M'", ve.eje2(self.p.raiz)[0].detalle)

    def test_iteracion_sin_evidencia_o_con_cifra_distinta(self):
        (self.p.raiz / ve.EVIDENCIAS / "iteracion_2.json").unlink()
        self.assertIn("iteración 2: sin evidencia ejecutada", ve.eje2(self.p.raiz)[0].detalle)
        self.p.evidencia("iteracion_2", 15)
        self.assertIn("no coincide con su evidencia", ve.eje2(self.p.raiz)[0].detalle)

    def test_antes_no_encadenado(self):
        self.p.bitacora([FILAS[0], ("2",) + FILAS[1][1:4] + ("18 de 19",) + FILAS[1][5:]])
        self.assertIn("no coincide con el estado vigente 17 de 19", ve.eje2(self.p.raiz)[0].detalle)

    def test_conservar_un_empeoramiento(self):
        self.p.bitacora([FILAS[0], FILAS[1][:6] + ("conservar",)])
        self.assertIn("se conserva un cambio que empeora", ve.eje2(self.p.raiz)[0].detalle)


# --- EJE-3 a EJE-5 ------------------------------------------------------------------------------------------------

class TestServiciosYEjecucion(Base):
    def setUp(self):
        super().setUp()
        filas = [FILAS[0], FILAS[1], ("3", "V-04", "Regla", "cobertura", "17 de 19", "19 de 19", "conservar")]
        self.p.bitacora(filas)
        self.p.evidencia("iteracion_3", 19)

    def test_todo_pasa(self):
        r = self.verificar(primera=corrida())
        self.assertTrue(all(x.estado == ve.PASA for x in r.values()), [(x.id, x.detalle) for x in r.values()])

    def test_11_interfaz_caida(self):
        def http(url):
            if ":8080" in url:
                raise ConnectionError("rechazada")
            return salud_ok(url)
        caida = corrida(fallidos=[e["id"] for e in ESCENARIOS])
        for x in caida:
            x.http, x.origen = "sin conexión", None
        r = self.verificar(primera=caida, http=http)
        self.assertEqual(r["EJE-3"].estado, ve.FALLA)
        self.assertIn("interfaz no responde", r["EJE-3"].detalle)
        self.assertEqual(r["EJE-4"].estado, ve.FALLA)

    def test_12_api_caida(self):
        def http(url):
            if ":8099" in url:
                raise ConnectionError("rechazada")
            return salud_ok(url)
        r = self.verificar(primera=corrida(), http=http)
        self.assertIn("API no responde", r["EJE-3"].detalle)

    def test_salud_no_valida(self):
        r = self.verificar(primera=corrida(), http=lambda url: (200, {"estado": "ok", "servicio": "otro"}))
        self.assertEqual(r["EJE-3"].estado, ve.FALLA)

    def test_escenario_fallido(self):
        r = self.verificar(primera=corrida(fallidos=("K-02",)))
        self.assertIn("18 de 19 aprobados; fallan K-02", r["EJE-4"].detalle)

    def test_10_cifra_final_distinta_de_la_ejecucion(self):
        r = self.verificar(primera=corrida(fallidos=("V-04",)))
        self.assertIn("dice 19 de 19 y la ejecución real da 18 de 19", r["EJE-5"].detalle)

    def test_conjunto_cambiado_sin_reevaluacion(self):
        mas = copy.deepcopy(ESCENARIOS) + [dict(copy.deepcopy(ESCENARIOS[0]), id="F-99")]
        primera = [resultado(e) for e in mas]
        r = self.verificar(escenarios=mas, primera=primera)
        self.assertIn("falta una nueva línea base", r["EJE-5"].detalle)

    def test_15_resultado_no_determinista(self):
        segunda = corrida(**{"K-01": {"cantidad": 11}})
        r = self.verificar(primera=corrida(), segunda=segunda)
        self.assertIn("no determinista: K-01", r["EJE-5"].detalle)

    def test_trace_id_y_duracion_distintos_no_son_no_determinismo(self):
        segunda = corrida(**{e["id"]: {"trace_id": "otro", "duracion_ms": 99.0} for e in ESCENARIOS})
        self.assertEqual(self.verificar(primera=corrida(), segunda=segunda)["EJE-5"].estado, ve.PASA)

    def test_16_interfaz_y_api_distintas(self):
        api = corrida(**{"SM-01": {"cantidad": 3}})
        r = self.verificar(primera=corrida(), api=api)
        self.assertIn("la interfaz y la API devuelven datos distintos en SM-01", r["EJE-5"].detalle)

    def test_18_respuesta_que_no_paso_por_la_api(self):
        r = self.verificar(primera=corrida(**{"F-01": {"origen": None}}))
        self.assertIn("no provienen de la API a través de la interfaz: F-01", r["EJE-4"].detalle)

    def test_18_ejecutor_con_llamada_directa_a_la_logica(self):
        for trampa in ("from servicio.logica import crear_servicio_demo", "from fastapi.testclient import TestClient",
                       "import servicio.main"):
            with self.subTest(trampa=trampa):
                (self.p.raiz / "ejecutar_escenarios.py").write_text(trampa + "\n" + EJECUTOR, encoding="utf-8")
                r = self.verificar(primera=corrida())
                self.assertIn("no es una prueba end-to-end", r["EJE-4"].detalle)


# --- Ejecutor: evaluación de respuestas (dobles HTTP) -------------------------------------------------------------

def esc(eid):
    return next(e for e in ESCENARIOS if e["id"] == eid)


RESPONDIDA = {"estado": "respondida", "trace_id": "a" * 32,
              "respuesta": "Filtro de aceite FA-150 (DEMO-001): 12 unidades disponibles según inventario_simulado.",
              "producto": {"sku": "DEMO-001", "nombre": "Filtro de aceite FA-150"}, "cantidad": 12,
              "fuente": "inventario_simulado"}
ORIGEN_API = {"x-stockia-origen": "api"}


class TestEvaluar(unittest.TestCase):
    def evaluar(self, eid, cuerpo, http=200, cabeceras=ORIGEN_API, destino="interfaz"):
        return ee.evaluar(esc(eid), http, cuerpo, cabeceras, json.dumps(cuerpo, ensure_ascii=False), destino)[0]

    def test_respuesta_correcta(self):
        self.assertEqual(self.evaluar("F-01", RESPONDIDA), [])

    def test_13_respuesta_sin_fuente_esperada(self):
        texto = " ".join(self.evaluar("F-01", {**RESPONDIDA, "fuente": "otra_fuente"}))
        self.assertIn("fuente 'otra_fuente' no es una de", texto)

    def test_14_cantidad_inventada_en_abstencion(self):
        inventada = {**RESPONDIDA, "estado": "abstencion", "producto": None, "fuente": None,
                     "respuesta": "No encontré el SKU DEMO-999. Precisa el SKU."}
        texto = " ".join(self.evaluar("K-03", inventada))
        self.assertIn("(cantidad inventada)", texto)

    def test_cantidad_cero_no_es_null(self):
        cero = {**RESPONDIDA, "producto": {"sku": "DEMO-002", "nombre": "Pastillas"}, "cantidad": None,
                "respuesta": "DEMO-002: 0 unidades"}
        self.assertIn("cantidad = None, se esperaba 0", " ".join(self.evaluar("K-02", cero)))

    def test_fragmento_prohibido_y_mezcla(self):
        mezcla = {**RESPONDIDA, "producto": {"sku": "DEMO-014", "nombre": "Disco de freno DF-220"}, "cantidad": 2,
                  "respuesta": "Disco de freno DF-220 (DEMO-014): 2 unidades; ver también DEMO-008"}
        self.assertIn("prohibido 'DEMO-008'", " ".join(self.evaluar("SM-01", mezcla)))

    def test_17_error_400_de_la_interfaz_no_es_el_422_esperado(self):
        propio = {"origen": "interfaz", "codigo": "entrada_rechazada", "mensaje": "x"}
        texto = " ".join(self.evaluar("E-02", propio, http=400, cabeceras={}))
        self.assertIn("HTTP 400, se esperaba 422 (rechazo propio de la interfaz)", texto)
        self.assertNotIn("inventada", texto)

    def test_18_sin_cabecera_de_origen(self):
        self.assertIn("no indica haber pasado por la API", " ".join(self.evaluar("F-01", RESPONDIDA, cabeceras={})))

    def test_contrato_estricto_en_200(self):
        self.assertIn("contrato: cantidad", " ".join(self.evaluar("F-01", {**RESPONDIDA, "cantidad": "12"})))


class ClienteCaido:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def post(self, *a, **k):
        raise ConnectionRefusedError("sin servicio")

    def get(self, *a, **k):
        raise ConnectionRefusedError("sin servicio")


class TestConexion(unittest.TestCase):
    def test_servicio_caido_sin_traceback(self):
        resultados = ee.ejecutar("interfaz", fabrica=lambda base: ClienteCaido())
        self.assertEqual(len(resultados), len(ESCENARIOS))
        self.assertTrue(all(r.http == "sin conexión" and not r.ok for r in resultados))
        self.assertIn("no responde", ee.comprobar_salud("api", fabrica=lambda base: ClienteCaido()))

    def test_diferencias_ignoran_trace_id_y_duracion(self):
        a = corrida()
        b = corrida(**{e["id"]: {"trace_id": "x", "duracion_ms": 1.0} for e in ESCENARIOS})
        self.assertEqual(ee.diferencias(a, b), [])
        self.assertEqual(ee.diferencias(a, corrida(fallidos=("F-01",))), ["F-01: resultado distinto entre corridas"])


if __name__ == "__main__":
    unittest.main()
