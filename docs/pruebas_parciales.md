# Pruebas parciales — StockIA (Bloque 39)

> Estado: **BLOQUE_39_LISTO_PARA_REVISION** (técnico). La revisión cruzada humana del Bloque 34 y la verificación cruzada del Bloque 38 siguen **PENDIENTES**. El Gate 3 no está aprobado.

## Introducción

El Bloque 39 protege cada componente real de StockIA con pruebas **parciales**: rápidas, deterministas y aisladas (sin red, Docker, servidor HTTP ni claves). Cada componente tiene pruebas de comportamiento, de caso límite y de **contrato** (`test_contrato...`). Después se comprueban los contratos entre componentes consecutivos (**pares**) y el flujo completo en proceso (**cadena**). Por último, se introducen **defectos intencionales** en copias temporales del proyecto para demostrar que cada defecto lo detecta la prueba del componente que lo contiene, antes de ejecutar la aplicación completa.

No se crearon funciones de negocio nuevas ni una cadena RAG: los componentes son los que ya existían. Lo único nuevo en el código de producción es `servicio/contratos.py`, que no usa ninguna ruta.

## Mapa de componentes

Flujo de una consulta:

```text
navegador -> [adaptador_interfaz] --HTTP--> [adaptador_http] -> [esquemas] (PeticionConsulta)
          -> [respuestas] ServicioConsulta.consultar
               -> [busqueda] identificar(pregunta, repositorio) -> [inventario] RepositorioMemoria
          -> [respuestas] ResultadoConsulta -> [adaptador_http] RespuestaConsulta (6 campos)
errores de validación / internos -> [errores] -> ErrorConsulta / RespuestaError
GET /salud -> [adaptador_http] salud() <- [configuracion] entorno(), estado_modelo()
[contratos] valida las interfaces internas (inventario, búsqueda, respuestas, configuración)
```

Funciones que solo delegan (sin componente propio): `servicio.main.obtener_servicio` (devuelve el servicio), `crear_servicio_demo` (construye el servicio con el repositorio), el middleware `cabecera_modo` y los manejadores `async` de `servicio.errores` (envuelven funciones puras que sí se prueban; su comportamiento HTTP lo cubren las pruebas HTTP heredadas). No existe un componente separado de "consulta de existencias": la cantidad se lee del inventario en la búsqueda y la empaqueta `ServicioConsulta._respondida`.

| Componente | Implementación | Entradas (tipos) | Salidas garantizadas | Casos vacíos | Entradas incorrectas | Dependencias | Doble de prueba | Lo consume |
|---|---|---|---|---|---|---|---|---|
| `inventario` | `servicio/logica.py` `RepositorioMemoria` | `sku: str`; productos `tuple[Producto]`, `fuente: str` | `obtener -> Producto \| None`; `listar -> tuple[Producto]`; `fuente: str` | repositorio vacío: `()` y `None` | SKU vacío, mal formado o inexistente: `None` | ninguna (memoria) | repositorio con productos sintéticos o vacío | `busqueda`, `respuestas` |
| `busqueda` | `servicio/logica.py` `identificar`, `normalizar`, `palabras_clave` | `pregunta: str`, repositorio | `Identificacion(tipo, producto?, sku_buscado?, candidatos: tuple)` | sin coincidencias: `sin_informacion` | varios SKU o empate: `ambigua`; SKU inexistente: `sku_inexistente` | `inventario` | repositorio sintético | `respuestas` |
| `respuestas` | `servicio/logica.py` `ServicioConsulta` | `pregunta: str`, `trace_id: str \| None` | `ResultadoConsulta` (6 campos); `trace_id` uuid4 hex generado aquí | abstención con `producto`, `cantidad`, `fuente` en `None` | no lanza: abstención explicada | `busqueda`, `inventario` | repositorio con fuente sintética | `adaptador_http` |
| `configuracion` | `servicio/config.py` | variables `ENTORNO`, `GEMINI_API_KEY` | `entorno() -> str`; `modelo_configurado() -> bool`; `estado_modelo()`; `clave_modelo() -> str` | sin variables: `desarrollo`, `sin clave`; `clave_modelo` lanza `ConfiguracionIncompleta` | entorno desconocido: `desconocido`; clave de espacios: `sin clave` | entorno del proceso | `monkeypatch.setenv/delenv` con valores sintéticos | `adaptador_http` (salud) |
| `esquemas` | `servicio/esquemas.py` | diccionarios JSON | modelos Pydantic: `PeticionConsulta`, `RespuestaConsulta` (6 campos), `ErrorConsulta`, `RespuestaSalud`... | pregunta vacía o de espacios: error | campo ausente, tipo incorrecto, <3 o >500 caracteres: `ValidationError` | Pydantic 2 | ninguno (modelos puros) | `adaptador_http`, `errores` |
| `errores` | `servicio/errores.py` | lista de errores Pydantic; código, `trace_id`, mensaje | `list[CampoInvalido]`; `JSONResponse` con `RespuestaError` o `ErrorConsulta` y su código HTTP | lista vacía: `[]` | campo desconocido: se informa como `cuerpo`; nunca copia `input`, `msg` ni `ctx` | `esquemas` | errores Pydantic sintéticos | manejadores de la app |
| `adaptador_http` | `servicio/main.py` (funciones de ruta llamadas directamente) | `PeticionConsulta`, `ServicioConsulta`, `sku: str` | `RespuestaConsulta`; `JSONResponse` 500 controlado; `ProductoDetalle`; `ErrorAPI` 404; `RespuestaSalud` | — | excepción de la lógica: 500 sin detalle | `respuestas`, `configuracion`, `errores` | servicio que lanza excepciones; repositorio sintético | FastAPI, `adaptador_interfaz` |
| `adaptador_interfaz` | `interfaz/interfaz_web/main.py` | `pregunta: str`; variable `API_URL` | `motivo_rechazo -> str \| None`; `api_url -> str`; `reenviar_consulta -> (int, dict)` o `ConnectionError`; `error -> JSONResponse` | `API_URL` vacía: `http://api:8000` | código/SQL/comandos: motivo; API caída o no JSON: `ConnectionError` | `urllib` (red) | `urlopen` sustituido por una API simulada | ruta `/api/consulta`, navegador |
| `contratos` | `servicio/contratos.py` | dataclasses o diccionarios | modelos Pydantic 2 estrictos; `errores_de -> list[str]` sin valores | lista vacía de candidatos: válida | `None` en colección, texto en entero, campo extra o renombrado, invariantes rotas: error | `esquemas`, `config` | dataclasses y diccionarios sintéticos | pruebas, `diagnostico.py` |

## Contratos explícitos (`servicio/contratos.py`)

`servicio/esquemas.py` ya define los contratos **públicos** (sin cambios). Faltaban contratos para las interfaces **internas**, que eran dataclasses sin validación, y el esquema público es laxo (Pydantic convierte `"12"` en `12`). Se añadieron modelos mínimos de Pydantic 2 (`model_config`, `Field`, `model_validator`), en modo estricto, con `extra="forbid"` y `from_attributes=True`:

| Modelo | Obligatorios | Opcionales (null) | Restricciones e invariantes |
|---|---|---|---|
| `ContratoProducto` | `sku`, `nombre`, `descripcion`, `existencias` | — | `sku` `^DEMO-\d{3}$`; textos no vacíos; `existencias` `int >= 0` (no texto ni decimal) |
| `ContratoProductoRef` | `sku`, `nombre` | — | igual que arriba |
| `ContratoIdentificacion` | `tipo` | `producto`, `sku_buscado`; `candidatos` (tupla, vacía por defecto, **nunca null**) | `producto` solo y siempre con tipo `producto` (sin candidatos); `sku_inexistente` exige `sku_buscado`; `sin_informacion` sin candidatos |
| `ContratoResultadoConsulta` | los 6 campos de la ficha | `producto`, `cantidad`, `fuente` | **subclase de `RespuestaConsulta`** (compatible con el esquema público); `trace_id` 32 hexadecimales; `respondida` exige producto, cantidad y fuente; otros estados exigen los tres en null y una respuesta sin "N unidades" |
| `ContratoConfiguracionPublica` | `entorno`, `modelo` | — | `entorno` admitido o `desconocido`; `modelo` `configurado` o `sin clave` |

Errores de validación: `errores_de(contrato, valor)` devuelve `campo: tipo de error` sin incluir nunca el valor recibido (`include_input=False`). Ninguna ruta usa estos modelos, así que el OpenAPI no cambia.

## Tabla del plan (formato exigido)

| Componente | Entrada | Salida | Doble de prueba | Archivo | Defecto introducido | Detectado |
|---|---|---|---|---|---|---|
| `inventario` | `sku: str` | `Producto \| None`; `tuple[Producto]`; `fuente` | repositorio sintético o vacío | `tests/parciales/test_inventario.py` | D-INV-1: `listar()` devuelve `list` en vez de `tuple`; D-INV-2: `obtener()` deja de normalizar mayúsculas | sí (D-INV-1: 2 de 13 fallan; D-INV-2: 3 de 13) |
| `busqueda` | `pregunta: str`, repositorio | `Identificacion` | repositorio sintético | `tests/parciales/test_busqueda.py` | D-BUS-1: `sku_inexistente` sin `sku_buscado` | sí (D-BUS-1: 2 de 32 fallan) |
| `respuestas` | `pregunta`, `trace_id?` | `ResultadoConsulta` | repositorio con fuente sintética | `tests/parciales/test_respuestas.py` | D-RES-1: 0 unidades -> `None`; D-RES-2: cantidad como texto | sí (D-RES-1: 2 de 17 fallan; D-RES-2: 6 de 17) |
| `configuracion` | `ENTORNO`, `GEMINI_API_KEY` | `str`, `bool`, estado del modelo | `monkeypatch` con valores sintéticos | `tests/parciales/test_configuracion.py` | D-CFG-1: entorno por defecto `produccion` | sí (D-CFG-1: 3 de 17 fallan) |
| `esquemas` | diccionario JSON | modelos Pydantic | ninguno (modelos puros) | `tests/parciales/test_esquemas.py` | D-ESQ-1: campo `cantidad` renombrado a `existencias` | sí (D-ESQ-1: 1 de 12 falla, la de contrato) |
| `errores` | errores Pydantic, código | `CampoInvalido`, `JSONResponse` | errores Pydantic sintéticos | `tests/parciales/test_errores.py` | D-ERR-1: el nombre de campo del cliente se refleja | sí (D-ERR-1: 1 de 19 falla) |
| `adaptador_http` | `PeticionConsulta`, servicio | `RespuestaConsulta`, 500 controlado, salud | servicio que lanza excepciones | `tests/parciales/test_adaptador_http.py` | D-HTTP-1: devuelve `dict` en vez de `RespuestaConsulta` | sí (D-HTTP-1: 6 de 9 fallan) |
| `adaptador_interfaz` | `pregunta`, `API_URL` | motivo, URL, `(int, dict)` | `urlopen` simulado | `tests/parciales/test_adaptador_interfaz.py` | D-INT-1: URL por defecto `localhost` | sí (D-INT-1: 2 de 24 fallan) |
| `contratos` | dataclass o dict | modelo validado o errores | dataclasses sintéticas | `tests/parciales/test_contratos.py` | D-CON-1: no exige `producto` con tipo `producto` | sí (D-CON-1: 1 de 6 falla) |

"Detectado" se completó solo después de ejecutar cada defecto con `verificar_defectos.py`; `verificar_parciales.py` (PAR-5) vuelve a ejecutarlos y falla si esta columna no coincide con el resultado real.

## Objetivo, contrato protegido y aislamiento por componente

| Componente | Objetivo de las pruebas | Contrato que protege (`test_contrato...`) | Por qué está aislado |
|---|---|---|---|
| `inventario` | SKU existente, normalizado, inexistente, cero; datos idénticos a la ficha; solo lectura | `test_contrato_inventario`: `ContratoProducto` para los 20, `tuple`, sin SKU duplicados, `fuente` | datos en memoria; sin red ni archivos salvo la ficha versionada |
| `busqueda` | SKU, nombre, descripción, ambigua, sin coincidencias, repositorio doble | `test_contrato_identificacion`: tipo reconocido, invariantes, `candidatos` tupla, mismo objeto que el inventario | reglas deterministas; repositorio sustituible |
| `respuestas` | cantidad conocida, cero frente a desconocida, singular, abstenciones, fuente declarada, `trace_id`, log sin pregunta | `test_contrato_resultado`: 6 campos, `ContratoResultadoConsulta`, nulos solo en abstención, cantidad igual al inventario | repositorio sustituible por inyección |
| `configuracion` | defecto, configurado, desconocido, ausente, vacía, sintética, lectura diferida, excepción sin valores | `test_contrato_configuracion`: tipos, valores posibles, ausencia del secreto | `monkeypatch` controla todas las variables |
| `esquemas` | entrada válida, campo ausente, tipo incorrecto, límites 3/500, salida inválida | `test_contrato_esquemas`: 6 campos obligatorios, enum de estados, nulos, ejemplos del OpenAPI válidos, salud sin campos de clave | modelos puros |
| `errores` | nombres de campo, traducción de cada tipo de error, deduplicación, 422/500 | `test_contrato_errores`: código HTTP, campos del contrato común, `campos` solo en 422, sin valores recibidos | funciones puras; sin manejadores async |
| `adaptador_http` | salud, conversión, excepción -> 500, 404, dependencia sustituible | `test_contrato_adaptador_http`: `RespuestaConsulta` (no `dict`) con 6 campos y el estado de la lógica | funciones de ruta llamadas directamente; sin TestClient ni servidor |
| `adaptador_interfaz` | filtro de entradas, `API_URL`, reenvío, API caída, respuesta no JSON | `test_contrato_adaptador_interfaz`: `(int, dict)` con el cuerpo intacto; solo se envía `pregunta` | `urlopen` simulado; la red está bloqueada |
| `contratos` | aceptación de salidas reales y rechazo de cada forma incorrecta; Pydantic 2 | `test_contrato_modelos`: estrictos, sin extras, subclase compatible del esquema público | modelos puros |

Aislamiento común (`tests/parciales/conftest.py`, autouse): borra `GEMINI_API_KEY`, `GOOGLE_API_KEY`, `ENTORNO` y `API_URL` con `monkeypatch` antes de cada prueba, y bloquea `socket.connect`, `connect_ex`, `create_connection`, `getaddrinfo` y `subprocess.Popen`. Ninguna prueba de la carpeta usa `TestClient`, Docker, Uvicorn ni claves reales.

## Pruebas de pares y de cadena

- `tests/parciales/test_pares.py` (35 pruebas): inventario -> búsqueda (repositorio real y doble), búsqueda -> respuestas, respuestas -> esquemas (sin pérdida de valores), respuestas -> adaptador HTTP, configuración -> salud, errores -> esquemas, adaptador HTTP -> adaptador de interfaz (API en proceso; solo se sustituye la red).
- `tests/parciales/test_cadena.py` (32 pruebas): entrada -> búsqueda -> inventario -> respuestas -> adaptador HTTP, validando el contrato en cada eslabón, para los 20 productos DEMO, los casos válidos de `/consulta` de `casos.py` (sin copiarlos) y los cinco tipos de búsqueda; y la cadena completa desde la interfaz.

## Resultado por componente

| Componente | Funciones de prueba | Pruebas ejecutadas (con parámetros) | Defectos | Detectados |
|---|---|---|---|---|
| `inventario` | 8 | 13 | 2 | 2 |
| `busqueda` | 11 | 32 | 1 | 1 |
| `respuestas` | 8 | 17 | 2 | 2 |
| `configuracion` | 7 | 17 | 1 | 1 |
| `esquemas` | 5 | 12 | 1 | 1 |
| `errores` | 5 | 19 | 1 | 1 |
| `adaptador_http` | 6 | 9 | 1 | 1 |
| `adaptador_interfaz` | 7 | 24 | 1 | 1 |
| `contratos` | 6 | 6 | 1 | 1 |
| pares | 7 | 35 | — | — |
| cadena | 4 | 32 | — | — |
| **Total** | **74** | **216** | **11** | **11** |

## Defectos ejecutados

Catálogo: [defectos_parciales.json](defectos_parciales.json). Evidencia de la última ejecución: [evidencia_defectos.json](evidencia_defectos.json) (resultado, pruebas que fallaron, recuentos con y sin defecto, hash del archivo original y confirmación de que no cambió).

| Id | Componente | Archivo | Cambio | Prueba que lo detectó | Resultado |
|---|---|---|---|---|---|
| D-INV-1 | inventario | `servicio/logica.py` | `return tuple(...)` -> `return list(...)` | `test_doble_con_datos_sinteticos_y_vacio`, `test_contrato_inventario` | DETECTADO |
| D-INV-2 | inventario | `servicio/logica.py` | `sku.strip().upper()` -> `sku.strip()` | `test_obtener_normaliza_mayusculas_y_espacios` y otras 2 | DETECTADO |
| D-BUS-1 | busqueda | `servicio/logica.py` | se quita `sku_buscado=skus[0]` | `test_sku_inexistente`, `test_contrato_identificacion` | DETECTADO |
| D-RES-1 | respuestas | `servicio/logica.py` | `p.existencias` -> `p.existencias or None` | `test_cantidad_cero_frente_a_cantidad_desconocida`, `test_contrato_resultado` | DETECTADO |
| D-RES-2 | respuestas | `servicio/logica.py` | `p.existencias` -> `str(p.existencias)` | `test_producto_existente_con_cantidad` y otras 5 | DETECTADO |
| D-CFG-1 | configuracion | `servicio/config.py` | defecto `desarrollo` -> `produccion` | `test_entorno_por_defecto` y otras 2 | DETECTADO |
| D-ESQ-1 | esquemas | `servicio/esquemas.py` | campo `cantidad` -> `existencias` | `test_contrato_esquemas` | DETECTADO |
| D-ERR-1 | errores | `servicio/errores.py` | se refleja el nombre de campo del cliente | `test_campos_sin_duplicados_y_campo_desconocido_no_se_refleja` | DETECTADO |
| D-HTTP-1 | adaptador_http | `servicio/main.py` | `RespuestaConsulta.model_validate(asdict(r))` -> `asdict(r)` | `test_consultar_convierte_resultado` y otras 5 | DETECTADO |
| D-INT-1 | adaptador_interfaz | `interfaz/interfaz_web/main.py` | URL por defecto `http://localhost:8000` | `test_api_url_por_defecto_y_configurada`, `test_reenvio_exitoso` | DETECTADO |
| D-CON-1 | contratos | `servicio/contratos.py` | `if self.producto is None:` -> `if False:` | `test_identificacion_invariantes_y_colecciones` | DETECTADO |

Segundo defecto sobre un mismo componente: `inventario` (D-INV-1 y D-INV-2) y `respuestas` (D-RES-1 y D-RES-2).

**Defectos invisibles desde la API.** D-HTTP-1 y D-INV-1 se ejecutaron también contra la suite HTTP heredada `tests/test_casos_http.py` (90 pruebas con TestClient): **NO DETECTADO** en ambos casos (90 de 90 pasan con el defecto). Solo las pruebas parciales los detectan, porque FastAPI serializa igual un `dict` que un modelo y una lista que una tupla.

En todas las ejecuciones la línea base (sin defecto) pasó, el número de pruebas recolectadas no cambió, no hubo errores de importación y el hash del repositorio original fue el mismo antes y después.

## Cómo repetir una mutación

```powershell
.\.venv\Scripts\python.exe verificar_defectos.py --archivo servicio/config.py `
    --original 'ENTORNO_POR_DEFECTO = "desarrollo"' --reemplazo 'ENTORNO_POR_DEFECTO = "produccion"' `
    --prueba tests/parciales/test_configuracion.py
.\.venv\Scripts\python.exe verificar_defectos.py --catalogo            # los 11 defectos del catálogo
.\.venv\Scripts\python.exe verificar_defectos.py --catalogo --guardar  # y actualiza evidencia_defectos.json
```

El script valida que las rutas estén dentro del repositorio (`servicio/` o `interfaz/interfaz_web/` para el código; `tests/**/test_*.py` para las pruebas), que el texto original aparezca exactamente una vez, copia solo el subconjunto necesario a un directorio temporal (sin `.env`, `.git`, `.venv`, cachés, registros, imágenes ni exportaciones), ejecuta las pruebas sin y con el defecto, y borra la copia. Resultados: `DETECTADO` (código 0), `NO DETECTADO` (1), `INVÁLIDO` (2: línea base rota, sin pruebas, error de sintaxis, de importación o de recolección; nunca cuenta como detección).

## Diagnóstico de integración

```powershell
.\.venv\Scripts\python.exe diagnostico.py --todos
.\.venv\Scripts\python.exe diagnostico.py "¿Cuántas unidades tenemos de DEMO-004?"
```

Recorre entrada -> inventario -> búsqueda -> respuestas -> adaptador HTTP -> configuración, valida el contrato de cada paso e informa el **primer** componente que lo incumple. Los ejemplos `esquema_incompatible` y `campo_renombrado` usan dobles de diagnóstico declarados en el propio script y señalan `respuestas` y `adaptador HTTP`. No imprime la pregunta de un usuario, valores de entorno ni los valores que incumplen un contrato. `--http URL` añade, de forma explícita y opcional, la comparación con un servidor real.

## Comandos de verificación

```powershell
.\.venv\Scripts\python.exe -m pytest tests/parciales -q     # 216 pruebas (Bloque 40: +10 de búsqueda), sin red, Docker ni claves
.\.venv\Scripts\python.exe verificar_parciales.py           # PAR-1 a PAR-5 (vuelve a ejecutar los 11 defectos)
.\.venv\Scripts\python.exe verificar_parciales.py --sin-mutaciones   # rápido; PAR-5 queda NO EJECUTADO (código 2)
```

## Limitaciones

- Las mutaciones son manuales y dirigidas (11), no una mutación exhaustiva; demuestran la capacidad de detección, no la ausencia de defectos.
- PAR-3 es un análisis estático por patrones; la garantía en ejecución la da el bloqueo de red y procesos del `conftest.py` (una prueba que intente conectarse falla).
- Los manejadores `async` de `servicio.errores` y el middleware no se prueban en `tests/parciales/` (necesitan el bucle de eventos, que en Windows abre sockets locales); los cubren las pruebas HTTP heredadas.
- `test_inventario.py` lee `docs/ficha_diseno_funcional.md` (archivo local versionado) para comparar los 20 productos.
- Una detección se basa en que una prueba falle en la copia con el defecto y pase sin él; no se analiza el texto del fallo más allá de mostrarlo como evidencia.

## Pendientes

- Revisión cruzada humana del Bloque 34 (`docs/revision_alcance.md`): PENDIENTE.
- Verificación cruzada del Bloque 38 (`docs/verificacion_cruzada.md`): PENDIENTE.
- Hitos H2 a H5 sin cerrar; el Gate 3 no está aprobado.
