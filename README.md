# stockia
Inteligencia que conoce tu inventario.  Asistente inteligente de inventarios para microempresas.

## Qué es StockIA

StockIA es un asistente de consulta de inventarios para microempresas. Permite que el personal de venta pregunte por un producto (SKU, nombre o descripción) y reciba su disponibilidad con la fuente de los datos, o una abstención explícita cuando la información no basta. El caso de referencia es GL Repuestos, una tienda de repuestos y accesorios para motocicletas. El MVP trabaja solo con datos ficticios, en modo de solo lectura.

> Estado: **Bloque 35** (hito H1: primer servicio HTTP con FastAPI, MODO DEMO), listo para revisión. La revisión cruzada humana del Bloque 34 sigue **pendiente**; los hitos H2 a H5 no están cerrados.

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

Versiones fijadas (`requirements.txt`): fastapi 0.143.0, uvicorn 0.46.0, pydantic 2.13.3 y httpx2 2.13.0. `fastapi.testclient.TestClient` (Starlette 1.10.0) importa `httpx2`, no `httpx`. El paquete `httpx` no hace falta.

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

Pregunta vacía, campo ausente, más de 500 caracteres o JSON malformado (HTTP 422): `estado = "error_validacion"` con el mismo contrato y `cantidad = null`. Un fallo inesperado devuelve HTTP 500 con `estado = "error_interno"`. Este valor es una extensión del Bloque 35 que no añade campos al contrato de la ficha.

### Pruebas y verificadores

Con el entorno virtual activo:

```powershell
py verificar_fastapi.py               # entorno: versiones e importaciones
py verificar_servicio.py              # Parte A: documentación; Parte B: CA-01 a CA-19 (PASA, PENDIENTE o FALLA)
py -m unittest discover -s tests      # pruebas de los Bloques 33, 34 y 35
```

`verificar_servicio.py` devuelve 0 si ninguna comprobación FALLA. Solo los criterios del hito H1 (CA-01, CA-02, CA-03, CA-18 y CA-19) pueden figurar como PASA. Los de H2 a H4 siguen PENDIENTE aunque su verificación preliminar con el inventario DEMO pase. Sin el entorno virtual, las pruebas del servicio aparecen como omitidas (`skipped`), no como aprobadas.

### Funcionalidades pendientes

- **H2:** conector con interfaz común y búsqueda sobre una fuente persistente de datos ficticios (CA-04 a CA-07).
- **H3:** consulta de existencias con consultas predefinidas y parametrizadas (CA-08 a CA-10, CA-15).
- **H4:** respuestas con Gemini y abstención, configuración de logs del servicio (CA-16) y Docker (CA-17).
- **H5:** pruebas de aceptación, documentación final y defensa.
- **Bloque 34:** revisión cruzada humana en `docs/revision_alcance.md`.
