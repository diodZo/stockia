# Verificación cruzada — StockIA (Bloque 38)

> **Estado: PENDIENTE.** Esta verificación todavía no se ha realizado. El archivo es una plantilla: no contiene revisor, fechas, resultados, hallazgos ni decisiones reales. Mientras la palabra PENDIENTE aparezca en este archivo, `verificar_entrega.py` muestra ENT-6 como PENDIENTE, termina con un código distinto de cero y el Bloque 38 no se puede entregar.

## Instrucciones para la persona revisora

1. Usa un equipo o, como mínimo, una terminal nueva, y clona el repositorio en una carpeta vacía (clon limpio). Anota el commit clonado (`git rev-parse HEAD`).
2. Sigue **únicamente** el [README](../README.md), desde "Requisitos" hasta "Cómo detener". No abras el código ni uses conocimientos que no estén en el README. Si un paso no se entiende o no funciona, eso es un hallazgo.
3. Para cada criterio VC-1 a VC-6 escribe PASA o FALLA y la evidencia que otra persona podría reproducir (comando y resultado observado, sin valores secretos).
4. Registra cada hallazgo **real** asociado a su criterio. No hay un número mínimo: no inventes hallazgos. Si no encontraste ninguno, escribe "Sin hallazgos" en esa sección.
5. La persona responsable decide sobre cada hallazgo (`aceptado` con el cambio aplicado, `rechazado` o `aplazado`, con justificación) y registra su decisión final.
6. Elimina todas las marcas PENDIENTE, incluido el aviso de estado.

**Autorrevisión diferida (último recurso).** Solo si no hay otra persona disponible: deben pasar al menos un día desde el último cambio del responsable, se trabaja en una terminal nueva sobre un clon limpio, sin abrir el código ni usar conocimientos ajenos al README. Se declara en "Tipo de revisión" como `autorrevisión diferida` y se informa al evaluador de que **no reemplaza la mirada de otra persona**.

Formato obligatorio de los hallazgos (la decisión va en la línea siguiente, con dos espacios):

```text
- Hallazgo 1 (VC-2): descripción
  Decisión: aceptado. Cambio: descripción del cambio aplicado
```

## Datos de la revisión

- Revisor: [PENDIENTE: nombre o identificación real de la persona revisora]
- Tipo de revisión: [PENDIENTE: revisión cruzada | autorrevisión diferida]
- Repositorio revisado: https://github.com/diodZo/stockia
- Commit revisado: [PENDIENTE: hash del commit clonado]
- Fecha de revisión: [PENDIENTE: AAAA-MM-DD real]
- Fecha del último cambio revisado: [PENDIENTE: AAAA-MM-DD del commit revisado]
- Entorno del revisor: [PENDIENTE: sistema operativo, versión de Docker y de Docker Compose]
- Declaración: [PENDIENTE: la persona revisora declara con sus palabras que siguió únicamente el README]

## Resultados por criterio

| Criterio | Descripción | Resultado | Evidencia reproducible |
|---|---|---|---|
| VC-1 | Clon limpio: el repositorio se clona en una carpeta vacía y contiene lo que el README menciona | PENDIENTE | PENDIENTE |
| VC-2 | Configuración documentada: `.env` se crea desde `.env.example` y cada variable está explicada | PENDIENTE | PENDIENTE |
| VC-3 | Arranque completo con un comando: `docker compose up -d --build` | PENDIENTE | PENDIENTE |
| VC-4 | Servicios saludables y accesibles: `docker compose ps` muestra ambos `healthy`; 127.0.0.1:8080 y 127.0.0.1:8099 responden | PENDIENTE | PENDIENTE |
| VC-5 | Comportamiento verificable: la consulta de DEMO-001 devuelve 12 unidades y los verificadores dan el resultado que describe el README | PENDIENTE | PENDIENTE |
| VC-6 | Ausencia de secretos y apagado limpio: `buscar_secretos.py` pasa y `docker compose down` no deja contenedores | PENDIENTE | PENDIENTE |

## Hallazgos

- Hallazgo 1 (VC-PENDIENTE): [PENDIENTE: solo hallazgos reales; si no hay, sustituir esta lista por "Sin hallazgos"]
  Decisión: [PENDIENTE]

## Decisión del responsable

- Decisión: [PENDIENTE: entregar | corregir y repetir la verificación]
- Justificación: [PENDIENTE]
