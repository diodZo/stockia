# StockIA

Inteligencia que conoce tu inventario. Asistente de consulta de inventarios para microempresas.

## Descripción

StockIA responde preguntas sobre la disponibilidad de productos. El personal de venta pregunta por un producto (SKU, nombre o descripción) y recibe la cantidad disponible con la fuente del dato. Si la información no basta para identificar un único producto, recibe una **abstención** explícita, sin cifras inventadas.

- **Para quién:** microempresas con un inventario pequeño. El caso de referencia es GL Repuestos, una tienda de repuestos y accesorios para motocicletas.
- **Problema que resuelve:** consultar existencias sin abrir el sistema de inventario ni recordar códigos, con una respuesta trazable (`trace_id`) que nunca inventa una cantidad.
- **Qué puede consultar:** las existencias, el nombre y la fuente de 20 productos **ficticios** (`DEMO-001` a `DEMO-020`). Se identifican por SKU, nombre exacto o palabras de la descripción.
- **Qué no puede consultar:**
  - precios, compatibilidades entre repuestos y modelos de motocicleta, pedidos, clientes ni ningún dato real;
  - no modifica el inventario.

**Estado actual: MVP en MODO DEMO** (Bloque 44).

- El inventario es ficticio y está en memoria.
- Las preguntas se interpretan con reglas deterministas (motor `simulado`).
- **Gemini no está integrado** y **no existe un conector con el inventario real** de GL Repuestos.
- GL Repuestos no usa StockIA en producción. El Gate 3 no está aprobado, y las revisiones humanas de los Bloques 34 y 38 siguen pendientes (ver [Limitaciones conocidas](#limitaciones-conocidas)).

## Requisitos

Sistema operativo probado: **Windows 11** (PowerShell 5.1 y Git Bash). Linux y macOS **no se han comprobado**: los comandos de este README son de PowerShell.

| Para | Herramienta | Versión |
|---|---|---|
| Clonar | Git | probado con 2.50.1 |
| Ejecutar el servicio y las pruebas sin Docker | Python **3.11 a 3.13** con el lanzador `py` | 3.11.18 es la versión de la imagen Docker (`Dockerfile`); en Windows se probó 3.13.5. No se probó 3.10 ni 3.14 |
| Ejecutar con contenedores (opcional) | Docker Desktop (motor Linux) con Docker Compose v2 | probado con Docker 28.3.2 y Compose v2.38.2 |
| Instalar | Acceso a PyPI (paquetes) y, para Docker, a Docker Hub (imagen `python:3.11.18-slim-trixie`) | — |

Puertos que deben estar libres (siempre en `127.0.0.1`, nunca en la red):

| Ruta | Puerto del equipo | Servicio | Puerto en el contenedor |
|---|---|---|---|
| Sin Docker (Ruta A) | `127.0.0.1:8000` | API (Uvicorn local) | — |
| Sin Docker, opcional | `127.0.0.1:8080` | interfaz (Uvicorn local) | — |
| Con Docker (Ruta B) | `127.0.0.1:8099` | `api` | `8000` |
| Con Docker (Ruta B) | `127.0.0.1:8080` | `interfaz` | `8080` |

No se necesita ninguna cuenta, clave de Gemini, base de datos ni conexión con sistemas reales.

## Instalación

Desde la carpeta donde quieras el proyecto, en PowerShell:

```powershell
git clone https://github.com/diodZo/stockia.git
cd stockia
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
```

- No hace falta activar el entorno: todos los comandos usan directamente `.\.venv\Scripts\python.exe`.
- `py -m venv` usa el Python más reciente instalado. Para elegir uno: `py -3.11 -m venv .venv` (`py -0p` lista los instalados).
- No uses `pip` ni `python` a secas: en Windows pueden no existir o abrir el alias de Microsoft Store.

| Archivo | Contiene | Se usa en |
|---|---|---|
| [requirements.txt](requirements.txt) | Dependencias de **ejecución**: fastapi 0.143.0, uvicorn 0.46.0, pydantic 2.13.3 | El servicio y la imagen Docker (lo único que se instala en ella) |
| [requirements-dev.txt](requirements-dev.txt) | `-r requirements.txt` más **pruebas**: pytest 9.1.1 y httpx2 2.13.0 (el cliente que importa `fastapi.testclient`) | Desarrollo, pruebas y verificadores |

**Comprobar que terminó bien:**

```powershell
.\.venv\Scripts\python.exe verificar_fastapi.py
```

Resultado esperado: cinco líneas `[OK]` (fastapi, uvicorn, pydantic, httpx2 y TestClient) y `RESULTADO: entorno válido para el servicio StockIA.`

## Configuración

StockIA arranca **sin ninguna variable**: los valores por defecto son los de MODO DEMO. Todas se leen en el momento de usarse, no al importar.

| Variable | Tipo | Por defecto | Si falta | Uso |
|---|---|---|---|---|
| `GEMINI_API_KEY` | **secreto** (opcional) | vacía | `/salud` informa `"modelo": "sin clave"` y todo funciona | Reservada para una futura integración con Gemini. Con un valor, `/salud` dice `"configurado"`, lo que **solo significa que la variable existe**: no se valida ni se conecta. Déjala vacía. |
| `GOOGLE_API_KEY` | **secreto** (opcional) | vacía | nada | No se usa para conectarse. Si existe, la capa de salida (Bloque 43) comprueba que su valor nunca aparezca en una respuesta. No está en `.env.example` porque no hace falta definirla. |
| `ENTORNO` | configuración | `desarrollo` | `desarrollo` | Nombre que informa `/salud`: `desarrollo`, `pruebas`, `demo` o `produccion` (otro valor se muestra como `desconocido`). |
| `MODELO` | configuración | `simulado` | `simulado` | Motor de interpretación. `simulado` usa reglas DEMO y **no llama a Gemini**. `real` pide un motor **todavía no implementado**: sin respaldo, la API responde **503** y el contenedor queda `unhealthy`, de forma visible. Otro valor también da 503. |
| `PERMITIR_RESPALDO` | configuración | `0` | `0` | `1` autoriza, solo cuando se pidió `MODELO=real`, a sustituirlo deliberadamente por las reglas DEMO. `/salud` lo declara (`"activo": "respaldo"`) y la cabecera `X-StockIA-Motor` también. `0` nunca sustituye. |
| `API_URL` | configuración (solo la interfaz) | `http://api:8000` | `http://api:8000` | Dirección de la API que usa la interfaz. Ese nombre solo existe dentro de Compose; fuera de Docker usa `http://127.0.0.1:8000`. |

**Dónde se definen:**

- **Con Docker (Ruta B):** Compose lee el archivo `.env` de la carpeta del proyecto. Para crearlo sin sobrescribir uno existente: `if (-not (Test-Path .env)) { Copy-Item .env.example .env }`.
- **Sin Docker (Ruta A):** el servicio **no lee `.env`**, porque no usa dotenv. Define las variables en la misma ventana de PowerShell antes de arrancar, por ejemplo `$env:MODELO = "simulado"`, y elimínalas con `Remove-Item Env:MODELO`.

Reglas de secretos:

- [.env.example](.env.example) se versiona y nunca contiene valores reales. `.env` está en `.gitignore` y `.dockerignore`: no se versiona ni entra en las imágenes.
- `compose.yaml` solo contiene `${GEMINI_API_KEY:-}`. Aun así, quien administre Docker puede ver el entorno con `docker inspect` o `docker compose config`: no compartas esas salidas si definiste una clave.
- No uses nunca una clave real para probar StockIA.

## Cómo arrancar

### Ruta A — Sin Docker (desarrollo)

```powershell
.\.venv\Scripts\python.exe -m uvicorn servicio.main:app --host 127.0.0.1 --port 8000
```

- Resultado esperado: `Uvicorn running on http://127.0.0.1:8000 (Press CTRL+C to quit)`.
- Documentación interactiva: http://127.0.0.1:8000/docs. Para detenerlo, pulsa `Ctrl+C` en esa ventana.
- No uses `--host 0.0.0.0` en tu equipo: expondría la API en la red.

Interfaz web sin Docker (opcional, en otra ventana):

```powershell
$env:API_URL = "http://127.0.0.1:8000"
.\.venv\Scripts\python.exe -m uvicorn --app-dir interfaz interfaz_web.main:app --host 127.0.0.1 --port 8080
```

### Ruta B — Con Docker Compose

Con Docker Desktop iniciado (`docker info` responde sin error):

```powershell
docker compose up -d --build --wait --wait-timeout 120
```

- La composición `stockia` crea dos contenedores, `stockia-api-1` (imagen `stockia/api:0.2`) y `stockia-interfaz-1` (imagen `stockia/interfaz:0.1`), y la red `stockia_default`.
- La primera vez descarga `python:3.11.18-slim-trixie` e instala dependencias (uno o dos minutos).
- `--wait` espera a que ambos estén `healthy`. La interfaz arranca solo cuando la API está sana.

| Dirección (equipo) | Servicio | Puerto en el contenedor |
|---|---|---|
| http://127.0.0.1:8080 | interfaz web (aviso «MODO DEMO» y pregunta de ejemplo) | `8080` |
| http://127.0.0.1:8099 | API; documentación en http://127.0.0.1:8099/docs | `8000` |

Dentro de la red de Compose, la interfaz llama a la API como `http://api:8000`. Esa dirección es interna y no sirve desde el navegador.

## Cómo comprobar que funciona

Usa `$url = "http://127.0.0.1:8000"` (Ruta A) o `$url = "http://127.0.0.1:8099"` (Ruta B). Los resultados se obtuvieron con el inventario DEMO actual.

**1. Salud:**

```powershell
$url = "http://127.0.0.1:8000"
Invoke-RestMethod "$url/salud" | ConvertTo-Json -Compress -Depth 4
```

```json
{"estado":"ok","servicio":"StockIA","version":"0.2.0","modo":"DEMO","entorno":"desarrollo","modelo":"sin clave","motor":{"solicitado":"simulado","activo":"simulado","respaldo_permitido":false,"respaldo_en_uso":false,"integracion_disponible":true}}
```

**2. Consulta de un producto DEMO** con `POST /consulta`. El cuerpo tiene un único campo, `pregunta`:

```json
{"pregunta": "DEMO-001"}
```

```powershell
$r = Invoke-RestMethod "$url/consulta" -Method Post -ContentType "application/json" -Body '{"pregunta": "DEMO-001"}'
$r.estado; $r.producto.sku; $r.cantidad; $r.fuente
```

Resultado esperado: `respondida`, `DEMO-001`, `12` e `inventario_simulado`.

El texto de `respuesta` es `Filtro de aceite FA-150 (DEMO-001): 12 unidades disponibles según inventario_simulado.` PowerShell 5.1 puede mostrar mal la tilde de «según»; los campos estructurados no se ven afectados.

**3. Cantidad cero frente a producto inexistente:**

| Pregunta | `estado` | `cantidad` | `producto` | Significado |
|---|---|---|---|---|
| `DEMO-002` | `respondida` | `0` | `DEMO-002 · Pastillas de freno delanteras PF-110` | El producto existe y no tiene stock |
| `DEMO-999` | `abstencion` | `null` | `null` | El SKU no existe: no se informa ninguna cantidad |

**4. Petición inválida** (campo `texto` en lugar de `pregunta`) → HTTP **422**:

```powershell
try { Invoke-RestMethod "$url/consulta" -Method Post -ContentType "application/json" -Body '{"texto": "DEMO-001"}' }
catch { [int]$_.Exception.Response.StatusCode; $_.ErrorDetails.Message }
```

El cuerpo de la respuesta 422 trae:

- `estado: "error_validacion"`, con los 6 campos y `cantidad: null`;
- `codigo: "entrada_invalida"`;
- `campos: [{"campo":"pregunta","problema":"Falta el campo obligatorio."}]`.

El valor enviado nunca se repite en la respuesta.

**Contrato de respuesta** de `POST /consulta`. Siempre trae estas seis propiedades:

| Campo | Significado |
|---|---|
| `estado` | `respondida`, `abstencion`, `error_validacion` (422), `error_interno` (500) o `no_disponible` (503) |
| `trace_id` | Identificador de 32 caracteres hexadecimales para rastrear la consulta en los registros |
| `respuesta` | Texto para la persona usuaria |
| `producto` | `{"sku", "nombre"}` del producto identificado, o `null` |
| `cantidad` | Existencias leídas del inventario (`0` es un valor válido), o `null` si no se informa cantidad |
| `fuente` | Origen de la cantidad (`inventario_simulado`), o `null` |

Todas las respuestas llevan dos cabeceras:

- `X-StockIA-Modo: DEMO`;
- `X-StockIA-Motor`, con el motor que respondió: `simulado`, `respaldo` o `ninguno`.

Otras rutas:

- `GET /salud` es técnica.
- `GET /productos/{sku}` es una extensión de solo lectura.
- `GET /docs` y `GET /redoc` muestran la documentación interactiva.

**Referencia de la API:** [docs/api.md](docs/api.md) documenta cada operación con sus parámetros, estados HTTP y doce ejemplos (API-01 a API-12). Las respuestas se obtuvieron ejecutando cada petición, e incluye comandos para PowerShell (`curl.exe` e `Invoke-RestMethod`) y para Bash. La genera `generar_api_md.py` desde OpenAPI; `generar_api_md.py --comprobar` detecta si quedó desactualizada.

**Con Docker**, además:

- `docker compose ps` debe listar los dos contenedores con `(healthy)` y los puertos `127.0.0.1:8099->8000/tcp` y `127.0.0.1:8080->8080/tcp`.
- En http://127.0.0.1:8080, la pregunta de ejemplo debe mostrar «Respondida», `DEMO-001 · Filtro de aceite FA-150`, cantidad `12` y fuente `inventario_simulado`.

## Pruebas

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

La suite **no necesita Docker, Internet, Gemini ni `.env`**: usa `TestClient` en proceso y simula Docker donde hace falta. Las pruebas omitidas (`skipped`) no son aprobadas ni fallidas: dependen de condiciones del equipo y se informan aparte. Las cifras cambian con cada bloque; los informes de cada bloque registran el resultado con fecha, por ejemplo [docs/informe_bloque_43.md](docs/informe_bloque_43.md) (2026-12-09).

| Grupo | Qué cubre |
|---|---|
| `tests/` (general) | Contratos HTTP, validación y errores, configuración, respaldo explícito, Docker y Compose simulados, verificadores |
| `tests/parciales/` | Componentes aislados, sin red, procesos ni TestClient (`conftest.py` lo bloquea). Incluye seguridad, fundamentación y el verificador del README |
| Matriz de pruebas | 12 escenarios válidos, inválidos y de borde con resultados exactos ([docs/matriz_pruebas.md](docs/matriz_pruebas.md)) |
| Matriz de riesgos | 13 riesgos con evidencia ejecutada en vivo ([docs/matriz_riesgos.md](docs/matriz_riesgos.md)) |
| Referencia de la API | `tests/parciales/test_api_md.py` (generador con respuestas simuladas) y `tests/test_api_md_ejecucion.py` (ejecución real; falla si [docs/api.md](docs/api.md) quedó desactualizada) |
| Decisiones y transferencia | `test_decisiones.py` y `test_transferencia.py` en `tests/parciales/`: defectos que DEC-1 a DEC-7 y TRA-1 a TRA-6 deben detectar |
| Escenarios E2E | 19 recorridos completos del Bloque 40; contra contenedores reales requieren Docker |
| Documentación | `test_verificar_entrega.py` y `test_readme.py` comprueban este README: si falta una sección, fallan |

Verificadores (cada uno termina con código 0 solo si sus controles se cumplen):

| Comando | Comprueba | ¿Docker? |
|---|---|---|
| `.\.venv\Scripts\python.exe verificar_readme.py` | README-1 a README-8 de este archivo | No |
| `.\.venv\Scripts\python.exe contar_friccion.py --readme README.md` | Diario de fricción y secciones del README | No |
| `.\.venv\Scripts\python.exe verificar_matriz.py` | MAT-1 a MAT-6 de la matriz de pruebas | No |
| `.\.venv\Scripts\python.exe verificar_mitigaciones.py` | Ataques, fugas, alucinaciones y registros (Bloque 43) | No |
| `.\.venv\Scripts\python.exe verificar_riesgos.py` | RIE-1 a RIE-6 de la matriz de riesgos | No |
| `.\.venv\Scripts\python.exe verificar_parciales.py` | PAR-1 a PAR-5 de las pruebas parciales | No |
| `.\.venv\Scripts\python.exe verificar_servicio.py` | Documentación OpenAPI y criterios CA-01 a CA-19 por hito | No |
| `.\.venv\Scripts\python.exe verificar_entrega.py` | ENT-1 a ENT-7 de la entrega | No, salvo SEC-5 (ENT-7) |
| `.\.venv\Scripts\python.exe verificar_dockerfile.py` y `.\.venv\Scripts\python.exe verificar_dockerfile.py interfaz/Dockerfile` | DF-1 a DF-7 de los dos Dockerfile (análisis estático) | No |
| `docker compose config --quiet` | Sintaxis de `compose.yaml` | Solo el cliente Docker |
| `.\.venv\Scripts\python.exe buscar_secretos.py stockia/api:0.2 stockia/interfaz:0.1` | SEC-1 a SEC-5; SEC-5 revisa las imágenes | Sí, para SEC-5 |
| `.\.venv\Scripts\python.exe verificar_stack.py` | STK-1 a STK-7: arranque, salud, interfaz → API y apagado limpio | Sí (detén tu composición antes) |
| `.\.venv\Scripts\python.exe verificar_registro.py` | REG-1 a REG-6 del registro de ejecución del Bloque 41 | No para verificar; sí para regenerar el registro |
| `.\.venv\Scripts\python.exe probar_en_frio.py` | FRIO-1 a FRIO-5: clon limpio, instalación, pruebas, arranque y consulta siguiendo este README | No (necesita PyPI) |
| `.\.venv\Scripts\python.exe generar_api_md.py --comprobar` | Ejecuta los ejemplos API-01 a API-12 y compara [docs/api.md](docs/api.md) sin escribirlo | No |
| `.\.venv\Scripts\python.exe verificar_decisiones.py` | DEC-1 a DEC-7: [decisiones](docs/decisiones.md), [limitaciones](docs/limitaciones.md) y sus citas en este README | No |
| `.\.venv\Scripts\python.exe verificar_transferencia.py` | TRA-1 a TRA-6 de la [prueba de transferencia](docs/prueba_transferencia.md) | No |

`verificar_entrega.py` termina con ENT-6 `PENDIENTE` mientras no exista la verificación cruzada humana: no es una falla de instalación. Por el mismo motivo, `verificar_transferencia.py` termina con código 2 (`TRANSFERENCIA_PENDIENTE_DE_REVISION_HUMANA`) y `verificar_decisiones.py` deja DEC-7 `PENDIENTE` mientras ninguna persona independiente haya hecho la prueba de transferencia.

## Decisiones técnicas

| ID | Qué se decidió | Por qué | Costo o alternativa descartada |
|---|---|---|---|
| D-01 | API con **FastAPI** en tres capas: `esquemas.py` (Pydantic), `logica.py` (sin HTTP) y `main.py` (rutas); el servicio se inyecta con `Depends(obtener_servicio)` | Validación y OpenAPI generadas desde los contratos; la lógica se prueba sin servidor | Una dependencia externa más que la biblioteca estándar; se descartó Flask porque habría que validar y documentar a mano |
| D-02 | **Inventario DEMO** en memoria (`RepositorioMemoria`) detrás del protocolo `RepositorioInventario` | El MVP no toca datos reales; un conector futuro sustituye al repositorio sin cambiar las rutas | Los resultados no prueban el rendimiento ni los datos de un inventario real; el SQLite de la ficha (H2/H3) sigue pendiente |
| D-03 | La **identificación del SKU** (motor) está separada de la **lectura de existencias** (repositorio): el motor solo señala un SKU y nombre, cantidad y fuente se releen de la fuente | Ningún motor, tampoco uno de lenguaje, puede fijar una cantidad oficial | Una lectura extra por consulta; el motor no puede «corregir» datos aunque crea saberlos |
| D-04 | **Docker Compose** con dos servicios (`api`, `interfaz`), puertos solo en `127.0.0.1`, contenedores de solo lectura, sin capacidades y con usuario sin privilegios | Arranque reproducible con un comando y aislamiento básico | Requiere Docker Desktop; la Ruta A sin Docker existe para no depender de él |
| D-05 | Motor **`simulado` por defecto** y **respaldo explícito**: `MODELO=real` sin `PERMITIR_RESPALDO=1` responde 503 de forma visible | Un fallo del motor real nunca se oculta sustituyéndolo en silencio | Sin el modelo real, `MODELO=real` deja el servicio no disponible; se descartó el respaldo automático |
| D-06 | **Defensas en capas** (entrada, datos, salida, fundamentación y registros saneados); una respuesta sin respaldo se contiene con una abstención ([docs/informe_bloque_43.md](docs/informe_bloque_43.md)) | Una capa por patrones puede fallar; las siguientes no dependen de ella | Posibles falsos positivos; no detecta paráfrasis ni cifras en letras (H-04, H-05) |
| D-07 | **Pruebas independientes de Gemini**: dobles deterministas (`dobles.py`), `TestClient` en proceso y credenciales sintéticas | Las pruebas se repiten sin red, sin costo y sin claves | Comprobar con dobles no garantiza el comportamiento de un modelo real (L-07 en la matriz de riesgos) |
| D-08 | **Matrices y evidencia ejecutable**: escenarios, riesgos y sondas como datos; los resultados los calculan los verificadores y los registros llevan su huella | Una cifra escrita a mano puede quedar desactualizada sin que nadie lo note | Mantenimiento: la suite completa tarda unos tres minutos y cada cambio de contrato obliga a actualizar escenarios y registros |
| D-09 | **Referencia de la API generada** desde OpenAPI y respuestas reales ([docs/api.md](docs/api.md)) | Un ejemplo escrito a mano puede mostrar una cantidad o un estado que la API no devuelve | Cada cambio de texto del servicio obliga a regenerarla; se descartó escribirla a mano desde `/docs` |

El detalle de cada decisión (contexto, alternativas descartadas, costo y evidencia) está en [docs/decisiones.md](docs/decisiones.md). D-01 a D-07 conservan el significado que tienen desde el Bloque 44.

## Limitaciones conocidas

El inventario completo, con el origen, el riesgo, el efecto y lo que se decidió de cada una, está en [docs/limitaciones.md](docs/limitaciones.md). Las pruebas y los verificadores **no equivalen a una certificación de seguridad**.

**Del producto:**

- **LIM-07 — Gemini no está integrado** y las defensas se validaron solo con dobles de prueba. Con `MODELO=real` el servicio responde 503 (D-05).
- **LIM-08 — No existe el conector con el inventario de GL Repuestos:** el inventario son 20 productos ficticios en memoria.
- **LIM-01 — No hay información de compatibilidad** entre repuestos y modelos de motocicleta: StockIA no la garantiza ni la responde. El detector tampoco reconoce una compatibilidad agregada (H-04 en [docs/registro_alucinaciones.md](docs/registro_alucinaciones.md)).
- **LIM-02 — Las cantidades escritas en letras escapan al detector** (H-05). Hoy la respuesta se construye con una plantilla que siempre escribe dígitos, pero el riesgo no está mitigado.
- **LIM-03 — Una instrucción hostil parafraseada, en otro idioma o codificada puede pasar la capa de entrada.** Las capas de datos, salida y fundamentación siguen actuando (D-06).
- **LIM-04 — Una credencial transformada** (partida o codificada) no se reconoce en la salida.
- **LIM-05 — Un producto incorrecto o una fuente inventada solo se detectan** con un SKU explícito o con la fuente tras «según».
- **LIM-06 — Ante una consulta ambigua StockIA se abstiene:** no elige entre candidatos ni pregunta cuál.
- **LIM-09 — Los falsos positivos se midieron con preguntas del equipo,** no con el vocabulario de clientes reales.
- **LIM-10 — Trazas de Uvicorn:** si una excepción ocurre fuera de la ruta (por ejemplo, en la dependencia `obtener_servicio`), Uvicorn puede registrar su traza completa (L-10 en [docs/matriz_riesgos.md](docs/matriz_riesgos.md)).
- **LIM-11 — Dependencias transitivas sin fijar:** `requirements*.txt` fija solo las dependencias directas; `fastapi` admite cualquier `starlette` desde la 0.46.0. En la prueba en frío del Bloque 44, una versión más reciente de `opentelemetry` provocó un `DeprecationWarning` en pytest; las pruebas pasaron igual. Riesgo R-13, aceptado con supervisión.

**Pendientes de proceso:**

- **LIM-12 — Prueba de transferencia sin realizar:** ninguna persona independiente ha seguido todavía [docs/prueba_transferencia.md](docs/prueba_transferencia.md). TRA-2 a TRA-5 y DEC-7 quedan pendientes.
- **LIM-13 — Revisiones humanas pendientes:** la revisión cruzada del Bloque 34 ([docs/revision_alcance.md](docs/revision_alcance.md)) y la verificación cruzada del Bloque 38 ([docs/verificacion_cruzada.md](docs/verificacion_cruzada.md), ENT-6).
- **LIM-14 — El registro del Bloque 41** ([docs/registro_ejecucion.md](docs/registro_ejecucion.md)) queda ligado a su commit. Tras nuevos commits REG-3 lo marca desactualizado, y renovarlo requiere Docker.
- **LIM-15 — SEC-5 y ENT-7:** en la última comprobación (2026-12-11) el motor de Docker estaba detenido. Por eso SEC-5 (secretos en las imágenes) quedó **NO EJECUTADA** y ENT-7 **FALLA**, porque depende de SEC-5. Se recuperan con Docker en marcha y las imágenes construidas.
- **Hitos funcionales pendientes** según la [ficha de diseño](docs/ficha_diseno_funcional.md): H2 a H5. CA-04 a CA-17 siguen PENDIENTE en `verificar_servicio.py`.

## Estructura del repositorio

| Función | Archivos y carpetas |
|---|---|
| API | [servicio/main.py](servicio/main.py) (rutas FastAPI), [servicio/esquemas.py](servicio/esquemas.py) (contratos Pydantic), [servicio/errores.py](servicio/errores.py) |
| Contratos | [servicio/contratos.py](servicio/contratos.py) |
| Inventario y lógica | [servicio/logica.py](servicio/logica.py) (inventario DEMO, interpretación y flujo de consulta), [servicio/respaldo.py](servicio/respaldo.py) (selección de motor) |
| Configuración | [servicio/config.py](servicio/config.py), [.env.example](.env.example) |
| Seguridad | [servicio/seguridad.py](servicio/seguridad.py) (defensas en capas), [servicio/fundamentacion.py](servicio/fundamentacion.py) (detector de respaldo), [buscar_secretos.py](buscar_secretos.py) |
| Interfaz | [interfaz/](interfaz/): aplicación web (`interfaz/interfaz_web/`), su [interfaz/Dockerfile](interfaz/Dockerfile) y [interfaz/requirements.txt](interfaz/requirements.txt) |
| Docker | [Dockerfile](Dockerfile), [compose.yaml](compose.yaml), [.dockerignore](.dockerignore) |
| Pruebas | [tests/](tests/) y [tests/parciales/](tests/parciales/) |
| Matrices y sondas | [matriz_pruebas.py](matriz_pruebas.py), [riesgos.py](riesgos.py), [ataques.py](ataques.py), [alucinaciones.py](alucinaciones.py), [dobles.py](dobles.py) |
| Herramientas de verificación | `verificar_*.py`, [contar_friccion.py](contar_friccion.py), [probar_en_frio.py](probar_en_frio.py), [diagnostico.py](diagnostico.py) |
| Referencia de la API y transferencia | [generar_api_md.py](generar_api_md.py) y [ejemplos_api.py](ejemplos_api.py) → [docs/api.md](docs/api.md); [transferencia.py](transferencia.py) y [registrar_transferencia.py](registrar_transferencia.py) → [docs/prueba_transferencia.md](docs/prueba_transferencia.md) |
| Documentación y evidencias | [docs/](docs/): ficha de diseño, matrices, registros, [decisiones](docs/decisiones.md), [limitaciones](docs/limitaciones.md), [diario de fricción](docs/diario_de_friccion.md), informes por bloque y carpetas `evidencias_b40` a `evidencias_b45` |

## Cómo detener

- **Ruta A (Uvicorn local):** pulsa `Ctrl+C` en la ventana donde se ejecuta. Si lo iniciaste en segundo plano, `Get-NetTCPConnection -LocalPort 8000 -State Listen` muestra el proceso (`OwningProcess`). Detenlo con `Stop-Process -Id <id>` **solo si es tu Uvicorn**.
- **Ruta B (Compose de StockIA):** desde la carpeta del proyecto, `docker compose down`. Resultado esperado: `Container stockia-interfaz-1 Removed`, `Container stockia-api-1 Removed` y `Network stockia_default Removed`.
  - Las imágenes se conservan; para borrarlas también, `docker compose down --rmi local`.
  - Nunca uses `docker system prune`, `docker rm -f` ni `docker stop $(docker ps -q)`: afectarían a contenedores de otros proyectos.

## Problemas frecuentes

| Síntoma | Causa | Qué hacer |
|---|---|---|
| `pip` o `python` no se reconocen, o `python` abre Microsoft Store | Python no está en el PATH o solo existe el alias de la tienda | Usa `py` para crear el entorno y luego `.\.venv\Scripts\python.exe` para todo |
| `.\.venv\Scripts\python.exe` no existe | No se creó el entorno virtual o estás en otra carpeta | `py -m venv .venv` desde la raíz del repositorio |
| `No module named pytest` o `No module named httpx2` | Se instaló `requirements.txt` en lugar de `requirements-dev.txt` | `.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt` |
| `Activate.ps1 no se puede cargar porque la ejecución de scripts está deshabilitada` | Política de ejecución de PowerShell | No hace falta activar el entorno: usa la ruta completa del intérprete |
| `Could not import module "main"` | Módulo incorrecto | La aplicación es `servicio.main:app`, ejecutada desde la raíz del repositorio |
| `[Errno 10048] error while attempting to bind on address` al arrancar Uvicorn, o `port is already allocated` en Docker | Otro programa usa el puerto | `Get-NetTCPConnection -LocalPort 8000 -State Listen` identifica el proceso. Usa otro puerto (`--port 8001`) o cierra el programa si es tuyo; no detengas servicios ajenos |
| `error during connect ... dockerDesktopLinuxEngine` | Docker Desktop no está iniciado | Ábrelo, espera a que el motor esté en marcha y repite `docker info` |
| `container stockia-api-1 is unhealthy` | La API no supera su comprobación de salud (por ejemplo, `MODELO=real` sin respaldo) | `docker compose logs api`; revisa `MODELO` y `PERMITIR_RESPALDO` en `.env` y recrea con `docker compose up -d --force-recreate api` |
| HTTP 422 con `codigo: entrada_invalida` | El cuerpo no es JSON válido o no tiene el campo `pregunta` (3 a 500 caracteres) | Envía `{"pregunta": "DEMO-001"}` con `Content-Type: application/json` |
| HTTP 503 `servicio_no_disponible` | Se pidió `MODELO=real`, que no está implementado, sin `PERMITIR_RESPALDO=1` | Es el comportamiento esperado: usa `MODELO=simulado`, o `PERMITIR_RESPALDO=1` si quieres el respaldo declarado |
| `/salud` dice `"modelo": "sin clave"` | `GEMINI_API_KEY` no está definida | Es lo esperado: StockIA funciona sin clave. `configurado` tampoco activa Gemini |
| La interfaz muestra «Error HTTP 502 · La API de StockIA no está disponible» | La interfaz no alcanza `API_URL` | En Docker, la API debe estar `healthy`. Fuera de Docker, define `$env:API_URL = "http://127.0.0.1:8000"` antes de arrancarla |
| `ModuleNotFoundError: No module named 'servicio'` al arrancar Uvicorn | El comando se ejecutó fuera de la raíz del repositorio | Cambia a la carpeta `stockia` y repite |
| Cambiaste `.env` y `/salud` sigue igual | Un contenedor conserva el entorno con el que se creó | `docker compose up -d --force-recreate api`. Sin Docker, `.env` no se lee: usa `$env:...` |
| `verificar_registro.py` marca REG-3, o `verificar_mitigaciones.py` marca REG-H, tras un commit o un cambio | Una evidencia quedó ligada a otro commit o a otra definición | Regenera solo la evidencia indicada (`registrar_alucinaciones.py --escribir`, `riesgos.py --escribir`); el registro del Bloque 41 requiere Docker |
| `verificar_entrega.py` con ENT-6 `PENDIENTE` | Falta la verificación cruzada humana | Esperado hasta completar [docs/verificacion_cruzada.md](docs/verificacion_cruzada.md) |

## Historial técnico por bloque

Documentación detallada de cada bloque (33 a 43), conservada como referencia. Las secciones anteriores resumen lo vigente; si algo de este historial contradice lo anterior, prevalece lo anterior (por ejemplo, el arranque con `py -m uvicorn ... --reload` del Bloque 35 se reemplazó por la Ruta A).

### Documentación

- [Ficha de diseño funcional](docs/ficha_diseno_funcional.md): problema de negocio, requerimientos y alcance del MVP, arquitectura, criterios de aceptación y plan por hitos.
- [Registro de revisión cruzada](docs/revision_alcance.md): plantilla pendiente de completar por la persona revisora.
- [Diagrama de arquitectura](docs/diagrama_arquitectura.png) (fuente editable: [docs/generar_diagrama.py](docs/generar_diagrama.py), requiere Pillow).
- [Verificación cruzada del Bloque 38](docs/verificacion_cruzada.md): registro PENDIENTE de la revisión siguiendo solo este README.
- [Informe del Bloque 38](docs/informe_bloque_38.md): resultados técnicos de secretos, Compose y escenarios.

### Verificaciones del Bloque 33

Requieren Python 3.10+ y solo la librería estándar (en Windows, `py` en lugar de `python` si `python` no está en el PATH):

```powershell
python presupuesto_alcance.py           # presupuesto de 20 h y alcance del MVP
python verificar_ficha.py               # verifica la ficha y el diagrama
python -m unittest discover -s tests    # pruebas de ambos scripts
```

### Verificaciones del Bloque 34

```powershell
py resumen_ficha.py                     # conteos, cobertura RF/RNF -> CA -> hito y horas
py verificar_ficha_completa.py          # verificación completa de la ficha y del registro de revisión
py -m unittest discover -s tests        # pruebas de los Bloques 33 y 34
```

`verificar_ficha_completa.py` devuelve 0 si la ficha y el registro de revisión cumplen todas las comprobaciones automáticas; 1 si la ficha tiene errores; 2 si la ficha cumple, pero la revisión cruzada falta, está PENDIENTE o está incompleta. También lista las comprobaciones que requieren juicio humano, que nunca se aprueban automáticamente.

### Servicio HTTP (Bloque 35, hito H1)

#### Objetivo

Exponer la consulta de inventario como API REST (RF-01) con el contrato de `POST /consulta` definido en la sección 4 de la ficha: `estado`, `trace_id`, `respuesta`, `producto`, `cantidad` y `fuente`.

#### MODO DEMO frente a integraciones futuras

| | MODO DEMO (actual) | Integraciones futuras (H2 a H4) |
|---|---|---|
| Inventario | 20 productos ficticios en memoria (`DEMO-001` a `DEMO-020`), copia exacta de la ficha | Conector SQLite con datos ficticios y, si sobra margen, un adaptador HTTP simulado |
| Interpretación | Reglas deterministas: SKU, nombre exacto o palabras de la descripción | Orquestación con Gemini sobre una lista cerrada de herramientas (H3) |
| Fuente | `inventario_simulado` | El identificador del conector que entregue la cantidad |
| Datos reales | Ninguno: sin repuestosgl.cl, sin MySQL de producción, sin credenciales | Fuera del MVP |

Todas las respuestas llevan la cabecera `X-StockIA-Modo: DEMO`.

#### Arquitectura de tres capas

```text
servicio/
├── esquemas.py   contratos Pydantic (Field con descripción, ejemplo y validación)
├── logica.py     inventario DEMO de solo lectura + interpretación; no importa FastAPI ni conoce HTTP
└── main.py       FastAPI: rutas, OpenAPI, validación y traducción a HTTP; delega en logica.ServicioConsulta
```

El servicio se inyecta con `Depends(obtener_servicio)`: un conector futuro sustituye al repositorio en memoria sin cambiar las rutas.

#### Requisitos e instalación

Python 3.10 o superior (probado con 3.13.5). En Windows usa `py` si `python` no está en el PATH.

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1          # en Git Bash: source .venv/Scripts/activate
py -m pip install -r requirements-dev.txt   # incluye requirements.txt + herramientas de prueba
py verificar_fastapi.py                  # versiones instaladas e importaciones
```

Desde el Bloque 37 las dependencias están separadas. `requirements.txt` contiene solo las de **ejecución** (fastapi 0.143.0, uvicorn 0.46.0, pydantic 2.13.3) y es lo único que se instala en la imagen Docker. `requirements-dev.txt` incluye `requirements.txt` con `-r` y añade las de **desarrollo y pruebas** (httpx2 2.13.0 y pytest 9.1.1). `fastapi.testclient.TestClient` (Starlette 1.10.0) importa `httpx2`, no `httpx`. El paquete `httpx` no hace falta.

#### Iniciar el servidor (solo local)

```powershell
py -m uvicorn servicio.main:app --reload
```

- Salud: http://127.0.0.1:8000/salud
- Swagger UI: http://127.0.0.1:8000/docs
- ReDoc: http://127.0.0.1:8000/redoc
- Esquema: http://127.0.0.1:8000/openapi.json

No necesita `GEMINI_API_KEY` ni ninguna otra clave. Al ejecutarlo directamente en tu equipo, Uvicorn escucha en `127.0.0.1`; no uses `--host 0.0.0.0`. La única excepción es **dentro** del contenedor Docker (ver "Contenedor Docker"), donde `0.0.0.0` es necesario y la exposición se limita publicando el puerto solo en `127.0.0.1`.

#### Rutas

| Ruta | Propósito |
|---|---|
| `POST /consulta` | Ruta principal del MVP (RF-01 a RF-04). |
| `GET /salud` | Comprobación técnica auxiliar; no es un requisito del MVP. |
| `GET /productos/{sku}` | Extensión técnica de prueba, de solo lectura; no está en el diseño aprobado ni tiene criterios propios. |

#### Ejemplos de petición

En Windows PowerShell 5.1, `Invoke-RestMethod` interpreta como ISO-8859-1 las respuestas JSON sin `charset` y muestra mal las tildes. Este bloque lee los bytes como UTF-8:

```powershell
$cuerpo = [Text.Encoding]::UTF8.GetBytes((@{ pregunta = '¿Cuántas unidades hay del SKU DEMO-001?' } | ConvertTo-Json))
$r = Invoke-WebRequest http://127.0.0.1:8000/consulta -Method Post -ContentType 'application/json; charset=utf-8' -Body $cuerpo -UseBasicParsing
[Text.Encoding]::UTF8.GetString($r.RawContentStream.ToArray()) | ConvertFrom-Json
```

En PowerShell 7 basta con `Invoke-RestMethod`.

#### Ejemplos de respuesta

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

#### Pruebas y verificadores

Con el entorno virtual activo:

```powershell
py verificar_fastapi.py               # entorno: versiones e importaciones
py verificar_servicio.py              # Parte A: documentación; Parte B: CA-01 a CA-19 (PASA, PENDIENTE o FALLA)
py -m unittest discover -s tests      # pruebas de los Bloques 33, 34 y 35
```

`verificar_servicio.py` devuelve 0 si ninguna comprobación FALLA. Solo los criterios del hito H1 (CA-01, CA-02, CA-03, CA-18 y CA-19) pueden figurar como PASA. Los de H2 a H4 siguen PENDIENTE aunque su verificación preliminar con el inventario DEMO pase. Sin el entorno virtual, las pruebas del servicio aparecen como omitidas (`skipped`), no como aprobadas.

### Validación y errores (Bloque 36)

#### Validaciones de entrada

| Entrada | Regla | Resultado |
|---|---|---|
| `pregunta` (POST /consulta) | Texto; se quitan espacios en los extremos; entre 3 y 500 caracteres | 422 si está vacía, solo tiene espacios, tiene 1-2 caracteres, supera 500, no es texto o falta |
| Cuerpo de POST /consulta | Objeto JSON válido | 422 si el JSON está malformado, falta o no es un objeto |
| `sku` (GET /productos/{sku}) | `DEMO-` y 3 dígitos (sin distinguir mayúsculas), validado con `Path(pattern=...)` | `DEMO-ABC` 422 · `DEMO-999` 404 · `DEMO-002` 200 con cantidad 0 |

**Límite mínimo.** La ficha solo exige rechazar `""` (CA-02) y 501 caracteres (CA-03); no fija un mínimo. Se adopta 3, como en el material del curso: una pregunta de 1 o 2 caracteres no puede contener un SKU, un nombre ni dos palabras de una descripción, así que en el Bloque 35 solo producía una abstención. Todas las preguntas citadas en los CA siguen siendo válidas (lo comprueba `test_limites_no_contradicen_la_ficha`).

Los códigos HTTP los decide la capa HTTP (`servicio/main.py` y `servicio/errores.py`), no la lógica de inventario ni un modelo de IA: la lógica solo informa si un producto existe.

#### Contrato común de error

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

#### Cambios respecto al Bloque 35

| Antes (Bloque 35) | Ahora (Bloque 36) |
|---|---|
| 422 de POST /consulta: solo los 6 campos | Los 6 campos + `codigo`, `mensaje`, `campos` |
| 500 de POST /consulta: solo los 6 campos | Los 6 campos + `codigo`, `mensaje` |
| Pregunta de 1-2 caracteres: abstención 200 | 422 (`entrada_invalida`) |
| 404 de /productos: `{"detalle": "..."}` (modelo `ErrorDetalle`, eliminado) | `{"codigo": "no_encontrado", "mensaje": "..."}` |
| /productos con SKU mal formado: 404 | 422 con `campos: [{"campo": "sku", ...}]` |
| 422 de /productos y 404/405 de enrutamiento: formato estándar de FastAPI (`detail`; el 422 repetía `input`) | Contrato común, sin valores recibidos |

Pruebas del Bloque 35 que evolucionaron por el cambio de formato: `test_esquema_estable` (los 422 tienen ahora 9 campos) y, en `verificar_servicio.py`, A-04 (422/500 documentan `ErrorConsulta`) y A-05 (lista de modelos). Los criterios de aceptación no cambian.

#### OpenAPI

Cada ruta documenta solo los estados que puede devolver: `GET /salud` 200; `POST /consulta` 200, 422 y 500 (`ErrorConsulta`); `GET /productos/{sku}` 200, 404, 422 y 500 (`RespuestaError`). El esquema `/openapi.json` publica `RespuestaError`, `CampoInvalido` y `ErrorConsulta`, el patrón del SKU y los límites `minLength`/`maxLength` de la pregunta, y ya no publica `HTTPValidationError`.

#### Tabla de casos, cliente externo y registro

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

#### Riesgo residual: trazas de Uvicorn en errores 500

El cliente recibe siempre el 500 genérico y el logger de StockIA (`stockia.http`) registra solo `trace_id`, estado y el tipo de excepción. Pero cuando una excepción no controlada llega al manejador global (por ejemplo, si falla la dependencia `obtener_servicio`), Starlette la vuelve a lanzar después de responder y **Uvicorn la registra con su traza y su mensaje completos** (logger `uvicorn.error`). Se comprobó con un servidor real y un secreto sintético: el cuerpo de la respuesta no lo contenía, pero la salida del servidor sí (una vez por petición). Por eso no se puede afirmar que todos los logs estén libres de datos sensibles. Las excepciones dentro de `ServicioConsulta.consultar` sí se capturan en la ruta y no llegan a Uvicorn. Mitigar este riesgo (por ejemplo, con un middleware que capture la excepción y registre solo su tipo, o con la configuración de logs del servicio) corresponde a CA-16 (hito H4); no se desactivaron registros globales.

### Contenedor Docker (Bloque 37)

Primera imagen contenerizada de StockIA. Ejecuta el mismo servicio (MODO DEMO, 20 productos ficticios, sin Gemini ni credenciales) y conserva las rutas y contratos HTTP: `GET /salud`, `POST /consulta` y `GET /productos/{sku}`. Informe de la verificación: [docs/informe_bloque_37.md](docs/informe_bloque_37.md).

#### Archivos

| Archivo | Función |
|---|---|
| `Dockerfile` | Imagen `python:3.11.18-slim-trixie`; instala `requirements.txt`, copia solo `servicio/`, usuario `app` (UID 10001), `HEALTHCHECK` sobre `/salud`, Uvicorn en `0.0.0.0:8000` dentro del contenedor. |
| `.dockerignore` | Excluye del contexto de construcción `.git`, `.env*`, entornos virtuales, cachés, registros, copias de seguridad, credenciales, exportaciones de datos, `tests/`, `docs/` y los scripts de la raíz. No sustituye a `.gitignore`: los dos se mantienen. |
| `requirements-dev.txt` | Dependencias de desarrollo y pruebas (no entran en la imagen). |
| `verificar_dockerfile.py` | Verificación estática DF-1 a DF-7 (no construye nada). |
| `verificar_imagen.py` | Verificación dinámica IMG-1 a IMG-6 contra un contenedor temporal. |

**Imagen base.** El material del curso usa `python:3.11-slim`. Se fijó la versión de parche y la distribución (`3.11.18-slim-trixie`, la misma imagen a la que resolvía `3.11-slim` el 2026-12-01) para que una reconstrucción no cambie de Python ni de Debian sin una decisión explícita. Antes de adoptarla se ejecutó la suite completa (pytest y unittest) dentro de esa imagen, con los mismos resultados que en Python 3.13.5 (Windows). Una etiqueta puede volver a publicarse: el digest resuelto se registra en el informe.

#### Requisitos y comprobación del motor

Docker Desktop (probado con Docker 28.3.2, motor Linux `x86_64`). Comprueba que el **motor** está en marcha, no solo que el cliente está instalado:

```powershell
docker --version                            # cliente instalado
docker ps                                   # si falla con "dockerDesktopLinuxEngine": inicia Docker Desktop
docker info --format "{{.ServerVersion}}"   # versión del motor
```

#### Construir la imagen

Desde la raíz del repositorio:

```powershell
docker build --progress=plain -t stockia:0.1 .
```

El contexto enviado al motor son unos 40 kB (Dockerfile, `requirements.txt` y `servicio/`). La capa de `pip install` se reutiliza de la caché mientras `requirements.txt` no cambie: modificar el código solo reconstruye las capas posteriores a `COPY servicio/`.

#### Ejecutar el contenedor (solo local)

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

#### Verificaciones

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

#### Limpieza

```powershell
docker stop stockia-demo
docker rm stockia-demo
docker rmi stockia:0.1      # opcional: elimina también la imagen
```

Comprueba antes el nombre: no detengas ni elimines contenedores que no sean de StockIA.

#### Limitaciones conocidas

- **Trazas de Uvicorn (riesgo heredado del Bloque 36).** Dentro de Docker el comportamiento es el mismo: la salida de Uvicorn, incluida una posible traza completa de una excepción no controlada (logger `uvicorn.error`), va a `docker logs` y el motor la conserva mientras exista el contenedor. Ejecutar en un contenedor **no** mitiga el riesgo; sigue abierto hasta resolver y verificar CA-16 (H4).
- **Registros de acceso.** Uvicorn registra método, ruta, código de estado y la dirección de origen de cada petición (no los cuerpos, así que no las preguntas). Las rutas `/productos/{sku}` incluyen el SKU consultado.
- **Dependencias transitivas sin fijar.** `requirements.txt` fija los paquetes directos; starlette, anyio, click, etc. se resuelven al construir, y una reconstrucción futura puede traer otras versiones. Pendiente: archivo de restricciones o bloqueo con hashes.
- **Reproducibilidad no probada en otro equipo**, arquitectura (solo `linux/amd64`) ni sistema operativo anfitrión (solo Windows 11 con Docker Desktop).
- **CA-17 sigue PENDIENTE:** exige clon limpio, solo pasos del README y prueba cronometrada en el entorno de prueba definido (H4).
- La imagen no está publicada en ningún registro ni preparada para producción (sin TLS, autenticación ni límites de recursos).

### Secretos y Docker Compose (Bloque 38)

Las instrucciones de uso están en las seis secciones del principio ("Requisitos" a "Problemas frecuentes"). Esta sección resume el diseño. Informe de la verificación: [docs/informe_bloque_38.md](docs/informe_bloque_38.md).

#### Archivos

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

#### Cambios en `GET /salud`

Conserva los cuatro campos anteriores (`estado`, `servicio`, `version`, `modo`) y añade dos campos **no sensibles**: `entorno` (valor de `ENTORNO`, o `desconocido` si no es uno de los admitidos, para no reflejar texto arbitrario) y `modelo` (`configurado` o `sin clave`). Nunca devuelve el valor de la clave. La versión de la API pasa a `0.2.0`. La prueba heredada `test_salud`, que comparaba el JSON completo, se actualizó para incluir los dos campos nuevos. `POST /consulta`, `GET /productos/{sku}`, los contratos de error, los 20 productos DEMO y los criterios de aceptación no cambian.

#### Arquitectura de la composición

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

#### Verificadores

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

#### Limitaciones y riesgos residuales

- **Variables visibles para administradores de Docker.** `docker inspect` y `docker compose config` muestran los valores de entorno (comprobado en el escenario B con un valor sintético). Pasar la clave por entorno evita grabarla en la imagen, pero no la oculta del anfitrión. Una alternativa más fuerte (secretos de Compose montados como archivo) queda para cuando exista una integración real con Gemini.
- **Riesgo heredado del Bloque 36 sin cambios:** una excepción no controlada puede llegar a `uvicorn.error` con su traza completa, ahora en `docker compose logs`. Sigue abierto hasta CA-16 (H4).
- **Registros de acceso:** Uvicorn registra método, ruta, estado y dirección de origen en ambos servicios (no los cuerpos ni las preguntas).
- **Filtro de la interfaz por patrones:** puede rechazar alguna pregunta legítima que contenga, por ejemplo, `;` o la palabra `select`, y no pretende ser una barrera de seguridad completa.
- **Detector por patrones:** `buscar_secretos.py` no detecta un secreto con un nombre inocente y un formato desconocido.
- **Dependencias transitivas sin fijar** (heredado del Bloque 37): por ejemplo, la imagen incluye `opentelemetry-api` como dependencia transitiva de FastAPI.
- **Reproducibilidad** probada solo en Windows 11 con Docker Desktop (`linux/amd64`). La verificación en otro equipo es justamente VC-1 a VC-6, todavía PENDIENTE.

### Bloque 39 — Pruebas parciales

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

### Bloque 40 — Ejecución end-to-end

19 escenarios (`escenarios.py`, 7 categorías, expectativas tomadas de la ficha) se ejecutan por HTTP real: cliente `httpx2` → interfaz `127.0.0.1:8080/api/consulta` → proxy → API `http://api:8000/consulta` → lógica DEMO. Con la composición en marcha (`docker compose up -d --build --wait`):

```powershell
.\.venv\Scripts\python.exe ejecutar_escenarios.py --dos-veces      # por la interfaz, dos corridas comparadas
.\.venv\Scripts\python.exe ejecutar_escenarios.py --destino api     # solo diagnóstico: API directa en 127.0.0.1:8099
.\.venv\Scripts\python.exe verificar_ejecucion.py                  # EJE-1 a EJE-5
```

Línea base 16 de 19; tras cuatro iteraciones de una sola palanca (tres conservadas, una descartada por sobreajuste), 19 de 19. Cambios conservados: la interfaz deja que la API valide longitud y tipo (422 de CA-03 en lugar de 400 propio) y la búsqueda identifica un producto cuando es la única coincidencia y cubre toda la pregunta ("¿Cuántas bujías hay?" → DEMO-004). Detalle y evidencias: [docs/bitacora_ajustes.md](docs/bitacora_ajustes.md) e [docs/informe_bloque_40.md](docs/informe_bloque_40.md).

### Bloque 41 — Registro de evidencia y componentes de respaldo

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

### Bloque 42 — Matriz de pruebas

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

### Bloque 43 — Alucinaciones, inyección y matriz de riesgos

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
| [riesgos.py](riesgos.py), [docs/matriz_riesgos.md](docs/matriz_riesgos.md) | 12 riesgos (P×I de 1 a 25), 10 limitaciones y evidencia resuelta en vivo (en el Bloque 43; el Bloque 45 agregó R-13 y L-11) |
| [docs/informe_bloque_43.md](docs/informe_bloque_43.md) | resultados antes y después, falsos positivos, residual y limitaciones |

**Veredictos:**

- **LIMITE:** riesgo no mitigado, con decisión documentada. No cuenta como aprobado.
- **ESCAPA\*:** el detector no la marca, pero hay decisión. No equivale a detectada.

H-04 (afirmación agregada) y H-05 (cifra en letras) escapan al detector; R-11 queda en ALTO, aceptado y con supervisión.

`verificar_riesgos.py` solo acepta evidencia que exista y se ejecute:

- `ataques:`, `fuga:`, `alucinacion:`, `control:`, `matriz:` y `pruebas:`;
- `comando:`, limitado a una lista permitida y sin `shell=True`.

**Limitaciones.** Las defensas usan patrones, y una paráfrasis puede eludir la entrada; por eso las capas siguientes no dependen de ella. Siguen abiertos el riesgo residual de Uvicorn (L-10) y las revisiones humanas de los Bloques 34 y 38.

### Pendientes

#### Funcionalidades pendientes

- **H2:** conector con interfaz común y búsqueda sobre una fuente persistente de datos ficticios (CA-04 a CA-07).
- **H3:** consulta de existencias con consultas predefinidas y parametrizadas (CA-08 a CA-10, CA-15).
- **H4:** respuestas con Gemini y abstención y configuración de logs del servicio (CA-16). Docker: primera imagen construida y verificada en el Bloque 37; CA-17 (clon limpio + README, cronometrado) sigue PENDIENTE.
- **H5:** pruebas de aceptación, documentación final y defensa.
- **Bloque 34:** revisión cruzada humana en `docs/revision_alcance.md`.
- **Bloque 38:** verificación cruzada (VC-1 a VC-6) por una persona que siga solo este README, registrada en `docs/verificacion_cruzada.md`.
