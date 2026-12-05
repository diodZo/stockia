# Componentes de respaldo — StockIA (Bloque 41)

Un **respaldo** es una implementación alternativa que se activa **explícitamente** para sustituir una pieza que no está disponible. No es lo mismo que el modo DEMO: el inventario de 20 productos ficticios y el motor simulado son el comportamiento **normal** de esta versión (estado `simulado`), no respaldos.

StockIA tiene hoy **un único respaldo**: el del motor de interpretación real (Gemini). Es temporal y no debe tratarse como solución permanente.

## Tabla de respaldos

| Pieza incompleta | Respaldo | Contrato común | Condiciones de activación | Cómo se ve en `/salud` | Riesgos | Condiciones verificables de retiro |
|---|---|---|---|---|---|---|
| Motor de interpretación real (`MotorReal`, cliente de Gemini, hito H3). No existe cliente implementado ni probado; `MotorReal.disponible()` devuelve siempre `False`. | `MotorRespaldo` (`servicio/respaldo.py`): las mismas reglas deterministas de `servicio/logica.py`, declaradas como `respaldo` y limitadas al inventario simulado (`fuente == "inventario_simulado"`; con otra fuente lanza `MotorNoDisponible`). | `MotorInterpretacion`: `nombre`, `disponible()`, `identificar(pregunta, repositorio) -> Identificacion` (cumple `ContratoIdentificacion`). Las respuestas 200 conservan el contrato de 6 campos. | Las dos a la vez: `MODELO=real` **y** `PERMITIR_RESPALDO=1`. Con `MODELO=real` y `PERMITIR_RESPALDO=0` (por defecto) **no** hay sustitución: 503 en `/salud`, `/consulta` y `/productos`, y el contenedor queda `unhealthy`. Valores no reconocidos: 503 (`configuracion_invalida`). Tener `GEMINI_API_KEY` no activa nada. | 200 con `motor: {"solicitado": "real", "activo": "respaldo", "respaldo_permitido": true, "respaldo_en_uso": true, "integracion_disponible": false}`. Cada respuesta de la API lleva `X-StockIA-Motor: respaldo`. | Puede parecer que el modelo real responde: el texto y las cantidades son idénticos al modo simulado. La calidad de interpretación es la de las reglas DEMO (abstención ante sinónimos o paráfrasis que un modelo resolvería). Un E2E aprobado con respaldo **no** valida Gemini. La interfaz no reenvía `X-StockIA-Motor`: el modo se lee en `/salud` de la API. No resuelve el riesgo residual de trazas de Uvicorn (Bloque 36). | Ver la lista siguiente: las cuatro condiciones deben cumplirse y quedar registradas. |

## Cuándo deja de ser necesario

El respaldo se retira (se elimina `MotorRespaldo` y la variable `PERMITIR_RESPALDO`) cuando se cumplan **las cuatro** condiciones:

1. **Integración auténtica del motor real.** `MotorReal` usa un cliente de Gemini implementado en el repositorio, y `disponible()` refleja una comprobación real (no una constante).
2. **Pruebas de contrato sin omisiones.** Las pruebas del motor real en `tests/parciales/test_respaldo.py` (hoy `test_modelo_real_interpreta_con_gemini`, **omitida** con el motivo "modelo real no integrado") se ejecutan y pasan; `registrar_ejecucion.py` registra `Omisiones del modelo real | 0`.
3. **Pruebas de integración autorizadas.** El comportamiento del motor real se comprueba contra Gemini con una clave autorizada, fuera de las pruebas parciales (que bloquean la red), con evidencia registrada que no contenga la clave.
4. **Revisión de seguridad completada.** Manejo de la clave, datos enviados al proveedor, registro de errores (incluido el riesgo de trazas de Uvicorn) y revisión humana pendiente de los Bloques 34 y 38.

Hasta entonces, cualquier registro de ejecución con `motor.activo = respaldo` debe declararlo en la sección "Qué no se probó" (control REG-5 de `verificar_registro.py`).

## Evidencia del Bloque 41

| Escenario | Configuración | Resultado | Evidencia |
|---|---|---|---|
| A — simulado | sin variables (valores por defecto) | 2 servicios `healthy`; 19 de 19, dos corridas idénticas; `motor.activo = simulado` | `docs/evidencias_b41/escenario_a_simulado.json` |
| B — real sin respaldo | `MODELO=real`, `PERMITIR_RESPALDO=0` | `docker compose up --wait` termina con código 1 (`api` `unhealthy`); la interfaz no arranca; 503 en `/salud`, `/consulta` y `/productos` con `X-StockIA-Motor: ninguno` | `docs/evidencias_b41/escenario_b_real_sin_respaldo.json` |
| C — real con respaldo | `MODELO=real`, `PERMITIR_RESPALDO=1` | 2 servicios `healthy`; 19 de 19, dos corridas idénticas; `/salud` declara `respaldo` | `docs/evidencias_b41/escenario_c_respaldo.json`, `registro_respaldo_preliminar.md` |
| D — regreso a simulado | variables retiradas del proceso | contenedores recreados; `motor.activo = simulado`, `respaldo_permitido = false` | `docs/evidencias_b41/escenario_d_regreso.json` |

Las variables de los escenarios B y C se fijaron solo en el proceso de PowerShell que ejecutó `docker compose`; no se creó ni modificó `.env`.
