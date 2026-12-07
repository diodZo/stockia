# Registro de ejecución — StockIA (Bloque 41)

Generado por `registrar_ejecucion.py`. Solo la zona entre las marcas AUTO se regenera; las tres secciones
manuales las escribe y revisa el responsable del proyecto (el script nunca las modifica).

<!-- AUTO:INICIO -->
**Estado del registro: PRELIMINAR**

- 22 archivo(s) de código sin confirmar: el registro no identifica una versión reproducible (no puede pasar REG-3)

### Datos de la ejecución

| Dato | Valor |
|---|---|
| Fecha (UTC) | 2026-12-04 22:11:32 |
| Commit | `58bfca86ac32b6c0ad07481b0b2a23e1c73421a0` (`58bfca8`) |
| Estado Git | 22 cambio(s) de código sin confirmar: .env.example, README.md, compose.yaml, servicio/config.py, servicio/errores.py, servicio/esquemas.py, servicio/logica.py, servicio/main.py, tests/parciales/conftest.py, tests/parciales/test_adaptador_http.py, tests/parciales/test_esquemas.py, tests/parciales/test_pares.py, tests/test_casos_http.py, tests/test_config.py, tests/test_servicio.py, docs/respaldos.md, registrar_ejecucion.py, servicio/respaldo.py, tests/parciales/test_respaldo.py, tests/test_registro_ejecucion.py, tests/test_respaldo_http.py, verificar_registro.py; evidencia regenerada: docs/evidencias_b41/escenario_a_simulado.json, docs/evidencias_b41/escenario_b_real_sin_respaldo.json, docs/evidencias_b41/escenario_c_respaldo.json, docs/evidencias_b41/registro_respaldo_preliminar.json, docs/evidencias_b41/registro_respaldo_preliminar.md |
| Python | 3.13.5 |
| Docker | 28.3.2 |
| Compose | 2.38.2-desktop.1 |
| Motor activo (API /salud) | respaldo (solicitado real, respaldo permitido true) |
| Escenarios aprobados | 19 de 19 |
| Segunda corrida | 19 de 19; idéntica en la comparación semántica |
| Total de escenarios en escenarios.py | 19 |
| Pytest | 763 aprobadas, 3 omitidas, 0 fallidas, 0 errores (código 0) |
| Omisiones del modelo real | 1 (contadas como omitidas, no aprobadas) |
| Iteraciones en la bitácora | 4 |
| Ajustes conservados | 3 |
| Evidencia JSON | `docs/evidencias_b41/registro_respaldo_preliminar.json` (sha256 `dad2414924cfe188fb22c0c68fac66851cd8d6b9c0d407085352165ee56bac9c`) |
| Comando reproducible | `docker compose up -d --build --wait --wait-timeout 120 ; .\.venv\Scripts\python.exe registrar_ejecucion.py` |

### Servicios

| Servicio | Imagen | ID de imagen | Estado | Salud | Imagen vigente | Código en la imagen |
|---|---|---|---|---|---|---|
| api | stockia/api:0.2 | sha256:892d6ed52e33 | running | healthy | sí | coincide con el árbol de trabajo (sin confirmar) |
| interfaz | stockia/interfaz:0.1 | sha256:3cb8892f145e | running | healthy | sí | coincide con el commit |

### Componentes

| Componente | Implementación | Estado | Dependencia externa | Fuente de datos | Evidencia |
|---|---|---|---|---|---|
| Interfaz web | interfaz/interfaz_web (FastAPI + estáticos), contenedor interfaz | real | ninguna | - | /salud HTTP 200; página HTTP 200 |
| Proxy HTTP interno | POST /api/consulta -> http://api:8000/consulta | real | red interna de Compose | - | 19 de 19 respuestas con X-StockIA-Origen: api |
| FastAPI | servicio/main.py, contenedor api | real | ninguna | - | /salud HTTP 200 |
| Validación Pydantic | servicio/esquemas.py (PeticionConsulta, ErrorConsulta) | real | ninguna | - | 3 escenarios de error esperado con HTTP 422 |
| Motor de interpretación | MotorRespaldo (reglas DEMO que sustituyen al modelo real por autorización explícita) | respaldo | ninguna (sin red) | reglas deterministas | /salud motor.activo=respaldo, respaldo_en_uso=true |
| Inventario DEMO | RepositorioMemoria, 20 productos ficticios | simulado | ninguna | inventario_simulado | fuente informada en las respuestas |
| Conector empresarial (GL Repuestos) | no implementado (hito H2) | incompleto | PHP/BD empresarial (futuro) | - | ninguna ruta lo usa |
| Modelo Gemini | MotorReal sin cliente (hito H3) | incompleto | API de Gemini (futuro, no llamada) | - | /salud: solicitado=real, integracion_disponible=false |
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

[COMPLETAR] Observaciones del responsable sobre esta ejecución (pendiente de revisión humana).

## Qué no se probó

[COMPLETAR] Piezas reales no ejercitadas, respaldos usados y límites de la evidencia (pendiente).

## Siguiente paso

[COMPLETAR] Acción concreta siguiente acordada por el responsable (pendiente).
