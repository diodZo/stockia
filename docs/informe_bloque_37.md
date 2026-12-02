# Informe del Bloque 37 — Primera imagen contenerizada de StockIA

> Resultados de ejecuciones reales del 2026-12-01 (hora de Chile, UTC-3) en Windows 11 Pro con
> Docker Desktop. No contiene secretos, cuerpos de respuesta completos ni trazas.
> Estado del bloque: **listo para revisión**. No implica la aprobación del Gate 3 ni que el
> servicio esté listo para producción.

## Entorno

| Elemento | Valor |
|---|---|
| Fecha de ejecución | 2026-12-01, 19:45–20:05 (UTC-3) |
| Repositorio de partida | `1725fe6` (Bloque 36) + cambios del Bloque 37 sin commit |
| Docker | Cliente 28.3.2 (build 578ccf6), motor 28.3.2, `linux/x86_64` |
| Estado inicial del motor | Detenido (`dockerDesktopLinuxEngine` no encontrado). Se inició Docker Desktop sin cambiar su configuración. |
| Python anfitrión | 3.13.5 (`.venv`) |
| Imagen base | `python:3.11.18-slim-trixie` (Python 3.11.18, Debian 13) |
| Digest de la base | `sha256:7032841967d07aa3353905945dc186901c89b6b319c61425f4439f677a4a8a34` (mismo al inicio y al final; era también el destino de `python:3.11-slim` ese día) |
| Imagen construida | `stockia:0.1`, `linux/amd64`, 51 MB de contenido; ID de la última construcción `sha256:eee9c579861cec41eac1ad379bed39390c6bf0450b6dacfaecb4ba58b3e7c017` |

**Sobre el ID.** Cada reconstrucción con todas las capas en caché produjo un ID de imagen distinto (`cc0f4970…`, `d59f7397…`, `eee9c579…`), porque BuildKit vuelve a generar el manifiesto de atestación con una fecha nueva. Las capas son las mismas. La etiqueta `stockia:0.1` no garantiza identidad binaria; para fijar una imagen concreta hay que usar su digest.

## Decisiones

- **Python 3.11.** Es la versión del material del curso. Antes de adoptarla se ejecutó la suite dentro de `python:3.11.18-slim-trixie`: 220 pytest y 130 unittest aprobadas, y `verificar_servicio.py` con 5 PASA, 14 PENDIENTE y 0 FALLA. Es el mismo resultado que con 3.13.5.
- **Etiqueta con parche y distribución** en lugar de `3.11-slim`: evita cambios silenciosos de Python o Debian al reconstruir. No se usa `latest`.
- **Dependencias separadas.** `requirements.txt` queda con fastapi, uvicorn y pydantic, porque el código de `servicio/` solo importa fastapi/starlette y pydantic y se arranca con uvicorn. `requirements-dev.txt` contiene `-r requirements.txt`, httpx2 y pytest. `verificar_fastapi.py` lee ahora `requirements-dev.txt` siguiendo el `-r`.
- **Orden de capas** según el material: `requirements.txt` → `pip install` → `COPY servicio/` → `useradd` → `USER app`. El código queda propiedad de root y en solo lectura para `app` (UID 10001, sin shell ni directorio personal).

## Verificación estática (`verificar_dockerfile.py`)

| Regla | Resultado | Detalle |
|---|---|---|
| DF-1 | PASA | `python:3.11.18-slim-trixie` |
| DF-2 | PASA | `COPY requirements.txt` → `pip install` (línea 25) → `COPY servicio/` (línea 29) |
| DF-3 | PASA | `uvicorn servicio.main:app --host 0.0.0.0 --port 8000` |
| DF-4 | PASA | `USER app` (línea 33), última instrucción USER |
| DF-5 | PASA | 5 variables ENV/ARG sin nombre ni valor de credencial (comprobación sintáctica) |
| DF-6 | PASA | `.dockerignore` excluye `.env`, `.env.*`, `servicio/.env`, `.git` y `.venv` |
| DF-7 | PASA | HEALTHCHECK activo que consulta `/salud` |

Código de salida 0 (7/7).

## Construcción

| Construcción | Resultado | Tiempo real |
|---|---|---|
| Primera, con la base ya descargada (6,3 s de `docker pull` aparte) | exit 0 | 10,4 s (`pip install`: 6,0 s) |
| Segunda, sin cambios | exit 0; las 5 capas, CACHED | 1,0 s |
| Con un comentario temporal en `servicio/__init__.py` | exit 0; `WORKDIR`, `COPY requirements.txt` y `pip install` CACHED; se rehicieron `COPY servicio/` y `useradd` | 1,7 s |
| Final, desde el estado actual | exit 0; todo CACHED | 2,2 s |
| Desde una exportación limpia (35 archivos versionables, sin `.git`, `.venv` ni `.env`), con `--no-cache` | exit 0; IMG-1 a IMG-6 PASA | 12,0 s |

El archivo temporal se restauró (`git status` de `servicio/` limpio) y la imagen final no contiene el comentario.

**Contexto de construcción:** unos 40 kB, con exactamente 7 archivos: `Dockerfile`, `requirements.txt` y los 5 módulos de `servicio/`. Se comprobó con una construcción de solo caché que lista el contexto.

**Paquetes en la imagen** (`pip list`): fastapi 0.143.0, starlette 1.10.0, pydantic 2.13.3, pydantic_core 2.46.3, uvicorn 0.46.0 y sus dependencias transitivas (anyio, click, h11, idna, typing-extensions, typing-inspection, annotated-types, annotated-doc, opentelemetry-api), además de pip, setuptools y wheel de la imagen base. **No** están pytest, httpx2 ni httpx.

## Prueba manual (`stockia-demo`, `127.0.0.1:8099 → 8000`)

- `docker ps`: `Up 12 seconds (healthy)`, `127.0.0.1:8099->8000/tcp`.
- `docker logs`: `Started server process [1]` … `Uvicorn running on http://0.0.0.0:8000`.
- `GET /salud` → 200 `{"estado":"ok","servicio":"StockIA","version":"0.1.0","modo":"DEMO"}`.
- `GET /openapi.json` → 200; rutas `/salud`, `/consulta` y `/productos/{sku}`.
- `POST /consulta` (DEMO-001) → 200, `estado` `respondida`, `cantidad` 12, `fuente` `inventario_simulado`.
- PID 1 con `Uid: 10001` (real, efectivo, guardado y de sistema de archivos). `/app` solo contiene `requirements.txt` y `servicio/`.
- Limpieza: se comprobó que el ID era el creado en esta prueba (`00ff8156…`) antes de ejecutar `docker stop` y `docker rm`.

## Verificación dinámica (`verificar_imagen.py stockia:0.1`)

| Comprobación | Resultado | Detalle |
|---|---|---|
| IMG-1 | PASA | La imagen existe |
| IMG-2 | PASA | `GET http://127.0.0.1:8099/salud` → 200 desde el anfitrión |
| IMG-3 | PASA | PID 1 con UID 10001/10001; `USER=app` |
| IMG-4 | PASA | 7 entradas en `/app`; primer nivel `requirements.txt` y `servicio` |
| IMG-5 | PASA | **19 de 19** casos de `casos.CASOS` (8 V- y 11 I-) por HTTP real; cobertura mínima correcta |
| IMG-6 | PASA | `healthy`, racha de fallos 0 |

Código de salida 0 en cada una de las cuatro ejecuciones (imagen inicial, final, reconstrucción limpia e integración pytest). Los casos se importan de `casos.py` (`CASOS`, `ejecutar_caso`) y la comprobación del servidor de `cliente_externo.py`; no se copiaron ni se redujeron. Los logs del contenedor muestran el arranque en `0.0.0.0:8000` y 0 trazas de excepción.

**Limpieza:** en cada ejecución, `contenedor stockia-verif-b37 (<id>) eliminado; docker ps -a ya no lo lista`. Al final no queda ningún contenedor `stockia*` y la única imagen StockIA es `stockia:0.1`. Las imágenes y el contenedor que ya existían en el equipo (n8n y otras) no se tocaron.

## Regresión intencional

Se creó una variante del Dockerfile sin `USER` ni `HEALTHCHECK` **fuera del repositorio** (carpeta temporal) y se construyó como `stockia:regresion-b37` con el mismo contexto.

| Verificador | Resultado esperado | Resultado obtenido |
|---|---|---|
| Estático | Falla DF-4 y DF-7 | FALLA DF-4 ("no hay instrucción USER") y DF-7 ("no hay HEALTHCHECK activa"); las otras 5 PASA; exit 1 |
| Dinámico | Falla IMG-3 e IMG-6 | FALLA IMG-3 (PID 1 con UID 0) e IMG-6 ("la imagen no declara HEALTHCHECK"); IMG-1, 2, 4 y 5 PASA (19/19); exit 1; contenedor eliminado |

Después se eliminaron la imagen `stockia:regresion-b37`, la variante y la exportación limpia. El Dockerfile del repositorio no se modificó. Al repetir ambos verificadores sobre el Dockerfile final, los dos pasan (7/7 y 6/6).

## Pruebas automatizadas

| Conjunto | Resultado |
|---|---|
| `pytest -q` (unitarias) | 283 aprobadas, 1 omitida (integración Docker opcional) |
| `unittest discover -s tests` | 194 pruebas OK, 1 omitida |
| Integración real (`STOCKIA_DOCKER_TESTS=1`, `tests/test_verificar_imagen.py`) | 24 aprobadas (23 unitarias + 1 de integración contra `stockia:0.1`) |
| `verificar_servicio.py` | Exit 0: criterios 5 PASA, 14 PENDIENTE, 0 FALLA; Parte A 11/11 |
| `verificar_ficha_completa.py` | Exit 2: revisión cruzada humana del Bloque 34 todavía PENDIENTE (sin cambios) |
| `verificar_fastapi.py` | Exit 0 |

Nuevas pruebas: `tests/test_verificar_dockerfile.py` (40, con alteraciones negativas para DF-1 a DF-7: `latest`, sin etiqueta, `COPY . .` antes de instalar, `--host 127.0.0.1`, `0.0.0.0` solo en comentario, `# USER app`, `USER app` seguido de `USER root`, `ENV`/`ARG GEMINI_API_KEY`, `.dockerignore` sin `.env`/`.git`/`.venv` o con `!.env`, `.dockerignore.txt`, HEALTHCHECK comentado, `NONE` o sin `/salud`) y `tests/test_verificar_imagen.py` (23 unitarias con Docker simulado para IMG-1 a IMG-6, colisión de nombre, puerto ocupado, motor detenido o sin permisos, limpieza ante excepción y `docker run` fallido a medias, más 1 de integración real).

## Seguridad y reproducibilidad

**Comprobado con Docker:**
- Arranca sin `.env` ni variables (`docker run` sin `-e` ni `--env-file`) y responde en modo DEMO.
- No hay variables de credencial en la imagen ni literales con formato de clave en `/app`. El `GPG_KEY` de `docker inspect` es la huella pública con la que la imagen oficial de Python verifica sus fuentes; no es un secreto de StockIA.
- `/app` no contiene `.git`, `.venv`, `.env`, `tests` ni `docs`.
- El proceso no es root (UID 10001).
- Las herramientas de prueba no están instaladas.
- El contexto es mínimo (7 archivos).
- La imagen se reconstruye sin caché desde los archivos versionables y supera IMG-1 a IMG-6.
- Las rutas y los contratos HTTP coinciden con el entorno local: la misma tabla de 19 casos pasa en local y en el contenedor, y OpenAPI publica las mismas 3 rutas.

**Pendiente:**
- Construcción en otro equipo, en otra arquitectura (solo se probó `linux/amd64`) o desde otro sistema operativo anfitrión (solo Windows 11 con Docker Desktop).
- Las dependencias transitivas no están fijadas: una construcción futura puede resolver otras versiones de starlette, anyio, etc. Falta un archivo de restricciones o un bloqueo con hashes.
- CA-17: clon limpio desde GitHub, solo los pasos del README y prueba cronometrada. No se ejecutó así, porque los archivos del Bloque 37 aún no están en el repositorio remoto. La reconstrucción limpia de 12 s es una evidencia preliminar, no el cumplimiento del criterio.

## Riesgos y limitaciones abiertos

1. **Trazas de Uvicorn (heredado del Bloque 36, CA-16).** En el contenedor, stdout y stderr de Uvicorn van a `docker logs`, y el motor los conserva mientras exista el contenedor. Una excepción no controlada que Starlette vuelve a lanzar seguiría quedando con traza y mensaje completos en esos logs. Docker **no** mitiga este riesgo, que sigue abierto hasta resolverse y verificarse CA-16 (H4). En las ejecuciones de este bloque hubo 0 trazas.
2. **Registros de acceso.** Incluyen la dirección de origen, el método, la ruta (con el SKU en `/productos/{sku}`) y el código de estado. No incluyen cuerpos.
3. **Exposición.** La API no tiene autenticación ni TLS. Solo debe publicarse en `127.0.0.1`. Dentro del contenedor escucha en `0.0.0.0`, que es lo necesario para el reenvío de puertos.
4. **Etiquetas de la base.** Al final de la sesión, las etiquetas locales `python:3.11-slim` y `python:3.11.18-slim-trixie`, descargadas en esta misión, ya no aparecían en `docker images`. No se determinó la causa (no se ejecutó `docker rmi` sobre ellas). Se volvió a descargar la segunda y el digest coincidió.
5. Mejora posible, no aplicada para respetar el orden del material: mover `useradd` antes de `COPY servicio/` evitaría rehacer esa capa (0,3 s) con cada cambio de código.

## Criterios e hitos

- `verificar_servicio.py` mantiene 5 PASA (CA-01, CA-02, CA-03, CA-18 y CA-19, del hito H1) y 14 PENDIENTE. **CA-17 sigue PENDIENTE** (hito H4). No se modificaron RF, RNF, CA ni verificadores para obtener resultados verdes.
- Hitos: H1 se verificó con el inventario DEMO. H2 a H5 están pendientes. Este bloque adelanta la parte de empaquetado Docker de H4 sin cerrarla.
- La revisión cruzada humana del Bloque 34 sigue pendiente (`verificar_ficha_completa.py`, exit 2).

## Esfuerzo

- Estimación original del empaquetado Docker: 1,5 h (H4 en la ficha). No se modifica.
- Tiempo real de esta sesión asistida: unos 20 minutos (19:45–20:05, según las marcas de tiempo de los archivos y de las ejecuciones). No incluye la revisión humana del resultado, que debe sumarse al registrar el esfuerzo del bloque.
