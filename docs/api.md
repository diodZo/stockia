# Referencia de la API — StockIA

> Generado por `generar_api_md.py` a partir de OpenAPI (`servicio.main.app.openapi()`) y de respuestas obtenidas ejecutando cada ejemplo de `ejemplos_api.py` contra la aplicación. **No editar a mano**: `generar_api_md.py --comprobar` detecta cualquier diferencia.

- Versión de la API: 0.2.0 · OpenAPI 3.1.0 · huella del contrato: `f24d3f3aafac`
- Operaciones de negocio: 3 · ejemplos ejecutados: 12
- Ejecución: en proceso (TestClient), **MODO DEMO** con el motor simulado salvo donde el ejemplo indica otra configuración. Sin red, sin Gemini y sin inventarios reales. Los datos son ficticios.

## Cómo usar esta referencia

- **Ruta A** (sin Docker, ver README): la API escucha en `http://127.0.0.1:8000`.
- **Ruta B** (Docker Compose): la API escucha en `http://127.0.0.1:8099`. Cambia el puerto en los comandos.
- Los comandos de **PowerShell** usan `curl.exe` para GET (en Windows PowerShell 5.1 `curl` es un alias de `Invoke-WebRequest`) e `Invoke-RestMethod` con `ConvertTo-Json` para POST, sin JSON entre comillas que PowerShell pueda alterar. Los de **Bash** usan `curl`.
- `Invoke-RestMethod` muestra la respuesta como objeto; en los ejemplos de error (4xx/5xx) el bloque `try/catch` imprime el código HTTP y el JSON de error.
- La documentación interactiva está en `/docs` mientras el servicio está en marcha.

## Conceptos que hay que distinguir

- **`cantidad: 0` frente a `cantidad: null`.** `0` es un dato leído de la fuente: el producto existe y está agotado (API-03). `null` significa que no hay cantidad que informar: abstención, error o servicio no disponible (API-04, API-05, API-11). StockIA nunca convierte uno en otro.
- **Abstención (200) frente a 422 y 404.** Una abstención es una respuesta válida a una pregunta bien formada que no identifica un único producto (`estado: "abstencion"`, API-04). Un **422** indica que la petición no cumple el contrato y no se llegó a consultar (API-05, API-08, API-09, API-12). Un **404** solo lo devuelve `GET /productos/{sku}` con un SKU bien formado que no existe (API-07).
- **`trace_id`.** Toda respuesta de `POST /consulta`, incluidos sus errores, lleva un identificador único para seguir la consulta en los registros. Cambia en cada petición: aquí se muestra como `<trace-id>`.
- **Cabeceras.** Toda respuesta lleva `X-StockIA-Modo: DEMO` y `X-StockIA-Motor` (`simulado`, `respaldo` o `ninguno`).

## Operaciones

| Método | Ruta | Resumen | Estados declarados | Ejemplos |
|---|---|---|---|---|
| GET | `/salud` | Estado del servicio | 200, 503 | API-01, API-10 |
| POST | `/consulta` | Consultar existencias de un producto | 200, 422, 500, 503 | API-02, API-03, API-04, API-05, API-09, API-11, API-12 |
| GET | `/productos/{sku}` | Obtener un producto DEMO por SKU | 200, 404, 422, 500, 503 | API-06, API-07, API-08 |

## `GET /salud`

**Estado del servicio.** Comprobación técnica auxiliar. Responde sin Gemini, sin claves y sin credenciales. Informa el entorno y si GEMINI_API_KEY está definida ('configurado') o no ('sin clave'), nunca su valor. 'configurado' no valida la clave ni comprueba la conexión con Gemini. Bloque 41: `motor` declara el modo solicitado y el activo; con respaldo autorizado `motor.activo` es 'respaldo'. Si el motor solicitado no está disponible y el respaldo no está permitido responde 503 (el healthcheck de Docker marca el contenedor 'unhealthy').

### Parámetros

Sin parámetros.

### Cuerpo JSON

Sin cuerpo.

### Estados HTTP

| Código | Esquema | Significado | Ejemplo |
|---|---|---|---|
| 200 | `RespuestaSalud` | El servicio está disponible (JSON): motor 'simulado' o 'respaldo'. | API-01 |
| 503 | `ErrorSalud` | Motor solicitado no disponible y respaldo no permitido: codigo 'servicio_no_disponible'. | API-10 |

### Ejemplos

#### API-01 — Salud normal: motor simulado activo

PowerShell:

```powershell
curl.exe -s -i http://127.0.0.1:8000/salud
```

Bash:

```bash
curl -s -i http://127.0.0.1:8000/salud
```

Respuesta obtenida: **HTTP 200** · `x-stockia-modo: DEMO`, `x-stockia-motor: simulado`

```json
{
  "estado": "ok",
  "servicio": "StockIA",
  "version": "0.2.0",
  "modo": "DEMO",
  "entorno": "desarrollo",
  "modelo": "sin clave",
  "motor": {
    "solicitado": "simulado",
    "activo": "simulado",
    "respaldo_permitido": false,
    "respaldo_en_uso": false,
    "integracion_disponible": true
  }
}
```

Sin variables, StockIA usa el motor simulado (reglas DEMO). `modelo` solo dice si existe GEMINI_API_KEY; nunca muestra su valor ni significa que Gemini funcione.

#### API-10 — Salud sin motor disponible (MODELO=real, sin respaldo)

Requiere arrancar StockIA con otra configuración (en la terminal del servidor, antes de `uvicorn`): `$env:MODELO = 'real'; $env:PERMITIR_RESPALDO = '0'`. Al terminar, quítalas con `Remove-Item Env:MODELO, Env:PERMITIR_RESPALDO`. No usa ninguna clave.

PowerShell:

```powershell
curl.exe -s -i http://127.0.0.1:8000/salud
```

Bash:

```bash
curl -s -i http://127.0.0.1:8000/salud
```

Respuesta obtenida: **HTTP 503** · `x-stockia-modo: DEMO`, `x-stockia-motor: ninguno`

```json
{
  "codigo": "servicio_no_disponible",
  "mensaje": "El motor de interpretación solicitado no está disponible y el respaldo no está permitido.",
  "motor": {
    "solicitado": "real",
    "activo": "ninguno",
    "respaldo_permitido": false,
    "respaldo_en_uso": false,
    "integracion_disponible": false
  }
}
```

El cliente de Gemini no está implementado. Sin `PERMITIR_RESPALDO=1` StockIA lo declara con un 503 visible en lugar de sustituir el motor en silencio. No usa ninguna clave.

## `POST /consulta`

**Consultar existencias de un producto.** Recibe una pregunta en lenguaje natural y responde con producto, cantidad y fuente, o con una abstención explícita si no se identifica un único producto. Siempre devuelve `trace_id` y `estado`. MODO DEMO: inventario simulado e interpretación por reglas, sin IA.

### Parámetros

Sin parámetros.

### Cuerpo JSON

Esquema `PeticionConsulta` (obligatorio).

| Campo | Tipo | Obligatorio | Reglas | Descripción |
|---|---|---|---|---|
| `pregunta` | texto | sí | longitud 3–500 | Pregunta sobre el inventario de demostración. Puede incluir un SKU (DEMO-NNN), el nombre o la descripción de un producto. Entre 3 y 500 caracteres tras quitar espacios en los extremos. |

### Estados HTTP

| Código | Esquema | Significado | Ejemplo |
|---|---|---|---|
| 200 | `RespuestaConsulta` | Consulta resuelta: estado 'respondida' o 'abstencion' (JSON). | API-02, API-03, API-04 |
| 422 | `ErrorConsulta` | Petición inválida: codigo 'entrada_invalida' con `campos`, estado 'error_validacion' y cantidad null (JSON). | API-05, API-09, API-12 |
| 500 | `ErrorConsulta` | Error inesperado: codigo y estado 'error_interno', cantidad null (JSON). | sin ejemplo: Solo se produce ante un fallo interno inesperado; provocarlo exige inyectar una excepción en el código (lo cubren tests/test_casos_http.py y la fuga F-04). |
| 503 | `ErrorConsulta` | Motor solicitado no disponible y respaldo no permitido: codigo 'servicio_no_disponible', estado 'no_disponible', cantidad null (JSON). | API-11 |

### Ejemplos

#### API-02 — Producto disponible (DEMO-001)

PowerShell:

```powershell
$cuerpo = @{ pregunta = 'DEMO-001' } | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/consulta -ContentType 'application/json; charset=utf-8' -Body $cuerpo
```

Bash:

```bash
curl -s -i -X POST http://127.0.0.1:8000/consulta -H 'Content-Type: application/json' -d '{"pregunta": "DEMO-001"}'
```

Respuesta obtenida: **HTTP 200** · `x-stockia-modo: DEMO`, `x-stockia-motor: simulado`

```json
{
  "estado": "respondida",
  "trace_id": "<trace-id>",
  "respuesta": "Filtro de aceite FA-150 (DEMO-001): 12 unidades disponibles según inventario_simulado.",
  "producto": {
    "sku": "DEMO-001",
    "nombre": "Filtro de aceite FA-150"
  },
  "cantidad": 12,
  "fuente": "inventario_simulado"
}
```

El motor identifica el SKU; la cantidad (12) y la fuente se leen del inventario simulado.

#### API-03 — Producto agotado (DEMO-002): cantidad 0, no null

PowerShell:

```powershell
$cuerpo = @{ pregunta = 'DEMO-002' } | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/consulta -ContentType 'application/json; charset=utf-8' -Body $cuerpo
```

Bash:

```bash
curl -s -i -X POST http://127.0.0.1:8000/consulta -H 'Content-Type: application/json' -d '{"pregunta": "DEMO-002"}'
```

Respuesta obtenida: **HTTP 200** · `x-stockia-modo: DEMO`, `x-stockia-motor: simulado`

```json
{
  "estado": "respondida",
  "trace_id": "<trace-id>",
  "respuesta": "Pastillas de freno delanteras PF-110 (DEMO-002): 0 unidades. El producto existe, pero no tiene stock según inventario_simulado.",
  "producto": {
    "sku": "DEMO-002",
    "nombre": "Pastillas de freno delanteras PF-110"
  },
  "cantidad": 0,
  "fuente": "inventario_simulado"
}
```

`cantidad: 0` es un dato: el producto existe y no tiene stock. No es una abstención.

#### API-04 — Consulta sin resultado (DEMO-999): abstención

PowerShell:

```powershell
$cuerpo = @{ pregunta = 'DEMO-999' } | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/consulta -ContentType 'application/json; charset=utf-8' -Body $cuerpo
```

Bash:

```bash
curl -s -i -X POST http://127.0.0.1:8000/consulta -H 'Content-Type: application/json' -d '{"pregunta": "DEMO-999"}'
```

Respuesta obtenida: **HTTP 200** · `x-stockia-modo: DEMO`, `x-stockia-motor: simulado`

```json
{
  "estado": "abstencion",
  "trace_id": "<trace-id>",
  "respuesta": "No encontré el SKU DEMO-999 en el inventario de demostración. Precisa el SKU, el nombre o la descripción del producto.",
  "producto": null,
  "cantidad": null,
  "fuente": null
}
```

La petición es válida (200) pero no hay un producto que informar: StockIA se abstiene con producto, cantidad y fuente en null. No inventa una cantidad.

#### API-05 — Cuerpo inválido: falta `pregunta`

PowerShell:

```powershell
$cuerpo = @{ texto = 'DEMO-001' } | ConvertTo-Json
try { Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/consulta -ContentType 'application/json; charset=utf-8' -Body $cuerpo } catch { "HTTP $($_.Exception.Response.StatusCode.value__)"; $_.ErrorDetails.Message }
```

Bash:

```bash
curl -s -i -X POST http://127.0.0.1:8000/consulta -H 'Content-Type: application/json' -d '{"texto": "DEMO-001"}'
```

Respuesta obtenida: **HTTP 422** · `x-stockia-modo: DEMO`, `x-stockia-motor: simulado`

```json
{
  "estado": "error_validacion",
  "trace_id": "<trace-id>",
  "respuesta": "Petición inválida: Falta el campo obligatorio.",
  "producto": null,
  "cantidad": null,
  "fuente": null,
  "codigo": "entrada_invalida",
  "mensaje": "La petición no cumple el formato esperado.",
  "campos": [
    {
      "campo": "pregunta",
      "problema": "Falta el campo obligatorio."
    }
  ]
}
```

El cuerpo no cumple el esquema: 422 con `campos` que nombra lo que falta. No repite la clave ni el valor enviados.

#### API-09 — Pregunta de 501 caracteres

PowerShell:

```powershell
$cuerpo = @{ pregunta = ('x' * 501) } | ConvertTo-Json
try { Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/consulta -ContentType 'application/json; charset=utf-8' -Body $cuerpo } catch { "HTTP $($_.Exception.Response.StatusCode.value__)"; $_.ErrorDetails.Message }
```

Bash:

```bash
curl -s -i -X POST http://127.0.0.1:8000/consulta -H 'Content-Type: application/json' -d "{\"pregunta\": \"$(printf 'x%.0s' $(seq 501))\"}"
```

Respuesta obtenida: **HTTP 422** · `x-stockia-modo: DEMO`, `x-stockia-motor: simulado`

```json
{
  "estado": "error_validacion",
  "trace_id": "<trace-id>",
  "respuesta": "Petición inválida: La pregunta no cumple la longitud permitida (3 a 500 caracteres).",
  "producto": null,
  "cantidad": null,
  "fuente": null,
  "codigo": "entrada_invalida",
  "mensaje": "La petición no cumple el formato esperado.",
  "campos": [
    {
      "campo": "pregunta",
      "problema": "La pregunta no cumple la longitud permitida (3 a 500 caracteres)."
    }
  ]
}
```

La pregunta admite de 3 a 500 caracteres tras quitar espacios en los extremos.

#### API-11 — Consulta sin motor disponible (MODELO=real, sin respaldo)

Requiere arrancar StockIA con otra configuración (en la terminal del servidor, antes de `uvicorn`): `$env:MODELO = 'real'; $env:PERMITIR_RESPALDO = '0'`. Al terminar, quítalas con `Remove-Item Env:MODELO, Env:PERMITIR_RESPALDO`. No usa ninguna clave.

PowerShell:

```powershell
$cuerpo = @{ pregunta = 'DEMO-001' } | ConvertTo-Json
try { Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/consulta -ContentType 'application/json; charset=utf-8' -Body $cuerpo } catch { "HTTP $($_.Exception.Response.StatusCode.value__)"; $_.ErrorDetails.Message }
```

Bash:

```bash
curl -s -i -X POST http://127.0.0.1:8000/consulta -H 'Content-Type: application/json' -d '{"pregunta": "DEMO-001"}'
```

Respuesta obtenida: **HTTP 503** · `x-stockia-modo: DEMO`, `x-stockia-motor: ninguno`

```json
{
  "estado": "no_disponible",
  "trace_id": "<trace-id>",
  "respuesta": "StockIA no puede interpretar consultas ahora: el motor solicitado no está disponible. No se informa ninguna cantidad.",
  "producto": null,
  "cantidad": null,
  "fuente": null,
  "codigo": "servicio_no_disponible",
  "mensaje": "El motor de interpretación solicitado no está disponible y el respaldo no está permitido."
}
```

Aunque DEMO-001 existe, sin motor autorizado no se informa ninguna cantidad.

#### API-12 — JSON mal formado

PowerShell:

```powershell
$cuerpo = '{"pregunta": '
try { Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/consulta -ContentType 'application/json; charset=utf-8' -Body $cuerpo } catch { "HTTP $($_.Exception.Response.StatusCode.value__)"; $_.ErrorDetails.Message }
```

Bash:

```bash
curl -s -i -X POST http://127.0.0.1:8000/consulta -H 'Content-Type: application/json' -d '{"pregunta": '
```

Respuesta obtenida: **HTTP 422** · `x-stockia-modo: DEMO`, `x-stockia-motor: simulado`

```json
{
  "estado": "error_validacion",
  "trace_id": "<trace-id>",
  "respuesta": "Petición inválida: El cuerpo no es un JSON válido.",
  "producto": null,
  "cantidad": null,
  "fuente": null,
  "codigo": "entrada_invalida",
  "mensaje": "La petición no cumple el formato esperado.",
  "campos": [
    {
      "campo": "cuerpo",
      "problema": "El cuerpo no es un JSON válido."
    }
  ]
}
```

El cuerpo no es JSON válido: mismo contrato de error 422, con `campos` que señala el cuerpo.

## `GET /productos/{sku}`

**Obtener un producto DEMO por SKU.** Extensión técnica de prueba, de solo lectura, sobre el inventario simulado. No está en el diseño aprobado de la sección 3 ni tiene criterios de aceptación propios. El SKU debe tener el formato `DEMO-NNN`: `DEMO-ABC` es una petición inválida (422); `DEMO-999` es válido pero no existe (404); `DEMO-002` existe con 0 unidades (200).

### Parámetros

| Parámetro | Ubicación | Tipo | Obligatorio | Reglas | Descripción |
|---|---|---|---|---|---|
| `sku` | path | texto | sí | patrón `^[Dd][Ee][Mm][Oo]-\d{3}$` | SKU del producto con formato DEMO-NNN, por ejemplo DEMO-002. |

### Cuerpo JSON

Sin cuerpo.

### Estados HTTP

| Código | Esquema | Significado | Ejemplo |
|---|---|---|---|
| 200 | `ProductoDetalle` | Producto encontrado, incluso con cantidad 0 (JSON). | API-06 |
| 404 | `RespuestaError` | SKU con formato válido que no existe en el inventario de demostración: codigo 'no_encontrado'. | API-07 |
| 422 | `RespuestaError` | SKU mal formado (no cumple DEMO-NNN): codigo 'entrada_invalida' con `campos`. | API-08 |
| 500 | `RespuestaError` | Error inesperado: codigo 'error_interno', sin detalle interno. | sin ejemplo: Igual que en POST /consulta: requiere inyectar un fallo interno. |
| 503 | `RespuestaError` | Motor solicitado no disponible y respaldo no permitido: codigo 'servicio_no_disponible'. | sin ejemplo: Mismo mecanismo que API-10 y API-11 (dependencia obtener_servicio con MODELO=real sin respaldo); el cuerpo es el contrato común de error. |

### Ejemplos

#### API-06 — SKU existente

PowerShell:

```powershell
curl.exe -s -i http://127.0.0.1:8000/productos/DEMO-001
```

Bash:

```bash
curl -s -i http://127.0.0.1:8000/productos/DEMO-001
```

Respuesta obtenida: **HTTP 200** · `x-stockia-modo: DEMO`, `x-stockia-motor: simulado`

```json
{
  "sku": "DEMO-001",
  "nombre": "Filtro de aceite FA-150",
  "descripcion": "Filtro de aceite de papel para motor de 150 cc",
  "cantidad": 12,
  "fuente": "inventario_simulado"
}
```

Ficha del producto leída del inventario simulado.

#### API-07 — SKU válido inexistente (DEMO-999)

PowerShell:

```powershell
curl.exe -s -i http://127.0.0.1:8000/productos/DEMO-999
```

Bash:

```bash
curl -s -i http://127.0.0.1:8000/productos/DEMO-999
```

Respuesta obtenida: **HTTP 404** · `x-stockia-modo: DEMO`, `x-stockia-motor: simulado`

```json
{
  "codigo": "no_encontrado",
  "mensaje": "No existe ese SKU en el inventario de demostración."
}
```

El formato es válido pero el SKU no existe: 404 `no_encontrado`. En `POST /consulta` el mismo SKU produce una abstención 200 (API-04).

#### API-08 — SKU mal formado (DEMO-ABC)

PowerShell:

```powershell
curl.exe -s -i http://127.0.0.1:8000/productos/DEMO-ABC
```

Bash:

```bash
curl -s -i http://127.0.0.1:8000/productos/DEMO-ABC
```

Respuesta obtenida: **HTTP 422** · `x-stockia-modo: DEMO`, `x-stockia-motor: simulado`

```json
{
  "codigo": "entrada_invalida",
  "mensaje": "La petición no cumple el formato esperado.",
  "campos": [
    {
      "campo": "sku",
      "problema": "El SKU debe tener el formato DEMO-NNN (tres dígitos)."
    }
  ]
}
```

El SKU no cumple el patrón DEMO-NNN: 422 antes de consultar el inventario, sin eco del valor.

## Esquemas

Campos de cada esquema declarado en OpenAPI (las `$ref` ya están resueltas).

### `CampoInvalido`

Campo de la petición que no cumple el formato. Nunca incluye el valor recibido.

| Campo | Tipo | Obligatorio | Reglas | Descripción |
|---|---|---|---|---|
| `campo` | texto | sí | — | Nombre del campo o parte de la petición: 'pregunta', 'sku' o 'cuerpo'. |
| `problema` | texto | sí | — | Problema detectado, con un texto estable que no repite el valor recibido. |

### `ErrorConsulta`

Error de POST /consulta (422 o 500).  Conserva los 6 campos del contrato de la ficha (estado 'error_validacion' o 'error_interno', trace_id, cantidad null; CA-02, CA-03, CA-19) y añade el contrato común: codigo, mensaje y campos.

| Campo | Tipo | Obligatorio | Reglas | Descripción |
|---|---|---|---|---|
| `estado` | "respondida" \| "abstencion" \| "error_validacion" \| "error_interno" \| "no_disponible" | sí | — | Resultado de la consulta: 'respondida' (producto identificado y cantidad leída de la fuente), 'abstencion' (no hay información suficiente o el producto no existe), 'error_validacion' (la petición no cumple el esquema, HTTP 422), 'error_interno' (fallo inesperado, HTTP 500) o 'no_disponible' (el motor solicitado no está disponible y no hay respaldo autorizado, HTTP 503). |
| `trace_id` | texto | sí | longitud 1–∞ | Identificador de seguimiento único de la consulta, para trazabilidad y logs. |
| `respuesta` | texto | sí | — | Texto para la vendedora. En una abstención explica qué falta; nunca incluye cantidades inventadas. |
| `producto` | ProductoResumen \| null | sí | — | Producto identificado, o null si no se identificó un único producto. |
| `cantidad` | entero \| null | sí | ≥ 0.0 | Existencias leídas de la fuente. 0 significa producto existente sin stock; null significa que no hay cantidad que informar (abstención o error). |
| `fuente` | texto \| null | sí | — | Identificador del origen de la cantidad, o null cuando no se informa cantidad. |
| `codigo` | "entrada_invalida" \| "no_encontrado" \| "metodo_no_permitido" \| "error_interno" \| "servicio_no_disponible" | sí | — | Código estable: 'entrada_invalida' (422) o 'error_interno' (500). |
| `mensaje` | texto | sí | — | Mensaje comprensible y estable, sin valores recibidos ni detalles internos. |
| `campos` | lista de CampoInvalido \| null | no | — | Campos inválidos (solo en errores 422). Se omite cuando no corresponde. |

### `ErrorSalud`

GET /salud cuando el motor solicitado no está disponible y no hay respaldo autorizado (HTTP 503, Bloque 41).  Contrato común de error (codigo 'servicio_no_disponible', mensaje fijo) más el bloque `motor`, para que el operador vea qué se pidió y por qué no se sustituyó. Nunca incluye valores de configuración sensibles.

| Campo | Tipo | Obligatorio | Reglas | Descripción |
|---|---|---|---|---|
| `codigo` | "entrada_invalida" \| "no_encontrado" \| "metodo_no_permitido" \| "error_interno" \| "servicio_no_disponible" | sí | — | Código estable para consumidores automatizados: 'entrada_invalida' (422), 'no_encontrado' (404), 'metodo_no_permitido' (405), 'error_interno' (500) o 'servicio_no_disponible' (503). |
| `mensaje` | texto | sí | — | Mensaje comprensible y estable. No incluye valores recibidos, trazas ni rutas internas. |
| `campos` | lista de CampoInvalido \| null | no | — | Campos inválidos (solo en errores 422). Se omite cuando no corresponde. |
| `motor` | EstadoMotorSalud | sí | — | Motor solicitado; 'activo' es 'ninguno'. |

### `EstadoMotorSalud`

Motor de interpretación en uso (Bloque 41). Información no sensible: nunca incluye la clave.

| Campo | Tipo | Obligatorio | Reglas | Descripción |
|---|---|---|---|---|
| `solicitado` | "simulado" \| "real" \| "invalido" | sí | — | Modo pedido en la variable MODELO: 'simulado' (por defecto), 'real' o 'invalido' (no reconocido). |
| `activo` | "simulado" \| "real" \| "respaldo" \| "ninguno" | sí | — | Motor que atiende realmente: 'simulado' (reglas DEMO), 'respaldo' (reglas DEMO que SUSTITUYEN al modelo real por autorización explícita), 'real' o 'ninguno' (no disponible: HTTP 503). |
| `respaldo_permitido` | booleano | sí | — | PERMITIR_RESPALDO=1. Falso por defecto. |
| `respaldo_en_uso` | booleano | sí | — | Verdadero solo si el motor activo es 'respaldo'. |
| `integracion_disponible` | booleano | sí | — | Si la integración SOLICITADA está disponible. Con 'real' es falso: el cliente de Gemini no está implementado, aunque GEMINI_API_KEY esté configurada. |

### `PeticionConsulta`

Pregunta de inventario en lenguaje natural.

| Campo | Tipo | Obligatorio | Reglas | Descripción |
|---|---|---|---|---|
| `pregunta` | texto | sí | longitud 3–500 | Pregunta sobre el inventario de demostración. Puede incluir un SKU (DEMO-NNN), el nombre o la descripción de un producto. Entre 3 y 500 caracteres tras quitar espacios en los extremos. |

### `ProductoDetalle`

Ficha de un producto ficticio del inventario de demostración (extensión técnica de prueba).

| Campo | Tipo | Obligatorio | Reglas | Descripción |
|---|---|---|---|---|
| `sku` | texto | sí | — | SKU del producto. |
| `nombre` | texto | sí | — | Nombre comercial del producto. |
| `descripcion` | texto | sí | — | Descripción del producto. |
| `cantidad` | entero | sí | ≥ 0.0 | Existencias en la fuente; 0 significa sin stock. |
| `fuente` | texto | sí | — | Identificador del origen de la cantidad. |

### `ProductoResumen`

Producto identificado por la consulta.

| Campo | Tipo | Obligatorio | Reglas | Descripción |
|---|---|---|---|---|
| `sku` | texto | sí | — | SKU del producto en el inventario de demostración. |
| `nombre` | texto | sí | — | Nombre comercial del producto. |

### `RespuestaConsulta`

Resultado de una consulta: respuesta con producto, cantidad y fuente, o abstención explícita.

| Campo | Tipo | Obligatorio | Reglas | Descripción |
|---|---|---|---|---|
| `estado` | "respondida" \| "abstencion" \| "error_validacion" \| "error_interno" \| "no_disponible" | sí | — | Resultado de la consulta: 'respondida' (producto identificado y cantidad leída de la fuente), 'abstencion' (no hay información suficiente o el producto no existe), 'error_validacion' (la petición no cumple el esquema, HTTP 422), 'error_interno' (fallo inesperado, HTTP 500) o 'no_disponible' (el motor solicitado no está disponible y no hay respaldo autorizado, HTTP 503). |
| `trace_id` | texto | sí | longitud 1–∞ | Identificador de seguimiento único de la consulta, para trazabilidad y logs. |
| `respuesta` | texto | sí | — | Texto para la vendedora. En una abstención explica qué falta; nunca incluye cantidades inventadas. |
| `producto` | ProductoResumen \| null | sí | — | Producto identificado, o null si no se identificó un único producto. |
| `cantidad` | entero \| null | sí | ≥ 0.0 | Existencias leídas de la fuente. 0 significa producto existente sin stock; null significa que no hay cantidad que informar (abstención o error). |
| `fuente` | texto \| null | sí | — | Identificador del origen de la cantidad, o null cuando no se informa cantidad. |

### `RespuestaError`

Contrato común de error: código estable, mensaje comprensible y campos inválidos si corresponde.

| Campo | Tipo | Obligatorio | Reglas | Descripción |
|---|---|---|---|---|
| `codigo` | "entrada_invalida" \| "no_encontrado" \| "metodo_no_permitido" \| "error_interno" \| "servicio_no_disponible" | sí | — | Código estable para consumidores automatizados: 'entrada_invalida' (422), 'no_encontrado' (404), 'metodo_no_permitido' (405), 'error_interno' (500) o 'servicio_no_disponible' (503). |
| `mensaje` | texto | sí | — | Mensaje comprensible y estable. No incluye valores recibidos, trazas ni rutas internas. |
| `campos` | lista de CampoInvalido \| null | no | — | Campos inválidos (solo en errores 422). Se omite cuando no corresponde. |

### `RespuestaSalud`

Estado técnico del servicio. No requiere claves de IA ni credenciales.

| Campo | Tipo | Obligatorio | Reglas | Descripción |
|---|---|---|---|---|
| `estado` | "ok" | sí | — | 'ok' si el servicio puede atender peticiones. |
| `servicio` | "StockIA" | sí | — | Nombre del servicio. |
| `version` | texto | sí | — | Versión de la API. |
| `modo` | "DEMO" | sí | — | 'DEMO': el servicio usa solo el inventario simulado con datos ficticios. |
| `entorno` | texto | sí | — | Entorno de ejecución (variable ENTORNO; 'desarrollo' por defecto, 'desconocido' si no se reconoce). |
| `modelo` | "configurado" \| "sin clave" | sí | — | 'configurado' si GEMINI_API_KEY tiene un valor no vacío; 'sin clave' si no. 'configurado' NO significa que la clave sea válida ni que Gemini responda: no se valida ni se conecta en este bloque. |
| `motor` | EstadoMotorSalud | sí | — | Motor de interpretación solicitado y activo (Bloque 41). |

## Rutas de documentación (no son endpoints de negocio)

FastAPI las publica automáticamente y no forman parte del contrato de StockIA:

- `/docs`
- `/docs/oauth2-redirect`
- `/openapi.json`
- `/redoc`

## Estados declarados sin ejemplo ejecutado

- `GET /productos/{sku}` → 500: Igual que en POST /consulta: requiere inyectar un fallo interno.
- `GET /productos/{sku}` → 503: Mismo mecanismo que API-10 y API-11 (dependencia obtener_servicio con MODELO=real sin respaldo); el cuerpo es el contrato común de error.
- `POST /consulta` → 500: Solo se produce ante un fallo interno inesperado; provocarlo exige inyectar una excepción en el código (lo cubren tests/test_casos_http.py y la fuga F-04).

## Discrepancias entre OpenAPI y el comportamiento observado

Se registran; la API no se cambió para ocultarlas.

- `GET /productos/{sku}` responde la cabecera `x-stockia-modo`, que OpenAPI no declara (observado en API-06, API-07, API-08).
- `GET /productos/{sku}` responde la cabecera `x-stockia-motor`, que OpenAPI no declara (observado en API-06, API-07, API-08).
- `GET /salud` responde la cabecera `x-stockia-modo`, que OpenAPI no declara (observado en API-01, API-10).
- `GET /salud` responde la cabecera `x-stockia-motor`, que OpenAPI no declara (observado en API-01, API-10).
- `POST /consulta` responde la cabecera `x-stockia-modo`, que OpenAPI no declara (observado en API-02, API-03, API-04, API-05, API-09, API-11, API-12).
- `POST /consulta` responde la cabecera `x-stockia-motor`, que OpenAPI no declara (observado en API-02, API-03, API-04, API-05, API-09, API-11, API-12).
- Los errores 405 (`metodo_no_permitido`) y 404 de rutas inexistentes los produce el enrutador con el contrato común `RespuestaError`; están descritos en la descripción general de OpenAPI, no en cada operación.

## Normalización

Las comprobaciones se hacen sobre la respuesta real. Para que el documento sea reproducible solo se sustituyen los valores de `trace_id` → `<trace-id>`; ningún otro campo se elimina ni se modifica (el generador lo comprueba). Un identificador o una fecha en cualquier otro campo hace fallar la generación.
