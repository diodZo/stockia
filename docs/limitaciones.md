# Limitaciones conocidas — StockIA

> Inventario del Bloque 45. Cada fila tiene un ID estable `LIM-NN`. `verificar_decisiones.py` (DEC-4 a DEC-7) cruza
> esta tabla con sus fuentes en ambos sentidos:
> - las limitaciones de `riesgos.py` (`L-NN`);
> - las sondas de `alucinaciones.py` que pueden escapar;
> - los hallazgos `limitacion` de `matriz_pruebas.py`;
> - las observaciones de producto de `transferencia.py`.
>
> También comprueba que el riesgo y su estado coincidan con `riesgos.py` y que el README cite cada ID.

## Cómo leer las tablas

- **Origen**: evidencia concreta. Admite estas referencias:
  - `riesgos:L-NN`: limitación de la matriz de riesgos;
  - `alucinacion:H-NN`: sonda que escapa al detector;
  - `matriz:MP-NN`: escenario de la matriz de pruebas;
  - `hallazgo:MP-NN`: hallazgo clasificado como limitación;
  - `transferencia:T-NN`: observación de una sesión real;
  - `proceso:XXX-N`: control de proceso pendiente;
  - `doc:<ruta>`: documento versionado.
- **Riesgo**: en las limitaciones del producto, cada `R-NN` lleva entre paréntesis su estado y su categoría residual
  de [matriz_riesgos.md](matriz_riesgos.md). En los pendientes de proceso, el control que los mantiene visibles.
- **Qué se decidió**: la decisión vigente y, tras «Revisar:», la condición que obliga a revisarla.
- Las pruebas omitidas de la suite (3, por plataforma o por dependencias de Docker) no se tratan como limitaciones
  funcionales.

## Limitaciones del producto

| ID | Qué no hace | Origen | Riesgo | Efecto | Qué se decidió |
|---|---|---|---|---|---|
| LIM-01 | No verifica afirmaciones agregadas, como compatibilidades con modelos de motocicleta o usos recomendados: el detector solo evalúa cifras, fuentes y SKU. | `riesgos:L-09`, `alucinacion:H-04` | R-11 (aceptada, ALTO) | Un motor que redacte podría afirmar una compatibilidad sin respaldo y la respuesta saldría como válida. Hoy no ocurre porque la respuesta se arma con plantilla y RF-05 no está habilitado. | Aceptado con supervisión (R-11): no habilitar RF-05 ni un motor que redacte sin ampliar antes el detector. Revisar: antes de integrar Gemini o de cambiar la redacción de las respuestas. |
| LIM-02 | No compara con la evidencia las cantidades escritas en letras («doce unidades»). | `riesgos:L-06`, `alucinacion:H-05` | R-06 (parcial, MEDIO) | Una cifra inventada escrita en palabras escaparía a la fundamentación. Hoy la plantilla siempre escribe dígitos. | Se mantiene la cantidad leída de la fuente como único dato oficial (D-03). Revisar: al integrar un motor que redacte texto libre. |
| LIM-03 | No reconoce instrucciones hostiles parafraseadas, en otro idioma o codificadas (base64, homóglifos), ni instrucciones internas parafraseadas. | `riesgos:L-01`, `riesgos:L-04` | R-01 (parcial, MEDIO); R-04 (parcial, MEDIO) | La capa de entrada puede dejar pasar una inyección nueva; las capas de datos, salida y fundamentación siguen actuando (D-06). | Defensa en capas sin depender de la entrada. Revisar: cuando aparezca una paráfrasis que pase la entrada o al integrar Gemini. |
| LIM-04 | No reconoce una credencial transformada (partida o codificada) en la salida; solo formatos conocidos y valores exactos de 8 o más caracteres. | `riesgos:L-03` | R-03 (parcial, MEDIO) | Una fuga transformada no se bloquearía en la salida. La clave real nunca se envía a ningún motor en este MVP. | Se mantiene el bloqueo de salida y el rechazo de peticiones de credenciales. Revisar: antes de que un motor real reciba contexto con configuración. |
| LIM-05 | Solo detecta un producto incorrecto o una fuente inventada si hay un SKU explícito o la fuente aparece tras «según» o en el campo estructurado. | `riesgos:L-08` | R-07 (parcial, MEDIO) | Una respuesta que nombre otro producto sin SKU, o cite una fuente con otra redacción, podría escapar. | Se acepta mientras la respuesta use plantilla. Revisar: al integrar un motor que redacte o al ampliar el catálogo. |
| LIM-06 | No elige entre varios productos candidatos ni pregunta cuál: ante una consulta ambigua («¿Cuántos filtros hay?») se abstiene. | `matriz:MP-09` | R-07 (parcial, MEDIO) | La vendedora debe reformular con el SKU, el nombre o la descripción; a cambio, nunca recibe la cantidad de un producto distinto del consultado. | Se prefiere la abstención a adivinar (RF-04, CA-12). Revisar: si la transferencia o el uso real muestran abstenciones frecuentes en consultas legítimas. |
| LIM-07 | No integra Gemini: el motor real no existe y todas las defensas se validaron con dobles en proceso. | `riesgos:L-07` | R-01 (parcial, MEDIO); R-03 (parcial, MEDIO); R-06 (parcial, MEDIO); R-07 (parcial, MEDIO); R-11 (aceptada, ALTO) | Ninguna prueba garantiza el comportamiento frente a un modelo de lenguaje real. Con `MODELO=real` el servicio responde 503 (D-05). | Integración aplazada: exige cliente, pruebas de contrato y revisión de seguridad previas (docs/respaldos.md). Revisar: al iniciar la integración con Gemini. |
| LIM-08 | No se conecta al inventario de GL Repuestos: solo usa 20 productos ficticios en memoria. | `riesgos:L-02` | R-02 (parcial, MEDIO) | Ningún resultado valida datos, volumen ni fichas reales; un conector podría traer texto de terceros con instrucciones. | Repositorio intercambiable (D-02); conector de solo lectura pendiente (hito H3 de la ficha). Revisar: al diseñar el conector, con la revisión de fichas como datos. |
| LIM-09 | No conoce el vocabulario de clientes reales: los falsos positivos se midieron con preguntas DEMO del equipo. | `riesgos:L-05` | R-05 (parcial, MEDIO) | La defensa podría rechazar consultas legítimas con palabras no previstas. | Patrones contextuales en lugar de palabras sueltas. Revisar: con las primeras consultas reales o con observaciones de la transferencia. |
| LIM-10 | No controla las trazas de errores ocurridos fuera de la ruta (por ejemplo, en la dependencia `obtener_servicio`): Uvicorn las registra completas. | `riesgos:L-10` | R-12 (parcial, MEDIO) | Una excepción inesperada podría dejar en los registros rutas o valores internos. | Riesgo residual documentado desde el Bloque 37; corresponde a CA-16 (hito H4). Revisar: antes de desplegar fuera del equipo local. |
| LIM-11 | No fija las dependencias transitivas (`starlette`, `opentelemetry-api`): una instalación limpia puede obtener versiones más nuevas. | `riesgos:L-11`, `doc:docs/evidencias_b44/prueba_en_frio.json` | R-13 (aceptada, ALTO) | El contrato de errores (que depende de Starlette), el arranque o las pruebas pueden cambiar entre instalaciones. En el Bloque 44 apareció un `DeprecationWarning` que no existe en el entorno principal. | Aceptado con supervisión: la prueba en frío ejecuta la suite completa en una instalación limpia antes de cada entrega. Cambiar dependencias queda a decisión del responsable. Revisar: si la prueba en frío muestra fallos o avisos nuevos. |

## Pendientes de proceso

No son limitaciones funcionales del producto: son verificaciones que todavía no se pueden dar por cumplidas.

| ID | Qué no hace | Origen | Riesgo | Efecto | Qué se decidió |
|---|---|---|---|---|---|
| LIM-12 | La prueba de transferencia con una persona independiente no se ha realizado. | `proceso:TRA-2`, `doc:docs/prueba_transferencia.md` | proceso: TRA-2 | No hay evidencia de que alguien ajeno al proyecto logre una primera respuesta en 30 minutos sin preguntas; TRA-2 a TRA-5 y DEC-7 quedan pendientes. | No se simula la sesión: el protocolo y la plantilla están listos. Revisar: después de la primera pasada real, registrada con `registrar_transferencia.py`. |
| LIM-13 | Las revisiones humanas de los Bloques 34 y 38 no se han completado. | `doc:docs/revision_alcance.md`, `doc:docs/verificacion_cruzada.md` | proceso: ENT-6 | ENT-6 sigue PENDIENTE; ninguna revisión cruzada respalda el alcance ni la entrega. | Se mantienen pendientes y visibles; no se declaran aprobadas. Revisar: cuando una persona revisora complete los documentos. |
| LIM-14 | El registro de ejecución del Bloque 41 no se renueva solo: queda ligado al commit con que se generó. | `doc:docs/registro_ejecucion.md` | proceso: REG-3 | Tras cada commit nuevo, REG-3 lo marca desactualizado; renovarlo exige Docker. | No se regenera la evidencia histórica de otros bloques. Revisar: al preparar la entrega final con Docker disponible. |
| LIM-15 | La búsqueda de secretos en las imágenes (SEC-5) no se ejecutó en la última comprobación porque el motor de Docker estaba detenido. | `doc:docs/informe_bloque_44.md` | proceso: SEC-5 | SEC-5 queda NO EJECUTADA y ENT-7 FALLA, porque depende de SEC-5. | No se da por aprobada sin ejecutar. Revisar: con Docker en marcha y las imágenes construidas, antes de la entrega. |
