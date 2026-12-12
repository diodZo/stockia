# Informe del Bloque 45 — Documentación ejecutable de endpoints, transferencia y decisiones técnicas

> Estado: **BLOQUE_45_IMPLEMENTACION_LISTA_TRANSFERENCIA_PENDIENTE**.
>
> La documentación técnica y los verificadores están listos y pasan, pero falta la prueba de transferencia con una
> persona independiente. No se simuló ninguna revisión humana. El Gate 3 no está aprobado. No se hizo commit ni push.
> MODO DEMO: sin Gemini, sin datos reales y sin Internet (salvo PyPI en la prueba en frío). Docker estaba detenido.
>
> Las cifras de este informe son de la ejecución del 2026-12-11, no de bloques anteriores.

## 1. Estado Git inicial

- Rama `main`, árbol limpio (`git status --short` vacío).
- Últimos commits:
  - `350dd67` test: registra prueba en frío definitiva bloque 44;
  - `eecf86e` docs: README técnico, diario de fricción y prueba en frío bloque 44;
  - `241c322` (Bloque 43).
- No había cambios ajenos sin identificar.

## 2. Commit base del Bloque 44

Ambos commits del Bloque 44 están versionados.

- [evidencias_b44/prueba_en_frio.json](evidencias_b44/prueba_en_frio.json) registra FRIO-1 a FRIO-5 cumplidos (5 de 5) sobre `eecf86e9ad06c20ff369abd6b7792b558a33df46`.
- Se versionó en `350dd67`.

## 3. Línea base pytest

Ejecutada al inicio del bloque:

- `pytest -q`: **1016 passed, 3 skipped, 42 subtests passed** (193 s).
- `verificar_readme.py --sin-pytest`: 7 de 8. README-8 quedó NO EJECUTADA a propósito porque pytest se ejecutaba en paralelo; no cuenta como cumplida.

## 4. Endpoints públicos reales

Se enumeraron dinámicamente con `servicio.main.app.openapi()` (OpenAPI 3.1.0, API 0.2.0):

| Operación | Estados declarados | Cuerpo / parámetros |
|---|---|---|
| `GET /salud` | 200, 503 | — |
| `POST /consulta` | 200, 422, 500, 503 | `PeticionConsulta`: `pregunta` obligatoria, longitud 3–500 |
| `GET /productos/{sku}` | 200, 404, 422, 500, 503 | `sku` en la ruta, patrón `^[Dd][Ee][Mm][Oo]-\d{3}$` |

- **Herramientas de documentación, no de negocio** (`include_in_schema=False`): `/docs`, `/docs/oauth2-redirect`, `/openapi.json` y `/redoc`.
- No existen `/consultas` ni `/envios/{pedido_id}`.
- `POST /consulta` devuelve los seis campos `estado`, `trace_id`, `respuesta`, `producto`, `cantidad` y `fuente`, revisados en `servicio/esquemas.py`.

**Discrepancias registradas entre OpenAPI y el comportamiento.** No se cambió la API.

- Las cabeceras `X-StockIA-Modo` y `X-StockIA-Motor` aparecen en todas las respuestas, pero OpenAPI no las declara.
- El 405 y el 404 de rutas inexistentes solo aparecen en la descripción general, no en cada operación.

## 5. Ejemplos API ejecutados

[ejemplos_api.py](../ejemplos_api.py) define doce ejemplos, API-01 a API-12. Guardan la petición y las comprobaciones del contrato, nunca una respuesta escrita a mano. Respecto de la lista de la misión se agregaron dos:

- **API-11:** `POST /consulta` con `MODELO=real` y sin respaldo → 503 con `cantidad: null`;
- **API-12:** JSON mal formado → 422 con `campos` en `cuerpo`.

API-10 y API-11 se ejecutan con su propio entorno (`MODELO=real`, `PERMITIR_RESPALDO=0`), que se restaura después de cada ejemplo: no contaminan a los demás.

## 6. Cobertura de errores

| Estado | Ejemplos |
|---|---|
| 200 | API-01, 02, 03, 04, 06 |
| 404 | API-07 |
| 422 | API-05, 08, 09, 12 |
| 503 | API-10, 11 |

- Cada operación tiene al menos un ejemplo de error.
- Los estados declarados sin ejemplo están en `SIN_EJEMPLO`, con su razón: los 500 (exigen inyectar un fallo; los cubren `tests/test_casos_http.py` y F-04) y el 503 de `/productos/{sku}` (mismo mecanismo que API-10/11).
- El generador falla si un estado declarado no tiene ejemplo ni razón.

## 7. Resultado del generador

`generar_api_md.py` escribió [api.md](api.md) con los 12 ejemplos ejecutados y comprobados:

- Funcionamiento: TestClient en proceso, entorno aislado y restaurado, sin red.
- Normalización: solo `trace_id` se sustituye por `<trace-id>`.
- Comprobaciones posteriores a la normalización: que no se haya eliminado ni cambiado ningún otro campo, y que no queden identificadores ni fechas variables.

## 8. Resultado de `--comprobar`

- `generar_api_md.py --comprobar`: `PASA docs/api.md vigente: 12 ejemplos ejecutados y comprobados` (código 0); no escribe el archivo.
- `tests/test_api_md_ejecucion.py::test_documento_del_repositorio_vigente` hace la misma comprobación dentro de la suite y de la prueba en frío.

## 9. Cambios detectados en pruebas negativas

Fallos del PDF ejecutados con [evidencias_b45/fallos_api.py](evidencias_b45/fallos_api.py). Cada alteración se hizo en una copia temporal (`git ls-files`) y se comprobó con `--comprobar`; resultados en [fallos_api.json](evidencias_b45/fallos_api.json):

| Caso | Alteración en la copia | Código | Detección |
|---|---|---|---|
| CONTROL | Ninguna | 0 | PASA |
| F-API-1 | Cambio del servicio sin regenerar (texto del 404) | 1 | documento desactualizado, línea 467 |
| F-API-2 | Endpoint agregado sin ejemplo (`GET /pedidos`) | 1 | `GET /pedidos: operación sin ejemplo` |
| F-API-3 | Edición manual del documento (cantidad 12 → 15) | 1 | documento editado, línea 176 |
| F-API-4 | Cantidad del inventario DEMO cambiada (12 → 11) | 1 | `API-02: 'cantidad' vale 11, se esperaba 12` |

El repositorio principal no se modificó. Un error de importación no se habría contado como detección.

## 10. Documentación de PowerShell

- **GET:** `curl.exe -s -i`. En Windows PowerShell 5.1, `curl` es un alias de `Invoke-WebRequest`.
- **POST:** `Invoke-RestMethod` con `@{...} | ConvertTo-Json`, sin JSON entre comillas que PowerShell 5.1 pueda alterar.
- **Errores:** los ejemplos de error usan `try/catch` para mostrar el código y el cuerpo.
- **Bash:** cada ejemplo tiene también su variante `curl`.
- **Patrones rechazados:** `problemas_powershell()` rechaza `curl` sin `.exe`, `curl.exe -d '{...}'`, la continuación con `\` y `&&`/`||`.

**Ejecución real:** [evidencias_b45/comandos_powershell.py](evidencias_b45/comandos_powershell.py) ejecutó los 12 comandos generados en **Windows PowerShell 5.1.26100.9711** contra un Uvicorn temporal en un puerto libre. Resultado: **12 de 12 correctos** ([comandos_powershell.json](evidencias_b45/comandos_powershell.json)), incluidos API-10/11 con `MODELO=real`.

Las variantes Bash se probaron con el `curl` de Git Bash contra un servidor temporal, sin guardar evidencia: los 10 ejemplos sin configuración especial devolvieron el estado esperado. El cuerpo de API-09 es JSON válido de 501 caracteres.

## 11. Preparación de transferencia

- [transferencia.py](../transferencia.py) contiene:
  - el protocolo: meta de 30 minutos y 0 preguntas, requisitos del participante, versión de Git probada (`git version 2.50.1.windows.1`), instrucciones y reglas de observación (incluida la regla de los dos minutos);
  - cinco tareas adaptadas a StockIA (TAR-1 a TAR-5);
  - una plantilla vacía para la sesión.
- [registrar_transferencia.py](../registrar_transferencia.py) genera [prueba_transferencia.md](prueba_transferencia.md) con la huella de los datos y sin fechas de generación.
- El participante solo usa `README.md` y `docs/api.md`, sobre un clon de un commit confirmado.

## 12. Estado real de revisión humana

**No se ha realizado ninguna sesión con una persona independiente.**

- `SESION = None` en `transferencia.py`.
- Los ensayos automatizados se registran aparte (`ENSAYOS_AUTOMATIZADOS`, tipo «ensayo automatizado») y TRA-1 rechaza una pasada de ese tipo.
- Siguen pendientes las revisiones humanas de los Bloques 34 y 38 (ENT-6).

## 13. Datos auténticos de pasadas

No existen. No se registró participante, duración, preguntas, observaciones, correcciones, segunda pasada ni aprobación.

## 14. Observaciones clasificadas

Ninguna: no hubo sesión. Las causas admitidas (`documentacion`, `entorno`, `expectativa`, `producto`) y su tratamiento están en el protocolo y en TRA-1 a TRA-5.

## 15. Resultado TRA-1 a TRA-6

```
PASA      TRA-1 Estructura: protocolo completo
PENDIENTE TRA-2 Meta cumplida: sin sesión humana real; no se evalúa con datos inventados
PENDIENTE TRA-3 Preguntas coherentes: sin sesión humana real; no se evalúa con datos inventados
PENDIENTE TRA-4 Arreglos aplicados: sin sesión humana real; no se evalúa con datos inventados
PENDIENTE TRA-5 Producto declarado: sin sesión humana real; no se evalúa con datos inventados
PASA      TRA-6 Registro vigente: documento vigente
2 de 6 reglas PASAN · ESTADO: TRANSFERENCIA_PENDIENTE_DE_REVISION_HUMANA   (código 2, no 0)
```

## 16. Decisiones registradas

[decisiones.md](decisiones.md) registra nueve decisiones vigentes, cada una con contexto, decisión, alternativas descartadas, costo y evidencia:

- **D-01 a D-07** conservan el significado que tienen en el README desde el Bloque 44. D-07 es «Pruebas independientes de Gemini».
- Las dos decisiones nuevas de la misión llevan IDs nuevos, **D-08** (matrices y evidencia ejecutable) y **D-09** (API generada desde OpenAPI), para no reutilizar un ID con otro significado.
- `ataques:D-01` (verificar_mitigaciones) es una comprobación, no una decisión: se aclara en el documento y DEC-3 no la confunde.

## 17. Limitaciones registradas

[limitaciones.md](limitaciones.md) registra 15 filas con seis columnas (ID, Qué no hace, Origen, Riesgo, Efecto, Qué se decidió):

- **Producto, LIM-01 a LIM-11:** compatibilidades, cifras en letras, paráfrasis hostiles, credencial transformada, producto o fuente sin SKU, recuperación ambigua, Gemini no integrado, conector inexistente, vocabulario real, trazas de Uvicorn y dependencias transitivas.
- **Proceso, LIM-12 a LIM-15:** transferencia sin realizar, revisiones de los Bloques 34 y 38, registro del Bloque 41 ligado a su commit, SEC-5 sin ejecutar.
- Las 3 pruebas omitidas de la suite no se trataron como limitaciones funcionales.

## 18. Vinculación con riesgos

Riesgo nuevo justificado: **R-13** (dependencias transitivas no fijadas), con su limitación **L-11**.

- **Origen:** el `DeprecationWarning` de la prueba en frío del Bloque 44.
- **Hallazgo:** `fastapi==0.143.0` exige `starlette>=0.46.0` **sin tope superior** (hoy 1.10.0) y `opentelemetry-api>=1.44.0`.
- **Clasificación:** inherente P3×I3 = 9 ALTO; estado **aceptada**, con residual igual al inherente (fijar las directas no lo reduce) y supervisión (RIE-5).
- **Evidencia:** [tests/parciales/test_dependencias.py](../tests/parciales/test_dependencias.py), que comprueba las dependencias directas y las imágenes base fijadas.
- **Regeneración:** la matriz se regeneró con `riesgos.py --escribir`. No se borró ni se modificó ningún riesgo existente.

DEC-5 comprueba que el estado y la categoría residual citados en cada limitación coinciden con `riesgos.py`.

## 19. Resultado DEC-1 a DEC-7

Primera medición, antes de actualizar el README: DEC-3 y DEC-6 FALLABAN, porque el README no citaba D-08, D-09 ni ninguna LIM y no enlazaba los documentos. Tras corregirlo:

```
PASA      DEC-1 Decisiones completas: 9 decisiones con ID únicos, estado, cinco campos y evidencia existente
PASA      DEC-2 Costos reales: alternativas y costos concretos en todas
PASA      DEC-3 README cita decisiones: el README cita todas las vigentes y enlaza ambos documentos
PASA      DEC-4 Limitaciones completas: 15 limitaciones (11 del producto, 4 de proceso) cruzadas con 14 referencias de las fuentes
PASA      DEC-5 Limitaciones útiles: efecto, decisión con revisión y riesgo coherente con riesgos.py
PASA      DEC-6 README lista limitaciones: el README cita las 15 limitaciones
PENDIENTE DEC-7 Transferencia registrada: sin sesión humana de transferencia; no hay observaciones auténticas que registrar
6 de 7 comprobaciones PASAN; PENDIENTE DEC-7 (revisión humana)   (código 2)
```

## 20. Resultado RIE-1 a RIE-6

Las seis reglas PASAN:

- 13 riesgos;
- 40 referencias ejecutadas, 2 LIMITE en riesgos no verificados;
- 11 limitaciones;
- residual ALTO con supervisión: R-11 y R-13;
- huella vigente.

## 21. Pruebas parciales

| Archivo | Pruebas | Cubre |
|---|---|---|
| `tests/parciales/test_api_md.py` | 42 | Los 26 puntos de la Fase 4 y los defectos API de la Fase 14 (1–6, 26) con el OpenAPI real y respuestas sintéticas |
| `tests/test_api_md_ejecucion.py` | 6 | Ejecución real: documento vigente, dos ejecuciones idénticas, entorno restaurado, API-10 aislado, sin red, `--comprobar` no escribe |
| `tests/parciales/test_transferencia.py` | 25 | Defectos 16–21, 23 y 25 de la Fase 14 y el estado pendiente sin sesión |
| `tests/parciales/test_decisiones.py` | 36 | Defectos 7–15, 22, 24 y 25 de la Fase 14, filas malformadas y `\|` escapado |
| `tests/parciales/test_dependencias.py` | 4 | Evidencia de R-13 |

Las pruebas del generador quedaron repartidas en dos archivos porque el aislamiento de `tests/parciales` (PAR-3) bloquea `socket.connect`. En Windows, el bucle de eventos de TestClient crea un `socketpair` local que ese bloqueo intercepta; se comprobó con una prueba temporal, ya borrada.

Por eso `test_api_md.py` prueba el generador como función pura, con dobles. `test_api_md_ejecucion.py`, fuera de `tests/parciales`, ejecuta TestClient: bloquea `getaddrinfo` y `create_connection`, pero no el `socketpair` local. El aislamiento de `tests/parciales` no se debilitó.

`verificar_parciales.py` (completo, con PAR-5): **PAR-1 a PAR-5 PASAN**:

- 21 archivos aislados;
- 517 pruebas parciales aprobadas en 20 archivos;
- 11 defectos del Bloque 39 detectados de nuevo en copias temporales.

## 22. Suite completa

`pytest -q`, ejecutado por README-8 de `verificar_readme.py` al final del bloque: **1129 passed, 3 skipped, 42 subtests passed** (298 s), código 0. Son 113 pruebas más que la línea base de 1016.

- **Pruebas heredadas:** no se modificó ninguna.
- **`verificar_readme.py`:** 8 de 8.
- **`generar_api_md.py --comprobar`:** código 0.
- **Verificadores heredados:**
  - `verificar_matriz.py`: MAT-1 a MAT-6 PASAN;
  - `verificar_riesgos.py`: RIE-1 a RIE-6 PASAN;
  - `verificar_mitigaciones.py`: 32 PASA, 2 LIMITE, 0 FALLA;
  - `verificar_servicio.py`: 0 FALLA (5 PASA, 14 PENDIENTE de hitos posteriores);
  - `verificar_entrega.py`: 5 de 7 (ENT-6 PENDIENTE, ENT-7 FALLA por SEC-5);
  - `buscar_secretos.py`: 4 de 5, SEC-5 NO EJECUTADA;
  - `verificar_registro.py`: REG-3 FALLA (LIM-14), las demás PASAN;
  - `contar_friccion.py`: sin errores.

## 23. Omisiones justificadas

- **Fuera del alcance de los ejemplos:** el 500 de `POST /consulta` y de `GET /productos/{sku}` (exige inyectar un fallo) y el 503 de `/productos` (mismo mecanismo que API-10/11). Están registrados en `SIN_EJEMPLO` y visibles en `docs/api.md`.
- **Pruebas omitidas de la suite:** 3, como en la línea base; dependen de condiciones del equipo y no son aprobadas ni fallidas.
- **Prueba en frío definitiva:** no se ejecutó sobre el repositorio principal porque el trabajo no está confirmado (falta autorización). Se hizo un ensayo provisional en un repositorio temporal (ver «Ensayo automatizado»).
- **Bash:** las variantes se comprobaron sin guardar evidencia.

## 24. Pendientes de seguridad

- **SEC-5 NO EJECUTADA y ENT-7 FALLA:** el motor de Docker sigue detenido (comprobado el 2026-12-11; LIM-15).
- **ENT-6 PENDIENTE:** verificación cruzada humana (LIM-13).
- **REG-3 FALLA:** el registro del Bloque 41 está ligado a su commit (LIM-14).
- **L-10 / LIM-10:** trazas de Uvicorn.
- **H-04 / H-05:** LIMITE, no mitigadas.
- **R-11 y R-13:** ALTO, aceptados con supervisión.
- Gemini no está integrado y el conector no existe.
- Las pruebas y los verificadores no son una certificación de seguridad.

## 25. Nuevos archivos

- **Código y herramientas:**
  - `ejemplos_api.py`, `generar_api_md.py`;
  - `transferencia.py`, `registrar_transferencia.py`, `verificar_transferencia.py`, `verificar_decisiones.py`.
- **Documentación:** `docs/api.md`, `docs/prueba_transferencia.md`, `docs/decisiones.md`, `docs/limitaciones.md`, `docs/informe_bloque_45.md`.
- **Pruebas:**
  - `tests/parciales/test_api_md.py`, `tests/parciales/test_transferencia.py`, `tests/parciales/test_decisiones.py`, `tests/parciales/test_dependencias.py`;
  - `tests/test_api_md_ejecucion.py`.
- **Evidencias:** `docs/evidencias_b45/fallos_api.py`, `fallos_api.json`, `comandos_powershell.py`, `comandos_powershell.json`, `ensayo_provisional.json`.

## 26. Archivos modificados

- **`README.md`:**
  - enlace a `docs/api.md`;
  - nuevas filas de pruebas y verificadores;
  - D-08 y D-09 y el enlace a `docs/decisiones.md`;
  - la sección de limitaciones reorganizada con LIM-01 a LIM-15 y el enlace a `docs/limitaciones.md`;
  - la tabla de estructura;
  - la nota visible en el historial del Bloque 43 sobre R-13 y L-11.
- **`riesgos.py`:** L-11 y R-13; no se modificó ningún riesgo existente.
- **`docs/matriz_riesgos.md`:** regenerada con `riesgos.py --escribir`.

Los informes y registros de los Bloques 33 a 44 no se modificaron.

## 27. Lista exacta para commit

```powershell
git add README.md riesgos.py docs/matriz_riesgos.md ejemplos_api.py generar_api_md.py transferencia.py registrar_transferencia.py verificar_transferencia.py verificar_decisiones.py docs/api.md docs/prueba_transferencia.md docs/decisiones.md docs/limitaciones.md docs/informe_bloque_45.md tests/parciales/test_api_md.py tests/parciales/test_transferencia.py tests/parciales/test_decisiones.py tests/parciales/test_dependencias.py tests/test_api_md_ejecucion.py docs/evidencias_b45/fallos_api.py docs/evidencias_b45/fallos_api.json docs/evidencias_b45/comandos_powershell.py docs/evidencias_b45/comandos_powershell.json docs/evidencias_b45/ensayo_provisional.json
git commit -m "docs: referencia API ejecutable, protocolo de transferencia y decisiones bloque 45"
```

## 28. Pasos para cerrar la transferencia

1. Confirmar el commit de arriba (requiere autorización).
2. Ejecutar la prueba en frío definitiva sobre ese commit: `.\.venv\Scripts\python.exe probar_en_frio.py --guardar docs/evidencias_b45/prueba_en_frio.json`. Exigir 5 de 5 y registrar el resultado en `ENSAYOS_AUTOMATIZADOS`.
3. Convocar a una persona que no conozca StockIA. Entregarle el commit, `README.md` y `docs/api.md`; cronometrar y observar según [prueba_transferencia.md](prueba_transferencia.md).
4. Completar `SESION` en `transferencia.py` solo con datos reales, usando el identificador P-NN y sin datos personales. Clasificar cada observación.
5. Arreglos según la causa:
   - `documentacion`/`entorno`: corregir, confirmar el cambio y registrar `{commit, archivo, contiene}`;
   - `producto`: registrar la LIM-NN con `transferencia:T-NN` en su origen y el riesgo correspondiente.
6. Repetir la pasada sobre el commit corregido. Si la hace otra persona, registrarla como otro participante.
7. Ejecutar `registrar_transferencia.py`, `verificar_transferencia.py` (exigir 6 de 6), `verificar_decisiones.py` (7 de 7), `generar_api_md.py --comprobar` y la suite completa.
8. Solo entonces el estado puede pasar a `BLOQUE_45_LISTO_PARA_REVISION`. El Gate 3 lo decide la revisión del curso, no este informe.

## Ensayo automatizado preparatorio (Fase 9)

Se reutilizó `probar_en_frio.py` del Bloque 44, sin crear otra herramienta. Su FRIO-3 ejecuta la suite completa del clon, incluida `test_documento_del_repositorio_vigente`, que comprueba los ejemplos de `docs/api.md` en una instalación limpia.

El ensayo se hizo sobre un **repositorio temporal**: el árbol de trabajo, sin `.env` ni `.venv`, se confirmó allí en el commit `4421194`, nunca en el repositorio principal. Resultado: **5 de 5** ([evidencias_b45/ensayo_provisional.json](evidencias_b45/ensayo_provisional.json); rutas temporales redactadas).

| Paso | Resultado |
|---|---|
| FRIO-1 | Clon limpio: 167 archivos, sin `.env` ni `.venv`, rutas del README presentes |
| FRIO-2 | Instalación según el README en un entorno virtual nuevo (37 s) |
| FRIO-3 | 1129 passed, 3 skipped, 1 warning, 42 subtests (374 s) |
| FRIO-4 | Arranque de Uvicorn en un puerto libre; `/salud` con el motor simulado |
| FRIO-5 | DEMO-001 → `respondida`, cantidad 12, `inventario_simulado`, contrato de 6 propiedades |

- **Cierre:** solo se terminó el árbol del proceso propio; el puerto quedó libre y el directorio temporal se eliminó.
- **Aviso:** el «1 warning» es el `DeprecationWarning` de `opentelemetry` ya conocido (R-13 / LIM-11).
- **Cambio posterior al ensayo:** la copia del ensayo es anterior a un único cambio del README (la fecha de la comprobación de Docker en LIM-15).

**Es un ensayo automatizado: no es una revisión humana ni una pasada de transferencia, y no sustituye la prueba en frío definitiva sobre el commit confirmado.**

## Hallazgos

- **TestClient y `tests/parciales`.** El aislamiento de PAR-3 impide ejecutar TestClient en Windows (`socketpair` local); se resolvió separando las pruebas sin debilitar el aislamiento (punto 21).
- **Starlette sin tope superior.** Se registró como R-13 aceptado (punto 18); fijar dependencias queda a decisión del responsable.
- **Cabeceras no declaradas.** `X-StockIA-*` no está en OpenAPI; se registró como discrepancia y la API no se cambió.
- **Hito de Gemini inconsistente.** El README de los Bloques 43–44 lo situaba en «H4», `servicio/respaldo.py` dice «H3» y la ficha no asigna Gemini a ningún hito (H3 es el conector y H4 las respuestas verificables). Los documentos nuevos no le asignan hito; corregir el código o la ficha queda para el responsable.
- **El verificador del README funcionó.** Detectó una referencia a `test_decisiones.py` antes de que existiera (README-4), y DEC-3/DEC-6 fallaron antes de actualizar el README.
- **Falso positivo evitado.** La primera versión de la expresión de teléfonos de TRA-1 habría marcado fechas `AAAA-MM-DD`; se corrigió antes de usarla y quedó cubierta con una prueba.
