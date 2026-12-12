# Prueba de transferencia — StockIA (Bloque 45)

> Generado por `registrar_transferencia.py` desde `transferencia.py`. No editar a mano: `verificar_transferencia.py` (TRA-6) regenera este documento y compara su huella.

- Huella de la estructura fuente: `bad111eb744c`
- Estado: **TRANSFERENCIA_PENDIENTE_DE_REVISION_HUMANA**

**No se ha realizado ninguna sesión con una persona independiente.** Este documento contiene solo la preparación de la sesión. No hay participante, duración, preguntas, observaciones ni aprobación registradas, y no se deben inferir de los ensayos automatizados.

## Meta

Primera respuesta funcional de StockIA en 30 minutos o menos, con cero preguntas al autor. Primera respuesta funcional: POST /consulta con DEMO-001 devuelve estado «respondida» y cantidad 12 (tarea TAR-2).

## Requisitos del participante

- No haber participado en StockIA ni haber visto su código o sus documentos antes de la sesión.
- Equipo propio con Git y Python 3.11 o superior; Docker Desktop es opcional (Ruta B del README).
- Saber usar una terminal (PowerShell o Bash); no se exige conocer FastAPI.
- Aceptar que se registren un identificador (P-NN), el tiempo, las preguntas y las observaciones, sin nombre ni datos de contacto.
- Versión de Git probada: git version 2.50.1.windows.1 (equipo del autor; el participante registra la suya).

## Instrucciones que recibe el participante

Documentos permitidos: `README.md`, `docs/api.md`.

1. Clona el repositorio en el commit que te entrega el observador (git clone y git checkout <commit>).
2. Usa solo README.md y docs/api.md. No abras el código ni otros documentos para resolver dudas.
3. Lee las tareas en orden. Piensa en voz alta: el observador anota lo que dices.
4. Si quieres preguntar algo al autor, dilo: cuenta como pregunta y se registra.
5. Avisa cuando obtengas la primera respuesta funcional (tarea TAR-2).

## Reglas de observación

- El observador no interviene, no sugiere comandos y no responde dudas del contenido.
- Si no hay avance durante dos minutos, ofrece la opción de preguntar y registra el hecho y el minuto.
- Se anotan literalmente las interrupciones y las preguntas reales, con el minuto y la tarea.
- El cronómetro empieza al entregar el commit y se detiene en la primera respuesta funcional; se anota en minutos enteros redondeados hacia arriba.
- Cada observación se clasifica después de la sesión (documentacion, entorno, expectativa o producto).
- Si una pasada no tiene observaciones, se registra explícitamente que no hubo hallazgos.
- Una nueva pasada usa un commit confirmado con los arreglos; si la hace otra persona se registra como otro participante y los tiempos no se comparan como mejora de la misma persona.

## Tareas

| ID | Tarea | Criterio de cumplimiento |
|---|---|---|
| TAR-1 | Arrancar StockIA y comprobar GET /salud. | /salud responde 200 con motor.activo «simulado». |
| TAR-2 | Consultar DEMO-001 y confirmar 12 unidades. | POST /consulta responde «respondida», DEMO-001, cantidad 12, fuente inventario_simulado. |
| TAR-3 | Consultar DEMO-002 y explicar qué significa la cantidad. | Cantidad 0 y la persona explica que el producto existe pero está agotado (no es null). |
| TAR-4 | Provocar y explicar un error 422 o 404. | Obtiene el código y explica por qué no es una abstención. |
| TAR-5 | Hacer dos consultas propias y decidir si la respuesta está respaldada o corresponde una abstención. | Para cada consulta indica producto, cantidad y fuente, o explica la abstención. |

No se pide usar Gemini ni ninguna clave: StockIA funciona en MODO DEMO.

## Pasadas

Ninguna pasada humana registrada.

## Observaciones clasificadas

Ninguna observación registrada.

## Arreglos aplicados

Ninguno.

## Limitaciones del producto observadas

Ninguna.

## Ensayos automatizados preparatorios (no son revisión humana)

Pruebas técnicas para reducir fricciones antes de convocar a una persona. No cuentan como pasadas, no miden la meta de 30 minutos y no sustituyen la revisión cruzada.

| ID | Herramienta | Alcance | Commit | Resultado | Evidencia | Nota |
|---|---|---|---|---|---|---|
| EA-01 | `probar_en_frio.py` | Clon limpio del commit, instalación, pytest completo (incluye la vigencia de docs/api.md), arranque, /salud y POST /consulta según el README. | `eecf86e` | 5 de 5 pasos | docs/evidencias_b44/prueba_en_frio.json | Bloque 44: anterior a docs/api.md. |
| EA-02 | `probar_en_frio.py --provisional` | Igual que EA-01 sobre un repositorio temporal con el árbol de trabajo del Bloque 45 confirmado allí (no es el repositorio principal). | `provisional` | 5 de 5 pasos (1129 pruebas aprobadas en el clon, 3 omitidas, 1 aviso) | docs/evidencias_b45/ensayo_provisional.json | No sustituye a la prueba definitiva. |

## Plantilla para registrar una sesión real

Completar `SESION` en `transferencia.py` con los datos de la sesión (nunca datos de ejemplo), ejecutar `registrar_transferencia.py` y después `verificar_transferencia.py`.

```python
SESION = {
    "participante": "P-01",
    "independiente": None,
    "autorizacion": None,
    "condiciones": "",
    "pasadas": [
        {
            "numero": 1,
            "participante": "P-01",
            "commit": "",
            "fecha": "AAAA-MM-DD",
            "tipo": "humana",
            "ejecutada": False,
            "minutos_primera_respuesta": None,
            "preguntas": None,
            "tareas_completadas": [],
            "sin_hallazgos": None
        }
    ],
    "observaciones": [
        {
            "id": "T-01",
            "pasada": 1,
            "tarea": "TAR-1",
            "momento": "min 00",
            "descripcion": "",
            "causa": "",
            "pregunta": False,
            "accion": "",
            "referencia": None,
            "estado": "pendiente",
            "evidencia": None
        }
    ]
}
```
