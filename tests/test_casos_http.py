"""Pruebas pytest del Bloque 36: validación de entradas, errores HTTP y tabla CASOS.

Se ejecutan con:  .\\.venv\\Scripts\\python.exe -m pytest -q
Son funciones pytest (no unittest.TestCase): `unittest discover` importa este módulo pero no
las ejecuta; sin pytest instalado el módulo no define pruebas.

Usan solo datos ficticios (DEMO-001 a DEMO-020, DEMO-999) y TestClient, sin red, sin Uvicorn
y sin Gemini. Los "secretos" son valores sintéticos.
"""

from __future__ import annotations

import logging
import socket
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

try:
    import pytest
    from fastapi.testclient import TestClient
    from pydantic import ValidationError

    import casos as tabla
    import ficha_datos as fd
    import verificar_servicio as vs
    from servicio import logica
    from servicio.errores import MENSAJE_ERROR_INTERNO, MENSAJE_ENTRADA_INVALIDA
    from servicio.esquemas import (
        MAX_LARGO_PREGUNTA,
        MIN_LARGO_PREGUNTA,
        ErrorConsulta,
        PeticionConsulta,
        RespuestaConsulta,
        RespuestaError,
    )
    from servicio.main import app, obtener_servicio
except ModuleNotFoundError:  # pragma: no cover - sin pytest/FastAPI este módulo no define pruebas
    pytest = None

if pytest is not None:
    CAMPOS = {"estado", "trace_id", "respuesta", "producto", "cantidad", "fuente"}
    CAMPOS_ERROR = {"codigo", "mensaje", "campos"}
    CODIGOS = {404: "no_encontrado", 405: "metodo_no_permitido", 422: "entrada_invalida", 500: "error_interno",
               503: "servicio_no_disponible"}  # 503: Bloque 41, motor no disponible sin respaldo
    SECRETO = "clave-ficticia-de-prueba-sk-000"  # valor sintético, nunca una clave real
    MARCA = "valor-sintetico-privado"

    @pytest.fixture
    def cliente():
        app.dependency_overrides.clear()
        with TestClient(app, raise_server_exceptions=False) as c:
            yield c
        app.dependency_overrides.clear()

    # --- Tabla CASOS: cada caso es una prueba independiente ----------------------------

    @pytest.mark.parametrize("caso", tabla.CASOS, ids=[c["id"] for c in tabla.CASOS])
    def test_caso(cliente, caso):
        ok, estado, cuerpo = tabla.ejecutar_caso(cliente, caso)
        assert estado == caso["estado"], f"{caso['id']}: HTTP {estado}, se esperaba {caso['estado']}"
        assert ok, f"{caso['id']}: falta algún fragmento {caso['contiene']} en {cuerpo}"

    def test_tabla_cumple_cobertura_minima():
        rutas = tabla.rutas_de_openapi(app.openapi())
        assert tabla.verificar_cobertura(tabla.CASOS, rutas) == []
        validos = [c for c in tabla.CASOS if c["id"].startswith("V-")]
        invalidos = [c for c in tabla.CASOS if c["id"].startswith("I-")]
        assert len(validos) >= 4 and len(invalidos) >= 10

    def test_tabla_sin_peticiones_repetidas():
        firmas = [(c["metodo"], c["ruta"], repr(c.get("json")), c.get("contenido")) for c in tabla.CASOS]
        assert len(firmas) == len(set(firmas))

    def test_cobertura_detecta_faltantes():
        solo_validos = [c for c in tabla.CASOS if c["id"].startswith("V-")]
        problemas = tabla.verificar_cobertura(solo_validos, {"/salud": {"get"}})
        assert any("I-" in p for p in problemas) and any("404" in p for p in problemas)
        problemas = tabla.verificar_cobertura(tabla.CASOS, {"/nueva": {"get"}})
        assert problemas == ["sin caso válido para GET /nueva"]

    def test_ejecutar_caso_detecta_estado_y_fragmento_incorrectos(cliente):
        base = next(c for c in tabla.CASOS if c["id"] == "V-01")
        assert tabla.ejecutar_caso(cliente, {**base, "estado": 404})[0] is False
        ok, estado, cuerpo = tabla.ejecutar_caso(cliente, {**base, "contiene": '"estado":"caido"'})
        assert (ok, estado, cuerpo["estado"]) == (False, 200, "ok")

    # --- Validaciones Pydantic ---------------------------------------------------------

    def test_pregunta_normaliza_espacios_externos():
        assert PeticionConsulta(pregunta="  ¿Hay DEMO-001?  ").pregunta == "¿Hay DEMO-001?"

    @pytest.mark.parametrize("valor", ["", "   ", "\t\n ", "ab", "  ab  ", "x" * (MAX_LARGO_PREGUNTA + 1), 123, None])
    def test_pregunta_invalida_en_el_modelo(valor):
        with pytest.raises(ValidationError):
            PeticionConsulta(pregunta=valor)

    @pytest.mark.parametrize("valor", ["abc", "x" * MAX_LARGO_PREGUNTA, "  " + "x" * MAX_LARGO_PREGUNTA + "  "])
    def test_pregunta_en_los_limites(valor):
        assert MIN_LARGO_PREGUNTA <= len(PeticionConsulta(pregunta=valor).pregunta) <= MAX_LARGO_PREGUNTA

    def test_limites_no_contradicen_la_ficha():
        """CA-02 rechaza "" y CA-03 rechaza 501 caracteres; todas las preguntas de los CA siguen siendo válidas."""
        ficha = fd.leer_ficha()
        preguntas = [p for c in ficha.criterios for p in vs.RE_PREGUNTA.findall(c.texto) if p]
        assert len(preguntas) >= 10
        for p in preguntas:
            PeticionConsulta(pregunta=p)
        assert MAX_LARGO_PREGUNTA == 500

    def test_cuerpo_ausente_y_cuerpo_no_objeto(cliente):
        for kwargs in ({}, {"json": ["DEMO-001"]}, {"json": "DEMO-001"}):
            r = cliente.post("/consulta", **kwargs)
            assert r.status_code == 422, kwargs
            assert r.json()["campos"][0]["campo"] == "cuerpo"

    # --- Contrato común de errores --------------------------------------------------------

    @pytest.mark.parametrize("caso", [c for c in tabla.CASOS if c["id"].startswith("I-")],
                             ids=[c["id"] for c in tabla.CASOS if c["id"].startswith("I-")])
    def test_contrato_comun_de_error(cliente, caso):
        _, estado, cuerpo = tabla.ejecutar_caso(cliente, caso)
        assert cuerpo["codigo"] == CODIGOS[estado]
        assert isinstance(cuerpo["mensaje"], str) and cuerpo["mensaje"]
        assert not {"detail", "input", "ctx", "url", "msg"} & set(cuerpo)
        if estado == 422:
            assert cuerpo["campos"] and all(set(c) == {"campo", "problema"} for c in cuerpo["campos"])
            assert cuerpo["mensaje"] == MENSAJE_ENTRADA_INVALIDA
        else:
            assert "campos" not in cuerpo
        if caso["ruta"] == "/consulta" and caso["metodo"] == "POST":
            assert set(cuerpo) == CAMPOS | CAMPOS_ERROR
            ErrorConsulta.model_validate(cuerpo)
            RespuestaConsulta.model_validate(cuerpo)  # compatible con el contrato de la ficha
            assert (cuerpo["estado"], cuerpo["cantidad"], cuerpo["producto"], cuerpo["fuente"]) == (
                "error_validacion", None, None, None)
            assert cuerpo["trace_id"]
        else:
            assert set(cuerpo) <= CAMPOS_ERROR
            RespuestaError.model_validate(cuerpo)

    def test_405_indica_metodos_permitidos(cliente):
        r = cliente.get("/consulta")
        assert r.status_code == 405 and r.headers["allow"] == "POST"
        assert cliente.delete("/productos/DEMO-001").status_code == 405

    def test_errores_no_repiten_lo_recibido(cliente):
        respuestas = [
            cliente.post("/consulta", json={"pregunta": MARCA * 40}),           # demasiado larga
            cliente.post("/consulta", json={"pregunta": [MARCA]}),              # tipo incorrecto
            cliente.post("/consulta", json={MARCA: "DEMO-001"}),                # campo desconocido, falta pregunta
            cliente.post("/consulta", content=f'{{"pregunta": "{MARCA}'.encode(),
                         headers={"Content-Type": "application/json"}),        # JSON malformado
            cliente.get(f"/productos/DEMO-{MARCA}"),                            # patrón incorrecto
            cliente.get(f"/{MARCA}"),                                           # ruta inexistente
        ]
        for r in respuestas:
            assert r.status_code in (404, 422), r.status_code
            assert MARCA not in r.text
            assert "Traceback" not in r.text and ".py" not in r.text

    # --- 404 frente a 422 frente a 200 -----------------------------------------------------

    @pytest.mark.parametrize("sku,estado", [
        ("DEMO-ABC", 422), ("DEMO-12", 422), ("DEMO-0001", 422), ("XYZ-001", 422),
        ("DEMO-999", 404), ("DEMO-000", 404),
        ("DEMO-002", 200), ("demo-002", 200),
    ])
    def test_sku_mal_formado_inexistente_o_existente(cliente, sku, estado):
        r = cliente.get(f"/productos/{sku}")
        assert r.status_code == estado
        if estado == 200:
            assert (r.json()["sku"], r.json()["cantidad"]) == ("DEMO-002", 0)
        else:
            assert r.json()["codigo"] == CODIGOS[estado]

    def test_logica_no_decide_codigos_http(cliente):
        """La lógica devuelve None para un SKU inexistente; el 404 lo decide la capa HTTP."""
        assert logica.crear_servicio_demo().obtener_producto("DEMO-999") is None
        assert cliente.get("/productos/DEMO-999").status_code == 404

    # --- Abstención y cantidad cero se conservan ---------------------------------------

    @pytest.mark.parametrize("pregunta", ["¿Tienen repuestos?", "¿Cuántos filtros hay?",
                                          "¿Cuántas unidades hay del SKU DEMO-999?"])
    def test_abstencion_sigue_siendo_200(cliente, pregunta):
        r = cliente.post("/consulta", json={"pregunta": pregunta})
        assert r.status_code == 200
        b = r.json()
        assert set(b) == CAMPOS  # el contrato de éxito no gana campos de error
        assert (b["estado"], b["producto"], b["cantidad"], b["fuente"]) == ("abstencion", None, None, None)

    def test_cantidad_cero_se_conserva(cliente):
        b = cliente.post("/consulta", json={"pregunta": "¿Hay stock del SKU DEMO-002?"}).json()
        assert (b["estado"], b["cantidad"]) == ("respondida", 0)
        assert cliente.get("/productos/DEMO-002").json()["cantidad"] == 0

    # --- Error interno genérico -----------------------------------------------------------

    def _dependencia_rota():
        raise RuntimeError(f"fallo de prueba con {SECRETO} en C:/interno/config.py")

    @pytest.mark.parametrize("metodo,ruta,kwargs", [
        ("GET", "/productos/DEMO-001", {}),
        ("POST", "/consulta", {"json": {"pregunta": "¿Cuántas unidades hay del SKU DEMO-001?"}}),
    ])
    def test_error_interno_por_dependencia_es_generico(cliente, caplog, metodo, ruta, kwargs):
        app.dependency_overrides[obtener_servicio] = _dependencia_rota
        with caplog.at_level(logging.INFO, logger="stockia"):
            r = cliente.request(metodo, ruta, **kwargs)
        assert r.status_code == 500
        b = r.json()
        assert (b["codigo"], b["mensaje"]) == ("error_interno", MENSAJE_ERROR_INTERNO)
        assert SECRETO not in r.text and "RuntimeError" not in r.text and "config.py" not in r.text
        if ruta == "/consulta":
            assert set(b) == CAMPOS | {"codigo", "mensaje"}
            assert (b["estado"], b["cantidad"]) == ("error_interno", None) and b["trace_id"]
        else:
            assert b == {"codigo": "error_interno", "mensaje": MENSAJE_ERROR_INTERNO}
        registros = [r.getMessage() for r in caplog.records if r.name.startswith("stockia")]
        assert any("estado=error_interno tipo=RuntimeError" in l for l in registros)
        assert not any(SECRETO in l for l in registros)  # logger de StockIA; ver riesgo residual de Uvicorn

    def test_error_interno_dentro_de_la_logica(cliente):
        class Roto:
            def consultar(self, pregunta, trace_id=None):
                raise ValueError(SECRETO)

        app.dependency_overrides[obtener_servicio] = lambda: Roto()
        r = cliente.post("/consulta", json={"pregunta": "¿Cuántas unidades hay del SKU DEMO-001?"})
        assert r.status_code == 500 and r.json()["codigo"] == "error_interno"
        assert SECRETO not in r.text

    # --- OpenAPI ---------------------------------------------------------------------------

    def _ref(respuesta):
        return respuesta["content"]["application/json"]["schema"]["$ref"].rsplit("/", 1)[-1]

    def test_openapi_documenta_solo_errores_reales(cliente):
        esquema = cliente.get("/openapi.json").json()
        rutas = esquema["paths"]
        # Bloque 41: 503 documentado en las tres rutas (motor solicitado no disponible, sin respaldo).
        assert set(rutas["/salud"]["get"]["responses"]) == {"200", "503"}
        assert set(rutas["/consulta"]["post"]["responses"]) == {"200", "422", "500", "503"}
        assert set(rutas["/productos/{sku}"]["get"]["responses"]) == {"200", "404", "422", "500", "503"}
        assert _ref(rutas["/salud"]["get"]["responses"]["503"]) == "ErrorSalud"
        consulta = rutas["/consulta"]["post"]["responses"]
        assert _ref(consulta["200"]) == "RespuestaConsulta"
        assert _ref(consulta["422"]) == _ref(consulta["500"]) == _ref(consulta["503"]) == "ErrorConsulta"
        producto = rutas["/productos/{sku}"]["get"]["responses"]
        assert {_ref(producto[c]) for c in ("404", "422", "500", "503")} == {"RespuestaError"}
        assert "HTTPValidationError" not in esquema["components"]["schemas"]

    def test_openapi_esquemas_de_error_reconocibles(cliente):
        esquemas = cliente.get("/openapi.json").json()["components"]["schemas"]
        error = esquemas["RespuestaError"]
        assert set(error["properties"]) == CAMPOS_ERROR and set(error["required"]) == {"codigo", "mensaje"}
        assert set(error["properties"]["codigo"]["enum"]) == set(CODIGOS.values())
        assert set(esquemas["CampoInvalido"]["properties"]) == {"campo", "problema"}
        consulta = esquemas["ErrorConsulta"]
        assert set(consulta["properties"]) == CAMPOS | CAMPOS_ERROR
        assert "campos" not in consulta["required"]

    def test_openapi_documenta_patron_sku_y_limites(cliente):
        esquema = cliente.get("/openapi.json").json()
        param = esquema["paths"]["/productos/{sku}"]["get"]["parameters"][0]
        assert param["name"] == "sku" and param["schema"]["pattern"]
        pregunta = esquema["components"]["schemas"]["PeticionConsulta"]["properties"]["pregunta"]
        assert (pregunta["minLength"], pregunta["maxLength"]) == (MIN_LARGO_PREGUNTA, MAX_LARGO_PREGUNTA)

    # --- Sin Gemini ni red -----------------------------------------------------------------

    def test_casos_sin_red_ni_gemini(cliente, monkeypatch):
        def bloqueado(*a, **k):
            raise AssertionError("intento de conexión de red")

        monkeypatch.setenv("GEMINI_API_KEY", SECRETO)
        monkeypatch.setattr(socket.socket, "connect", bloqueado)
        monkeypatch.setattr(socket, "create_connection", bloqueado)
        monkeypatch.setattr(socket, "getaddrinfo", bloqueado)
        for caso in tabla.CASOS:
            assert tabla.ejecutar_caso(cliente, caso)[0], caso["id"]
        assert not [m for m in sys.modules if m.startswith(("google.generativeai", "google.genai"))]
        for archivo in (RAIZ / "servicio").glob("*.py"):
            texto = archivo.read_text(encoding="utf-8").casefold()
            assert "import google" not in texto and "generativelanguage" not in texto, archivo.name

    # --- Regresión de CA-01 a CA-19 según su hito real ----------------------------------

    @pytest.fixture(scope="module")
    def verificacion():
        app.dependency_overrides.clear()
        return vs.ejecutar(app, fd.leer_ficha())

    def test_parte_a_sin_fallos(verificacion):
        a, _ = verificacion
        assert [(r.id, r.evidencia) for r in a if r.estado != vs.PASA] == []

    @pytest.mark.parametrize("ca", [f"CA-{n:02d}" for n in range(1, 20)])
    def test_criterio_segun_su_hito(verificacion, ca):
        """Solo H1 (CA-01, 02, 03, 18, 19) puede figurar como PASA; el resto sigue PENDIENTE."""
        _, b = verificacion
        r = {x.id: x for x in b}[ca]
        esperado = vs.PASA if ca in {"CA-01", "CA-02", "CA-03", "CA-18", "CA-19"} else vs.PENDIENTE
        assert r.estado == esperado, r.evidencia
