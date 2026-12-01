# Registro de pruebas HTTP — StockIA (Bloque 36)

> Generado automáticamente por `registrar_pruebas.py` a partir de una ejecución real contra Uvicorn.
> No editar a mano: vuelve a ejecutar el script para actualizarlo. No contiene cuerpos de petición
> ni de respuesta, preguntas completas ni credenciales.

## Ejecución

- Fecha de ejecución: 2026-11-30T20:45:19-03:00
- URL base: http://127.0.0.1:8000
- Servicio: StockIA 0.1.0 (modo DEMO)
- Python: 3.13.5 (Windows 11)
- Paquetes: fastapi 0.143.0, starlette 1.10.0, pydantic 2.13.3, uvicorn 0.46.0, httpx2 2.13.0, pytest 9.1.1
- Versión del repositorio: 329d9c5 + cambios locales sin commit
- Cliente: httpx2 (HTTP real), tabla `CASOS` de `casos.py`

## Resultados

| ID | Descripción | Estado esperado | Estado obtenido | Resultado |
|---|---|---|---|---|
| V-01 | GET /salud responde sin credenciales de IA | 200 | 200 | PASA |
| V-02 | Consulta por SKU existente DEMO-001 con cantidad y fuente | 200 | 200 | PASA |
| V-03 | GET /productos/DEMO-002: producto existente con cantidad cero (no 404) | 200 | 200 | PASA |
| V-04 | Consulta sin información suficiente: abstención con HTTP 200 | 200 | 200 | PASA |
| V-05 | Consulta de producto sin stock: respondida con cantidad 0, no abstención | 200 | 200 | PASA |
| V-06 | Consulta de SKU válido inexistente: abstención 200 (en /consulta no es 404) | 200 | 200 | PASA |
| V-07 | Pregunta en el límite mínimo (3 caracteres tras quitar espacios) | 200 | 200 | PASA |
| V-08 | Pregunta en el límite máximo (500 caracteres) | 200 | 200 | PASA |
| I-01 | Pregunta vacía | 422 | 422 | PASA |
| I-02 | Pregunta compuesta solo por espacios | 422 | 422 | PASA |
| I-03 | Falta el campo obligatorio 'pregunta' | 422 | 422 | PASA |
| I-04 | Pregunta con tipo incorrecto (número) | 422 | 422 | PASA |
| I-05 | Pregunta demasiado larga (501 caracteres) | 422 | 422 | PASA |
| I-06 | Cuerpo JSON malformado | 422 | 422 | PASA |
| I-07 | SKU con patrón incorrecto (DEMO-ABC) | 422 | 422 | PASA |
| I-08 | SKU con formato válido pero inexistente (DEMO-999) | 404 | 404 | PASA |
| I-09 | GET sobre /consulta: método no permitido | 405 | 405 | PASA |
| I-10 | Ruta inexistente | 404 | 404 | PASA |
| I-11 | Pregunta no vacía bajo el mínimo (2 caracteres) | 422 | 422 | PASA |

## Cobertura mínima

- PASA: al menos 3 casos V- y 5 casos I-; casos 404, 405 y 422; un caso válido por cada endpoint expuesto en /openapi.json; un caso de respuesta sin información (abstención).

## Resumen

- Casos ejecutados: 19 (8 V-, 11 I-)
- PASA: 19
- FALLA: 0
- Resultado: APROBADO
