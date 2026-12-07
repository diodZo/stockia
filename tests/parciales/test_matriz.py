"""Pruebas parciales de la herramienta que juzga a StockIA: ejecutor y verificador de la matriz (Bloque 42).

Sin Docker, red, TestClient ni procesos (conftest.py lo bloquea). El servicio se sustituye por DOBLES:
- ClienteServicio: validación Pydantic REAL (servicio.esquemas o un esquema mutado), traducción de campos
  REAL (servicio.errores.campos_invalidos) y lógica REAL (servicio.logica), sin HTTP.
- ClienteFijo: respuestas programadas para provocar fallas concretas (cantidad, fuente, 500, conexión).
Las mutaciones reales en copias temporales se ejecutan en tests/test_matriz_ejecucion.py.
"""

from __future__ import annotations

import copy
import hashlib
import json
import re
from dataclasses import asdict
from pathlib import Path
from typing import Annotated, Any

import pytest
from pydantic import StringConstraints, ValidationError, create_model

import ejecutar_matriz as em
import verificar_defectos as vd
import verificar_matriz as vm
from servicio import errores, esquemas, logica

RAIZ = Path(__file__).resolve().parents[2]
FICHA = vm.leer_ficha((RAIZ / vm.FICHA).read_text(encoding="utf-8"))
MATRIZ, HALLAZGOS = em.cargar()
FECHA = "2026-12-07T00:00:00-03:00"


# --- Dobles ---------------------------------------------------------------------------------------------

class Respuesta:
    def __init__(self, status: int, cuerpo: Any):
        self.status_code = status
        self._cuerpo = cuerpo
        self.text = json.dumps(cuerpo, ensure_ascii=False, separators=(",", ":")) if cuerpo is not None else "texto"

    def json(self):
        if self._cuerpo is None:
            raise ValueError("no es JSON")
        return self._cuerpo


def esquema_mutado(maximo: int = esquemas.MAX_LARGO_PREGUNTA, recortar: bool = True):
    texto = Annotated[str, StringConstraints(strip_whitespace=recortar, min_length=esquemas.MIN_LARGO_PREGUNTA,
                                             max_length=maximo)]
    return create_model("PeticionMutada", pregunta=(texto, ...))


class ClienteServicio:
    """Doble en proceso de las rutas usadas por la matriz, con los componentes reales de StockIA."""

    def __init__(self, esquema=esquemas.PeticionConsulta, servicio=None):
        self.esquema = esquema
        self.servicio = servicio or logica.crear_servicio_demo()

    def request(self, metodo: str, ruta: str, json: Any = None) -> Respuesta:
        if (metodo, ruta) == ("POST", "/consulta"):
            try:
                peticion = self.esquema.model_validate(json)
            except ValidationError as exc:
                campos = errores.campos_invalidos(list(exc.errors()))
                return Respuesta(422, {
                    "estado": "error_validacion", "trace_id": logica.nuevo_trace_id(),
                    "respuesta": f"Petición inválida: {campos[0].problema}", "producto": None, "cantidad": None,
                    "fuente": None, "codigo": "entrada_invalida", "mensaje": errores.MENSAJE_ENTRADA_INVALIDA,
                    "campos": [c.model_dump() for c in campos]})
            return Respuesta(200, asdict(self.servicio.consultar(peticion.pregunta)))
        if metodo == "GET" and ruta.startswith("/productos/"):
            sku = ruta.rsplit("/", 1)[1]
            if not re.match(esquemas.PATRON_SKU_DEMO, sku):
                return Respuesta(422, {"codigo": "entrada_invalida", "mensaje": errores.MENSAJE_ENTRADA_INVALIDA,
                                       "campos": [{"campo": "sku", "problema": errores.PROBLEMA_SKU}]})
            p = self.servicio.obtener_producto(sku)
            if p is None:
                return Respuesta(404, {"codigo": "no_encontrado", "mensaje": errores.MENSAJE_SKU_NO_ENCONTRADO})
            return Respuesta(200, {"sku": p.sku, "nombre": p.nombre, "descripcion": p.descripcion,
                                   "cantidad": p.existencias, "fuente": self.servicio.repositorio.fuente})
        return Respuesta(404, {"codigo": "no_encontrado", "mensaje": errores.MENSAJE_NO_ENCONTRADO})


class ClienteFijo(ClienteServicio):
    """Como ClienteServicio, pero sustituye la respuesta de los escenarios indicados."""

    def __init__(self, cambios: dict[str, Any]):
        super().__init__()
        self.cambios = cambios

    def request(self, metodo, ruta, json=None):
        clave = next((i for i, e in POR_ID.items() if e["peticion"]["ruta"] == ruta and e["peticion"].get("json") == json), None)
        cambio = self.cambios.get(clave)
        if isinstance(cambio, Exception):
            raise cambio
        if callable(cambio):
            return cambio(super().request(metodo, ruta, json))
        return super().request(metodo, ruta, json)


class ClienteCaido:
    def request(self, *args, **kwargs):
        raise ConnectionError("rechazada")


POR_ID = {e["id"]: e for e in MATRIZ}


def con_cuerpo(**cambios):
    def aplicar(r: Respuesta) -> Respuesta:
        return Respuesta(r.status_code, {**r.json(), **cambios})
    return aplicar


def resultados(cliente=None, matriz=None, hallazgos=None):
    return em.ejecutar(matriz or MATRIZ, cliente or ClienteServicio(), hallazgos if hallazgos is not None else HALLAZGOS)


def por_id(lista):
    return {r.id: r for r in lista}


def registro(res, matriz=None, hallazgos=None, motor="simulado") -> vm.Registro:
    texto = em.registro_de(res, matriz or MATRIZ, hallazgos if hallazgos is not None else HALLAZGOS, fecha=FECHA,
                           modo="doble en proceso", motor=motor)
    return vm.leer_registro(texto)


def matriz_modificada(cambio) -> list[dict]:
    m = copy.deepcopy(MATRIZ)
    cambio(m)
    return m


# --- 1-9: carga, estructura, esperados y trazabilidad -----------------------------------------------------------

def test_contrato_carga_de_matriz(tmp_path):
    assert len(MATRIZ) >= 4 and isinstance(HALLAZGOS, dict)
    assert {e["tipo"] for e in MATRIZ} == set(em.TIPOS)
    archivo = tmp_path / "otra_matriz.py"
    archivo.write_text("MATRIZ = [{'id': 'X-01'}]\nHALLAZGOS = {'X-01': {'clasificacion': 'defecto'}}\n", encoding="utf-8")
    otra, hallazgos = em.cargar(str(archivo))
    assert otra == [{"id": "X-01"}] and hallazgos["X-01"]["clasificacion"] == "defecto"
    vacia = tmp_path / "sin_matriz.py"
    vacia.write_text("ESCENARIOS = []\n", encoding="utf-8")
    with pytest.raises(ValueError):
        em.cargar(str(vacia))


def test_estructura_real_pasa_mat1_y_mat2():
    assert vm.mat1(MATRIZ).estado == vm.PASA
    assert vm.mat2(MATRIZ).estado == vm.PASA


def test_ids_duplicados():
    m = matriz_modificada(lambda m: m[1].update(id=m[0]["id"]))
    r = vm.mat1(m)
    assert r.estado == vm.FALLA and "repetidos" in r.detalle


def test_tipo_desconocido_o_incorrecto():
    m = matriz_modificada(lambda m: m[0].update(tipo="positivo"))
    r = vm.mat1(m)
    assert r.estado == vm.FALLA and "tipo desconocido" in r.detalle


def test_menos_de_cuatro_escenarios():
    r = vm.mat1(copy.deepcopy(MATRIZ[:3]))
    assert r.estado == vm.FALLA and "mínimo 4" in r.detalle


def test_ausencia_de_escenarios_de_borde():
    m = [e for e in copy.deepcopy(MATRIZ) if e["tipo"] != "borde"]
    r = vm.mat1(m)
    assert r.estado == vm.FALLA and "borde" in r.detalle


def test_campo_obligatorio_ausente_y_peticion_mal_formada():
    m = matriz_modificada(lambda m: m[0].pop("cubre"))
    assert "faltan cubre" in vm.mat1(m).detalle
    m = matriz_modificada(lambda m: m[0]["peticion"].update(ruta="consulta"))
    assert "'/'" in vm.mat1(m).detalle
    m = matriz_modificada(lambda m: m[3]["peticion"].update(json={"pregunta": "x"}))  # MP-04 es GET
    assert "GET no lleva cuerpo" in vm.mat1(m).detalle


def test_esperado_que_solo_comprueba_http():
    m = matriz_modificada(lambda m: m[0].update(esperado={"estado": 200}))
    r = vm.mat2(m)
    assert r.estado == vm.FALLA and "solo comprueba el estado HTTP" in r.detalle
    # Una clave mal escrita no puede desactivar en silencio una comprobación.
    m = matriz_modificada(lambda m: m[0]["esperado"].update(cantida=12))
    assert "desconocidas cantida" in vm.mat2(m).detalle


def test_referencia_rf_o_ca_inexistente():
    res = registro(resultados())
    for ref in ("RF-99", "CA-20", "rf-01"):
        m = matriz_modificada(lambda m: m[0]["cubre"].append(ref))
        r = vm.mat3(m, FICHA, res)
        assert r.estado == vm.FALLA, ref
    m = matriz_modificada(lambda m: m[0]["cubre"].append("RF-05"))  # deseable, no implementado
    assert "no es imprescindible" in vm.mat3(m, FICHA, res).detalle


def test_requisito_imprescindible_sin_cobertura():
    assert FICHA.imprescindibles == ["RF-01", "RF-02", "RF-03", "RF-04"]
    m = matriz_modificada(lambda m: [e.update(cubre=[c for c in e["cubre"] if c != "RF-03"]) for e in m])
    r = vm.mat3(m, FICHA, registro(resultados(matriz=m), matriz=m))
    assert r.estado == vm.FALLA and "RF-03" in r.detalle


def test_cobertura_planificada_no_es_cumplimiento():
    """Si todos los escenarios de un RF fallan, la cobertura es solo planificada."""
    ids_rf03 = {e["id"] for e in MATRIZ if "RF-03" in e["cubre"]}
    cambios = {i: con_cuerpo(cantidad=999) for i in ids_rf03}
    r = vm.mat3(MATRIZ, FICHA, registro(resultados(ClienteFijo(cambios))))
    assert r.estado == vm.FALLA and "solo planificada" in r.detalle and "RF-03" in r.detalle


def test_cobertura_con_evidencia_no_cierra_hitos_pendientes():
    """RF-02 a RF-04 tienen escenarios PASA, pero sus hitos (H2-H4) siguen PENDIENTES en la ficha."""
    assert FICHA.cumplimiento["RF-01"].startswith("verificado")
    for rf in ("RF-02", "RF-03", "RF-04"):
        assert FICHA.cumplimiento[rf].startswith("PENDIENTE"), rf
    reg = registro(resultados())
    r = vm.mat3(MATRIZ, FICHA, reg)
    assert r.estado == vm.PASA and "RF-03 PENDIENTE (H3)" in r.detalle
    texto = em.registro_de(resultados(), MATRIZ, HALLAZGOS, fecha=FECHA, modo="doble", motor="simulado",
                           cumplimiento=FICHA.cumplimiento)
    assert "| RF-02 | " in texto and "PENDIENTE (H2)" in texto and "Cobertura no es cumplimiento" in texto


# --- 10-12: huella y registro --------------------------------------------------------------------------------------

def test_contrato_huella_determinista():
    h = em.huella(MATRIZ)
    assert re.fullmatch(r"[0-9a-f]{12}", h)
    assert em.huella(copy.deepcopy(MATRIZ)) == h
    reordenada = [dict(reversed(list(e.items()))) for e in MATRIZ]
    assert em.huella(reordenada) == h
    canonica = json.dumps(MATRIZ, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    assert h == hashlib.sha256(canonica.encode("utf-8")).hexdigest()[:12]


@pytest.mark.parametrize("cambio", [
    lambda m: m[0]["esperado"].update(cantidad=13),
    lambda m: m[0]["esperado"].update(estado=201),
    lambda m: m[0]["esperado"].update(fuente="otra"),
    lambda m: m[0]["peticion"]["json"].update(pregunta="¿Cuántas unidades hay del SKU DEMO-004?"),
    lambda m: m[0].update(tipo="borde"),
    lambda m: m[0]["cubre"].remove("RF-01"),
], ids=["cantidad", "estado", "fuente", "entrada", "tipo", "cubre"])
def test_huella_cambia_al_modificar_la_definicion(cambio):
    assert em.huella(matriz_modificada(cambio)) != em.huella(MATRIZ)


def test_huella_no_incluye_ejecucion_ni_hallazgos():
    h = em.huella(MATRIZ)
    resultados(ClienteFijo({"MP-01": con_cuerpo(cantidad=1)}), hallazgos={"MP-01": {"clasificacion": "defecto"}})
    assert em.huella(MATRIZ) == h


def test_registro_desactualizado():
    reg = registro(resultados())
    assert vm.mat4(MATRIZ, reg, None).estado == vm.PASA
    # Cambio de un resultado esperado sin regenerar el registro.
    cambiada = matriz_modificada(lambda m: m[1]["esperado"].update(cantidad=1))
    r = vm.mat4(cambiada, reg, None)
    assert r.estado == vm.FALLA and "huella" in r.detalle
    # Eliminación de un escenario.
    r = vm.mat4(MATRIZ[:-1], reg, None)
    assert r.estado == vm.FALLA
    # Registro editado a mano: dice PASA donde una ejecución nueva da FALLA.
    vivos = resultados(ClienteFijo({"MP-02": con_cuerpo(cantidad=None)}))
    r = vm.mat4(MATRIZ, reg, vivos)
    assert r.estado == vm.FALLA and "MP-02" in r.detalle
    assert vm.mat4(MATRIZ, None, None).estado == vm.FALLA


# --- 13-17: clasificación de fallas, 5xx y entorno ---------------------------------------------------------------

def _registro_con_falla(hallazgos):
    res = resultados(ClienteFijo({"MP-09": con_cuerpo(cantidad=12, producto={"sku": "DEMO-001", "nombre": "x"})}),
                     hallazgos=hallazgos)
    return registro(res, hallazgos=hallazgos)


def test_clasificacion_de_falla_valida():
    hallazgos = {"MP-09": {"clasificacion": "limitacion", "estado": "abierto",
                           "decision": "Se mantiene hasta integrar el motor real; documentado en el informe."}}
    reg = _registro_con_falla(hallazgos)
    fila = next(f for f in reg.filas if f.id == "MP-09")
    assert fila.resultado == vm.FALLA  # la limitación sigue visible como FALLA
    assert vm.mat5(MATRIZ, hallazgos, reg).estado == vm.PASA


def test_falla_sin_clasificacion():
    r = vm.mat5(MATRIZ, {}, _registro_con_falla({}))
    assert r.estado == vm.FALLA and "MP-09: FALLA sin hallazgo" in r.detalle


def test_limitacion_sin_decision_suficiente():
    hallazgos = {"MP-09": {"clasificacion": "limitacion", "estado": "abierto", "decision": "pendiente"}}
    r = vm.mat5(MATRIZ, hallazgos, _registro_con_falla(hallazgos))
    assert r.estado == vm.FALLA and "20 caracteres" in r.detalle


@pytest.mark.parametrize("hallazgo,texto", [
    ({"clasificacion": "defecto", "estado": "abierto", "decision": "corregir"}, "defecto abierto"),
    ({"clasificacion": "expectativa", "estado": "abierto", "decision": "revisar"}, "expectativa incorrecta"),
    ({"clasificacion": "entorno", "estado": "abierto", "decision": "repetir"}, "servicio respondió HTTP 200"),
    ({"clasificacion": "error", "estado": "abierto", "decision": "x" * 30}, "clasificación desconocida"),
    ({"clasificacion": "limitacion", "estado": "cerrado", "decision": "x" * 30}, "sigue fallando"),
], ids=["defecto", "expectativa", "entorno-falso", "desconocida", "limitacion-cerrada"])
def test_falla_clasificada_incorrectamente_o_abierta(hallazgo, texto):
    hallazgos = {"MP-09": hallazgo}
    r = vm.mat5(MATRIZ, hallazgos, _registro_con_falla(hallazgos))
    assert r.estado == vm.FALLA and texto in r.detalle


def test_no_se_borran_fallas():
    """Un hallazgo cuyo escenario desapareció de la matriz delata una falla borrada."""
    hallazgos = {"MP-13": {"clasificacion": "defecto", "estado": "abierto", "decision": "x" * 30}}
    r = vm.mat5(MATRIZ, hallazgos, registro(resultados()))
    assert r.estado == vm.FALLA and "ya no está en la matriz" in r.detalle


def test_error_http_500_detectado():
    res = resultados(ClienteFijo({"MP-12": lambda r: Respuesta(500, {"estado": "error_interno", "codigo": "error_interno"})}))
    r12 = por_id(res)["MP-12"]
    assert r12.resultado == em.FALLA and any("error del servidor HTTP 500" in m for m in r12.motivos)
    r = vm.mat6(registro(res), None)
    assert r.estado == vm.FALLA and "MP-12: HTTP 500" in r.detalle
    assert vm.mat6(registro(resultados()), None).estado == vm.PASA
    assert vm.mat6(registro(resultados(), motor="respaldo"), None).estado == vm.FALLA


def test_error_de_conexion_es_entorno_y_nunca_pasa():
    res = resultados(ClienteCaido())
    assert all(r.resultado == em.FALLA and r.http == em.SIN_CONEXION and r.clasificacion == "entorno" for r in res)
    assert em.codigo_salida(res) == 2
    r = vm.mat5(MATRIZ, HALLAZGOS, registro(res))
    assert r.estado == vm.FALLA and "entorno" in r.detalle
    # Una sola petición caída: ese escenario no se aprueba aunque el resto responda.
    mezcla = por_id(resultados(ClienteFijo({"MP-05": ConnectionError("rechazada")})))
    assert mezcla["MP-05"].resultado == em.FALLA and mezcla["MP-01"].resultado == em.PASA


def test_contrato_respuesta_no_json():
    motivos = em.motivos_de_falla({"estado": 200, "cantidad": 12}, 200, None, "<html>")
    assert "la respuesta no es un objeto JSON" in motivos


# --- 18-20: contrato de inventario ---------------------------------------------------------------------------------

def test_contrato_doble_fiel_matriz_completa_pasa():
    res = resultados()
    assert all(r.aprobado for r in res), [(r.id, r.motivos) for r in res if not r.aprobado]


def test_respuesta_con_cantidad_de_otro_producto():
    # HTTP 200 y estado respondida, pero con la cantidad de DEMO-005 (7): debe ser FALLA.
    r = por_id(resultados(ClienteFijo({"MP-01": con_cuerpo(cantidad=7)})))["MP-01"]
    assert r.resultado == em.FALLA and r.http == 200 and any("cantidad 7" in m for m in r.motivos)
    r = por_id(resultados(ClienteFijo({"MP-10": con_cuerpo(producto={"sku": "DEMO-006", "nombre": "Kit"})})))["MP-10"]
    assert any("producto 'DEMO-006'" in m for m in r.motivos)


def test_cantidad_cero_convertida_en_null():
    r = por_id(resultados(ClienteFijo({"MP-02": con_cuerpo(cantidad=None)})))["MP-02"]
    assert r.resultado == em.FALLA and any("0 convertido en null" in m for m in r.motivos)
    # Y al revés: en una abstención, cualquier cantidad es inventada.
    r = por_id(resultados(ClienteFijo({"MP-05": con_cuerpo(cantidad=0)})))["MP-05"]
    assert any("cantidad inventada" in m for m in r.motivos)


def test_respuesta_con_fuente_equivocada():
    r = por_id(resultados(ClienteFijo({"MP-01": con_cuerpo(fuente="inventario_real")})))["MP-01"]
    assert r.resultado == em.FALLA and any("fuente 'inventario_real'" in m for m in r.motivos)
    r = por_id(resultados(ClienteFijo({"MP-12": con_cuerpo(fuente="inventario_simulado")})))["MP-12"]
    assert any("se esperaba None" in m for m in r.motivos)


def test_pregunta_fuera_de_informacion_pero_valida():
    r = por_id(resultados())["MP-12"]
    assert r.resultado == em.PASA and r.http == 200
    # Tratarla como petición inválida (422) es un error: no es lo mismo que no tener información.
    r = por_id(resultados(ClienteFijo({"MP-12": lambda _: Respuesta(422, {"estado": "error_validacion"})})))["MP-12"]
    assert r.resultado == em.FALLA and "HTTP 422, se esperaba 200" in r.motivos
    # Ni puede "responder" con una cifra de unidades sin producto.
    r = por_id(resultados(ClienteFijo({"MP-12": con_cuerpo(respuesta="Quedan 3 unidades.")})))["MP-12"]
    assert any("N unidades" in m for m in r.motivos)


# --- 21-23: defectos intencionales --------------------------------------------------------------------------------

def test_deteccion_defecto_a_limite_501():
    res = por_id(resultados(ClienteServicio(esquema_mutado(maximo=501))))
    assert res["MP-06"].resultado == em.FALLA and "HTTP 200, se esperaba 422" in res["MP-06"].motivos
    assert all(r.aprobado for i, r in res.items() if i != "MP-06")


def test_deteccion_defecto_b_sin_recorte_de_espacios():
    res = por_id(resultados(ClienteServicio(esquema_mutado(recortar=False))))
    assert res["MP-08"].resultado == em.FALLA and "HTTP 200, se esperaba 422" in res["MP-08"].motivos


def test_aislamiento_de_las_mutaciones():
    # Cada defecto apunta a código de servicio/ y su texto original aparece exactamente una vez.
    for d in em.DEFECTOS:
        assert vd.validar_ruta(RAIZ, d["archivo"], "archivo") == d["archivo"]
        contenido = (RAIZ / d["archivo"]).read_text(encoding="utf-8")
        vd.validar_texto(contenido, d["original"], d["reemplazo"])
    with pytest.raises(vd.MutacionRechazada):
        vd.validar_ruta(RAIZ, "../fuera.py", "archivo")
    # La evidencia guardada corresponde a la matriz vigente: todos DETECTADOS por el escenario previsto,
    # con el mismo número de pruebas antes y después y el original intacto.
    evidencia = json.loads((RAIZ / em.EVIDENCIA_DEFECTOS).read_text(encoding="utf-8"))
    assert evidencia["huella_matriz"] == em.huella(MATRIZ)
    assert {d["id"] for d in evidencia["defectos"]} == {d["id"] for d in em.DEFECTOS}
    for d in evidencia["defectos"]:
        assert d["resultado"] == vd.DETECTADO and d["original_sin_cambios"], d["id"]
        assert set(d["espera"]) <= set(d["fallan"]) and d["pruebas_base"] == d["pruebas_mutado"] > 0


def test_error_de_importacion_no_cuenta_como_deteccion(monkeypatch):
    def mutar_invalido(*args, **kwargs):
        return vd.Informe("servicio/esquemas.py", em.PRUEBA_MATRIZ, vd.INVALIDO, "error de importación",
                          vd.Ejecucion(0, 14), vd.Ejecucion(2, 0, errores=1, detalle_fallos=["error: MP-06: ImportError"]))

    monkeypatch.setattr(vd, "mutar", mutar_invalido)
    (r,) = em.ejecutar_defectos(defectos=em.DEFECTOS[:1])
    assert r["resultado"] == vd.INVALIDO


def test_deteccion_por_escenario_equivocado_no_cuenta(monkeypatch):
    def mutar_otro(*args, **kwargs):
        return vd.Informe("servicio/esquemas.py", em.PRUEBA_MATRIZ, vd.DETECTADO, "1 falla",
                          vd.Ejecucion(0, 14), vd.Ejecucion(1, 14, fallidas=1,
                                                             detalle_fallos=["failure: test_escenario[MP-01]: x"]))

    monkeypatch.setattr(vd, "mutar", mutar_otro)
    (r,) = em.ejecutar_defectos(defectos=em.DEFECTOS[:1])
    assert r["resultado"] == vd.NO_DETECTADO and "se esperaba MP-06" in r["motivo"]


# --- Registro y verificador de punta a punta (con el doble) --------------------------------------------------------

def test_contrato_registro_saneado_y_verificable():
    texto = em.registro_de(resultados(), MATRIZ, HALLAZGOS, fecha=FECHA, modo="doble", motor="simulado")
    assert f"Huella de la matriz: {em.huella(MATRIZ)}" in texto
    assert "x" * 60 not in texto  # la pregunta de 500/501 caracteres no se copia entera
    assert "GEMINI" not in texto
    reg = vm.leer_registro(texto)
    assert [f.id for f in reg.filas] == [e["id"] for e in MATRIZ]
    assert reg.motor == "simulado" and reg.fecha == FECHA
    for control in (vm.mat3(MATRIZ, FICHA, reg), vm.mat4(MATRIZ, reg, None), vm.mat5(MATRIZ, HALLAZGOS, reg),
                    vm.mat6(reg, None)):
        assert control.estado == vm.PASA, control
