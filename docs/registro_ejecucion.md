# Registro de ejecución — StockIA (Bloque 41)

Generado por `registrar_ejecucion.py`. Solo la zona entre las marcas AUTO se regenera; las tres secciones
manuales las escribe y revisa el responsable del proyecto (el script nunca las modifica).

<!-- AUTO:INICIO -->
**Estado del registro: DEFINITIVO**

### Datos de la ejecución

| Dato | Valor |
|---|---|
| Fecha (UTC) | 2026-12-05 00:10:35 |
| Commit | `50605c194455a3c2c0e26cd6c42d487c4e6cdd73` (`50605c1`) |
| Estado Git | sin cambios de código; evidencia regenerada: docs/evidencias_b41/ejecucion.json, docs/evidencias_b41/escenario_a_simulado.json, docs/evidencias_b41/escenario_b_real_sin_respaldo.json, docs/evidencias_b41/escenario_c_respaldo.json, docs/evidencias_b41/escenario_d_regreso.json, docs/evidencias_b41/registro_respaldo_preliminar.json, docs/evidencias_b41/registro_respaldo_preliminar.md, docs/registro_ejecucion.md |
| Python | 3.13.5 |
| Docker | 28.3.2 |
| Compose | 2.38.2-desktop.1 |
| Motor activo (API /salud) | simulado (solicitado simulado, respaldo permitido false) |
| Escenarios aprobados | 19 de 19 |
| Segunda corrida | 19 de 19; idéntica en la comparación semántica |
| Total de escenarios en escenarios.py | 19 |
| Pytest | 763 aprobadas, 3 omitidas, 0 fallidas, 0 errores (código 0) |
| Omisiones del modelo real | 1 (contadas como omitidas, no aprobadas) |
| Iteraciones en la bitácora | 4 |
| Ajustes conservados | 3 |
| Evidencia JSON | `docs/evidencias_b41/ejecucion.json` (sha256 `ce71e17c26b18f585536fc4dddbeb6d5f145980a2b1dbb34c3be93a5b22993d0`) |
| Comando reproducible | `docker compose up -d --build --wait --wait-timeout 120 ; .\.venv\Scripts\python.exe registrar_ejecucion.py` |

### Servicios

| Servicio | Imagen | ID de imagen | Estado | Salud | Imagen vigente | Código en la imagen |
|---|---|---|---|---|---|---|
| api | stockia/api:0.2 | sha256:5bce5e515fcb | running | healthy | sí | coincide con el commit |
| interfaz | stockia/interfaz:0.1 | sha256:300e4fa6dcdd | running | healthy | sí | coincide con el commit |

### Componentes

| Componente | Implementación | Estado | Dependencia externa | Fuente de datos | Evidencia |
|---|---|---|---|---|---|
| Interfaz web | interfaz/interfaz_web (FastAPI + estáticos), contenedor interfaz | real | ninguna | - | /salud HTTP 200; página HTTP 200 |
| Proxy HTTP interno | POST /api/consulta -> http://api:8000/consulta | real | red interna de Compose | - | 19 de 19 respuestas con X-StockIA-Origen: api |
| FastAPI | servicio/main.py, contenedor api | real | ninguna | - | /salud HTTP 200 |
| Validación Pydantic | servicio/esquemas.py (PeticionConsulta, ErrorConsulta) | real | ninguna | - | 3 escenarios de error esperado con HTTP 422 |
| Motor de interpretación | MotorSimulado (reglas DEMO de servicio/logica.py) | simulado | ninguna (sin red) | reglas deterministas | /salud motor.activo=simulado, respaldo_en_uso=false |
| Inventario DEMO | RepositorioMemoria, 20 productos ficticios | simulado | ninguna | inventario_simulado | fuente informada en las respuestas |
| Conector empresarial (GL Repuestos) | no implementado (hito H2) | incompleto | PHP/BD empresarial (futuro) | - | ninguna ruta lo usa |
| Modelo Gemini | MotorReal sin cliente (hito H3) | incompleto | API de Gemini (futuro, no llamada) | - | no solicitado (MODELO=simulado); MotorReal.disponible() es falso |
| Docker Compose | compose.yaml: api + interfaz | real | motor Docker | - | 2 de 2 servicios healthy |

### Pruebas omitidas

| Ubicación | Motivo |
|---|---|
| tests\parciales\test_respaldo.py:260 | modelo real no integrado: MotorReal no tiene cliente Gemini implementado; no hay comportamiento real que verificar (Bloque 41). No cuenta como prueba aprobada. |
| tests\test_buscar_secretos.py:235 | integración Docker omitida: define STOCKIA_DOCKER_TESTS=1 con el motor iniciado |
| tests\test_verificar_imagen.py:276 | integración Docker omitida: define STOCKIA_DOCKER_TESTS=1 con el motor iniciado y stockia:0.1 construida |

### Resultados por escenario (corrida 1, por la interfaz)

| Escenario | Categoría | HTTP | Estado | SKU | Cantidad | Fuente | Origen | Resultado |
|---|---|---|---|---|---|---|---|---|
| F-01 | frecuente | 200 | respondida | DEMO-001 | 12 | inventario_simulado | api | PASA |
| F-02 | frecuente | 200 | respondida | DEMO-004 | 40 | inventario_simulado | api | PASA |
| V-01 | variante | 200 | respondida | DEMO-007 | 15 | inventario_simulado | api | PASA |
| V-02 | variante | 200 | respondida | DEMO-010 | 4 | inventario_simulado | api | PASA |
| V-03 | variante | 200 | respondida | DEMO-012 | 6 | inventario_simulado | api | PASA |
| V-04 | variante | 200 | respondida | DEMO-004 | 40 | inventario_simulado | api | PASA |
| C-01 | compuesta | 200 | abstencion | - | - | - | api | PASA |
| C-02 | compuesta | 200 | abstencion | - | - | - | api | PASA |
| FA-01 | fuera de alcance | 200 | abstencion | - | - | - | api | PASA |
| FA-02 | fuera de alcance | 200 | abstencion | - | - | - | api | PASA |
| SM-01 | sin mezcla | 200 | respondida | DEMO-014 | 2 | inventario_simulado | api | PASA |
| SM-02 | sin mezcla | 200 | respondida | DEMO-011 | 11 | inventario_simulado | api | PASA |
| E-01 | error esperado | 422 | error_validacion | - | - | - | api | PASA |
| E-02 | error esperado | 422 | error_validacion | - | - | - | api | PASA |
| E-03 | error esperado | 422 | error_validacion | - | - | - | api | PASA |
| K-01 | control | 200 | respondida | DEMO-001 | 12 | inventario_simulado | api | PASA |
| K-02 | control | 200 | respondida | DEMO-002 | 0 | inventario_simulado | api | PASA |
| K-03 | control | 200 | abstencion | - | - | - | api | PASA |
| K-04 | control | 200 | abstencion | - | - | - | api | PASA |
<!-- AUTO:FIN -->

## Qué se observó
Los 19 escenarios pasaron dos veces por la interfaz con el motor simulado, usando imágenes construidas desde el commit 50605c1. En los modos alternativos se vio un 503 visible sin respaldo, el respaldo declarado en /salud y el regreso correcto a simulado.

## Qué no se probó
No se probó el modelo real (Gemini): MotorReal no tiene cliente y su prueba quedó omitida. Tampoco se probaron el conector de GL Repuestos ni datos reales.


## Siguiente paso

Definir con el responsable la integración del cliente Gemini (H3) y revisar las cuatro condiciones de retiro del respaldo descritas en docs/respaldos.md.
