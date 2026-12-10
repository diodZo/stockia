# Informe del Bloque 44 — README técnico, diario de fricción y prueba en frío

> Estado: **BLOQUE_44_IMPLEMENTACION_LISTA**. El README, el diario, el contador, el verificador, las pruebas y la prueba en frío están implementados y pasan sobre el árbol de trabajo y en un ensayo provisional. Falta el commit autorizado para ejecutar la prueba en frío **definitiva**. El Gate 3 no está aprobado.
>
> Todo lo hizo un agente automatizado: **ninguna persona externa probó la documentación**. La verificación cruzada humana del Bloque 38 sigue pendiente.

## 1-3. Punto de partida

- **Git:** árbol limpio en `main`; HEAD `241c322` («security: agrega defensas y matriz de riesgos verificable bloque 43»). El Bloque 43 estaba versionado.
- **Pytest antes de cambiar nada (2026-12-10):** 972 aprobadas, 3 omitidas y 42 subpruebas, código 0. Coincide con la línea base histórica.
- **Entorno:**
  - Windows 11 con Python 3.13.5 como único intérprete instalado; no hay Python 3.11 en el equipo.
  - Docker 28.3.2 y Compose v2.38.2 instalados, con el **motor detenido**.
  - PyPI accesible.

## 4. Situación inicial del README

Primera medición, antes de editar ([evidencias_b44/primera_medicion.txt](evidencias_b44/primera_medicion.txt)): `contar_friccion.py --readme README.md` encontró **7 de 12** secciones requeridas como títulos de nivel 2.

- **Faltaban:** Instalación, Pruebas, Decisiones técnicas, Limitaciones conocidas y Estructura del repositorio.
- **Contenido disperso:** tres de ellas existían solo como subsecciones de nivel 3 de bloques anteriores («Requisitos e instalación», «Pruebas y verificadores», «Limitaciones conocidas» del contenedor Docker).
- **Desactualizado aunque la sección existía:**
  - el ejemplo de `/salud` no tenía el bloque `motor` ni la cabecera `X-StockIA-Motor` (Bloque 41);
  - el estado decía «Bloque 38»;
  - se pedía «Python 3.10 o superior» frente a la imagen 3.11 y la versión probada 3.13;
  - el arranque local usaba `py -m uvicorn ... --reload` tras activar el entorno;
  - no había ruta sin Docker en la parte principal.

## 5-6. Diario de fricción

[diario_de_friccion.md](diario_de_friccion.md): **17 fricciones** reales, obtenidas siguiendo un README mínimo en un clon temporal de `241c322`. El clon se eliminó al terminar; el README principal no se tocó durante el ejercicio.

| Sección | Fricciones |
|---|---|
| Cómo comprobar que funciona | 3 |
| Requisitos, Instalación, Configuración | 2 cada una |
| Descripción, Cómo arrancar, Pruebas, Decisiones técnicas, Limitaciones conocidas, Estructura del repositorio, Cómo detener, Problemas frecuentes | 1 cada una |

Las más reveladoras:

- `pip` y `python` no existen en este Windows; solo funciona `py`.
- `uvicorn main:app` falla, porque la aplicación es `servicio.main:app`.
- La ruta `/consultas` no existe y el campo correcto es `pregunta`.
- La interfaz fuera de Docker responde 502, porque su `API_URL` por defecto solo existe en Compose.
- La suite pytest falla con un README incompleto: `test_verificar_entrega.py` comprueba la documentación.

## 7. Cambios en el README

El README se reorganizó en las 10 secciones académicas más las dos que ya exigía ENT-2 (Cómo detener, Problemas frecuentes). El material de los Bloques 33 a 43 se conservó íntegro bajo «Historial técnico por bloque», un nivel más abajo, con los bloques de código sin tocar.

Novedades:

- **Descripción:** qué consulta y qué no; MVP DEMO; sin Gemini ni conector; GL Repuestos no lo usa en producción.
- **Requisitos:**
  - separados para el servicio, las pruebas y Docker;
  - Python 3.11 a 3.13 (imagen 3.11.18; probado 3.13.5);
  - Linux y macOS declarados como no comprobados.
- **Instalación sin activar el entorno:** `py -m venv .venv` y `.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt`, con la diferencia entre los dos archivos de dependencias.
- **Configuración:**
  - seis variables con tipo, valor por defecto, comportamiento si faltan y uso; se añadieron `GOOGLE_API_KEY` y `API_URL`, que el README no documentaba;
  - aviso de que sin Docker **no se lee `.env`** (comprobado: no hay dotenv).
- **Arranque:**
  - Ruta A (Uvicorn en `127.0.0.1:8000`), comprobada;
  - interfaz sin Docker con `API_URL`, comprobada;
  - Ruta B (`docker compose up -d --build --wait --wait-timeout 120`): la opción existe en Compose v2.38.2, pero no se pudo arrancar porque el motor estaba detenido.
- **Comprobación:** salud, consulta, cero frente a inexistente, 422 y contrato de 6 campos con sus cabeceras. Todas las salidas se obtuvieron ejecutando los comandos documentados contra un servidor local.
- **Pruebas:** qué cubre cada grupo y una tabla de verificadores con indicación de si requieren Docker, sin cifras de pytest.
- **Decisiones técnicas D-01 a D-07** (qué, por qué y costo), contrastadas con el código.
- **Limitaciones:** Gemini, conector, compatibilidad, H-04, H-05, L-10, dobles, revisiones humanas, hitos, SEC-5/ENT-7 con su estado del día y REG-3.
- **Estructura, Cómo detener y Problemas frecuentes:** 17 síntomas. Los mensajes `[Errno 10048]`, `No module named 'servicio'` y 503 se reprodujeron antes de documentarlos.

## 8-10. Puertos, versiones y variables

- **Puertos** (README-5 contra `compose.yaml`): `api` 127.0.0.1:8099 → contenedor 8000; `interfaz` 127.0.0.1:8080 → contenedor 8080. Ruta A local: 127.0.0.1:8000 y, opcional, 8080. La dirección interna `http://api:8000` se documenta aparte.
- **Versiones:**
  - Imagen `python:3.11.18-slim-trixie`.
  - Ejecución: fastapi 0.143.0, uvicorn 0.46.0, pydantic 2.13.3.
  - Pruebas: pytest 9.1.1 y httpx2 2.13.0.
  - Herramientas: Git 2.50.1, Docker 28.3.2, Compose v2.38.2.
- **Variables:**
  - Secretos: `GEMINI_API_KEY` y `GOOGLE_API_KEY`.
  - Configuración: `ENTORNO`, `MODELO`, `PERMITIR_RESPALDO` y `API_URL` (solo la interfaz).

## 11-12. Decisiones y limitaciones

Están en el README (secciones «Decisiones técnicas» y «Limitaciones conocidas»). Las decisiones no afirman ventajas medidas.

Estado comprobado el 2026-12-10:

- **SEC-5:** NO EJECUTADA, también con los nombres de las imágenes, porque el motor Docker estaba detenido.
- **ENT-7:** FALLA por SEC-5.
- **ENT-6:** PENDIENTE (revisión humana).

## 13. README-1 a README-8 (árbol de trabajo)

`verificar_readme.py`: **8 de 8 comprobaciones cumplidas**.

| Regla | Evidencia |
|---|---|
| README-1 | 10 secciones académicas y 2 de entrega, con contenido |
| README-2 | 6 variables con su tipo |
| README-3 | 62 invocaciones de Python: 27 scripts existentes y los módulos pip, pytest, unittest, uvicorn y venv |
| README-4 | 91 referencias existentes y no ignoradas. Los 5 archivos nuevos se informan como «pendientes de commit» |
| README-5 | Puertos coherentes con Compose |
| README-6 | Sin secretos |
| README-7 | python:3.11.18 coherente con «3.11 a 3.13» |
| README-8 | `python -m pytest -q`: 1016 aprobadas, 3 omitidas y 42 subpruebas, código 0 |

README-4 aprueba los archivos versionables aún sin confirmar e informa cuáles son. Que lleguen de verdad a un clon lo comprueba FRIO-1, y el caso N-7 lo demuestra.

## 14. Pruebas del verificador

[tests/parciales/test_readme.py](../tests/parciales/test_readme.py): 44 pruebas puras, sin Git, Docker ni procesos (PAR-3). Cubren los 18 puntos de la fase 5, más el intérprete de la prueba en frío, que rechaza órdenes no permitidas como `Remove-Item`, `pip install` de paquetes externos o `curl | sh`.

## 15. Pruebas negativas (copias temporales)

Evidencia: [evidencias_b44/fallos_intencionales.json](evidencias_b44/fallos_intencionales.json); script: [evidencias_b44/fallos_b44.py](evidencias_b44/fallos_b44.py). Cada caso clonó el repositorio de ensayo, aplicó un cambio, ejecutó la herramienta real y eliminó el clon.

| Caso | Cambio | Detectado por | Código |
|---|---|---|---|
| N-1 | `os.environ.get("VARIABLE_NUEVA_B44")` en `servicio/config.py` | README-2 | 1 |
| N-2 | README cita `verificar_inexistente_b44.py` | README-3 (y README-4) | 1 |
| N-3 | Compose publica 8097; el README sigue en 8099 | README-5 | 1 |
| N-4 | Asignación con un valor sintético con formato de clave | README-6 (el valor no aparece en la salida) | 1 |
| N-5 | «3.11» → «3.9» en el README | README-7 | 1 |
| N-6 | Prueba con `assert 1 == 2` | README-8 («1 failed») | 1 |
| N-7 | README confirmado que enlaza un archivo no confirmado | FRIO-1 (`0 de 5 pasos cumplidos`) | 1 |
| N-8 | README confirmado con `pip install ...`; la corrección queda solo en local | FRIO-2 (`1 de 5`) | 1 |

En los 8 casos la herramienta se ejecutó completa: no hubo errores de importación y la causa coincidió con la esperada.

La primera tanda dio N-6 con «2 failed». La segunda falla venía del defecto real descrito en el punto 16, así que se corrigió el README y se repitió la tanda.

## 16. Prueba en frío preliminar (ensayo provisional)

`probar_en_frio.py --repo <repositorio temporal> --provisional`: el árbol de trabajo se confirmó en un repositorio temporal, nunca en el principal.

1. **Primer ensayo** ([evidencias_b44/ensayo_provisional_1.json](evidencias_b44/ensayo_provisional_1.json)): **2 de 5**. FRIO-3 falló en `test_verificar_entrega.py::TestEnt4::test_detecta_referencias`: la reestructuración había eliminado la mención a `interfaz/Dockerfile`, que una prueba heredada exige. **El fallo no apareció en el árbol de trabajo** porque no se había vuelto a ejecutar la suite completa tras editar el README. Se corrigió el README; la prueba heredada no se tocó.
2. **Segundo ensayo:** 5 de 5. El cierre informó «puerto TODAVÍA EN USO»: en Windows, `.venv\Scripts\python.exe` es un lanzador que crea el intérprete real como proceso hijo. La herramienta ahora termina el árbol del proceso iniciado (`taskkill /PID … /T /F`, solo ese PID), espera a que el puerto quede libre y devuelve un código distinto de 0 si no lo consigue.
3. **Tercer ensayo:** 5 de 5, con el árbol terminado, el puerto libre y el directorio eliminado.
4. **Cuarto ensayo** ([evidencias_b44/ensayo_provisional.json](evidencias_b44/ensayo_provisional.json)): **5 de 5**, árbol de procesos terminado, puerto libre y directorio temporal eliminado.

En el clon, pytest informa «1 warning» que no aparece al ejecutar la suite con el entorno principal. Es un `DeprecationWarning` de `opentelemetry`, una dependencia transitiva (no la declara `requirements*.txt`). El entorno principal tiene `opentelemetry-api` 1.45.2; una instalación limpia resuelve una versión ≥ 1.46, que emite el aviso. **No es un fallo**: las pruebas pasan en ambos entornos. Sí demuestra una limitación de reproducibilidad: las dependencias transitivas no están fijadas, de modo que dos instalaciones en fechas distintas pueden obtener versiones diferentes. No se fijaron en este bloque, porque cambiar dependencias queda a decisión del responsable; la limitación figura en el README.

El texto del aviso incluía rutas del directorio temporal con el nombre de usuario de Windows. `probar_en_frio.py` ahora redacta esas rutas (`<clon>`, `<usuario>`) en `avisos_pytest` y en el detalle de cada paso. A las evidencias provisionales ya generadas se les aplicó la misma redacción antes de copiarlas a `docs/evidencias_b44/`.

## 17. Prueba en frío definitiva

**No ejecutada:** requiere el commit autorizado de los archivos del punto 21. El resultado del ensayo provisional no se presenta como resultado del repositorio principal.

## 18-19. Archivos y verificadores heredados

- **Nuevos:**
  - herramientas: `contar_friccion.py`, `verificar_readme.py`, `probar_en_frio.py`;
  - pruebas: `tests/parciales/test_readme.py`;
  - documentación: `docs/diario_de_friccion.md`, `docs/informe_bloque_44.md`;
  - evidencias: `docs/evidencias_b44/` (`primera_medicion.txt`, `fallos_intencionales.json`, `fallos_b44.py`, `ensayo_provisional_1.json`, `ensayo_provisional.json`).
- **Modificado:** `README.md`.

| Verificador heredado | Resultado (árbol de trabajo) |
|---|---|
| `verificar_entrega.py` | ENT-1 a ENT-5 PASA, ENT-6 PENDIENTE, ENT-7 FALLA (SEC-5) |
| `buscar_secretos.py` | SEC-1 a SEC-4 PASA, SEC-5 NO EJECUTADA |
| Suite completa | 1016 aprobadas, 3 omitidas y 42 subpruebas |
| `verificar_parciales.py`, `verificar_matriz.py`, `verificar_riesgos.py`, `verificar_mitigaciones.py` | Ver la validación final (punto 22) |

## 20. Riesgos pendientes

- L-10, H-04, H-05 y L-07 siguen abiertos.
- Gemini y el conector no están implementados.
- SEC-5 y ENT-7 requieren Docker.
- ENT-6 y la revisión del Bloque 34 son humanas.
- REG-3 del Bloque 41 marcará desactualizado su registro tras el próximo commit.
- **Solo se probó Windows con Python 3.13.5.** La ruta con Python 3.11 local y la Ruta B no se ejecutaron en este bloque.

## 21. Archivos para el commit

```powershell
git add README.md contar_friccion.py verificar_readme.py probar_en_frio.py tests/parciales/test_readme.py docs/diario_de_friccion.md docs/informe_bloque_44.md docs/evidencias_b44/primera_medicion.txt docs/evidencias_b44/fallos_intencionales.json docs/evidencias_b44/fallos_b44.py docs/evidencias_b44/ensayo_provisional_1.json docs/evidencias_b44/ensayo_provisional.json
```

## 22. Pasos pendientes para cerrar la misión

1. La persona responsable revisa y autoriza el commit con los archivos del punto 21.
2. Ejecutar la prueba en frío definitiva contra ese commit y guardar su evidencia:
   `.\.venv\Scripts\python.exe probar_en_frio.py --guardar docs/evidencias_b44/prueba_en_frio.json`
3. Si da `5 de 5 pasos cumplidos`, confirmar la evidencia en un segundo commit autorizado y declarar `BLOQUE_44_LISTO_PARA_REVISION`.
4. Con Docker en marcha, opcionalmente: `buscar_secretos.py stockia/api:0.2 stockia/interfaz:0.1` (SEC-5) y la Ruta B.
