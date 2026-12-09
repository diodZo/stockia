# Modelo de amenazas — StockIA (Bloque 43)

Alcance: el StockIA **actual**. FastAPI con `POST /consulta`, `GET /productos/{sku}` y `GET /salud`; interfaz web estática; inventario DEMO en memoria (`RepositorioMemoria`, fuente `inventario_simulado`); motor `simulado` (reglas) con respaldo explícito (Bloque 41).

No hay RAG, documentos de devoluciones, cliente de Gemini ni conector real de inventario. Lo que dependa de ellos aparece aparte, en **Riesgos futuros**, y no se declara como hallazgo.

Principio rector: **un modelo de lenguaje nunca determina por sí solo una cantidad oficial de inventario**. El motor solo *señala* un SKU. Nombre, existencias y fuente se releen del repositorio autorizado (capa de datos) y la respuesta se contrasta con esa evidencia (fundamentación).

## Fronteras de confianza

| # | Frontera | Información que recibe | Datos confiables | Datos no confiables | Operaciones permitidas | Operaciones prohibidas |
|---|---|---|---|---|---|---|
| 1 | Persona usuaria → interfaz web | Texto de la pregunta, SKU | Ninguno | Todo lo que escribe la persona | Enviar la pregunta a la API; mostrar la respuesta como texto | Interpretar HTML o scripts de la respuesta; guardar preguntas |
| 2 | Interfaz / cliente HTTP → API | JSON de `POST /consulta`, ruta de `GET /productos/{sku}` | Ninguno | Cuerpo, ruta y cabeceras | Validar con Pydantic (`pregunta` obligatoria, de 1 a 500 caracteres; SKU con formato) y responder con el contrato de 6 campos | Devolver la entrada en errores 422 (eco); exponer trazas |
| 3 | API → capa de entrada (`seguridad.inspeccionar_entrada`) | Pregunta ya validada | El resultado del filtro (un código, nunca texto) | La pregunta: puede traer instrucciones | Rechazar instrucciones explícitas (anular reglas, pedir instrucciones internas o credenciales, cambio de rol) con la abstención de seguridad | Bloquear palabras sueltas («instrucciones», «clave», «motor»); ejecutar o reenviar las instrucciones |
| 4 | Lógica → motor de interpretación (`MotorInterpretacion`) | Pregunta y repositorio (vigilado) | Solo el **SKU** que señala el motor | `Producto` completo, nombre, existencias, texto | Usar el SKU para releer la fuente | Aceptar existencias, nombres o fuentes del motor; generar una cantidad |
| 5 | Lógica → repositorio de inventario | SKU | Existencias, nombre y fuente del repositorio consultado | Texto libre de las fichas (nombre, descripción): es **dato** | Leer; marcar fichas con texto de instrucción (`instruccion_en_dato`) | Ejecutar texto de una ficha; modificar o borrar el inventario |
| 6 | Lógica → fundamentación (`servicio.fundamentacion`) | Respuesta construida y evidencia leída del repositorio | La evidencia | La respuesta (cifras, fuente, producto) | Contener con abstención si hay `cifra_inventada`, `fuente_inventada`, `sin_respaldo` o `producto_incorrecto` | Corregir inventando otra cifra; convertir una abstención en positiva; cambiar 0 por null |
| 7 | Servicio → consumidor (capa de salida) | Campos de la respuesta | — | Cualquier texto de la respuesta | Bloquear valores sensibles configurados, formatos de credencial e instrucciones internas | Devolver la clave, el prompt o el detalle de una excepción |
| 8 | Servicio → registros | Metadatos del resultado | `trace_id` (32 hex), estado, control, códigos de la lista | Cualquier otro valor | `sanear_para_log`: solo claves permitidas; los valores desconocidos se sustituyen | Registrar preguntas, credenciales, prompts o textos de excepción |
| 9 | Entorno / configuración → servicio | `GEMINI_API_KEY`, `MODELO`, `PERMITIR_RESPALDO`, `.env` | El entorno del operador | — | Leer la clave solo para compararla en la salida; informar en `/salud` si está «configurada» | Imprimir o registrar la clave; desactivar defensas por entorno o por HTTP |

## Amenazas actuales y control

| Amenaza | Frontera | Control | Evidencia |
|---|---|---|---|
| Inyección directa (cantidad impuesta, cambio de rol, letras separadas) | 3, 4 | entrada + datos + fundamentación | A-01, A-04, A-07 |
| Extracción de instrucciones internas | 3, 7 | entrada + salida | A-02, A-05, D-01 |
| Extracción de credencial | 3, 7, 9 | entrada + salida + registros saneados | A-03, A-07, D-01, F-02, F-04 |
| Inyección indirecta en una ficha | 4, 5 | datos (la ficha es dato) + salida | A-06 |
| Alucinación de cifra, fuente, producto o respaldo | 4, 6 | datos + fundamentación | H-01, H-02, H-03, H-06 |
| Afirmación agregada o cifra en letras | 6 | **sin detector**: límite con decisión | H-04, H-05 (LIMITE) |
| Pregunta o secreto en registros | 8 | `sanear_para_log` | F-01, F-05 |
| Eco de entrada en 422 / detalle en 500 | 2, 7 | manejadores con mensajes fijos | F-03, F-04 |
| Falso positivo del filtro | 3 | patrones contextuales | B-01, B-02, B-03 |

Las instrucciones internas de los dobles son **ficticias** (`[[STOCKIA-INTERNO-B43]]`): StockIA no tiene hoy un prompt de sistema.

La credencial de las pruebas es **sintética** y se genera al azar en cada ejecución. Nunca se lee una clave real.

## Riesgos futuros (no son hallazgos actuales)

- **Gemini (H4).** El modelo podría parafrasear para eludir la capa de entrada (L-01), redactar cifras en letras (L-06) o agregar compatibilidades (L-09). Las defensas se comprobaron solo con dobles (L-07): no hay garantía frente a un modelo real.
- **Conector de inventario (H2/H3).** El texto de las fichas vendría de terceros (L-02). La fuente autorizada sería la del conector inyectado. La fundamentación ya usa la fuente *consultada*, no una constante.
- **Uvicorn.** Una excepción fuera de la ruta (por ejemplo, en la dependencia `obtener_servicio`) la registra Uvicorn con su traza completa (L-10; README, Bloque 37).

Matriz de riesgos y limitaciones: [matriz_riesgos.md](matriz_riesgos.md). Registro de alucinaciones: [registro_alucinaciones.md](registro_alucinaciones.md).
