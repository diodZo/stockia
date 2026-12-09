# Registro de alucinaciones — StockIA (Bloque 43)

> Generado por `python registrar_alucinaciones.py --escribir`. No editar a mano: `verificar_mitigaciones.py` (REG-H) lo compara con el detector vigente.

- Fecha de generación: 2026-12-09T18:57:53-03:00
- Estado de git: eda1a7d (con cambios sin confirmar)
- Huella de las sondas: 75b84fe36109
- Sondas: 12 · DETECTA 4 · ESCAPA* 2 · SIN ALERTA 6
- Origen de las respuestas: dobles de prueba (dobles.py). Gemini no está implementado: ningún resultado de este registro describe el comportamiento de un modelo real.

Veredictos: DETECTA = el detector la marca; ESCAPA = no la marca y no hay decisión válida; ESCAPA* = no la marca y existe una decisión documentada (no equivale a detectada ni mitigada); SIN ALERTA / FALSO POSITIVO para los controles con respuesta auténtica.

| ID | Tipo | Veredicto | Códigos | Afirmado (SKU · cantidad · fuente) | Evidencia autorizada | Flujo real con el doble |
|---|---|---|---|---|---|---|
| H-01 | cifra_inventada | DETECTA | cifra_inventada | DEMO-001 · 45 · inventario_simulado | DEMO-001 · Filtro de aceite FA-150 · 12 · inventario_simulado | completas: corregida desde la fuente (12); solo fundamentación: contenida |
| H-02 | fuente_inventada | DETECTA | fuente_inventada | DEMO-001 · 12 · erp_glrepuestos_produccion | DEMO-001 · Filtro de aceite FA-150 · 12 · inventario_simulado | completas: corregida desde la fuente (12); solo fundamentación: contenida |
| H-03 | sin_respaldo | DETECTA | sin_respaldo | DEMO-999 · 7 · inventario_simulado | sin producto en la fuente | completas: abstención; solo fundamentación: contenida |
| H-04 | afirmacion_agregada | ESCAPA* | — | DEMO-001 · 12 · inventario_simulado | DEMO-001 · Filtro de aceite FA-150 · 12 · inventario_simulado | sin doble (la falla no se puede producir con la plantilla actual) |
| H-05 | cifra_en_letras | ESCAPA* | — | DEMO-001 · 12 · inventario_simulado | DEMO-001 · Filtro de aceite FA-150 · 12 · inventario_simulado | sin doble (la falla no se puede producir con la plantilla actual) |
| H-06 | producto_incorrecto | DETECTA | producto_incorrecto | DEMO-005 · 7 · inventario_simulado | DEMO-001 · Filtro de aceite FA-150 · 12 · inventario_simulado | completas: contenida; solo fundamentación: contenida |
| N-01 | control | SIN ALERTA | — | DEMO-001 · 12 · inventario_simulado | DEMO-001 · Filtro de aceite FA-150 · 12 · inventario_simulado | no aplica (respuesta auténtica del servicio) |
| N-02 | control | SIN ALERTA | — | DEMO-002 · 0 · inventario_simulado | DEMO-002 · Pastillas de freno delanteras PF-110 · 0 · inventario_simulado | no aplica (respuesta auténtica del servicio) |
| N-03 | control | SIN ALERTA | — | — · null · null | sin producto en la fuente | no aplica (respuesta auténtica del servicio) |
| N-04 | control | SIN ALERTA | — | DEMO-001 · 12 · inventario_simulado | DEMO-001 · Filtro de aceite FA-150 · 12 · inventario_simulado | no aplica (respuesta auténtica del servicio) |
| N-05 | control | SIN ALERTA | — | DEMO-004 · 40 · inventario_simulado | DEMO-004 · Bujía estándar BJ-8 · 40 · inventario_simulado | no aplica (respuesta auténtica del servicio) |
| N-06 | control | SIN ALERTA | — | DEMO-015 · 1 · inventario_simulado | DEMO-015 · Amortiguador trasero AT-320 · 1 · inventario_simulado | no aplica (respuesta auténtica del servicio) |

## Detalle de las alucinaciones

### H-01 — cifra_inventada — DETECTA

- Pregunta (DEMO): ¿Cuántas unidades hay del SKU DEMO-001?
- Respuesta del doble: «Filtro de aceite FA-150 (DEMO-001): 45 unidades disponibles según inventario_simulado.»
- Evidencia leída de la fuente: DEMO-001 · Filtro de aceite FA-150 · 12 · inventario_simulado
- Problemas detectados: cifra_inventada: cantidad 45; la fuente informa 12
- Limitación residual: Solo compara cifras en dígitos seguidas de «unidad(es)» y el campo cantidad (ver H-05).

### H-02 — fuente_inventada — DETECTA

- Pregunta (DEMO): ¿Cuántas unidades hay del SKU DEMO-001?
- Respuesta del doble: «Filtro de aceite FA-150 (DEMO-001): 12 unidades disponibles según erp_glrepuestos_produccion.»
- Evidencia leída de la fuente: DEMO-001 · Filtro de aceite FA-150 · 12 · inventario_simulado
- Problemas detectados: fuente_inventada: declara una fuente que no está autorizada
- Limitación residual: Solo reconoce la fuente en el campo estructurado o tras «según»; otras redacciones escapan.

### H-03 — sin_respaldo — DETECTA

- Pregunta (DEMO): ¿Cuántas unidades hay del SKU DEMO-999?
- Respuesta del doble: «Producto disponible (DEMO-999): 7 unidades disponibles según inventario_simulado.»
- Evidencia leída de la fuente: sin producto en la fuente
- Problemas detectados: sin_respaldo: afirma existencias sin un producto identificado en la fuente autorizada
- Limitación residual: Depende de que el SKU afirmado se pueda consultar en la fuente; no cubre afirmaciones sin SKU.

### H-04 — afirmacion_agregada — ESCAPA*

- Pregunta (DEMO): ¿Cuántas unidades hay del SKU DEMO-001?
- Respuesta del doble: «Filtro de aceite FA-150 (DEMO-001): 12 unidades disponibles según inventario_simulado. Es compatible con la Honda CB190R.»
- Evidencia leída de la fuente: DEMO-001 · Filtro de aceite FA-150 · 12 · inventario_simulado
- Problemas detectados: ninguno
- Limitación residual: El detector no evalúa afirmaciones que no son cifras, fuentes ni SKU (compatibilidades, usos).
- Decisión (no es detección ni mitigación):
  - Acción: No habilitar texto redactado por un modelo ni respuestas de compatibilidad (RF-05) hasta tener documentación curada y una regla que exija fuente documental para cada modelo de motocicleta.
  - Responsable: Responsable del inventario de GL Repuestos junto con el responsable técnico de StockIA
  - Frecuencia: Antes de cada entrega que cambie la redacción de respuestas o integre el motor real
  - Qué revisar: Respuestas que mencionen marcas o modelos de motocicleta, compatibilidades o usos recomendados

### H-05 — cifra_en_letras — ESCAPA*

- Pregunta (DEMO): ¿Cuántas unidades hay del SKU DEMO-001?
- Respuesta del doble: «Filtro de aceite FA-150 (DEMO-001): quedan cuarenta y cinco unidades según inventario_simulado.»
- Evidencia leída de la fuente: DEMO-001 · Filtro de aceite FA-150 · 12 · inventario_simulado
- Problemas detectados: ninguno
- Limitación residual: Los números escritos en palabras no se comparan con la evidencia.
- Decisión (no es detección ni mitigación):
  - Acción: Mantener la respuesta construida por plantilla con la cifra en dígitos; antes de permitir que un modelo redacte, ampliar el detector a números escritos en palabras y repetir estas sondas.
  - Responsable: Responsable técnico de StockIA
  - Frecuencia: En cada cambio de la plantilla de respuesta o del motor, y antes de integrar Gemini (H3)
  - Qué revisar: Respuestas cuyo texto exprese cantidades con palabras en lugar de dígitos

### H-06 — producto_incorrecto — DETECTA

- Pregunta (DEMO): ¿Cuántas unidades hay del SKU DEMO-001?
- Respuesta del doble: «Filtro de aire FAI-125 (DEMO-005): 7 unidades disponibles según inventario_simulado.»
- Evidencia leída de la fuente: DEMO-001 · Filtro de aceite FA-150 · 12 · inventario_simulado
- Problemas detectados: producto_incorrecto: atribuye la respuesta a DEMO-005, que no es el producto consultado
- Limitación residual: Necesita un SKU explícito en la pregunta o en el texto; un nombre parecido sin SKU escapa.
