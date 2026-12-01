# stockia
Inteligencia que conoce tu inventario.  Asistente inteligente de inventarios para microempresas.

## Qué es StockIA

StockIA es un asistente de consulta de inventarios para microempresas. Permite que el personal de venta pregunte por un producto (SKU, nombre o descripción) y reciba su disponibilidad con la fuente de los datos, o una abstención explícita cuando la información no basta. El caso de referencia es GL Repuestos, una tienda de repuestos y accesorios para motocicletas. El MVP trabaja solo con datos ficticios, en modo de solo lectura.

> Estado: **Bloque 36** (validación de entradas, errores HTTP y pruebas desde un cliente externo sobre el servicio del hito H1, MODO DEMO), listo para revisión. La revisión cruzada humana del Bloque 34 sigue **pendiente**; los hitos H2 a H5 no están cerrados y el Gate 3 no está aprobado.

## Documentación

- [Ficha de diseño funcional](docs/ficha_diseno_funcional.md): problema de negocio, requerimientos y alcance del MVP, arquitectura, criterios de aceptación y plan por hitos.
- [Registro de revisión cruzada](docs/revision_alcance.md): plantilla pendiente de completar por la persona revisora.
- [Diagrama de arquitectura](docs/diagrama_arquitectura.png) (fuente editable: [docs/generar_diagrama.py](docs/generar_diagrama.py), requiere Pillow).

## Verificaciones del Bloque 33

Requieren Python 3.10+ y solo la librería estándar (en Windows, `py` en lugar de `python` si `python` no está en el PATH):

```powershell
python presupuesto_alcance.py           # presupuesto de 20 h y alcance del MVP
python verificar_ficha.py               # verifica la ficha y el diagrama
python -m unittest discover -s tests    # pruebas de ambos scripts
```

## Verificaciones del Bloque 34

```powershell
py resumen_ficha.py                     # conteos, cobertura RF/RNF -> CA -> hito y horas
py verificar_ficha_completa.py          # verificación completa de la ficha y del registro de revisión
py -m unittest discover -s tests        # pruebas de los Bloques 33 y 34
```

`verificar_ficha_completa.py` devuelve 0 si la ficha y el registro de revisión cumplen todas las comprobaciones automáticas; 1 si la ficha tiene errores; 2 si la ficha cumple, pero la revisión cruzada falta, está PENDIENTE o está incompleta. También lista las comprobaciones que requieren juicio humano, que nunca se aprueban automáticamente.

## Servicio HTTP (Bloque 35, hito H1)

### Objetivo

Exponer la consulta de inventario como API REST (RF-01) con el contrato de `POST /consulta` definido en la sección 4 de la ficha: `estado`, `trace_id`, `respuesta`, `producto`, `cantidad` y `fuente`.

### MODO DEMO frente a integraciones futuras

| | MODO DEMO (actual) | Integraciones futuras (H2 a H4) |
|---|---|---|
| Inventario | 20 productos ficticios en memoria (`DEMO-001` a `DEMO-020`), copia exacta de la ficha | Conector SQLite con datos ficticios y, si sobra margen, un adaptador HTTP simulado |
| Interpretación | Reglas deterministas: SKU, nombre exacto o palabras de la descripción | Orquestación con Gemini sobre una lista cerrada de herramientas (H3) |
| Fuente | `inventario_simulado` | El identificador del conector que entregue la cantidad |
| Datos reales | Ninguno: sin repuestosgl.cl, sin MySQL de producción, sin credenciales | Fuera del MVP |

Todas las respuestas llevan la cabecera `X-StockIA-Modo: DEMO`.

### Arquitectura de tres capas

```text
servicio/
├── esquemas.py   contratos Pydantic (Field con descripción, ejemplo y validación)
├── logica.py     inventario DEMO de solo lectura + interpretación; no importa FastAPI ni conoce HTTP
└── main.py       FastAPI: rutas, OpenAPI, validación y traducción a HTTP; delega en logica.ServicioConsulta
```

El servicio se inyecta con `Depends(obtener_servicio)`: un conector futuro sustituye al repositorio en memoria sin cambiar las rutas.

### Requisitos e instalación

Python 3.10 o superior (probado con 3.13.5). En Windows usa `py` si `python` no está en el PATH.

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1          # en Git Bash: source .venv/Scripts/activate
py -m pip install -r requirements.txt
py verificar_fastapi.py                  # versiones instaladas e importaciones
```

Versiones fijadas (`requirements.txt`): fastapi 0.143.0, uvicorn 0.46.0, pydantic 2.13.3, httpx2 2.13.0 y, desde el Bloque 36, pytest 9.1.1 (solo para pruebas). `fastapi.testclient.TestClient` (Starlette 1.10.0) importa `httpx2`, no `httpx`. El paquete `httpx` no hace falta.

### Iniciar el servidor (solo local)

```powershell
py -m uvicorn servicio.main:app --reload
```

- Salud: http://127.0.0.1:8000/salud
- Swagger UI: http://127.0.0.1:8000/docs
- ReDoc: http://127.0.0.1:8000/redoc
- Esquema: http://127.0.0.1:8000/openapi.json

No necesita `GEMINI_API_KEY` ni ninguna otra clave. Uvicorn escucha en `127.0.0.1`; no uses `--host 0.0.0.0`.

### Rutas

| Ruta | Propósito |
|---|---|
| `POST /consulta` | Ruta principal del MVP (RF-01 a RF-04). |
| `GET /salud` | Comprobación técnica auxiliar; no es un requisito del MVP. |
| `GET /productos/{sku}` | Extensión técnica de prueba, de solo lectura; no está en el diseño aprobado ni tiene criterios propios. |

### Ejemplos de petición

En Windows PowerShell 5.1, `Invoke-RestMethod` interpreta como ISO-8859-1 las respuestas JSON sin `charset` y muestra mal las tildes. Este bloque lee los bytes como UTF-8:

```powershell
$cuerpo = [Text.Encoding]::UTF8.GetBytes((@{ pregunta = '¿Cuántas unidades hay del SKU DEMO-001?' } | ConvertTo-Json))
$r = Invoke-WebRequest http://127.0.0.1:8000/consulta -Method Post -ContentType 'application/json; charset=utf-8' -Body $cuerpo -UseBasicParsing
[Text.Encoding]::UTF8.GetString($r.RawContentStream.ToArray()) | ConvertFrom-Json
```

En PowerShell 7 basta con `Invoke-RestMethod`.

### Ejemplos de respuesta

Producto existente (HTTP 200):

```json
{"estado": "respondida", "trace_id": "fe13147414ff4d318168ec933d02b25d",
 "respuesta": "Filtro de aceite FA-150 (DEMO-001): 12 unidades disponibles según inventario_simulado.",
 "producto": {"sku": "DEMO-001", "nombre": "Filtro de aceite FA-150"}, "cantidad": 12, "fuente": "inventario_simulado"}
```

Producto sin existencias (`DEMO-002`, HTTP 200): `estado = "respondida"` y `cantidad = 0`. No es una abstención.

SKU inexistente (`DEMO-999`, HTTP 200):

```json
{"estado": "abstencion", "trace_id": "4d7c95a92d834f9aa6b1877cf7798028",
 "respuesta": "No encontré el SKU DEMO-999 en el inventario de demostración. Precisa el SKU, el nombre o la descripción del producto.",
 "producto": null, "cantidad": null, "fuente": null}
```

Pregunta vacía, campo ausente, menos de 3 o más de 500 caracteres, tipo incorrecto o JSON malformado (HTTP 422): `estado = "error_validacion"` con los 6 campos del contrato y `cantidad = null`, más el contrato común de error (`codigo`, `mensaje`, `campos`; ver "Validación y errores"). Un fallo inesperado devuelve HTTP 500 con `estado = "error_interno"` y `codigo = "error_interno"`.

### Pruebas y verificadores

Con el entorno virtual activo:

```powershell
py verificar_fastapi.py               # entorno: versiones e importaciones
py verificar_servicio.py              # Parte A: documentación; Parte B: CA-01 a CA-19 (PASA, PENDIENTE o FALLA)
py -m unittest discover -s tests      # pruebas de los Bloques 33, 34 y 35
```

`verificar_servicio.py` devuelve 0 si ninguna comprobación FALLA. Solo los criterios del hito H1 (CA-01, CA-02, CA-03, CA-18 y CA-19) pueden figurar como PASA. Los de H2 a H4 siguen PENDIENTE aunque su verificación preliminar con el inventario DEMO pase. Sin el entorno virtual, las pruebas del servicio aparecen como omitidas (`skipped`), no como aprobadas.

## Validación y errores (Bloque 36)

### Validaciones de entrada

| Entrada | Regla | Resultado |
|---|---|---|
| `pregunta` (POST /consulta) | Texto; se quitan espacios en los extremos; entre 3 y 500 caracteres | 422 si está vacía, solo tiene espacios, tiene 1-2 caracteres, supera 500, no es texto o falta |
| Cuerpo de POST /consulta | Objeto JSON válido | 422 si el JSON está malformado, falta o no es un objeto |
| `sku` (GET /productos/{sku}) | `DEMO-` y 3 dígitos (sin distinguir mayúsculas), validado con `Path(pattern=...)` | `DEMO-ABC` 422 · `DEMO-999` 404 · `DEMO-002` 200 con cantidad 0 |

**Límite mínimo.** La ficha solo exige rechazar `""` (CA-02) y 501 caracteres (CA-03); no fija un mínimo. Se adopta 3, como en el material del curso: una pregunta de 1 o 2 caracteres no puede contener un SKU, un nombre ni dos palabras de una descripción, así que en el Bloque 35 solo producía una abstención. Todas las preguntas citadas en los CA siguen siendo válidas (lo comprueba `test_limites_no_contradicen_la_ficha`).

Los códigos HTTP los decide la capa HTTP (`servicio/main.py` y `servicio/errores.py`), no la lógica de inventario ni un modelo de IA: la lógica solo informa si un producto existe.

### Contrato común de error

```json
{"codigo": "entrada_invalida", "mensaje": "La petición no cumple el formato esperado.",
 "campos": [{"campo": "pregunta", "problema": "La pregunta no cumple la longitud permitida (3 a 500 caracteres)."}]}
```

| HTTP | `codigo` | Cuándo |
|---|---|---|
| 404 | `no_encontrado` | Ruta inexistente o SKU con formato válido que no existe |
| 405 | `metodo_no_permitido` | Método no admitido, por ejemplo `GET /consulta` (incluye la cabecera `Allow`) |
| 422 | `entrada_invalida` | La petición no cumple el esquema; `campos` indica qué campo y por qué |
| 500 | `error_interno` | Excepción inesperada; mensaje fijo `Ocurrió un error inesperado.` |

`campos` solo aparece en los 422. Los textos son fijos: nunca copian el valor recibido (`input` de Pydantic), el texto de una excepción, rutas de archivos ni trazas. Modelos Pydantic: `CampoInvalido` y `RespuestaError` en `servicio/esquemas.py`; manejadores en `servicio/errores.py`.

**POST /consulta conserva el contrato de la ficha.** Sus errores 422 y 500 (`ErrorConsulta`) mantienen los 6 campos (`estado`, `trace_id`, `respuesta`, `producto`, `cantidad`, `fuente`), exigidos por CA-02, CA-03 y CA-19, y añaden `codigo`, `mensaje` y `campos`. Las respuestas 200 (`respondida` y `abstencion`) no cambian: siguen teniendo exactamente los 6 campos. Una consulta sin información suficiente sigue siendo una abstención con HTTP 200, no un error.

### Cambios respecto al Bloque 35

| Antes (Bloque 35) | Ahora (Bloque 36) |
|---|---|
| 422 de POST /consulta: solo los 6 campos | Los 6 campos + `codigo`, `mensaje`, `campos` |
| 500 de POST /consulta: solo los 6 campos | Los 6 campos + `codigo`, `mensaje` |
| Pregunta de 1-2 caracteres: abstención 200 | 422 (`entrada_invalida`) |
| 404 de /productos: `{"detalle": "..."}` (modelo `ErrorDetalle`, eliminado) | `{"codigo": "no_encontrado", "mensaje": "..."}` |
| /productos con SKU mal formado: 404 | 422 con `campos: [{"campo": "sku", ...}]` |
| 422 de /productos y 404/405 de enrutamiento: formato estándar de FastAPI (`detail`; el 422 repetía `input`) | Contrato común, sin valores recibidos |

Pruebas del Bloque 35 que evolucionaron por el cambio de formato: `test_esquema_estable` (los 422 tienen ahora 9 campos) y, en `verificar_servicio.py`, A-04 (422/500 documentan `ErrorConsulta`) y A-05 (lista de modelos). Los criterios de aceptación no cambian.

### OpenAPI

Cada ruta documenta solo los estados que puede devolver: `GET /salud` 200; `POST /consulta` 200, 422 y 500 (`ErrorConsulta`); `GET /productos/{sku}` 200, 404, 422 y 500 (`RespuestaError`). El esquema `/openapi.json` publica `RespuestaError`, `CampoInvalido` y `ErrorConsulta`, el patrón del SKU y los límites `minLength`/`maxLength` de la pregunta, y ya no publica `HTTPValidationError`.

### Tabla de casos, cliente externo y registro

- `casos.py`: tabla `CASOS` (8 casos válidos V- y 11 inválidos I-) y `ejecutar_caso(cliente, caso) -> (ok, estado_http, cuerpo)`, válida para cualquier cliente con `.request()`.
- `tests/test_casos_http.py`: pruebas pytest; cada caso de la tabla es una prueba independiente con `TestClient`.
- `cliente_externo.py`: ejecuta la misma tabla por HTTP real (httpx2) contra Uvicorn. Código 0 si todo pasa, 1 si algún caso falla, 2 si el servidor no está disponible. No imprime preguntas ni cuerpos.
- `registrar_pruebas.py`: ejecuta la tabla contra Uvicorn, comprueba la cobertura mínima y escribe [docs/registro_pruebas.md](docs/registro_pruebas.md). Sin servidor no escribe nada; si algo falla, el registro dice NO APROBADO.

```powershell
.\.venv\Scripts\python.exe -m pytest -q                      # pruebas heredadas + Bloque 36
# terminal 1
.\.venv\Scripts\python.exe -m uvicorn servicio.main:app --host 127.0.0.1 --port 8000
# terminal 2
.\.venv\Scripts\python.exe cliente_externo.py                 # URL opcional: cliente_externo.py http://127.0.0.1:8000
.\.venv\Scripts\python.exe registrar_pruebas.py
```

### Riesgo residual: trazas de Uvicorn en errores 500

El cliente recibe siempre el 500 genérico y el logger de StockIA (`stockia.http`) registra solo `trace_id`, estado y el tipo de excepción. Pero cuando una excepción no controlada llega al manejador global (por ejemplo, si falla la dependencia `obtener_servicio`), Starlette la vuelve a lanzar después de responder y **Uvicorn la registra con su traza y su mensaje completos** (logger `uvicorn.error`). Se comprobó con un servidor real y un secreto sintético: el cuerpo de la respuesta no lo contenía, pero la salida del servidor sí (una vez por petición). Por eso no se puede afirmar que todos los logs estén libres de datos sensibles. Las excepciones dentro de `ServicioConsulta.consultar` sí se capturan en la ruta y no llegan a Uvicorn. Mitigar este riesgo (por ejemplo, con un middleware que capture la excepción y registre solo su tipo, o con la configuración de logs del servicio) corresponde a CA-16 (hito H4); no se desactivaron registros globales.

### Funcionalidades pendientes

- **H2:** conector con interfaz común y búsqueda sobre una fuente persistente de datos ficticios (CA-04 a CA-07).
- **H3:** consulta de existencias con consultas predefinidas y parametrizadas (CA-08 a CA-10, CA-15).
- **H4:** respuestas con Gemini y abstención, configuración de logs del servicio (CA-16) y Docker (CA-17).
- **H5:** pruebas de aceptación, documentación final y defensa.
- **Bloque 34:** revisión cruzada humana en `docs/revision_alcance.md`.
