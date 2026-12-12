"""Pruebas parciales del generador de docs/api.md (Bloque 45).

Usan el OpenAPI REAL de servicio.main.app (su construcción no ejecuta peticiones) y respuestas SINTÉTICAS (dobles)
con la forma del contrato. Aquí no se ejecuta TestClient: en Windows su bucle de eventos crea un socketpair que el
aislamiento de tests/parciales bloquea. La ejecución real la cubren tests/test_api_md_ejecucion.py y
`generar_api_md.py --comprobar`.
"""

from __future__ import annotations

import copy
import dataclasses
import json

import pytest

import ejemplos_api as ea
import generar_api_md as g
from servicio import config
from servicio.main import app

TRACE_A = "0123456789abcdef0123456789abcdef"
TRACE_B = "fedcba9876543210fedcba9876543210"
RUTAS_DOC = ["/docs", "/docs/oauth2-redirect", "/openapi.json", "/redoc"]
SIMULADO = {"x-stockia-modo": "DEMO", "x-stockia-motor": "simulado", "content-type": "application/json"}
NINGUNO = {**SIMULADO, "x-stockia-motor": "ninguno"}
MOTOR_OK = {"solicitado": "simulado", "activo": "simulado", "respaldo_permitido": False, "respaldo_en_uso": False,
            "integracion_disponible": True}
MOTOR_NO = {"solicitado": "real", "activo": "ninguno", "respaldo_permitido": False, "respaldo_en_uso": False,
            "integracion_disponible": False}


def _consulta(trace, estado, producto, cantidad, fuente, respuesta="Texto de prueba."):
    return {"estado": estado, "trace_id": trace, "respuesta": respuesta, "producto": producto, "cantidad": cantidad,
            "fuente": fuente}


def _error_consulta(trace, campo, estado="error_validacion", codigo="entrada_invalida"):
    cuerpo = {**_consulta(trace, estado, None, None, None, "Petición inválida."), "codigo": codigo,
              "mensaje": "La petición no cumple el formato esperado."}
    if campo:
        cuerpo["campos"] = [{"campo": campo, "problema": "Problema fijo."}]
    return cuerpo


def cuerpos(trace=TRACE_A):
    f = ea.FUENTE
    return {
        "API-01": (200, {"estado": "ok", "servicio": "StockIA", "version": "0.2.0", "modo": "DEMO",
                         "entorno": "desarrollo", "modelo": "sin clave", "motor": MOTOR_OK}, SIMULADO),
        "API-02": (200, _consulta(trace, "respondida", {"sku": "DEMO-001", "nombre": "Filtro de aceite FA-150"}, 12, f),
                   SIMULADO),
        "API-03": (200, _consulta(trace, "respondida", {"sku": "DEMO-002", "nombre": "Pastillas"}, 0, f), SIMULADO),
        "API-04": (200, _consulta(trace, "abstencion", None, None, None), SIMULADO),
        "API-05": (422, _error_consulta(trace, "pregunta"), SIMULADO),
        "API-06": (200, {"sku": "DEMO-001", "nombre": "Filtro", "descripcion": "Filtro", "cantidad": 12, "fuente": f},
                   SIMULADO),
        "API-07": (404, {"codigo": "no_encontrado", "mensaje": "No existe."}, SIMULADO),
        "API-08": (422, {"codigo": "entrada_invalida", "mensaje": "Formato.", "campos": [{"campo": "sku",
                                                                                          "problema": "Formato."}]},
                   SIMULADO),
        "API-09": (422, _error_consulta(trace, "pregunta"), SIMULADO),
        "API-10": (503, {"codigo": "servicio_no_disponible", "mensaje": "No disponible.", "motor": MOTOR_NO}, NINGUNO),
        "API-11": (503, _error_consulta(trace, None, "no_disponible", "servicio_no_disponible"), NINGUNO),
        "API-12": (422, _error_consulta(trace, "cuerpo"), SIMULADO),
    }


def observaciones(trace=TRACE_A, cambios=None):
    datos = cuerpos(trace)
    for id_, funcion in (cambios or {}).items():
        datos[id_] = funcion(copy.deepcopy(datos[id_]))
    return {i: g.Observacion(e, dict(c), json.dumps(b, ensure_ascii=False)) for i, (e, b, c) in datos.items()}


@pytest.fixture
def esquema():
    return copy.deepcopy(app.openapi())


def generar(esquema, obs=None, ejemplos=ea.EJEMPLOS, sin_ejemplo=None):
    return g.generar(esquema, ejemplos, observaciones() if obs is None else obs,
                     ea.SIN_EJEMPLO if sin_ejemplo is None else sin_ejemplo, RUTAS_DOC)


def seccion(texto, titulo, hasta="\n## "):
    inicio = texto.index(titulo)
    fin = texto.find(hasta, inicio + len(titulo))
    return texto[inicio: fin if fin != -1 else len(texto)]


# --- Contrato ---------------------------------------------------------------------------------------------------------

def test_contrato_documento_completo_sin_problemas(esquema):
    r = generar(esquema)
    assert r.problemas == []
    for e in ea.EJEMPLOS:
        assert f"#### {e.id} — {e.titulo}" in r.texto


def test_contrato_operaciones_reales(esquema):
    ops = {o.clave for o in g.operaciones(esquema)}
    assert ops == {("GET", "/salud"), ("POST", "/consulta"), ("GET", "/productos/{sku}")}


def test_contrato_rutas_de_documentacion_separadas(esquema):
    r = generar(esquema)
    parte = seccion(r.texto, "## Rutas de documentación")
    assert "`/docs`" in parte and "`/openapi.json`" in parte
    assert "## `GET /docs`" not in r.texto


# --- 1-8: OpenAPI ----------------------------------------------------------------------------------------------------

def test_get_documentado(esquema):
    texto = generar(esquema).texto
    assert "## `GET /salud`" in texto and "## `GET /productos/{sku}`" in texto
    assert "curl.exe -s -i http://127.0.0.1:8000/productos/DEMO-001" in texto


def test_post_documentado(esquema):
    parte = seccion(generar(esquema).texto, "## `POST /consulta`")
    assert "Invoke-RestMethod -Method Post" in parte and "ConvertTo-Json" in parte
    assert "curl -s -i -X POST" in parte


def test_parametros_de_ruta(esquema):
    op = next(o for o in g.operaciones(esquema) if o.ruta == "/productos/{sku}")
    (ubicacion, campo), = op.parametros
    assert (ubicacion, campo.nombre, campo.requerido) == ("path", "sku", True)
    assert "| `sku` | path | texto | sí |" in generar(esquema).texto


def test_reglas_de_longitud(esquema):
    op = next(o for o in g.operaciones(esquema) if o.ruta == "/consulta")
    assert op.campos_cuerpo[0].reglas == "longitud 3–500"


def test_reglas_de_patron(esquema):
    op = next(o for o in g.operaciones(esquema) if o.ruta == "/productos/{sku}")
    assert "patrón `^[Dd][Ee][Mm][Oo]-\\d{3}$`" in op.parametros[0][1].reglas


def test_resolucion_de_ref(esquema):
    nombre, nodo = g.resolver_ref(esquema, "#/components/schemas/RespuestaConsulta")
    assert nombre == "RespuestaConsulta" and "cantidad" in nodo["properties"]
    campos = {c.nombre: c.tipo for c in g.campos_de(esquema, {"$ref": "#/components/schemas/RespuestaConsulta"})}
    assert campos["producto"] == "ProductoResumen | null"
    roto = copy.deepcopy(esquema)
    roto["paths"]["/consulta"]["post"]["responses"]["200"]["content"]["application/json"]["schema"] = {
        "$ref": "#/components/schemas/NoExiste"}
    r = generar(roto)
    assert any("referencia inexistente" in p for p in r.problemas)


def test_campos_json_obligatorios(esquema):
    op = next(o for o in g.operaciones(esquema) if o.ruta == "/consulta")
    assert op.cuerpo == "PeticionConsulta" and op.cuerpo_requerido and op.campos_cuerpo[0].requerido
    # Una respuesta real sin un campo obligatorio del esquema declarado es una discrepancia contrato/comportamiento.
    obs = observaciones(cambios={"API-06": lambda d: (d[0], {k: v for k, v in d[1].items() if k != "descripcion"},
                                                      d[2])})
    assert any("falta 'descripcion', obligatorio en ProductoDetalle" in p for p in generar(esquema, obs).problemas)


def test_agrupacion_por_operacion(esquema):
    texto = generar(esquema).texto
    productos = seccion(texto, "## `GET /productos/{sku}`")
    consulta = seccion(texto, "## `POST /consulta`")
    assert all(f"#### {i}" in productos for i in ("API-06", "API-07", "API-08"))
    assert "#### API-02" in consulta and "#### API-02" not in productos


# --- 9-14: vigencia y errores del generador ----------------------------------------------------------------------

def test_endpoint_nuevo_sin_ejemplo(esquema):
    esquema["paths"]["/pedidos"] = {"get": {"summary": "Nuevo", "responses": {"200": {"description": "ok"}}}}
    assert "GET /pedidos: operación sin ejemplo" in generar(esquema).problemas


def test_ejemplo_con_ruta_invalida(esquema):
    malo = dataclasses.replace(ea.EJEMPLOS[1], id="API-99", ruta="/consultas")
    obs = {**observaciones(), "API-99": observaciones()["API-02"]}
    r = generar(esquema, obs, ejemplos=(*ea.EJEMPLOS, malo))
    assert any("API-99: la ruta POST /consultas no corresponde" in p for p in r.problemas)


def test_documento_alterado_manualmente(esquema, tmp_path):
    texto = generar(esquema).texto
    ruta = tmp_path / "api.md"
    ruta.write_text(texto.replace('"cantidad": 12', '"cantidad": 13', 1), encoding="utf-8", newline="\n")
    motivo = g.comprobar_documento(ruta, texto)
    assert motivo and "editado a mano" in motivo and "cantidad" in motivo


def test_documento_desactualizado_por_cambio_del_servicio(esquema, tmp_path):
    ruta = tmp_path / "api.md"
    ruta.write_text(generar(esquema).texto, encoding="utf-8", newline="\n")
    cambiado = copy.deepcopy(esquema)
    cambiado["paths"]["/salud"]["get"]["summary"] = "Estado del servicio (cambiado)"
    assert g.comprobar_documento(ruta, generar(cambiado).texto) is not None
    assert g.comprobar_documento(tmp_path / "no_existe.md", "x").startswith("no existe")


def test_regeneracion_de_documento_vigente(esquema, tmp_path):
    ruta = tmp_path / "api.md"
    ruta.write_text(generar(esquema).texto, encoding="utf-8", newline="\n")
    assert g.comprobar_documento(ruta, generar(esquema).texto) is None


def test_respuesta_con_json_invalido(esquema):
    obs = observaciones()
    obs["API-02"] = g.Observacion(200, SIMULADO, "<html>no es json</html>")
    assert "API-02: la respuesta no es JSON válido" in generar(esquema, obs).problemas
    # La petición con JSON mal formado (API-12) sí está documentada con su 422.
    assert "$cuerpo = '{\"pregunta\": '" in generar(esquema).texto


# --- 15-22: normalización y contenido ------------------------------------------------------------------------------

def test_normalizacion_de_trace_id(esquema):
    texto = generar(esquema).texto
    assert TRACE_A not in texto and '"trace_id": "<trace-id>"' in texto


def test_normalizacion_estable_en_dos_ejecuciones(esquema):
    assert generar(esquema, observaciones(TRACE_A)).texto == generar(esquema, observaciones(TRACE_B)).texto


def test_preserva_producto_y_cantidad_reales():
    original = cuerpos()["API-02"][1]
    normalizado, cambios = g.normalizar(original)
    assert cambios == ["trace_id"]
    assert normalizado["producto"] == {"sku": "DEMO-001", "nombre": "Filtro de aceite FA-150"}
    assert normalizado["cantidad"] == 12 and normalizado["fuente"] == ea.FUENTE
    alterado = {**normalizado, "cantidad": 11}
    assert "API-02: la normalización alteró 'cantidad'" in g.comprobar_normalizacion("API-02", original, alterado,
                                                                                     cambios)


def test_cantidad_cero_preservada(esquema):
    normalizado, _ = g.normalizar(cuerpos()["API-03"][1])
    assert normalizado["cantidad"] == 0 and normalizado["cantidad"] is not None and type(normalizado["cantidad"]) is int
    assert '"cantidad": 0,' in seccion(generar(esquema).texto, "#### API-03", "\n#### ")
    # Un 0 convertido en null o en false no pasa la comprobación del ejemplo.
    for valor in (None, False):
        obs = observaciones(cambios={"API-03": lambda d, v=valor: (d[0], {**d[1], "cantidad": v}, d[2])})
        assert any("API-03: 'cantidad' vale" in p for p in generar(esquema, obs).problemas)


def test_abstencion_documentada(esquema):
    parte = seccion(generar(esquema).texto, "#### API-04", "\n#### ")
    assert '"estado": "abstencion"' in parte and '"cantidad": null' in parte and "**HTTP 200**" in parte


@pytest.mark.parametrize("codigo, ids", [(404, ["API-07"]), (422, ["API-05", "API-08", "API-09", "API-12"]),
                                         (503, ["API-10", "API-11"])])
def test_codigos_de_error_documentados(esquema, codigo, ids):
    texto = generar(esquema).texto
    for i in ids:
        assert f"**HTTP {codigo}**" in seccion(texto, f"#### {i}", "\n#### ")


def test_codigo_404_documentado(esquema):
    assert "| 404 | `RespuestaError` |" in generar(esquema).texto


def test_codigo_422_documentado(esquema):
    assert "| 422 | `ErrorConsulta` |" in generar(esquema).texto


def test_codigo_503_documentado(esquema):
    parte = seccion(generar(esquema).texto, "#### API-10", "\n#### ")
    assert "$env:MODELO = 'real'" in parte and "**HTTP 503**" in parte


# --- 23-26: seguridad, entorno, red y cobertura ------------------------------------------------------------------

def test_sin_filtracion_de_secretos(esquema):
    sintetica = "AIza" + "Q" * 35  # valor sintético construido en ejecución, no es una clave
    obs = observaciones(cambios={"API-02": lambda d: (d[0], {**d[1], "respuesta": f"clave {sintetica}"}, d[2])})
    r = generar(esquema, obs)
    assert any("API-02: la respuesta contiene datos con formato sensible" in p for p in r.problemas)
    assert sintetica not in "\n".join(r.problemas)


def test_entorno_restaurado(monkeypatch):
    monkeypatch.setenv("MODELO", "valor-previo")
    monkeypatch.setenv("GEMINI_API_KEY", "sintetica-b45-" + "z" * 20)
    with g.entorno_controlado({**g.ENTORNO_BASE, "MODELO": "real"}):
        assert config.modo_solicitado() == "real" and not config.modelo_configurado()
    assert config.modo_solicitado() == "invalido"  # vuelve el valor previo, que StockIA no reconoce
    assert config.modelo_configurado()
    with pytest.raises(RuntimeError):
        with g.entorno_controlado(g.ENTORNO_BASE):
            raise RuntimeError("falla dentro del bloque")
    assert config.modo_solicitado() == "invalido" and config.modelo_configurado()


def test_sin_red(esquema):
    # conftest.py bloquea socket y subprocess: la generación con respuestas ya obtenidas no los usa.
    assert generar(esquema).problemas == []


def test_ausencia_de_ejemplos_solamente_felices(esquema):
    felices = tuple(e for e in ea.EJEMPLOS if e.id not in ("API-07", "API-08"))
    r = generar(esquema, ejemplos=felices)
    assert "GET /productos/{sku}: solo tiene ejemplos con éxito; falta ilustrar un error" in r.problemas


# --- Fase 14: más defectos detectados ------------------------------------------------------------------------------

def test_ejemplo_ausente_por_operacion(esquema):
    sin_salud = tuple(e for e in ea.EJEMPLOS if e.ruta != "/salud")
    assert "GET /salud: operación sin ejemplo" in generar(esquema, ejemplos=sin_salud).problemas


def test_estado_declarado_sin_ejemplo_ni_razon(esquema):
    r = generar(esquema, sin_ejemplo={})
    assert "POST /consulta: el estado 500 no tiene ejemplo ni razón en SIN_EJEMPLO" in r.problemas
    falsa = {**ea.SIN_EJEMPLO, ("GET", "/salud", 418): "no existe"}
    assert "SIN_EJEMPLO: GET /salud 418 no está declarado en OpenAPI" in generar(esquema, sin_ejemplo=falsa).problemas


def test_respuesta_variable_sin_normalizar(esquema):
    obs = observaciones(cambios={"API-04": lambda d: (d[0], {**d[1], "respuesta": f"id {TRACE_B}"}, d[2])})
    assert "API-04: valor variable sin normalizar en 'respuesta'" in generar(esquema, obs).problemas


def test_cantidad_alterada(esquema):
    obs = observaciones(cambios={"API-02": lambda d: (d[0], {**d[1], "cantidad": 11}, d[2])})
    assert "API-02: 'cantidad' vale 11, se esperaba 12" in generar(esquema, obs).problemas


def test_estado_http_erroneo(esquema):
    obs = observaciones(cambios={"API-07": lambda d: (200, d[1], d[2])})
    assert "API-07: estado HTTP 200, se esperaba 404" in generar(esquema, obs).problemas
    obs = observaciones(cambios={"API-01": lambda d: (418, d[1], d[2])})
    assert "API-01: el estado 418 no está declarado en OpenAPI para GET /salud" in generar(esquema, obs).problemas


def test_eco_del_valor_enviado(esquema):
    obs = observaciones(cambios={"API-08": lambda d: (d[0], {**d[1], "mensaje": "DEMO-ABC no vale"}, d[2])})
    assert "API-08: la respuesta repite un valor enviado (eco)" in generar(esquema, obs).problemas


def test_cabecera_de_motor_incorrecta(esquema):
    obs = observaciones(cambios={"API-02": lambda d: (d[0], d[1], {**d[2], "x-stockia-motor": "respaldo"})})
    assert any("API-02: cabecera x-stockia-motor='respaldo'" in p for p in generar(esquema, obs).problemas)


def test_comandos_incompatibles_con_powershell():
    assert g.problemas_powershell("curl -s http://127.0.0.1:8000/salud")
    assert g.problemas_powershell("curl.exe -X POST http://x/consulta -d '{\"pregunta\":\"DEMO-001\"}'")
    assert g.problemas_powershell("curl.exe http://x \\")
    assert g.problemas_powershell("cd x && curl.exe http://x")
    for e in ea.EJEMPLOS:
        assert g.problemas_powershell(g.comando_powershell(e)) == [], e.id


def test_discrepancia_de_cabeceras_registrada(esquema):
    r = generar(esquema)
    assert any("`POST /consulta` responde la cabecera `x-stockia-motor`" in d for d in r.discrepancias)
    assert "## Discrepancias entre OpenAPI y el comportamiento observado" in r.texto


def test_ids_duplicados_o_mal_formados(esquema):
    dup = (*ea.EJEMPLOS, dataclasses.replace(ea.EJEMPLOS[0], id="API-01"),
           dataclasses.replace(ea.EJEMPLOS[0], id="X-1"))
    r = generar(esquema, ejemplos=dup)
    assert "API-01: ID duplicado" in r.problemas and "X-1: ID con formato inválido (API-NN)" in r.problemas
