"""Datos estructurados de la prueba de transferencia de StockIA (Bloque 45).

La prueba exige una PERSONA REAL que no conozca StockIA. Este archivo solo contiene:

    PROTOCOLO   preparación de la sesión: requisitos, instrucciones, meta, reglas de observación y tareas.
    SESION      None mientras no exista una sesión humana real. NUNCA se completa con datos inventados ni con el
                resultado de un agente automatizado.
    ENSAYOS_AUTOMATIZADOS  pruebas técnicas preparatorias (probar_en_frio.py). No son pasadas ni revisión humana.

Cuando haya una sesión real, SESION debe seguir PLANTILLA_SESION (ver docs/prueba_transferencia.md):

    participante      identificador autorizado (P-NN), nunca nombre, correo ni teléfono
    independiente     True solo si la persona no participó en StockIA ni conoce su código
    autorizacion      True si la persona autorizó registrar el identificador y sus observaciones
    condiciones       equipo, sistema operativo, Python y Docker del participante (sin datos personales)
    pasadas           [{numero, participante, commit, fecha, tipo="humana", ejecutada, minutos_primera_respuesta,
                        preguntas, tareas_completadas, sin_hallazgos}]
    observaciones     [{id T-NN, pasada, tarea, momento, descripcion (literal), causa, pregunta, accion, referencia,
                        estado, evidencia}]

    causa       documentacion | entorno | expectativa | producto
    estado      resuelta | pendiente | no_aplica
    evidencia   para documentacion/entorno resuelta: {"commit": sha, "archivo": ruta, "contiene": texto agregado}
    referencia  D-NN o LIM-NN; obligatoria (LIM-NN) para causa producto

verificar_transferencia.py comprueba TRA-1 a TRA-6; registrar_transferencia.py genera docs/prueba_transferencia.md.
"""

from __future__ import annotations

from typing import Any

META_MINUTOS = 30
META_PREGUNTAS = 0
CAUSAS = ("documentacion", "entorno", "expectativa", "producto")
ESTADOS_OBSERVACION = ("resuelta", "pendiente", "no_aplica")

PROTOCOLO: dict[str, Any] = {
    "meta": {
        "descripcion": "Primera respuesta funcional de StockIA en 30 minutos o menos, con cero preguntas al autor.",
        "minutos": META_MINUTOS,
        "preguntas": META_PREGUNTAS,
        "primera_respuesta_funcional": "POST /consulta con DEMO-001 devuelve estado «respondida» y cantidad 12 "
                                       "(tarea TAR-2).",
    },
    "requisitos_participante": [
        "No haber participado en StockIA ni haber visto su código o sus documentos antes de la sesión.",
        "Equipo propio con Git y Python 3.11 o superior; Docker Desktop es opcional (Ruta B del README).",
        "Saber usar una terminal (PowerShell o Bash); no se exige conocer FastAPI.",
        "Aceptar que se registren un identificador (P-NN), el tiempo, las preguntas y las observaciones, sin nombre "
        "ni datos de contacto.",
    ],
    "version_git_probada": "git version 2.50.1.windows.1 (equipo del autor; el participante registra la suya)",
    "documentos_permitidos": ["README.md", "docs/api.md"],
    "instrucciones": [
        "Clona el repositorio en el commit que te entrega el observador (git clone y git checkout <commit>).",
        "Usa solo README.md y docs/api.md. No abras el código ni otros documentos para resolver dudas.",
        "Lee las tareas en orden. Piensa en voz alta: el observador anota lo que dices.",
        "Si quieres preguntar algo al autor, dilo: cuenta como pregunta y se registra.",
        "Avisa cuando obtengas la primera respuesta funcional (tarea TAR-2).",
    ],
    "reglas_observacion": [
        "El observador no interviene, no sugiere comandos y no responde dudas del contenido.",
        "Si no hay avance durante dos minutos, ofrece la opción de preguntar y registra el hecho y el minuto.",
        "Se anotan literalmente las interrupciones y las preguntas reales, con el minuto y la tarea.",
        "El cronómetro empieza al entregar el commit y se detiene en la primera respuesta funcional; se anota en "
        "minutos enteros redondeados hacia arriba.",
        "Cada observación se clasifica después de la sesión (documentacion, entorno, expectativa o producto).",
        "Si una pasada no tiene observaciones, se registra explícitamente que no hubo hallazgos.",
        "Una nueva pasada usa un commit confirmado con los arreglos; si la hace otra persona se registra como otro "
        "participante y los tiempos no se comparan como mejora de la misma persona.",
    ],
    "tareas": [
        {"id": "TAR-1", "descripcion": "Arrancar StockIA y comprobar GET /salud.",
         "criterio": "/salud responde 200 con motor.activo «simulado»."},
        {"id": "TAR-2", "descripcion": "Consultar DEMO-001 y confirmar 12 unidades.",
         "criterio": "POST /consulta responde «respondida», DEMO-001, cantidad 12, fuente inventario_simulado."},
        {"id": "TAR-3", "descripcion": "Consultar DEMO-002 y explicar qué significa la cantidad.",
         "criterio": "Cantidad 0 y la persona explica que el producto existe pero está agotado (no es null)."},
        {"id": "TAR-4", "descripcion": "Provocar y explicar un error 422 o 404.",
         "criterio": "Obtiene el código y explica por qué no es una abstención."},
        {"id": "TAR-5", "descripcion": "Hacer dos consultas propias y decidir si la respuesta está respaldada o "
                                       "corresponde una abstención.",
         "criterio": "Para cada consulta indica producto, cantidad y fuente, o explica la abstención."},
    ],
    "no_exige": "No se pide usar Gemini ni ninguna clave: StockIA funciona en MODO DEMO.",
}

PLANTILLA_SESION: dict[str, Any] = {
    "participante": "P-01",
    "independiente": None,
    "autorizacion": None,
    "condiciones": "",
    "pasadas": [{"numero": 1, "participante": "P-01", "commit": "", "fecha": "AAAA-MM-DD", "tipo": "humana",
                 "ejecutada": False, "minutos_primera_respuesta": None, "preguntas": None,
                 "tareas_completadas": [], "sin_hallazgos": None}],
    "observaciones": [{"id": "T-01", "pasada": 1, "tarea": "TAR-1", "momento": "min 00", "descripcion": "",
                       "causa": "", "pregunta": False, "accion": "", "referencia": None, "estado": "pendiente",
                       "evidencia": None}],
}

# Sin sesión humana real todavía. No completar con datos de ejemplo ni con el ensayo automatizado.
SESION: dict[str, Any] | None = None

# Pruebas técnicas preparatorias (Fase 9). Reducen fricciones técnicas; NO son revisión de una persona.
ENSAYOS_AUTOMATIZADOS: list[dict[str, Any]] = [
    {"id": "EA-01", "herramienta": "probar_en_frio.py", "tipo": "ensayo automatizado",
     "alcance": "Clon limpio del commit, instalación, pytest completo (incluye la vigencia de docs/api.md), "
                "arranque, /salud y POST /consulta según el README.",
     "commit": "eecf86e", "resultado": "5 de 5 pasos", "evidencia": "docs/evidencias_b44/prueba_en_frio.json",
     "nota": "Bloque 44: anterior a docs/api.md."},
    {"id": "EA-02", "herramienta": "probar_en_frio.py --provisional", "tipo": "ensayo automatizado",
     "alcance": "Igual que EA-01 sobre un repositorio temporal con el árbol de trabajo del Bloque 45 confirmado allí "
                "(no es el repositorio principal).",
     "commit": "provisional", "resultado": "5 de 5 pasos (1129 pruebas aprobadas en el clon, 3 omitidas, 1 aviso)",
     "evidencia": "docs/evidencias_b45/ensayo_provisional.json", "nota": "No sustituye a la prueba definitiva."},
]
