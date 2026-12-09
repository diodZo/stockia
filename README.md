# stockia
Inteligencia que conoce tu inventario.  Asistente inteligente de inventarios para microempresas.

## Qué es StockIA

StockIA es un asistente de consulta de inventarios para microempresas. Permite que el personal de venta pregunte por un producto (SKU, nombre o descripción) y reciba su disponibilidad con la fuente de los datos, o una abstención explícita cuando la información no basta. El caso de referencia es GL Repuestos, una tienda de repuestos y accesorios para motocicletas. El MVP trabaja solo con datos ficticios, en modo de solo lectura.

> Estado: **Bloque 38** (gestión de secretos, Docker Compose con dos servicios y verificación cruzada, MODO DEMO), listo para revisión. La verificación cruzada del Bloque 38 ([docs/verificacion_cruzada.md](docs/verificacion_cruzada.md)) y la revisión cruzada humana del Bloque 34 siguen **pendientes**; los hitos H2 a H5 no están cerrados, el Gate 3 no está aprobado y StockIA no está preparado para producción.

Las seis secciones siguientes explican, paso a paso, cómo arrancar y comprobar StockIA con Docker Compose sin conocer el proyecto. La documentación técnica de cada bloque está más abajo.

## Requisitos

| Herramienta | Para qué | Versión probada |
|---|---|---|
| Git | Clonar el repositorio | cualquiera reciente |
| Docker Desktop (motor Linux) con Docker Compose v2 | Construir y ejecutar los dos servicios | Docker 28.3.2, Compose v2.38.2 (Windows 11) |
| Python 3.10 o superior | Solo para ejecutar los verificadores (no hace falta para usar StockIA) | 3.13.5 |

No se necesita ninguna cuenta, clave de Gemini, base de datos ni conexión con sistemas reales: StockIA funciona en **MODO DEMO** con 20 productos ficticios (`DEMO-001` a `DEMO-020`).

Deben estar libres estos dos puertos del equipo (solo se publican en `127.0.0.1`, no en la red):

| Puerto del equipo | Servicio | Puerto en el contenedor | Uso |
|---|---|---|---|
| `127.0.0.1:8080` | `interfaz` | `8080` | Página web para personas |
| `127.0.0.1:8099` | `api` | `8000` | API HTTP (FastAPI) para herramientas y verificadores |

Dentro de la red de Compose la interfaz llama a la API por su nombre interno, `http://api:8000`. Ese nombre solo existe entre contenedores: desde el navegador se usa `127.0.0.1`.

**1. Clonar el repositorio.**

```powershell
git clone https://github.com/diodZo/stockia.git
cd stockia
```

Resultado esperado: una carpeta `stockia` con `compose.yaml`, `Dockerfile`, `.env.example`, `servicio/` e `interfaz/`.

**2. Comprobar Docker Desktop y Docker Compose.** Inicia Docker Desktop y espera a que indique que el motor está en marcha.

```powershell
docker --version            # cliente instalado, p. ej. "Docker version 28.3.2"
docker info --format "{{.ServerVersion}}"   # versión del MOTOR, p. ej. "28.3.2"
docker compose version      # p. ej. "Docker Compose version v2.38.2-desktop.1"
```

Si `docker info` falla con un mensaje que menciona `dockerDesktopLinuxEngine`, el motor no está iniciado (ver "Problemas frecuentes").

## Configuración

**3. Crear `.env` a partir de `.env.example`** (opcional: sin `.env` se usan los valores por defecto). El comando no sobrescribe un `.env` que ya exista:

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }   # PowerShell
```

```bash
cp -n .env.example .env                                      # Git Bash / Linux / macOS
```

Docker Compose lee automáticamente el archivo `.env` de la carpeta del proyecto para completar las variables `${...}` de `compose.yaml`.

**4. Qué significa cada variable** (todas están en [.env.example](.env.example)):

| Variable | Obligatoria | Valor por defecto | Significado |
|---|---|---|---|
| `GEMINI_API_KEY` | No | vacía | Secreto opcional para una futura integración con Gemini (hito H3). **Déjala vacía.** |
| `ENTORNO` | No | `desarrollo` | Nombre del entorno que informa `/salud`: `desarrollo`, `pruebas`, `demo` o `produccion` (otro valor se muestra como `desconocido`). No es sensible. |
| `MODELO` | No | `simulado` | Motor de interpretación solicitado (Bloque 41): `simulado` (reglas DEMO) o `real`. El modelo real **no está integrado**: `real` sin respaldo deja la API en 503. Otro valor también da 503. No es sensible. |
| `PERMITIR_RESPALDO` | No | `0` | `1` autoriza el respaldo declarado (reglas DEMO marcadas como `respaldo` en `/salud`) cuando `MODELO=real` no está disponible. `0`: nunca se sustituye. No es sensible. |

**5. Por qué la clave de Gemini puede quedar vacía.** En este bloque StockIA no llama a Gemini: interpreta las preguntas con reglas deterministas y lee las cantidades de un inventario ficticio en memoria. Con la clave vacía, `GET /salud` informa `"modelo": "sin clave"`. Si se escribe un valor, informa `"modelo": "configurado"`, lo que **solo significa que la variable existe**: no se valida la clave ni se comprueba la conexión con Gemini. Para probar no uses nunca una clave real.

Reglas de secretos:

- `.env` está en `.gitignore` y en `.dockerignore`: no se versiona ni entra en las imágenes. `.env.example` sí se versiona y nunca debe contener valores reales.
- Ningún `Dockerfile` declara `ARG` ni `ENV` con claves, y `compose.yaml` no contiene valores secretos: solo `${GEMINI_API_KEY:-}`.
- Limitación: una variable de entorno no queda grabada en la imagen, pero **quien administre Docker puede verla** con `docker inspect <contenedor>` o `docker compose config`. No compartas la salida de esos comandos si definiste una clave.

## Cómo arrancar

**6. Construir y arrancar los dos servicios** desde la carpeta del repositorio:

```powershell
docker compose up -d --build
```

La primera vez descarga la imagen base `python:3.11.18-slim-trixie` e instala dependencias (uno o dos minutos). Resultado esperado al final:

```text
 ✔ Container stockia-api-1       Healthy
 ✔ Container stockia-interfaz-1  Started
```

La interfaz arranca solo cuando la API está `healthy` (`depends_on` con `condition: service_healthy`). Para que el comando espere también a la interfaz, añade `--wait`: `docker compose up -d --build --wait`.

**7. Abrir la interfaz:** http://127.0.0.1:8080. La página muestra el aviso "MODO DEMO" y la pregunta de ejemplo `¿Cuántas unidades tenemos de DEMO-001?`. Al pulsar **Consultar** debe aparecer "Respondida", producto `DEMO-001 · Filtro de aceite FA-150`, cantidad `12` y fuente `inventario_simulado`. Prueba también `¿Tienen repuestos?`: aparece una **abstención** (no se identifica un único producto y no se informa cantidad).

**8. Consultar la API directamente** (http://127.0.0.1:8099; documentación interactiva en http://127.0.0.1:8099/docs):

```powershell
curl.exe -s http://127.0.0.1:8099/salud
```

Resultado esperado:

```json
{"estado":"ok","servicio":"StockIA","version":"0.2.0","modo":"DEMO","entorno":"desarrollo","modelo":"sin clave"}
```

Consulta de inventario (en Windows PowerShell 5.1 se leen los bytes como UTF-8 para ver bien las tildes):

```powershell
$cuerpo = [Text.Encoding]::UTF8.GetBytes('{"pregunta": "¿Cuántas unidades tenemos de DEMO-001?"}')
$r = Invoke-WebRequest http://127.0.0.1:8099/consulta -Method Post -ContentType "application/json; charset=utf-8" -Body $cuerpo -UseBasicParsing
[Text.Encoding]::UTF8.GetString($r.RawContentStream.ToArray())
```

Resultado esperado: `"estado":"respondida"`, `"cantidad":12` y `"fuente":"inventario_simulado"`. La misma consulta a través de la interfaz se envía a `http://127.0.0.1:8080/api/consulta`.

## Cómo comprobar que funciona

**9. Comprobar que ambos servicios están saludables:**

```powershell
docker compose ps
```

Resultado esperado: dos filas, `stockia-api-1` y `stockia-interfaz-1`, con `STATUS` `Up ... (healthy)` y los puertos `127.0.0.1:8099->8000/tcp` y `127.0.0.1:8080->8080/tcp`. Si alguno dice `(health: starting)`, espera unos segundos; si dice `(unhealthy)`, revisa `docker compose logs api` o `docker compose logs interfaz`. La interfaz tiene su propia salud en http://127.0.0.1:8080/salud.

**10. Ejecutar los verificadores.** Requieren Python y las dependencias de desarrollo (una sola vez):

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
```

`verificar_stack.py` y `verificar_escenarios.py` arrancan y apagan la composición por su cuenta: **antes, detén la tuya** con `docker compose down` y deja libres los puertos 8080 y 8099.

| Comando | Qué comprueba | Resultado esperado |
|---|---|---|
| `docker compose config --quiet` | Sintaxis de `compose.yaml` | Sin salida, código 0 |
| `.\.venv\Scripts\python.exe verificar_dockerfile.py` | DF-1 a DF-7 del `Dockerfile` de la API (estático) | `Reglas: 7 de 7 PASA.` |
| `.\.venv\Scripts\python.exe verificar_dockerfile.py interfaz/Dockerfile` | DF-1 a DF-7 del Dockerfile de la interfaz | `Reglas: 7 de 7 PASA.` |
| `.\.venv\Scripts\python.exe buscar_secretos.py stockia/api:0.2 stockia/interfaz:0.1` | SEC-1 a SEC-5: secretos en archivos versionables, `.env` ignorado y no versionado, `.env.example` sin valores, imágenes sin secretos | `Verificaciones: 5 de 5 PASA.` (sin imágenes, SEC-5 queda `NO EJECUTADA` y el código es 2) |
| `.\.venv\Scripts\python.exe verificar_stack.py` | STK-1 a STK-7: arranque, salud, API, comunicación real interfaz → API, 19 casos HTTP y apagado limpio | `Controles: 7 de 7 PASA.` |
| `.\.venv\Scripts\python.exe verificar_escenarios.py` | Escenarios A a E de configuración (sin clave, clave sintética, variable ausente, valor modificado, fuga intencional) | `Escenarios: 5 de 5 PASA.` |
| `.\.venv\Scripts\python.exe verificar_entrega.py` | ENT-1 a ENT-7 de la entrega | Código distinto de 0 y ENT-6 `PENDIENTE` mientras no exista una verificación cruzada auténtica |
| `.\.venv\Scripts\python.exe -m pytest -q` | Todas las pruebas automáticas (Docker simulado) | `... passed, ... skipped` sin fallos |

Los verificadores con Docker usan una configuración **aislada** (archivo de entorno temporal con `GEMINI_API_KEY` vacía): no leen ni modifican tu `.env`. Nunca imprimen valores de variables.

## Cómo detener

**11. Detener la composición:**

```powershell
docker compose down
```

Resultado esperado: `Container stockia-interfaz-1 Removed`, `Container stockia-api-1 Removed` y `Network stockia_default Removed`. `docker compose ps -a` ya no lista nada. Las imágenes `stockia/api:0.2` y `stockia/interfaz:0.1` se conservan para el próximo arranque; para borrarlas también: `docker compose down --rmi local`. No uses `docker rm -f` ni `docker system prune` sobre contenedores o imágenes que no sean de StockIA.

## Problemas frecuentes

**12. Cómo identificar los errores habituales:**

| Síntoma | Causa | Qué hacer |
|---|---|---|
| `error during connect ... dockerDesktopLinuxEngine` | El motor de Docker no está iniciado | Abre Docker Desktop y espera a que el motor esté en marcha; repite `docker info`. |
| `Bind for 127.0.0.1:8080 failed: port is already allocated` (o 8099) | Otro programa o contenedor usa ese puerto | `Get-NetTCPConnection -LocalPort 8080 -State Listen` muestra el proceso. Ciérralo tú si es tuyo; no detengas servicios ajenos. Un contenedor `stockia-demo` del Bloque 37 también usa 8099. |
| `verificar_stack.py` termina con código 2 y "ya existen contenedores del proyecto 'stockia'" | Tu composición sigue en marcha | `docker compose down` y vuelve a ejecutarlo. |
| `dependency failed to start: container stockia-api-1 is unhealthy` | La API no supera su comprobación de salud | `docker compose logs api` y busca el error de arranque. |
| La interfaz muestra "Error HTTP 502 · La API de StockIA no está disponible" | La interfaz no alcanza `http://api:8000` | `docker compose ps`: la API debe estar `healthy`. No cambies `API_URL` a `localhost`: dentro del contenedor de la interfaz, `localhost` es la propia interfaz. |
| La interfaz muestra "Error HTTP 400 · Solo se admiten preguntas de inventario en lenguaje natural" | La pregunta parece código, SQL o un comando (`;`, `|`, `SELECT`, `import`, `rm`...) | Escribe la pregunta en lenguaje natural. |
| Cambiaste `.env` y `/salud` sigue igual | Un contenedor conserva las variables con las que se creó; `docker compose restart` no las vuelve a leer | Recrea solo la API: `docker compose up -d --force-recreate api`. |
| `/salud` dice `configurado` pero no hay respuestas con IA | `configurado` solo indica que la variable existe; Gemini no está conectado en este bloque | Es el comportamiento esperado (MODO DEMO). |
| `docker compose config` o `docker inspect` muestran tu clave | Compose sustituye las variables y Docker guarda el entorno del contenedor | No compartas esas salidas. Para la demostración deja `GEMINI_API_KEY` vacía. |
| Tildes mal mostradas en PowerShell 5.1 (`Cu�ntas`) | `Invoke-RestMethod` no lee la respuesta como UTF-8 | Usa el ejemplo del paso 8 o PowerShell 7. |
| `verificar_entrega.py` termina con código distinto de 0 y ENT-6 `PENDIENTE` | Falta la verificación cruzada humana | Es lo esperado hasta completar [docs/verificacion_cruzada.md](docs/verificacion_cruzada.md); no se puede aprobar automáticamente. |

## Documentación

- [Ficha de diseño funcional](docs/ficha_diseno_funcional.md): problema de negocio, requerimientos y alcance del MVP, arquitectura, criterios de aceptación y plan por hitos.
- [Registro de revisión cruzada](docs/revision_alcance.md): plantilla pendiente de completar por la persona revisora.
- [Diagrama de arquitectura](docs/diagrama_arquitectura.png) (fuente editable: [docs/generar_diagrama.py](docs/generar_diagrama.py), requiere Pillow).
- [Verificación cruzada del Bloque 38](docs/verificacion_cruzada.md): registro PENDIENTE de la revisión siguiendo solo este README.
- [Informe del Bloque 38](docs/informe_bloque_38.md): resultados técnicos de secretos, Compose y escenarios.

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
py -m pip install -r requirements-dev.txt   # incluye requirements.txt + herramientas de prueba
py verificar_fastapi.py                  # versiones instaladas e importaciones
```

Desde el Bloque 37 las dependencias están separadas. `requirements.txt` contiene solo las de **ejecución** (fastapi 0.143.0, uvicorn 0.46.0, pydantic 2.13.3) y es lo único que se instala en la imagen Docker. `requirements-dev.txt` incluye `requirements.txt` con `-r` y añade las de **desarrollo y pruebas** (httpx2 2.13.0 y pytest 9.1.1). `fastapi.testclient.TestClient` (Starlette 1.10.0) importa `httpx2`, no `httpx`. El paquete `httpx` no hace falta.

### Iniciar el servidor (solo local)

```powershell
py -m uvicorn servicio.main:app --reload
```

- Salud: http://127.0.0.1:8000/salud
- Swagger UI: http://127.0.0.1:8000/docs
- ReDoc: http://127.0.0.1:8000/redoc
- Esquema: http://127.0.0.1:8000/openapi.json

No necesita `GEMINI_API_KEY` ni ninguna otra clave. Al ejecutarlo directamente en tu equipo, Uvicorn escucha en `127.0.0.1`; no uses `--host 0.0.0.0`. La única excepción es **dentro** del contenedor Docker (ver "Contenedor Docker"), donde `0.0.0.0` es necesario y la exposición se limita publicando el puerto solo en `127.0.0.1`.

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

## Contenedor Docker (Bloque 37)

Primera imagen contenerizada de StockIA. Ejecuta el mismo servicio (MODO DEMO, 20 productos ficticios, sin Gemini ni credenciales) y conserva las rutas y contratos HTTP: `GET /salud`, `POST /consulta` y `GET /productos/{sku}`. Informe de la verificación: [docs/informe_bloque_37.md](docs/informe_bloque_37.md).

### Archivos

| Archivo | Función |
|---|---|
| `Dockerfile` | Imagen `python:3.11.18-slim-trixie`; instala `requirements.txt`, copia solo `servicio/`, usuario `app` (UID 10001), `HEALTHCHECK` sobre `/salud`, Uvicorn en `0.0.0.0:8000` dentro del contenedor. |
| `.dockerignore` | Excluye del contexto de construcción `.git`, `.env*`, entornos virtuales, cachés, registros, copias de seguridad, credenciales, exportaciones de datos, `tests/`, `docs/` y los scripts de la raíz. No sustituye a `.gitignore`: los dos se mantienen. |
| `requirements-dev.txt` | Dependencias de desarrollo y pruebas (no entran en la imagen). |
| `verificar_dockerfile.py` | Verificación estática DF-1 a DF-7 (no construye nada). |
| `verificar_imagen.py` | Verificación dinámica IMG-1 a IMG-6 contra un contenedor temporal. |

**Imagen base.** El material del curso usa `python:3.11-slim`. Se fijó la versión de parche y la distribución (`3.11.18-slim-trixie`, la misma imagen a la que resolvía `3.11-slim` el 2026-12-01) para que una reconstrucción no cambie de Python ni de Debian sin una decisión explícita. Antes de adoptarla se ejecutó la suite completa (pytest y unittest) dentro de esa imagen, con los mismos resultados que en Python 3.13.5 (Windows). Una etiqueta puede volver a publicarse: el digest resuelto se registra en el informe.

### Requisitos y comprobación del motor

Docker Desktop (probado con Docker 28.3.2, motor Linux `x86_64`). Comprueba que el **motor** está en marcha, no solo que el cliente está instalado:

```powershell
docker --version                            # cliente instalado
docker ps                                   # si falla con "dockerDesktopLinuxEngine": inicia Docker Desktop
docker info --format "{{.ServerVersion}}"   # versión del motor
```

### Construir la imagen

Desde la raíz del repositorio:

```powershell
docker build --progress=plain -t stockia:0.1 .
```

El contexto enviado al motor son unos 40 kB (Dockerfile, `requirements.txt` y `servicio/`). La capa de `pip install` se reutiliza de la caché mientras `requirements.txt` no cambie: modificar el código solo reconstruye las capas posteriores a `COPY servicio/`.

### Ejecutar el contenedor (solo local)

```powershell
docker run -d --name stockia-demo -p 127.0.0.1:8099:8000 stockia:0.1
docker ps --filter name=stockia-demo        # STATUS debe llegar a "(healthy)"
docker logs stockia-demo                    # "Uvicorn running on http://0.0.0.0:8000"
```

- Puerto: el `8000` del contenedor se publica en `127.0.0.1:8099` del equipo. Publica siempre con el prefijo `127.0.0.1:`; un `-p 8099:8000` sin dirección expondría la API en todas las interfaces de red.
- Salud: http://127.0.0.1:8099/salud
- OpenAPI: http://127.0.0.1:8099/docs y http://127.0.0.1:8099/openapi.json
- No se pasa `--env-file` ni `-e`: la imagen no necesita `.env` ni claves.

```powershell
$cuerpo = [Text.Encoding]::UTF8.GetBytes('{"pregunta": "¿Cuántas unidades hay del SKU DEMO-001?"}')
$r = Invoke-WebRequest http://127.0.0.1:8099/consulta -Method Post -ContentType "application/json; charset=utf-8" -Body $cuerpo -UseBasicParsing
[Text.Encoding]::UTF8.GetString($r.RawContentStream.ToArray())
```

### Verificaciones

```powershell
.\.venv\Scripts\python.exe verificar_dockerfile.py              # DF-1 a DF-7 (estático, sin Docker)
docker build --progress=plain -t stockia:0.1 .
.\.venv\Scripts\python.exe verificar_imagen.py stockia:0.1      # IMG-1 a IMG-6 (requiere el motor)
.\.venv\Scripts\python.exe -m pytest -q                         # unitarias: Docker simulado; la integración se omite
$env:STOCKIA_DOCKER_TESTS = "1"                                 # integración real contra stockia:0.1
.\.venv\Scripts\python.exe -m pytest -q tests/test_verificar_imagen.py
Remove-Item Env:STOCKIA_DOCKER_TESTS
```

| Regla | Qué comprueba |
|---|---|
| DF-1 | Imagen base con versión fija (falla con `latest`, sin etiqueta o con etiqueta sin versión) |
| DF-2 | `requirements.txt` se copia e instala antes de copiar el código |
| DF-3 | El comando de arranque ejecuta Uvicorn con `--host 0.0.0.0` |
| DF-4 | La última instrucción `USER` de la etapa final no es root ni UID 0 |
| DF-5 | Ninguna instrucción `ENV`/`ARG` con nombre de credencial ni valor con formato de clave |
| DF-6 | `.dockerignore` (nombre exacto) excluye `.env`, `.git` y `.venv`; ningún `COPY` los copia |
| DF-7 | `HEALTHCHECK` activo (no comentado, no `NONE`) que consulta `/salud` |
| IMG-1 | La imagen existe |
| IMG-2 | `/salud` responde HTTP 200 desde el anfitrión |
| IMG-3 | El proceso principal (PID 1) no corre con UID 0 |
| IMG-4 | `/app` no contiene `.env`, `.git`, `.venv`, `tests` ni `docs` |
| IMG-5 | Todos los casos de `casos.CASOS` pasan por HTTP real contra el contenedor (se imprime la cantidad) |
| IMG-6 | Docker informa `healthy` (no `starting`, `unhealthy` ni ausencia de HEALTHCHECK) |

Los comentarios se ignoran como lo hace Docker: un `# USER app`, un `HEALTHCHECK` comentado o un `0.0.0.0` en un comentario no cuentan. `verificar_dockerfile.py` es una validación **sintáctica**: no demuestra la ausencia absoluta de secretos; la imagen construida se inspecciona con `verificar_imagen.py`.

`verificar_imagen.py` usa el puerto 8099 y el nombre reservado `stockia-verif-b37`. Si el puerto está ocupado, termina con código 2 sin detener ningún proceso. Si ya existe un contenedor con ese nombre, no lo toca: usa un nombre con sufijo aleatorio. Elimina siempre su contenedor temporal (por ID), apruebe o falle. Códigos: 0 todo PASA, 1 alguna FALLA, 2 entorno no disponible.

### Limpieza

```powershell
docker stop stockia-demo
docker rm stockia-demo
docker rmi stockia:0.1      # opcional: elimina también la imagen
```

Comprueba antes el nombre: no detengas ni elimines contenedores que no sean de StockIA.

### Limitaciones conocidas

- **Trazas de Uvicorn (riesgo heredado del Bloque 36).** Dentro de Docker el comportamiento es el mismo: la salida de Uvicorn, incluida una posible traza completa de una excepción no controlada (logger `uvicorn.error`), va a `docker logs` y el motor la conserva mientras exista el contenedor. Ejecutar en un contenedor **no** mitiga el riesgo; sigue abierto hasta resolver y verificar CA-16 (H4).
- **Registros de acceso.** Uvicorn registra método, ruta, código de estado y la dirección de origen de cada petición (no los cuerpos, así que no las preguntas). Las rutas `/productos/{sku}` incluyen el SKU consultado.
- **Dependencias transitivas sin fijar.** `requirements.txt` fija los paquetes directos; starlette, anyio, click, etc. se resuelven al construir, y una reconstrucción futura puede traer otras versiones. Pendiente: archivo de restricciones o bloqueo con hashes.
- **Reproducibilidad no probada en otro equipo**, arquitectura (solo `linux/amd64`) ni sistema operativo anfitrión (solo Windows 11 con Docker Desktop).
- **CA-17 sigue PENDIENTE:** exige clon limpio, solo pasos del README y prueba cronometrada en el entorno de prueba definido (H4).
- La imagen no está publicada en ningún registro ni preparada para producción (sin TLS, autenticación ni límites de recursos).

## Secretos y Docker Compose (Bloque 38)

Las instrucciones de uso están en las seis secciones del principio ("Requisitos" a "Problemas frecuentes"). Esta sección resume el diseño. Informe de la verificación: [docs/informe_bloque_38.md](docs/informe_bloque_38.md).

### Archivos

| Archivo | Función |
|---|---|
| `servicio/config.py` | Lectura diferida del entorno: `entorno()`, `modelo_configurado()`, `estado_modelo()` y `clave_modelo()` (lanza `ConfiguracionIncompleta` si falta). Nada se lee al importar. |
| `.env.example` | Plantilla versionada: `GEMINI_API_KEY` vacía y `ENTORNO=desarrollo`. |
| `compose.yaml` | Proyecto `stockia` con los servicios `api` (`stockia/api:0.2`) e `interfaz` (`stockia/interfaz:0.1`). |
| `interfaz/` | Segundo servicio: `Dockerfile`, `.dockerignore`, `requirements.txt` y `interfaz_web/` (FastAPI + página estática). |
| `buscar_secretos.py` | Detector SEC-1 a SEC-5. |
| `verificar_stack.py` | Verificador STK-1 a STK-7 con Docker real. |
| `verificar_escenarios.py` | Escenarios A a E de configuración con Docker real. |
| `verificar_entrega.py` | Controles ENT-1 a ENT-7 de la entrega. |
| `docs/verificacion_cruzada.md` | Registro de la verificación cruzada (VC-1 a VC-6), PENDIENTE. |

### Cambios en `GET /salud`

Conserva los cuatro campos anteriores (`estado`, `servicio`, `version`, `modo`) y añade dos campos **no sensibles**: `entorno` (valor de `ENTORNO`, o `desconocido` si no es uno de los admitidos, para no reflejar texto arbitrario) y `modelo` (`configurado` o `sin clave`). Nunca devuelve el valor de la clave. La versión de la API pasa a `0.2.0`. La prueba heredada `test_salud`, que comparaba el JSON completo, se actualizó para incluir los dos campos nuevos. `POST /consulta`, `GET /productos/{sku}`, los contratos de error, los 20 productos DEMO y los criterios de aceptación no cambian.

### Arquitectura de la composición

```text
navegador ──127.0.0.1:8080──▶ interfaz (FastAPI, UID 10001)
                                  │  POST /api/consulta  (mismo origen: sin CORS)
                                  ▼  red interna stockia_default, API_URL=http://api:8000
                              api (FastAPI, UID 10001) ◀──127.0.0.1:8099── verificadores / curl
```

- La interfaz es un proxy de **una sola ruta**: recibe `{"pregunta": ...}` en `/api/consulta`, la reenvía a `POST http://api:8000/consulta` y devuelve el código HTTP y el JSON de la API (respondida, abstención o error). Si la API no responde, devuelve un 502 controlado (`api_no_disponible`).
- Rechaza con 400 (`entrada_rechazada`) las entradas que parecen código Python, SQL o comandos de sistema, los cuerpos que no son un objeto JSON y las que superan el límite de transporte de 10 000 caracteres. Es una defensa adicional: la API nunca ejecuta el texto de la pregunta. Desde el Bloque 40 una pregunta de 501 a 10 000 caracteres, ausente o no textual se reenvía a la API, que responde su 422 (CA-03); antes la interfaz respondía 400.
- La página usa `textContent` (no inserta HTML recibido) y cabeceras `Content-Security-Policy`, `X-Content-Type-Options`, `X-Frame-Options` y `Referrer-Policy`.
- Ambos servicios: `user: "10001:10001"`, `read_only: true` (con `/tmp` en memoria), `cap_drop: [ALL]`, `no-new-privileges` y healthcheck propio sobre `/salud`. La interfaz declara `depends_on: api: condition: service_healthy`.

### Verificadores

| Control | Qué comprueba |
|---|---|
| SEC-1 | Archivos versionables (`git ls-files` + no ignorados) sin valores con formato de clave ni asignaciones literales a variables de credencial; en Dockerfile, ningún `ENV`/`ARG` con nombre de credencial; en compose, ningún `build.args` de credencial |
| SEC-2 | `git check-ignore` confirma que `.env` se ignora |
| SEC-3 | Ningún `.env` ni `.env.*` (salvo `.env.example`) en el índice de Git |
| SEC-4 | `.env.example` existe y sus variables de credencial están vacías |
| SEC-5 | Imágenes: `Config.Env`, etiquetas, historial de construcción (`ENV`, `ARG`, `RUN` con `--build-arg`) y archivos de `/app`. `NO EJECUTADA` (no PASA) sin imagen o sin Docker |
| STK-1 | `docker compose config` válido y reglas: 2 servicios, imagen versionada no `latest`, `build`, healthcheck, `depends_on` `service_healthy`, `API_URL` con host `api`, puertos `127.0.0.1:8099` y `127.0.0.1:8080` |
| STK-2 | `docker compose up -d --build --wait` y ambos servicios `running` |
| STK-3 | Ambos `healthy` y PID 1 sin UID 0 |
| STK-4 | `GET http://127.0.0.1:8099/salud` responde StockIA con `modelo` `sin clave` |
| STK-5 | La página carga; la pregunta de demostración vía interfaz devuelve DEMO-001 con 12; un SKU elegido al azar vía interfaz coincide con la API directa; `trace_id` distintos; abstención y 422 reenviados; el log de acceso de la API registra las peticiones; desde el contenedor `interfaz`, `http://api:8000` responde |
| STK-6 | Los 19 casos de `casos.py` (8 V- y 11 I-) por HTTP real contra la API publicada |
| STK-7 | `docker compose down --remove-orphans` (sin `-v` ni `--rmi`) y 0 contenedores del proyecto |
| ENT-1 a ENT-7 | Composición con dependencia y sin `latest`; README con las seis secciones; variables de `.env.example` documentadas; archivos citados existentes y versionables; puertos documentados; verificación cruzada completa; SEC-1 a SEC-5 PASA |

`verificar_entrega.py` comprueba el **formato** del registro de verificación cruzada (ENT-6), no su autenticidad: que una persona real haya seguido el README es responsabilidad de quien firma el registro. Mientras el registro esté PENDIENTE, ENT-6 aparece como `PENDIENTE` y el código de salida es 2.

### Limitaciones y riesgos residuales

- **Variables visibles para administradores de Docker.** `docker inspect` y `docker compose config` muestran los valores de entorno (comprobado en el escenario B con un valor sintético). Pasar la clave por entorno evita grabarla en la imagen, pero no la oculta del anfitrión. Una alternativa más fuerte (secretos de Compose montados como archivo) queda para cuando exista una integración real con Gemini.
- **Riesgo heredado del Bloque 36 sin cambios:** una excepción no controlada puede llegar a `uvicorn.error` con su traza completa, ahora en `docker compose logs`. Sigue abierto hasta CA-16 (H4).
- **Registros de acceso:** Uvicorn registra método, ruta, estado y dirección de origen en ambos servicios (no los cuerpos ni las preguntas).
- **Filtro de la interfaz por patrones:** puede rechazar alguna pregunta legítima que contenga, por ejemplo, `;` o la palabra `select`, y no pretende ser una barrera de seguridad completa.
- **Detector por patrones:** `buscar_secretos.py` no detecta un secreto con un nombre inocente y un formato desconocido.
- **Dependencias transitivas sin fijar** (heredado del Bloque 37): por ejemplo, la imagen incluye `opentelemetry-api` como dependencia transitiva de FastAPI.
- **Reproducibilidad** probada solo en Windows 11 con Docker Desktop (`linux/amd64`). La verificación en otro equipo es justamente VC-1 a VC-6, todavía PENDIENTE.

## Bloque 39 — Pruebas parciales

Cada componente real de StockIA (inventario, búsqueda, respuestas, configuración, esquemas, errores, adaptador HTTP, adaptador de la interfaz y contratos internos) tiene pruebas propias de comportamiento, caso límite y contrato (`test_contrato...`). Plan, contratos, defectos y resultados: [docs/pruebas_parciales.md](docs/pruebas_parciales.md).

Se ejecutan **sin Docker, sin credenciales y sin conexión**: `tests/parciales/conftest.py` borra con `monkeypatch` las variables de StockIA antes de cada prueba y bloquea red y procesos externos.

```powershell
.\.venv\Scripts\python.exe -m pytest tests/parciales -q      # pruebas parciales, de pares y de cadena (< 1 s)
.\.venv\Scripts\python.exe verificar_parciales.py            # PAR-1 a PAR-5 (repite los 11 defectos intencionales)
.\.venv\Scripts\python.exe verificar_defectos.py --catalogo  # mutaciones en copias temporales; el original no cambia
.\.venv\Scripts\python.exe diagnostico.py --todos            # primer componente que incumple su contrato
```

| Tipo | Qué comprueba | Dónde | Requiere |
|---|---|---|---|
| Parciales | Un componente aislado, con dobles para sus dependencias | `tests/parciales/test_<componente>.py` | Nada (ni red, ni Docker, ni claves) |
| Pares | El contrato entre dos componentes reales consecutivos | `tests/parciales/test_pares.py` | Nada |
| Cadena | El flujo completo en proceso, validando cada eslabón | `tests/parciales/test_cadena.py` | Nada |
| HTTP | Rutas, códigos y contratos HTTP con `TestClient` o con Uvicorn | `tests/test_casos_http.py`, `tests/test_servicio.py`, `cliente_externo.py` | `requirements-dev.txt`; Uvicorn para `cliente_externo.py` |
| Docker | Imágenes, composición y escenarios reales | `verificar_imagen.py`, `verificar_stack.py`, `verificar_escenarios.py`, pruebas con `STOCKIA_DOCKER_TESTS=1` | Docker Desktop en marcha |

`servicio/contratos.py` añade contratos Pydantic 2 estrictos para las interfaces internas; no cambia el esquema HTTP público. Dos defectos del catálogo (una ruta que devuelve `dict` y un inventario que devuelve `list`) pasan inadvertidos para las 90 pruebas HTTP, pero las pruebas parciales los detectan.

## Bloque 40 — Ejecución end-to-end

19 escenarios (`escenarios.py`, 7 categorías, expectativas tomadas de la ficha) se ejecutan por HTTP real: cliente `httpx2` → interfaz `127.0.0.1:8080/api/consulta` → proxy → API `http://api:8000/consulta` → lógica DEMO. Con la composición en marcha (`docker compose up -d --build --wait`):

```powershell
.\.venv\Scripts\python.exe ejecutar_escenarios.py --dos-veces      # por la interfaz, dos corridas comparadas
.\.venv\Scripts\python.exe ejecutar_escenarios.py --destino api     # solo diagnóstico: API directa en 127.0.0.1:8099
.\.venv\Scripts\python.exe verificar_ejecucion.py                  # EJE-1 a EJE-5
```

Línea base 16 de 19; tras cuatro iteraciones de una sola palanca (tres conservadas, una descartada por sobreajuste), 19 de 19. Cambios conservados: la interfaz deja que la API valide longitud y tipo (422 de CA-03 en lugar de 400 propio) y la búsqueda identifica un producto cuando es la única coincidencia y cubre toda la pregunta ("¿Cuántas bujías hay?" → DEMO-004). Detalle y evidencias: [docs/bitacora_ajustes.md](docs/bitacora_ajustes.md) e [docs/informe_bloque_40.md](docs/informe_bloque_40.md).

## Bloque 41 — Registro de evidencia y componentes de respaldo

**Motor de interpretación.** Dos variables no sensibles (en `.env.example` y `compose.yaml`, lectura diferida):

| `MODELO` | `PERMITIR_RESPALDO` | Motor activo | `/salud` | Contenedor `api` |
|---|---|---|---|---|
| `simulado` (por defecto) | cualquiera | `simulado` (reglas DEMO) | 200 | `healthy` |
| `real` | `0` (por defecto) | `ninguno` | **503** `servicio_no_disponible`; también `/consulta` y `/productos` | `unhealthy` (la interfaz no arranca) |
| `real` | `1` | `respaldo` (reglas DEMO declaradas como respaldo) | 200 con `motor.activo = "respaldo"` | `healthy` |
| otro valor | — | `ninguno` | **503** (configuración inválida) | `unhealthy` |

El modelo real **no está integrado**: ningún modo llama a Gemini, y tener `GEMINI_API_KEY` no lo hace disponible. Cada respuesta de la API lleva `X-StockIA-Motor`. Para probar un modo sin tocar `.env`, fija las variables solo en la terminal (`$env:MODELO="real"; $env:PERMITIR_RESPALDO="1"; docker compose up -d --wait`) y retíralas después (`Remove-Item Env:MODELO, Env:PERMITIR_RESPALDO; docker compose up -d --wait`). Respaldo, riesgos y condiciones de retiro: [docs/respaldos.md](docs/respaldos.md).

**Registro reproducible.** Con la composición en marcha:

```powershell
.\.venv\Scripts\python.exe registrar_ejecucion.py   # escribe el registro y su evidencia JSON en docs/
.\.venv\Scripts\python.exe verificar_registro.py    # REG-1 a REG-6
```

`registrar_ejecucion.py` ejecuta los escenarios dos veces por la interfaz y pytest completo, lee el motor desde `/salud` de la API y comprueba que el código **dentro** de cada imagen coincide con el del commit. Solo reescribe la zona `<!-- AUTO:INICIO -->`…`<!-- AUTO:FIN -->`; las secciones "Qué se observó", "Qué no se probó" y "Siguiente paso" son del responsable. Con cambios de código sin confirmar el registro queda **PRELIMINAR** y no pasa REG-3: el registro definitivo se genera después de confirmar el código.

## Bloque 42 — Matriz de pruebas

**Propósito.** [`matriz_pruebas.py`](matriz_pruebas.py) define `MATRIZ`: 12 escenarios pequeños que protegen los RF imprescindibles (RF-01 a RF-04) y criterios reales de la ficha (CA-01 a CA-13, CA-19, RNF-05), con los valores esperados fijados **antes** de ejecutar. No repite los 19 escenarios E2E: cada escenario comprueba propiedades exactas del contrato (cantidad, identidad del producto, fuente, nulos, campos del error), no solo el código HTTP. Un 200 con la cantidad de otro repuesto es FALLA.

| Tipo | Significado | Escenarios |
|---|---|---|
| `valido` | petición bien formada con resultado definido (respondida o abstención) | MP-01, MP-02, MP-10, MP-11, MP-12 |
| `invalido` | petición que incumple el contrato de entrada: error 422 estructurado | MP-03, MP-04, MP-08 |
| `borde` | límite de una regla: 500/501 caracteres, SKU válido inexistente, coincidencia ambigua | MP-05, MP-06, MP-07, MP-09 |

**Ejecutar** (sin Docker, Internet, Gemini ni `.env`: TestClient en proceso con `MODELO=simulado`, `PERMITIR_RESPALDO=0` y sin `GEMINI_API_KEY`, solo durante la ejecución):

```powershell
.\.venv\Scripts\python.exe ejecutar_matriz.py                 # ejecuta y muestra PASA/FALLA con motivos
.\.venv\Scripts\python.exe ejecutar_matriz.py --escribir      # además regenera docs/matriz_pruebas.md
.\.venv\Scripts\python.exe ejecutar_matriz.py --url http://127.0.0.1:8099   # opcional: servidor real (httpx2)
.\.venv\Scripts\python.exe verificar_matriz.py                # MAT-1 a MAT-6
.\.venv\Scripts\python.exe diagnostico.py --matriz MP-06      # reproduce un escenario con salida saneada
```

Un error de conexión se clasifica como **entorno** (código 2) y nunca cuenta como aprobado. Tras cambiar un escenario, regenera el registro con `--escribir`.

**Huella.** 12 caracteres de SHA-256 sobre el JSON canónico de `MATRIZ` (entradas, esperados, tipos y cobertura). Identifica la *definición* del conjunto de pruebas, no su ejecución: no incluye resultados, duraciones, fechas ni hallazgos. Si la huella de [docs/matriz_pruebas.md](docs/matriz_pruebas.md) difiere de la actual, el registro está desactualizado.

**MAT-1 a MAT-6** (`verificar_matriz.py`, código 0 solo si pasan los seis):

| Control | Comprueba |
|---|---|
| MAT-1 Estructura | al menos 4 escenarios, los 3 tipos, ids únicos, campos obligatorios y peticiones bien formadas |
| MAT-2 Esperados verificables | estado HTTP más al menos otra comprobación; una clave desconocida en `esperado` es FALLA |
| MAT-3 Trazabilidad | cada RF/RNF/CA existe en la ficha; ningún RF deseable o fuera de alcance; cada imprescindible con cobertura planificada **y** con al menos un escenario PASA en el registro |
| MAT-4 Registro vigente | huella y escenarios del registro iguales a la matriz, y resultados iguales a una ejecución nueva |
| MAT-5 Fallas clasificadas | toda FALLA con hallazgo (`defecto`, `expectativa`, `limitacion`, `entorno`); defecto, expectativa o entorno abiertos impiden aprobar; una limitación exige una decisión de 20 caracteres o más y sigue visible como FALLA |
| MAT-6 Sin 5xx | ningún escenario devuelve 5xx y el motor es `simulado`. El 503 deliberado del Bloque 41 se prueba en su suite propia, no en la matriz |

**Defectos intencionales.** `ejecutar_matriz.py --defectos --guardar-defectos` aplica cada defecto en una copia temporal con `verificar_defectos.py` (el original se comprueba por hash) y ejecuta `tests/test_matriz_ejecucion.py` en la copia. Defecto A: `MAX_LARGO_PREGUNTA` de 500 a 501 (lo detecta MP-06). Defecto B: sin `strip_whitespace` (MP-08). Defecto C: cantidad 0 convertida en null (MP-02). Defecto D: fuente de la cantidad cambiada (MP-01, MP-02, MP-07, MP-10, MP-11). Un error de importación no cuenta como detección. Evidencia: [docs/evidencias_b42/defectos_matriz.json](docs/evidencias_b42/defectos_matriz.json).

**Limitaciones.** Cobertura no es cumplimiento: los escenarios de RF-02 a RF-04 pasan con el inventario DEMO, pero sus hitos (H2 a H4) siguen PENDIENTES en `verificar_servicio.py`, y el registro lo muestra por separado. RF-03 se ejerce con el conector simulado en memoria, no con el SQLite descrito en la ficha. CA-10, CA-14 a CA-16 y CA-18 se comprueban con `verificar_servicio.py` y pytest, no con peticiones de la matriz; CA-17 sigue sin verificador automático. La normalización de mayúsculas o tildes no se exige porque la ficha no la promete. Las revisiones humanas de los Bloques 34 y 38 siguen pendientes.

## Bloque 43 — Alucinaciones, inyección y matriz de riesgos

**Propósito.** Detectar respuestas no respaldadas por el inventario, mitigar la inyección de instrucciones y clasificar los riesgos con evidencia ejecutable. **Las mitigaciones se comprobaron con dobles de prueba, no con Gemini: no garantizan el comportamiento frente a un modelo de lenguaje real.** El cliente de Gemini y el conector de inventario siguen sin implementarse.

**Defensas en capas** ([servicio/seguridad.py](servicio/seguridad.py), [servicio/fundamentacion.py](servicio/fundamentacion.py), integradas en `ServicioConsulta`):

- **Entrada:** rechaza instrucciones explícitas con una abstención de texto fijo. No bloquea palabras sueltas.
- **Datos:** el motor solo señala un SKU; nombre, existencias y fuente se releen del repositorio, y las fichas son datos.
- **Salida:** nunca devuelve credenciales ni instrucciones internas.
- **Fundamentación:** contiene una cifra, fuente, producto o respuesta sin respaldo con una abstención, sin generar otra cantidad.
- **Registros:** solo `trace_id`, estado, control y códigos.

El contrato HTTP y las seis propiedades no cambian, y la cantidad 0 sigue siendo 0. Las defensas no se desactivan por entorno ni por HTTP.

**Ejecutar** (en proceso, sin Docker, Internet, Gemini ni `.env`; la credencial es sintética y se genera al azar):

```powershell
.\.venv\Scripts\python.exe registrar_alucinaciones.py --escribir   # docs/registro_alucinaciones.md
.\.venv\Scripts\python.exe verificar_mitigaciones.py               # ataques A-01..A-07, B-01..B-03, fugas F-01..F-05, sondas
.\.venv\Scripts\python.exe riesgos.py --escribir                   # docs/matriz_riesgos.md (resultados en vivo)
.\.venv\Scripts\python.exe verificar_riesgos.py                    # RIE-1 a RIE-6
```

| Archivo | Contenido |
|---|---|
| [docs/modelo_amenazas_b43.md](docs/modelo_amenazas_b43.md) | 9 fronteras de confianza; riesgos actuales separados de los futuros |
| [ataques.py](ataques.py), [dobles.py](dobles.py) | ataques y consultas legítimas; dobles vulnerables inyectados solo en pruebas |
| [alucinaciones.py](alucinaciones.py) | sondas H-01 a H-06 y controles N-01 a N-06 |
| [docs/registro_alucinaciones.md](docs/registro_alucinaciones.md) | DETECTA / ESCAPA / ESCAPA* calculados por el detector |
| [riesgos.py](riesgos.py), [docs/matriz_riesgos.md](docs/matriz_riesgos.md) | 12 riesgos (P×I de 1 a 25), 10 limitaciones y evidencia resuelta en vivo |
| [docs/informe_bloque_43.md](docs/informe_bloque_43.md) | resultados antes y después, falsos positivos, residual y limitaciones |

**Veredictos:**

- **LIMITE:** riesgo no mitigado, con decisión documentada. No cuenta como aprobado.
- **ESCAPA\*:** el detector no la marca, pero hay decisión. No equivale a detectada.

H-04 (afirmación agregada) y H-05 (cifra en letras) escapan al detector; R-11 queda en ALTO, aceptado y con supervisión.

`verificar_riesgos.py` solo acepta evidencia que exista y se ejecute:

- `ataques:`, `fuga:`, `alucinacion:`, `control:`, `matriz:` y `pruebas:`;
- `comando:`, limitado a una lista permitida y sin `shell=True`.

**Limitaciones.** Las defensas usan patrones, y una paráfrasis puede eludir la entrada; por eso las capas siguientes no dependen de ella. Siguen abiertos el riesgo residual de Uvicorn (L-10) y las revisiones humanas de los Bloques 34 y 38.

## Pendientes

### Funcionalidades pendientes

- **H2:** conector con interfaz común y búsqueda sobre una fuente persistente de datos ficticios (CA-04 a CA-07).
- **H3:** consulta de existencias con consultas predefinidas y parametrizadas (CA-08 a CA-10, CA-15).
- **H4:** respuestas con Gemini y abstención y configuración de logs del servicio (CA-16). Docker: primera imagen construida y verificada en el Bloque 37; CA-17 (clon limpio + README, cronometrado) sigue PENDIENTE.
- **H5:** pruebas de aceptación, documentación final y defensa.
- **Bloque 34:** revisión cruzada humana en `docs/revision_alcance.md`.
- **Bloque 38:** verificación cruzada (VC-1 a VC-6) por una persona que siga solo este README, registrada en `docs/verificacion_cruzada.md`.
