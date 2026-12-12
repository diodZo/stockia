# Decisiones técnicas — StockIA

> Registro de decisiones (Bloque 45). Cada decisión tiene un identificador estable `D-NN` que no se reutiliza:
> D-01 a D-07 conservan el significado con que aparecen en el README desde el Bloque 44, y D-08 y D-09 se agregan en
> el Bloque 45. `verificar_decisiones.py` (DEC-1 a DEC-3) comprueba los campos, los costos, la evidencia y las
> referencias del README.
>
> No confundir con `ataques:D-01` de la matriz de riesgos: es una comprobación de `verificar_mitigaciones.py` (defensa
> de salida sin la capa de entrada), no una decisión.

Solo se registran decisiones ya implementadas. Lo que falta construir (Gemini, conector de inventario) aparece como
limitación en [limitaciones.md](limitaciones.md), no como decisión.

## D-01 — FastAPI en tres capas

- Estado: vigente
- Contexto: El MVP necesita una API HTTP con un contrato estricto (seis campos en `POST /consulta`, errores con
  código estable) que se pueda probar sin levantar un servidor y documentar sin mantener un segundo texto a mano.
- Decisión: FastAPI con tres capas: contratos Pydantic en `servicio/esquemas.py`, lógica sin HTTP en
  `servicio/logica.py` y rutas en `servicio/main.py`. El servicio se inyecta con `Depends(obtener_servicio)`, y los
  errores se traducen en `servicio/errores.py`.
- Alternativas descartadas: Flask con validación manual (habría que escribir a mano la validación de longitud y del
  patrón DEMO-NNN y mantener OpenAPI por separado); un servidor con `http.server` de la biblioteca estándar, sin
  validación ni documentación automática.
- Costo: Tres dependencias externas fijadas (`fastapi`, `uvicorn`, `pydantic`) y sus transitivas sin fijar, como
  Starlette, de la que dependen los manejadores de error (R-13, LIM-11). Además, los mensajes de error de Pydantic se
  reescriben a mano en `servicio/errores.py` para no devolver el valor recibido.
- Evidencia: `servicio/main.py`, `servicio/esquemas.py`, `servicio/errores.py`, `requirements.txt`

## D-02 — Inventario DEMO detrás de un repositorio intercambiable

- Estado: vigente
- Contexto: El MVP no puede tocar datos reales de GL Repuestos y, a la vez, debe poder conectarse más adelante a un
  inventario real sin reescribir las rutas.
- Decisión: Un inventario de 20 productos ficticios en memoria (`RepositorioMemoria`), detrás del protocolo
  `RepositorioInventario` de `servicio/logica.py`, con la fuente declarada como `inventario_simulado`.
- Alternativas descartadas: Una base SQLite con datos de ejemplo desde el principio (la ficha la prevé para H2/H3);
  usar una copia del inventario real (expone datos de la empresa y exige permisos que el proyecto no tiene).
- Costo: Ningún resultado dice nada del rendimiento, la calidad de los datos ni el vocabulario de un inventario real.
  El conector sigue pendiente (LIM-08) y las pruebas de falsos positivos usan preguntas redactadas por el equipo
  (LIM-09).
- Evidencia: `servicio/logica.py`, `docs/ficha_diseno_funcional.md`

## D-03 — Identificación separada de la lectura de existencias

- Estado: vigente
- Contexto: Un motor de interpretación, sobre todo uno de lenguaje, puede inventar una cifra; la cantidad es el dato
  que la vendedora usa para responder al cliente.
- Decisión: El motor solo identifica el producto (devuelve una `Identificacion`); nombre, cantidad y fuente se
  vuelven a leer del repositorio en `ServicioConsulta`, y la capa de datos de `servicio/seguridad.py` los relee
  antes de responder.
- Alternativas descartadas: Que el motor devuelva la respuesta completa con la cantidad (patrón habitual de un
  asistente que redacta); validar la cifra del motor después, en lugar de no aceptarla.
- Costo: Una lectura adicional del repositorio por consulta y una frontera rígida: el motor no puede responder
  preguntas que no sean de existencias (compatibilidades, usos), lo que deja fuera RF-05 (LIM-01).
- Evidencia: `servicio/logica.py`, `servicio/respaldo.py`, `servicio/contratos.py`, `servicio/seguridad.py`

## D-04 — Docker Compose con dos servicios

- Estado: vigente
- Contexto: La entrega debe arrancar de forma reproducible en otro equipo y aislar la API y la interfaz web.
- Decisión: `compose.yaml` con los servicios `api` e `interfaz`, puertos publicados solo en `127.0.0.1` (8099 y 8080),
  contenedores de solo lectura, sin capacidades, con usuario sin privilegios y con imagen base de versión exacta
  (`python:3.11.18-slim-trixie`).
- Alternativas descartadas: Una sola imagen con la API y la interfaz juntas (mezcla dependencias y superficies);
  publicar los puertos en todas las interfaces (`0.0.0.0`), lo que expone el servicio a la red local.
- Costo: Exige Docker Desktop, que no siempre está disponible; por eso existe la Ruta A sin Docker y hay que
  mantener las dos. Con el motor de Docker detenido, SEC-5 y ENT-7 no se pueden ejecutar (LIM-15).
- Evidencia: `compose.yaml`, `Dockerfile`, `interfaz/Dockerfile`

## D-05 — Motor simulado por defecto y respaldo explícito

- Estado: vigente
- Contexto: Gemini no está integrado. Si `MODELO=real` usara las reglas DEMO en silencio, el operador creería que
  responde el modelo real.
- Decisión: `MODELO=simulado` por defecto. `MODELO=real` sin `PERMITIR_RESPALDO=1` responde 503
  (`servicio_no_disponible`) en `/salud` y en las rutas de negocio. Con el permiso, el respaldo se declara en `/salud`
  y en la cabecera `X-StockIA-Motor`.
- Alternativas descartadas: Respaldo automático y silencioso hacia las reglas DEMO; arrancar con error si falta el
  modelo real, lo que impediría usar la demostración.
- Costo: Con `MODELO=real`, hoy el servicio queda no disponible (API-10, API-11 en `docs/api.md`). El respaldo usa
  las mismas reglas que el modo simulado, así que no valida nada del modelo real (LIM-07).
- Evidencia: `servicio/respaldo.py`, `servicio/config.py`, `docs/respaldos.md`

## D-06 — Defensa en capas

- Estado: vigente
- Contexto: Una sola defensa por patrones contra la inyección de instrucciones o las fugas falla ante paráfrasis; la
  respuesta debe seguir siendo segura si una capa no detecta el ataque.
- Decisión: Capas de entrada, datos, salida, fundamentación y registros saneados (`servicio/seguridad.py`,
  `servicio/fundamentacion.py`). Una respuesta sin respaldo se contiene con el contrato de abstención existente, sin
  estados HTTP nuevos.
- Alternativas descartadas: Un único filtro de entrada por palabras clave (bloquea consultas legítimas y deja pasar
  paráfrasis); delegar la seguridad en un modelo de moderación externo, que no existe en este proyecto.
- Costo: Posibles falsos positivos medidos solo con preguntas del equipo (LIM-09). Las paráfrasis, otros idiomas y las
  codificaciones pueden pasar la entrada (LIM-03), y el detector no reconoce cifras en letras (LIM-02) ni
  afirmaciones agregadas (LIM-01).
- Evidencia: `servicio/seguridad.py`, `servicio/fundamentacion.py`, `docs/modelo_amenazas_b43.md`, `docs/informe_bloque_43.md`

## D-07 — Pruebas independientes de Gemini

- Estado: vigente
- Contexto: Las pruebas deben repetirse sin red, sin costo y sin claves, y el cliente de Gemini no existe.
- Decisión: Dobles deterministas (`dobles.py`), `TestClient` en proceso y credenciales sintéticas. Las pruebas
  parciales bloquean la red y los procesos (`tests/parciales/conftest.py`).
- Alternativas descartadas: Probar contra Gemini con una clave de desarrollo (no repetible, con costo y con riesgo de
  exponer la clave); grabar y reproducir respuestas de un modelo, lo que no aplica porque no hay ninguna respuesta
  real que grabar.
- Costo: Una mitigación comprobada con dobles no garantiza el comportamiento frente a un modelo real (L-07, LIM-07).
  Además, el bloqueo de sockets de las pruebas parciales impide usar `TestClient` en ellas: en Windows, su bucle de
  eventos necesita un `socketpair` local.
- Evidencia: `dobles.py`, `tests/parciales/conftest.py`, `verificar_mitigaciones.py`

## D-08 — Matrices y evidencia ejecutable

- Estado: vigente
- Contexto: Las afirmaciones de cobertura y de riesgo residual de los informes no eran comprobables, y una cifra
  escrita a mano puede quedar desactualizada sin que nadie lo note.
- Decisión: Matrices como datos (`matriz_pruebas.py`, `riesgos.py`, `alucinaciones.py`), resultados obtenidos en
  cada ejecución por verificadores (`verificar_matriz.py`, `verificar_riesgos.py`) y registros generados con su
  huella, que un control compara con la ejecución en vivo.
- Alternativas descartadas: Tablas de riesgos y de pruebas mantenidas a mano en Markdown; un informe de cobertura de
  líneas, que mide el código ejecutado y no los criterios de aceptación.
- Costo: Mantenimiento elevado: la suite completa tarda unos tres minutos y más de 1000 pruebas deben seguir verdes.
  Cada cambio de contrato obliga a actualizar escenarios, ejemplos y registros. En el Bloque 44, un cambio del README
  rompió una prueba heredada. Un registro generado queda ligado a su commit (LIM-14).
- Evidencia: `matriz_pruebas.py`, `ejecutar_matriz.py`, `riesgos.py`, `verificar_riesgos.py`, `verificar_matriz.py`

## D-09 — Referencia de la API generada desde OpenAPI y respuestas reales

- Estado: vigente
- Contexto: Una referencia escrita a mano diverge del servicio sin que nadie lo note, y una respuesta de ejemplo
  inventada puede mostrar una cantidad o un estado que la API no devuelve.
- Decisión: `generar_api_md.py` combina `app.openapi()` (contrato) con las respuestas de ejecutar `ejemplos_api.py`
  en proceso, comprueba cada respuesta real antes de normalizar el `trace_id` y escribe `docs/api.md`. Con
  `--comprobar`, una prueba de la suite y la prueba en frío detectan un documento desactualizado o editado a mano.
- Alternativas descartadas: Escribir `docs/api.md` a mano a partir de `/docs`; publicar solo la página interactiva de
  FastAPI, que no explica la diferencia entre cantidad 0, abstención, 404 y 422, ni da comandos para PowerShell.
- Costo: Cualquier cambio de un texto del servicio obliga a regenerar el documento (caso F-API-1). La explicación
  humana vive en `ejemplos_api.py` y en el generador, no en el Markdown. Las cabeceras `X-StockIA-*` no están
  declaradas en OpenAPI y se registran como discrepancia. La ejecución real no se puede probar dentro de
  `tests/parciales` (D-07).
- Evidencia: `generar_api_md.py`, `ejemplos_api.py`, `docs/api.md`, `tests/test_api_md_ejecucion.py`
