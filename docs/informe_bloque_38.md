# Informe del Bloque 38 — Secretos, Docker Compose y verificación cruzada

> **Estado: BLOQUE_38_LISTO_PARA_REVISION.** La implementación técnica está comprobada con Docker real, pero la verificación cruzada humana (VC-1 a VC-6) no se ha realizado: [verificacion_cruzada.md](verificacion_cruzada.md) sigue PENDIENTE y `verificar_entrega.py` termina con código distinto de cero. La revisión cruzada del Bloque 34 también sigue PENDIENTE. El Gate 3 **no** está aprobado y StockIA no está preparado para producción.

- Fecha de la verificación técnica: 2026-12-02.
- Punto de partida: commit `12d4898` (Bloque 37), árbol de trabajo limpio.
- Entorno: Windows 11 Pro, Docker Desktop (motor 28.3.2, `linux/amd64`), Docker Compose v2.38.2-desktop.1, Python 3.13.5 en `.venv`.
- Reglas respetadas: sin GL Repuestos ni bases de datos reales, sin llamadas a Gemini, sin claves reales (solo valores sintéticos generados al azar y nunca impresos), los 20 productos DEMO sin cambios, `POST /consulta` en singular, sin operaciones de escritura, sin commit ni push, sin tocar contenedores ni imágenes ajenos.

## Línea base (antes de los cambios)

| Comprobación | Resultado |
|---|---|
| `pytest -q` | 283 aprobadas, 1 omitida (integración Docker) |
| `unittest discover -s tests` | 194 pruebas OK (1 omitida) |
| `verificar_dockerfile.py` | 7 de 7 |
| `verificar_servicio.py` | Parte A 11 de 11; 5 PASA, 14 PENDIENTE, 0 FALLA |
| `verificar_ficha_completa.py` | código 2 (revisión del Bloque 34 PENDIENTE) |

## Resultados

| Control | Resultado | Evidencia resumida |
|---|---|---|
| SEC-1 | PASA | 55 archivos de texto versionables, 0 hallazgos |
| SEC-2 | PASA | `git check-ignore` confirma `.env`; `.env.example` versionable |
| SEC-3 | PASA | ningún `.env` ni `.env.*` en el índice |
| SEC-4 | PASA | `GEMINI_API_KEY` vacía, `ENTORNO=desarrollo` |
| SEC-5 | PASA | `stockia/api:0.2` y `stockia/interfaz:0.1`: 10 variables ENV, 20 capas de historial y `/app` revisados, 0 hallazgos |
| DF-1 a DF-7 | 7 de 7 en ambos Dockerfile | `verificar_dockerfile.py` y `verificar_dockerfile.py interfaz/Dockerfile` |
| IMG-1 a IMG-6 | 6 de 6 sobre `stockia/api:0.2` | `verificar_imagen.py stockia/api:0.2` |
| STK-1 a STK-7 | 7 de 7 | `verificar_stack.py`, código 0 |
| Escenarios A a E | 5 de 5 | `verificar_escenarios.py`, código 0 |
| ENT-1 a ENT-5, ENT-7 | PASA | `verificar_entrega.py` |
| ENT-6 | PENDIENTE | verificación cruzada humana no realizada; código de salida 2 |

### Comunicación real interfaz → API (STK-5)

- `GET http://127.0.0.1:8080/` devuelve la página con el formulario.
- `POST http://127.0.0.1:8080/api/consulta` con "¿Cuántas unidades tenemos de DEMO-001?" devuelve `respondida`, `DEMO-001`, cantidad 12.
- Un SKU elegido al azar en cada ejecución (por ejemplo, DEMO-003: 5 unidades) devuelve por la interfaz la misma cantidad que `GET /productos/{sku}` en la API. Una interfaz con respuesta fija no lo supera (prueba negativa).
- Los `trace_id` son distintos en cada consulta; la abstención (200, cantidad null) y el 422 de la API se reenvían de forma controlada.
- El registro de acceso de la API anota 4 `POST /consulta` nuevos durante STK-5.
- Desde el contenedor `interfaz`, `http://api:8000/salud` responde 200 (DNS interno de Compose). En la prueba manual, `http://localhost:8000` desde ese mismo contenedor fue rechazado (`Connection refused`).

### Casos HTTP

19 casos de `casos.py` (8 V- y 11 I-), sin copiarlos: 19 de 19 PASA contra `http://127.0.0.1:8099` dentro de la composición, con la cobertura mínima de rutas y estados.

### Escenarios de configuración

| Escenario | Resultado observado |
|---|---|
| A. Sin clave | Arranque `healthy`; `/salud` `sin clave`; la interfaz devuelve DEMO-001 con 12; la imagen no contiene el paquete `google` |
| B. Clave sintética | `/salud` `configurado`; el valor no aparece en `/salud`, en las respuestas ni en los logs; la interfaz sigue en MODO DEMO. **`docker inspect` sí muestra el valor** (limitación documentada) |
| C. Variable ausente | Contenedor sin `GEMINI_API_KEY` en su entorno: `/salud` `sin clave`, entorno `desarrollo`, consulta DEMO correcta |
| D. Valor modificado | Cambiar el archivo de entorno no altera el contenedor; `docker compose restart api` tampoco; `docker compose up -d --no-deps --force-recreate api` crea un contenedor nuevo con `configurado`; la interfaz sigue alcanzando la API recreada |
| E. Filtración intencional | Variante `stockia-prueba/fuga:b38-<azar>` con `ARG`/`ENV`: SEC-5 FALLA con 3 hallazgos (`Config.Env` e historial); variante eliminada; SEC-5 vuelve a PASA sobre las imágenes reales |

Durante la primera ejecución el escenario A falló por un error del propio script (`find_spec('google.genai')` lanza una excepción si falta `google`); se corrigió la comprobación y se repitieron los cinco escenarios.

### Pruebas automáticas al cierre

| Comprobación | Resultado |
|---|---|
| `pytest -q` | 388 aprobadas, 2 omitidas (integraciones Docker con motivo explícito) |
| `unittest discover -s tests` | 300 pruebas OK (2 omitidas) |
| Integración Docker real (`STOCKIA_DOCKER_TESTS=1`, `test_verificar_imagen.py` y `test_buscar_secretos.py`) | 50 aprobadas |

Pruebas heredadas modificadas: `test_salud` (compara el JSON completo de `/salud`; ahora incluye `entorno` y `modelo`, y la versión `0.2.0`). Ningún criterio de aceptación cambió.

## Riesgos residuales

- **Credenciales:** una clave pasada por entorno no queda en la imagen, pero es visible con `docker inspect` y `docker compose config` para quien administre Docker. `clave_modelo()` existe, pero ninguna ruta la usa en este bloque.
- **Logs:** riesgo heredado del Bloque 36 sin cambios (trazas completas de `uvicorn.error` ante una excepción no controlada, ahora en `docker compose logs`); CA-16 (H4) sigue PENDIENTE. Uvicorn registra método, ruta, estado y dirección de origen.
- **Docker:** dependencias transitivas sin fijar (por ejemplo, `opentelemetry-api` en la imagen); imágenes no publicadas; sin TLS, autenticación ni límites de recursos.
- **Detectores por patrones:** `buscar_secretos.py` y el filtro de entradas de la interfaz no son exhaustivos.

## Limitaciones de reproducibilidad

- Probado solo en un equipo Windows 11 con Docker Desktop y `linux/amd64`.
- La reproducción desde un clon limpio por otra persona (VC-1 a VC-6) no se ha hecho; es la condición pendiente para pasar a `BLOQUE_38_LISTO_PARA_ENTREGA`.
