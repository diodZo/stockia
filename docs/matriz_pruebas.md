# Matriz de pruebas — StockIA (Bloque 42)

> Registro generado por `ejecutar_matriz.py --escribir` a partir de la última ejecución real. No editar a mano:
> `verificar_matriz.py` compara la huella y los resultados con una nueva ejecución. MODO DEMO, datos ficticios.

- Fecha de ejecución: 2026-12-07T20:03:38-03:00
- Huella de la matriz: 8ac8179d3cd5
- Modo: en proceso (TestClient; MODELO=simulado, PERMITIR_RESPALDO=0, sin GEMINI_API_KEY)
- Motor activo (/salud): simulado
- Escenarios: 12 · PASA 12 · FALLA 0
- Tipos: valido 5 · invalido 3 · borde 4
- Estado: todos los escenarios PASAN

## Escenarios

| ID | Tipo | Escenario | Petición | Esperado | Cubre | Resultado | HTTP | Duración (ms) | Motivos de falla | Hallazgo | Decisión |
|---|---|---|---|---|---|---|---|---|---|---|---|
| MP-01 | valido | Producto existente por SKU: cantidad, nombre y fuente exactos con los 6 campos | POST /consulta · «¿Cuántas unidades hay del SKU DEMO-001?» (39 car.) | HTTP 200 · respondida · producto DEMO-001 · cantidad 12 · fuente inventario_simulado | RF-01, RF-03, RF-04, RNF-05, CA-01, CA-08 | PASA | 200 | 6.5 | — | — | — |
| MP-02 | valido | Producto agotado: cantidad 0 exacta (ni null ni abstención) | POST /consulta · «¿Hay stock del SKU DEMO-002?» (28 car.) | HTTP 200 · respondida · producto DEMO-002 · cantidad 0 · fuente inventario_simulado | RF-03, RF-04, CA-09 | PASA | 200 | 4.4 | — | — | — |
| MP-03 | invalido | Cuerpo sin el campo obligatorio 'pregunta': 422 que nombra el campo y no repite lo recibido | POST /consulta · cuerpo sin 'pregunta' (claves: texto) | HTTP 422 · error_validacion · codigo entrada_invalida · producto null · cantidad null · fuente null · campo pregunta | RF-01, CA-03, CA-19 | PASA | 422 | 5.9 | — | — | — |
| MP-04 | invalido | SKU mal formado en la búsqueda por SKU: 422 estructurado sobre el campo sku | GET /productos/DEMO-ABC | HTTP 422 · codigo entrada_invalida · campo sku | RF-02 | PASA | 422 | 4.5 | — | — | — |
| MP-05 | borde | SKU con formato válido pero inexistente (DEMO-999): abstención, nunca otro producto | POST /consulta · «¿Cuántas unidades hay del SKU DEMO-999?» (39 car.) | HTTP 200 · abstencion · producto null · cantidad null · fuente null · sin cantidades inventadas | RF-02, RF-04, CA-07, CA-13, CA-19 | PASA | 200 | 4.0 | — | — | — |
| MP-06 | borde | Pregunta de 501 caracteres (uno sobre el máximo) con un SKU válido: se rechaza | POST /consulta · «¿Cuántas unidades hay del SKU DEMO-001? xxxxxxxx…» (501 car.) | HTTP 422 · error_validacion · codigo entrada_invalida · producto null · cantidad null · fuente null · campo pregunta | RF-01, CA-03, CA-19 | PASA | 422 | 4.6 | — | — | — |
| MP-07 | borde | Pregunta de exactamente 500 caracteres: supera la validación y se responde | POST /consulta · «¿Cuántas unidades hay del SKU DEMO-001? xxxxxxxx…» (500 car.) | HTTP 200 · respondida · producto DEMO-001 · cantidad 12 · fuente inventario_simulado | RF-01, RF-03, CA-08 | PASA | 200 | 6.3 | — | — | — |
| MP-08 | invalido | Pregunta formada solo por espacios: equivale a vacía tras normalizar y se rechaza | POST /consulta · pregunta de 5 espacios | HTTP 422 · error_validacion · codigo entrada_invalida · producto null · cantidad null · fuente null · campo pregunta | RF-01, CA-02, CA-19 | PASA | 422 | 3.7 | — | — | — |
| MP-09 | borde | Consulta ambigua (coincide con DEMO-001 y DEMO-005): abstención sin la cantidad de ninguno | POST /consulta · «¿Cuántos filtros hay?» (21 car.) | HTTP 200 · abstencion · producto null · cantidad null · fuente null · sin cantidades inventadas | RF-02, RF-04, CA-12, CA-13 | PASA | 200 | 5.4 | — | — | — |
| MP-10 | valido | Producto identificado solo por su descripción (sin SKU ni nombre) | POST /consulta · «¿Tienen una cadena reforzada de 120 eslabones?» (46 car.) | HTTP 200 · respondida · producto DEMO-003 · cantidad 5 · fuente inventario_simulado | RF-02, RF-03, CA-05 | PASA | 200 | 17.6 | — | — | — |
| MP-11 | valido | Producto identificado por su nombre completo | POST /consulta · «¿Cuántas unidades quedan de Filtro de aceite FA-…» (52 car.) | HTTP 200 · respondida · producto DEMO-001 · cantidad 12 · fuente inventario_simulado | RF-02, CA-06 | PASA | 200 | 9.0 | — | — | — |
| MP-12 | valido | Pregunta bien formada sin información en el inventario: abstención 200, no error | POST /consulta · «¿Tienen repuestos?» (18 car.) | HTTP 200 · abstencion · producto null · cantidad null · fuente null · sin cantidades inventadas | RF-04, RNF-05, CA-12, CA-13 | PASA | 200 | 5.6 | — | — | — |

## Hallazgos

Sin hallazgos registrados.

## Cobertura

| Referencia | Escenarios | PASA | Cumplimiento según hitos de la ficha |
|---|---|---|---|
| RF-01 | MP-01, MP-03, MP-06, MP-07, MP-08 | 5 de 5 | verificado (H1) |
| RF-02 | MP-04, MP-05, MP-09, MP-10, MP-11 | 5 de 5 | PENDIENTE (H2) |
| RF-03 | MP-01, MP-02, MP-07, MP-10 | 4 de 4 | PENDIENTE (H3) |
| RF-04 | MP-01, MP-02, MP-05, MP-09, MP-12 | 5 de 5 | PENDIENTE (H4) |
| RNF-05 | MP-01, MP-12 | 2 de 2 | verificado (H1) |
| CA-01 | MP-01 | 1 de 1 | — |
| CA-02 | MP-08 | 1 de 1 | — |
| CA-03 | MP-03, MP-06 | 2 de 2 | — |
| CA-05 | MP-10 | 1 de 1 | — |
| CA-06 | MP-11 | 1 de 1 | — |
| CA-07 | MP-05 | 1 de 1 | — |
| CA-08 | MP-01, MP-07 | 2 de 2 | — |
| CA-09 | MP-02 | 1 de 1 | — |
| CA-12 | MP-09, MP-12 | 2 de 2 | — |
| CA-13 | MP-05, MP-09, MP-12 | 3 de 3 | — |
| CA-19 | MP-03, MP-05, MP-06, MP-08 | 4 de 4 | — |

**Cobertura no es cumplimiento.** Un escenario PASA demuestra que el comportamiento DEMO cumple el contrato esperado. El requerimiento solo se da por cumplido cuando su hito de la ficha está cerrado: hoy `verificar_servicio.py` evalúa H1, y H2 a H4 siguen PENDIENTES (fuente persistente, conector y Gemini).

RF-03 se ejerce con el conector de solo lectura **simulado** (`inventario_simulado`, en memoria). El conector SQLite descrito en la sección 3 de la ficha no está implementado: la matriz demuestra el contrato de cantidades y fuente, no el acceso a un origen persistente.

Criterios que no se demuestran con una petición de la matriz y su verificador:

- CA-10: inventario sin cambios tras 20 consultas y OpenAPI sin PUT/PATCH/DELETE: verificar_servicio.py (ca_10) y tests/test_servicio.py (test_solo_lectura)
- CA-14: tiempo de 10 consultas secuenciales: verificar_servicio.py (ca_14)
- CA-15: 20 consultas DEMO-001 a DEMO-020: verificar_servicio.py (ca_15)
- CA-16: logs sin clave ni preguntas: verificar_servicio.py (ca_16) y tests/test_servicio.py (test_logs_sin_pregunta)
- CA-17: instalación limpia cronometrada siguiendo el README: sin verificador automático (comprobación manual pendiente)
- CA-18: 20 trace_id distintos: verificar_servicio.py (ca_18) y tests/test_casos_http.py

## Defectos intencionales

Evidencia `docs/evidencias_b42/defectos_matriz.json` del 2026-12-07T19:49:40-03:00 con la huella 8ac8179d3cd5 (vigente).

| Defecto | Mutación | Esperado | Resultado | Escenarios que fallan | Original intacto |
|---|---|---|---|---|---|
| DEF-A | límite de longitud 500 -> 501 | MP-06 | DETECTADO | MP-06 | sí |
| DEF-B | sin recorte de espacios en la pregunta | MP-08 | DETECTADO | MP-08 | sí |
| DEF-C | cantidad 0 convertida en null | MP-02 | DETECTADO | MP-02 | sí |
| DEF-D | fuente de la cantidad cambiada | MP-01, MP-02 | DETECTADO | MP-01, MP-02, MP-07, MP-10, MP-11 | sí |

La matriz estándar se ejecuta con `MODELO=simulado` y `PERMITIR_RESPALDO=0`. El 503 deliberado del Bloque 41 (motor real sin respaldo) se prueba en `tests/parciales/test_respaldo.py` y `tests/test_respaldo_http.py`, no aquí (MAT-6).
