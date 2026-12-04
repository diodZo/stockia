# Bitácora de ajustes — StockIA (Bloque 40)

Ejecución end-to-end con datos simulados (MODO DEMO, sin Gemini). Cada iteración cambia **una sola palanca**, se prueba primero con una prueba de componente que falla por la causa esperada, se reconstruye solo el contenedor afectado y se ejecutan **todos** los escenarios por la interfaz (`ejecutar_escenarios.py`: httpx2 → interfaz `127.0.0.1:8080/api/consulta` → proxy → `http://api:8000/consulta` → lógica DEMO).

## Línea base

- Fecha: 2026-12-03 22:01 (-03:00). Commit base: `cc86678` (Bloque 39).
- Servicios: `stockia-api-1` y `stockia-interfaz-1` `healthy`; `/salud` de ambos respondió 200 por HTTP real.
- Pruebas heredadas antes de cambiar nada: pytest 633 aprobadas, 2 omitidas; unittest OK.
- Conjunto de evaluación: 19 escenarios de `escenarios.py`, escritos **antes** de la primera ejecución a partir de la ficha aprobada. No se modificaron después.
- Resultado por la interfaz: **16 de 19**, igual en dos corridas (≈100 ms de peticiones por corrida). Por la API directa: 18 de 19. Evidencia: `docs/evidencias_b40/linea_base_interfaz.json` y `linea_base_api.json`.

## Fallos encontrados y diagnóstico

| Escenario | Síntoma | Interfaz / API | Evidencia | Clase | Causa |
|---|---|---|---|---|---|
| E-02 (501 caracteres) | HTTP 400 `entrada_rechazada` en vez de 422 (CA-03) | 400 / **422** | respuesta con `origen: interfaz` en 1,8 ms, sin cabecera `X-StockIA-Origen`: la API no llegó a recibirla | B. Configuración | el proxy tenía un límite propio de 500 caracteres que duplicaba la validación de la API con otro código |
| E-03 (pregunta numérica) | HTTP 400 en vez de 422 (contrato del Bloque 36, caso I-04) | 400 / **422** | igual que E-02 | B. Configuración | regla de tipo propia del proxy |
| V-04 ("¿Cuántas bujías hay?") | abstención en vez de DEMO-004 con 40 unidades | abstención / abstención | `diagnostico.py`: búsqueda `tipo 'ambigua', 1 candidatos`, todos los contratos cumplen; pares y cadena 67/67 | B. Configuración | `MIN_PALABRAS_DESCRIPCION = 2` califica de "ambigua" una coincidencia única |

Ningún fallo era de clase A (todos los componentes cumplían su contrato) ni de clase C (las expectativas salen de CA-03, del contrato HTTP del Bloque 36 y de la tabla de la ficha). El 400 de la interfaz estaba descrito en el README del Bloque 38, pero no en el contrato aprobado de la ficha. Se privilegió CA-03.

## Iteraciones

| Iteración | Qué falló | Palanca | Cambio | Antes | Después | Decisión |
|---|---|---|---|---|---|---|
| 1 | E-02: 501 caracteres devolvía 400 de la interfaz en vez de 422 (CA-03) | Límite de longitud del proxy (`MAX_LARGO`) | `MAX_LARGO` 500 -> 10 000 como límite de transporte; la longitud válida (3-500) la decide la API | 16 de 19 | 17 de 19 | conservar |
| 2 | E-03: pregunta numérica devolvía 400 de la interfaz en vez de 422 | Regla de tipo del proxy | una `pregunta` ausente o no textual se reenvía a la API (con el mismo límite de transporte) | 17 de 19 | 18 de 19 | conservar |
| 3 | V-04: "¿Cuántas bujías hay?" -> abstención | Umbral `MIN_PALABRAS_DESCRIPCION` | 2 -> 1 coincidencias mínimas | 18 de 19 | 17 de 19 | descartar |
| 4 | V-04: "¿Cuántas bujías hay?" -> abstención | Regla de coincidencia única en `identificar` | identificar con menos de 2 coincidencias solo si el producto es el único mejor y cubre todas las palabras clave (al menos una no numérica) | 18 de 19 | 19 de 19 | conservar |

Evidencia de cada fila: `docs/evidencias_b40/iteracion_<n>.json`. `verificar_ejecucion.py` (EJE-2) comprueba que el "Después" de cada fila coincide con su evidencia y que cada "Antes" es el estado vigente tras la iteración anterior.

### Iteración 1 — conservada

- Hipótesis: si el proxy no rechaza por su cuenta lo que la API ya valida, el usuario recibe el 422 del contrato.
- Prueba añadida primero (falló con `400 != 422`): `tests/test_interfaz.py::test_pregunta_de_501_caracteres_se_delega_a_la_api` y `test_limite_de_transporte_sigue_protegiendo_la_api`.
- Cambio: `interfaz/interfaz_web/main.py`, `MAX_LARGO = 10_000`. La línea de `test_validacion_basica` que fijaba 400 para 501 caracteres se ajustó al nuevo límite de transporte: codificaba justo la regla que cambió.
- Contenedor reconstruido: `interfaz`. Controles K-01 a K-04: sin cambios.

### Iteración 2 — conservada

- Hipótesis: el filtro de la interfaz solo tiene sentido sobre texto; un tipo incorrecto debe recibir el 422 de la API.
- Prueba añadida primero (falló en los 5 tipos probados): `tests/test_interfaz.py::test_pregunta_no_textual_se_delega_a_la_api` (123, null, lista, objeto, booleano).
- Cambio: la ruta `/api/consulta` reenvía una `pregunta` no textual. Un cuerpo que no es un objeto JSON sigue en 400 propio. En `test_validacion_basica` se quitaron los dos casos que fijaban el 400 para "campo ausente" y "tipo 5" (ahora los cubre la prueba nueva) y se añadieron "cuerpo lista" y "no textual demasiado grande".
- Contenedor reconstruido: `interfaz`. Controles: sin cambios.

### Iteración 3 — descartada (sobreajuste)

- Hipótesis: con 1 palabra coincidente basta para identificar el producto.
- Pruebas: `test_nombre_comun_de_un_tipo_unico_identifica_el_producto` (falló antes, pasó después) y los controles `test_control_una_palabra_parcial_no_identifica_un_producto`, que pasaban antes y **fallaron** después en FA-01 y FA-02.
- Medición end-to-end: V-04 pasó, pero FA-01 respondió "Cable de embrague CE-200: 15 unidades" a una pregunta por un cable de velocímetro y FA-02 respondió el stock de la bujía a una pregunta de compatibilidad: cantidades atribuidas a la pregunta equivocada. 17 de 19.
- Decisión: descartar. `servicio/logica.py` se restauró con `git checkout`, se reconstruyó la API y se volvió a medir 18 de 19 (`iteracion_3_revertida.json`).

### Iteración 4 — conservada

- Hipótesis: el problema no es el umbral, sino que una coincidencia única que explica **toda** la pregunta no es ambigua.
- Prueba: la misma de V-04 (fallaba con el código vigente) y los controles de la iteración 3. Después se añadieron `test_coincidencia_unica_completa` (espejos -> DEMO-009, baterías -> DEMO-012) y `test_coincidencia_unica_no_aplica_a_numeros_ni_empates` ("¿Tienen 14?", discos, cadenas, aceite siguen en abstención).
- Cambio: `servicio/logica.py`, `identificar`. `MIN_PALABRAS_DESCRIPCION` no cambia.
- Contenedor reconstruido: `api`. 19 de 19, con FA-01, FA-02 y K-04 en abstención.

## Estado final

- Escenarios por la interfaz: 19 de 19 en dos corridas idénticas. Por la API directa: 19 de 19, con los mismos datos.
- Cambios conservados: iteraciones 1, 2 y 4. Descartados: iteración 3 (no queda en el código).
- No se cambió ninguna cantidad DEMO, ningún criterio CA ni ninguna expectativa de `escenarios.py`.
