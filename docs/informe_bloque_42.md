# Informe del Bloque 42 — Matriz de pruebas con escenarios válidos, inválidos y de borde

> Estado: **BLOQUE_42_LISTO_PARA_REVISION** (pendiente de commit). El Gate 3 no está aprobado. MODO DEMO: sin Gemini, sin datos reales y sin Docker en la matriz estándar.

## Punto de partida

- Commit `6b292cb` (registro definitivo del Bloque 41) con el árbol limpio. Los Bloques 40 y 41 están versionados.
- Pytest antes de cambiar nada: 763 aprobadas y 3 omitidas.

## Requerimientos protegidos

La ficha clasifica como imprescindibles RF-01 a RF-04. RF-05 y RF-06 son deseables, y RF-07 y RF-08 quedan fuera de alcance. La matriz cita solo identificadores reales: RF-01 a RF-04, RNF-05 y 11 de los 19 CA. Los CA que una petición de la matriz no puede demostrar (CA-10, CA-14 a CA-18) se remiten a su verificador en [matriz_pruebas.md](matriz_pruebas.md).

**Cobertura no es cumplimiento.** Los 12 escenarios pasan, pero los hitos de RF-02 (H2), RF-03 (H3) y RF-04 (H4) siguen **PENDIENTES** según `verificar_servicio.py`. La matriz aporta evidencia del comportamiento DEMO y no cierra esos hitos. RF-03 se ejerce con el conector simulado en memoria, no con el SQLite de la ficha.

## Escenarios

| ID | Tipo | Qué protege | Cubre |
|---|---|---|---|
| MP-01 | válido | DEMO-001: cantidad 12, nombre, fuente y `trace_id` | RF-01, RF-03, RF-04, RNF-05, CA-01, CA-08 |
| MP-02 | válido | DEMO-002: cantidad 0 exacta, ni null ni abstención | RF-03, RF-04, CA-09 |
| MP-03 | inválido | cuerpo sin `pregunta` (cuerpo de CA-03): 422 que nombra el campo y no repite lo recibido | RF-01, CA-03, CA-19 |
| MP-04 | inválido | `GET /productos/DEMO-ABC`: 422 estructurado sobre `sku` | RF-02 |
| MP-05 | borde | DEMO-999 (formato válido e inexistente): abstención sin otro producto | RF-02, RF-04, CA-07, CA-13, CA-19 |
| MP-06 | borde | 501 caracteres con un SKU válido: se rechaza | RF-01, CA-03, CA-19 |
| MP-07 | borde | 500 caracteres exactos: se responde DEMO-001 con 12 | RF-01, RF-03, CA-08 |
| MP-08 | inválido | solo espacios: vacía tras normalizar, 422 | RF-01, CA-02, CA-19 |
| MP-09 | borde | ambigua (DEMO-001 y DEMO-005): abstención sin la cantidad de ninguno | RF-02, RF-04, CA-12, CA-13 |
| MP-10 | válido | identificación solo por descripción | RF-02, RF-03, CA-05 |
| MP-11 | válido | identificación por nombre completo | RF-02, CA-06 |
| MP-12 | válido | pregunta válida sin información: abstención 200, no error | RF-04, RNF-05, CA-12, CA-13 |

Ajustes respecto a la propuesta de la misión:

- **MP-03** usa el cuerpo de CA-03 (`{"texto": "DEMO-001"}`) en lugar de `{}`, para comprobar además que el valor recibido no se refleja.
- **MP-05** usa `POST /consulta` (CA-07: abstención 200) en lugar de `GET /productos/DEMO-999` (404), porque ese es el contrato que fija la ficha.
- **MP-11** prueba la búsqueda por nombre (CA-06) y no la normalización de mayúsculas o tildes, porque la ficha no la promete.
- **MP-04** cubre una extensión técnica sin CA propio. Se mantiene porque protege la validación de la búsqueda por SKU (RF-02).

## Ejecución

- **Primera ejecución** (antes de cualquier ajuste, [evidencias_b42/primera_ejecucion.json](evidencias_b42/primera_ejecucion.json)): 12 de 12 PASA, sin fallas que clasificar. No se modificó ningún esperado.
- **Huella de la matriz:** `8ac8179d3cd5`.
- **Modo HTTP** (`--url`): Docker Desktop no estaba en marcha. Los 12 escenarios quedaron clasificados como **entorno**, con código 2 y ninguno aprobado ([evidencias_b42/ejecucion_http_sin_servicio.json](evidencias_b42/ejecucion_http_sin_servicio.json)). No hubo ejecución HTTP evaluable contra un servidor real.

## Defectos intencionales

Cada defecto se aplicó en una copia temporal mediante `verificar_defectos.mutar`, comprobando el original por hash ([evidencias_b42/defectos_matriz.json](evidencias_b42/defectos_matriz.json)):

| Defecto | Mutación | Resultado | Escenarios que fallan |
|---|---|---|---|
| A | `MAX_LARGO_PREGUNTA` de 500 a 501 | DETECTADO | MP-06 |
| B | `strip_whitespace=False` | DETECTADO | MP-08 |
| C | cantidad 0 convertida en null | DETECTADO | MP-02 |
| D | fuente de la cantidad cambiada | DETECTADO | MP-01, MP-02, MP-07, MP-10, MP-11 |

En los cuatro casos se ejecutaron 14 pruebas antes y después de la mutación, sin errores de importación, y el original quedó intacto. El defecto B lo detectó MP-08 desde la matriz inicial: ese hueco ya estaba cubierto, así que no se fabricó ninguna falla ni se añadió ningún escenario.

## Controles y pruebas

- **`verificar_matriz.py`:** MAT-1 a MAT-6 PASAN.
- **`tests/parciales/test_matriz.py`:** 44 pruebas con dobles, sin red, procesos ni TestClient. Cubren los 23 puntos de la fase 11 y las regresiones negativas de la fase 12.
- **`tests/test_matriz_ejecucion.py`:** la matriz en proceso, una prueba por escenario.
- **`tests/test_matriz_defectos.py`:** las mutaciones reales, el diagnóstico, el verificador y el modo HTTP sin servidor.
- **Diagnóstico:** `diagnostico.py --matriz MP-NN` reutiliza la herramienta del Bloque 39 en lugar de crear un `mirar.py` paralelo.

## Pendientes y riesgos

- **Registro del Bloque 41:** `docs/registro_ejecucion.md` queda ligado a `50605c1`. Tras el commit de este bloque, REG-3 lo marcará desactualizado. Renovarlo exige Docker y `registrar_ejecucion.py`; no se regeneró automáticamente.
- **SEC-5:** no se ejecutó en esta validación, porque necesita una imagen Docker.
- **Hitos y criterios abiertos:** H2 a H4 siguen pendientes, CA-17 no tiene verificador automático y el modelo real no está integrado.
- **Revisiones humanas:** siguen pendientes la del Bloque 34 y la verificación cruzada del Bloque 38.
- **Riesgo residual:** las trazas de Uvicorn en errores 500 siguen sin resolver.
