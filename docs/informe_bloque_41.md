# Informe del Bloque 41 — Registro de evidencia y componentes de respaldo

> Estado técnico: **BLOQUE_41_IMPLEMENTACION_LISTA**. Falta el commit de implementación, el registro definitivo vinculado a ese commit y la revisión humana de sus tres secciones manuales. La revisión cruzada humana del Bloque 34 y la verificación cruzada del Bloque 38 siguen **PENDIENTES**. El Gate 3 no está aprobado. MODO DEMO, sin Gemini ni datos reales.

## Punto de partida

- Commit base `58bfca8` (Bloque 40), árbol limpio. Docker 28.3.2, Compose v2.38.2.
- Pytest antes de cambiar nada: 687 aprobadas, 2 omitidas.

## Componentes

| Componente | Implementación | Estado | Dependencia externa | Fuente de datos | Evidencia |
|---|---|---|---|---|---|
| Interfaz web | `interfaz/interfaz_web`, contenedor `interfaz` | real | ninguna | — | `/salud` y página 200 |
| Proxy HTTP interno | `POST /api/consulta` → `http://api:8000/consulta` | real | red de Compose | — | 19 de 19 respuestas con `X-StockIA-Origen: api` |
| FastAPI | `servicio/main.py`, contenedor `api` | real | ninguna | — | `/salud` 200 (503 en el escenario B) |
| Validación Pydantic | `servicio/esquemas.py` | real | ninguna | — | 3 escenarios de error esperado con 422 |
| Motor de interpretación | `MotorSimulado` (por defecto) o `MotorRespaldo` | simulado / respaldo | ninguna | reglas deterministas | `/salud` → `motor.activo` |
| Inventario DEMO | `RepositorioMemoria`, 20 productos ficticios | simulado | ninguna | `inventario_simulado` | fuente en cada respuesta |
| Conector empresarial (GL Repuestos) | no implementado (H2) | incompleto | PHP/BD (futuro) | — | ninguna ruta lo usa |
| Modelo Gemini | `MotorReal` sin cliente (H3) | incompleto | API de Gemini (futuro) | — | `disponible()` falso; prueba omitida |
| Docker Compose | `compose.yaml` | real | motor Docker | — | 2 servicios `healthy` (A, C, D) |

El modo DEMO **no** es un respaldo. El único respaldo es `MotorRespaldo`, que solo se activa con `MODELO=real` y `PERMITIR_RESPALDO=1`. Diseño, riesgos y condiciones de retiro: [respaldos.md](respaldos.md).

## Ejecución con y sin respaldo (Docker real)

| Escenario | Resultado |
|---|---|
| A — simulado | `healthy` ×2; 19 de 19 en dos corridas idénticas; EJE-1 a EJE-5 PASA |
| B — real sin respaldo | `compose up --wait` termina con código 1, `api` `unhealthy`, la interfaz no arranca; 503 en `/salud`, `/consulta` (6 campos, `estado: no_disponible`, `cantidad: null`) y `/productos`; logs sin trazas ni valores |
| C — real con respaldo | `healthy` ×2; `/salud` declara `respaldo`; 19 de 19 en dos corridas idénticas |
| D — regreso | solo `api` recreado; `MODELO=simulado`, `PERMITIR_RESPALDO=0`; 19 de 19 |

Ninguna ejecución llamó a Gemini. Un E2E aprobado con respaldo no valida la calidad de un modelo real.

## Pruebas

- Pytest: 763 aprobadas, 3 omitidas (2 heredadas y `test_modelo_real_interpreta_con_gemini`, omitida porque no hay modelo real), 0 fallidas.
- Nuevas: `tests/parciales/test_respaldo.py` (29 + 1 omitida), `tests/test_respaldo_http.py` (5), `tests/test_registro_ejecucion.py` (42: las 18 negativas de la fase 11 y un caso positivo en repositorios Git temporales).
- Pruebas heredadas ajustadas porque fijaban el contrato anterior de `/salud` y de OpenAPI: campo `motor`, respuestas 503, código `servicio_no_disponible` y estado `no_disponible`. No se aflojó ninguna aserción.
- PAR-1 a PAR-5, EJE-1 a EJE-5, SEC-1 a SEC-5 y `verificar_servicio.py` (11 de 11 en la Parte A): PASA. `verificar_stack.py` no se ejecutó porque exige detener la composición.

## Registro

`docs/registro_ejecucion.md` existe como **PRELIMINAR**: REG-1, REG-4 y REG-6 PASAN. REG-2 y REG-5 FALLAN porque las secciones manuales siguen en `[COMPLETAR]`, y REG-3 FALLA porque el código no está confirmado. Ese es el resultado correcto para esta etapa.

## Pendientes

- Commit de implementación y registro definitivo (Momento B).
- Revisión humana de "Qué se observó", "Qué no se probó" y "Siguiente paso".
- Bloque 34 (revisión cruzada humana) y Bloque 38 (verificación cruzada).
- Riesgo residual de las trazas de Uvicorn en errores 500: el respaldo no lo resuelve.
