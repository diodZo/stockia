# Informe del Bloque 40 — Ejecución end-to-end con datos simulados

> Estado técnico: **BLOQUE_40_LISTO_PARA_REVISION**. La revisión cruzada humana del Bloque 34 y la verificación cruzada del Bloque 38 siguen **PENDIENTES**. El Gate 3 no está aprobado. MODO DEMO, sin Gemini ni datos reales.

## Punto de partida

- Commit base `cc86678` (Bloque 39), árbol limpio. Docker 28.3.2, Compose v2.38.2; puertos 8080 y 8099 libres. El contenedor ajeno `n8n` no se tocó.
- Pruebas heredadas antes de cambiar nada: pytest 633 aprobadas, 2 omitidas; unittest OK.

## Contrato real de la interfaz

No existe `GET /preguntar`. La interfaz expone `POST /api/consulta` con `{"pregunta": ...}`, reenvía a `POST http://api:8000/consulta` y devuelve **el mismo código y JSON de la API, sin envoltura**, con la cabecera `X-StockIA-Origen: api`. Sus respuestas propias llevan `{"origen": "interfaz", "codigo", "mensaje"}` (400 por código/SQL/comandos, por un cuerpo que no es objeto o por superar el límite de transporte; 502 si la API no responde). Por eso el ejecutor compara directamente el JSON por ambos destinos y usa la cabecera como prueba de que la respuesta pasó por la API.

## Escenarios

`escenarios.py`: 19 escenarios en 7 categorías, escritos antes de la primera ejecución a partir de la ficha (cantidades de la sección 4 y CA-01 a CA-19). No se modificaron después.

| Categoría | Escenarios |
|---|---|
| frecuente | F-01 (DEMO-001 por SKU), F-02 (por nombre) |
| variante | V-01 (minúsculas), V-02 (espacios), V-03 (descripción), V-04 (plural común "bujías") |
| compuesta | C-01 (dos SKU), C-02 (dos nombres): abstención, un producto por consulta |
| fuera de alcance | FA-01 (producto inexistente), FA-02 (compatibilidad, RF-05 no implementado) |
| sin mezcla | SM-01 (disco de freno), SM-02 (cámara de aire) |
| error esperado | E-01 (vacía), E-02 (501 caracteres), E-03 (tipo numérico): 422 |
| control | K-01 (DEMO-001 = 12), K-02 (DEMO-002 = 0, respondida), K-03 (DEMO-999), K-04 (filtros ambiguos, CA-12) |

## Resultados

| Momento | Interfaz | API directa |
|---|---|---|
| Línea base (2026-12-03 22:01) | 16 de 19, dos corridas idénticas | 18 de 19 |
| Final (2026-12-03 22:13) | 19 de 19, dos corridas idénticas (103 ms y 89 ms de peticiones) | 19 de 19 (50 ms), mismos datos |

Fallos, diagnóstico (todos de clase B, configuración) e iteraciones: [bitacora_ajustes.md](bitacora_ajustes.md). Resumen:

| Iteración | Palanca | Antes | Después | Decisión |
|---|---|---|---|---|
| 1 | Límite de longitud del proxy | 16 de 19 | 17 de 19 | conservar |
| 2 | Regla de tipo del proxy | 17 de 19 | 18 de 19 | conservar |
| 3 | Umbral `MIN_PALABRAS_DESCRIPCION` 2 -> 1 | 18 de 19 | 17 de 19 | descartar (FA-01 y FA-02 entregaban cantidades de otro producto) |
| 4 | Regla de coincidencia única completa | 18 de 19 | 19 de 19 | conservar |

Evidencias ejecutadas (sin preguntas ni trace_id): `docs/evidencias_b40/` (`linea_base_*.json`, `iteracion_1..4.json`, `iteracion_3_revertida.json`, `final_*.json`).

## Pruebas añadidas

- `tests/test_interfaz.py`: delegación de 501 caracteres a la API, límite de transporte, delegación de tipos no textuales (5 casos). `test_validacion_basica` se ajustó porque codificaba la regla cambiada (detalle en la bitácora).
- `tests/parciales/test_busqueda.py`: V-04 (bujías), controles de sobreajuste (FA-01, FA-02, CA-12), coincidencia única completa (espejos, baterías) y casos en que no aplica (solo números, empates). 216 pruebas parciales en total.
- `tests/test_verificar_ejecucion.py`: 41 pruebas negativas de `verificar_ejecucion.py` y `ejecutar_escenarios.py` sin Docker (los 18 casos exigidos).
- El catálogo de defectos del Bloque 39 se volvió a ejecutar tras el cambio de `servicio/logica.py`: 11 de 11 DETECTADOS; PAR-1 a PAR-5 PASA.

## EJE-1 a EJE-5

| Control | Resultado |
|---|---|
| EJE-1 | PASA: 19 escenarios, 7 categorías, expectativas coherentes con la ficha |
| EJE-2 | PASA: 4 iteraciones (3 conservadas, 1 descartada), encadenadas desde 16 de 19 y respaldadas por evidencia |
| EJE-3 | PASA: `/salud` de API e interfaz y la página por HTTP real |
| EJE-4 | PASA: 19 de 19 por la interfaz; el ejecutor no usa TestClient ni la lógica en proceso |
| EJE-5 | PASA: corridas idénticas, interfaz = API, bitácora final 19 de 19 = ejecución real |

## Riesgos y limitaciones

- La regla de coincidencia única amplía lo que se responde: una pregunta de una sola palabra que coincida con un único producto ahora obtiene su cantidad (por ejemplo, "¿Tienen espejos?" -> DEMO-009). Se limitó a coincidencias que explican toda la pregunta, con al menos una palabra no numérica y sin empates; los controles FA-01, FA-02 y CA-12 lo protegen, pero un inventario real con más productos podría requerir otra revisión.
- La interfaz reenvía ahora a la API valores no textuales y preguntas de hasta 10 000 caracteres (antes los cortaba en 500). La API los rechaza con 422; el límite de transporte acota el tamaño.
- Las preguntas compuestas y las de compatibilidad siguen en abstención (comportamiento esperado del alcance: RF-05 no está implementado).
- Las mediciones de tiempo son de un solo equipo (Windows 11, Docker Desktop) y solo cuentan el tiempo de las peticiones, no el arranque.
- 19 escenarios no agotan el lenguaje natural; las reglas son deterministas y sin IA.
