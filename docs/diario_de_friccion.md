# Diario de fricción — StockIA (Bloque 44)

## Cómo se obtuvo

- **Fecha:** 2026-12-10, en Windows 11 con PowerShell 5.1 y Git Bash.
- **Clon:** un clon local temporal de `241c322` (Bloque 43), fuera del repositorio principal, en el directorio temporal de la sesión. Allí se reemplazó el README por uno mínimo, deliberadamente incompleto, y se confirmó **solo en el clon**: «Asistente de inventario con IA», `pip install -r requirements.txt`, `uvicorn main:app`, «configura tu clave de Gemini en `.env`» y `pytest`.
- **Método:** seguir ese README como alguien que no conoce el proyecto. Se usaron únicamente el README, los archivos visibles y los mensajes de error, y se anotó cada vez que hubo que adivinar, buscar en el código o corregir una instrucción.
- **Límites del ejercicio:**
  - No hubo instalación global de paquetes; se creó un entorno virtual dentro del clon.
  - Se detuvieron solo los dos procesos iniciados en el clon, identificados por su puerto y su ruta.
  - El clon se eliminó al terminar.
  - **Lo hizo un agente automatizado, no una persona externa.** No sustituye la verificación cruzada humana del Bloque 38.

Resultado: **17 fricciones** reales. No se copiaron las del ejemplo académico.

| Nº | Qué pasó | Qué faltaba | Sección |
|---|---|---|---|
| 1 | `pip install -r requirements.txt` falló en PowerShell y en Git Bash: «pip no se reconoce». `python` abría el alias de Microsoft Store y solo funcionó `py` | El comando real del intérprete en Windows (`py`) y usar `python -m pip` del entorno virtual | Requisitos |
| 2 | El README no indicaba versión de Python. El `Dockerfile` usa 3.11.18 y el equipo solo tenía 3.13.5, sin saber si era compatible | La versión requerida y las versiones probadas (imagen y desarrollo) | Requisitos |
| 3 | Seguir el README al pie de la letra instalaba paquetes en el Python global; hubo que adivinar que convenía un entorno virtual (`py -m venv .venv`) | La creación del entorno virtual y la ruta de su intérprete | Instalación |
| 4 | `pytest` no existía tras instalar `requirements.txt` («No module named pytest»). Hubo que descubrir `requirements-dev.txt` | La diferencia entre dependencias de ejecución y de desarrollo | Instalación |
| 5 | `uvicorn main:app` terminó con «Could not import module "main"». La aplicación está en `servicio/main.py` (`servicio.main:app`) | El comando de arranque correcto, con módulo, host y puerto | Cómo arrancar |
| 6 | Al buscar `FastAPI(` aparecieron dos aplicaciones (`servicio/main.py` e `interfaz/interfaz_web/main.py`) sin saber cuál era la API | Un mapa de carpetas que distinga API, interfaz y herramientas | Estructura del repositorio |
| 7 | Uvicorn quedó escuchando en segundo plano y no había instrucción para detenerlo; hubo que buscar el proceso por su puerto | Cómo detener el servidor local (Ctrl+C) y la composición de StockIA | Cómo detener |
| 8 | El README exigía configurar la clave de Gemini en `.env`, sin decir el nombre de la variable ni mencionar `.env.example`. Después se comprobó que el servicio arranca sin clave (`"modelo":"sin clave"`) | Las variables, cuáles son secretas, sus valores por defecto y que la clave es opcional | Configuración |
| 9 | `/salud` respondió `"modelo":"sin clave"` junto a `"motor":{"activo":"simulado",...}`. No se entendía si había IA, qué es «simulado» ni por qué el README hablaba de inteligencia artificial | Qué hace y qué no hace StockIA hoy: MVP DEMO, sin Gemini, interpretación por reglas | Descripción |
| 10 | Sin rutas documentadas, la primera adivinanza `POST /consultas` devolvió 404; la ruta real (`/consulta`) apareció leyendo `/openapi.json` | La ruta de consulta y un ejemplo ejecutable | Cómo comprobar que funciona |
| 11 | `{"query": "DEMO-001"}` devolvió 422 «Falta el campo obligatorio» en `pregunta`; el nombre del campo solo se supo por el error | El cuerpo JSON exacto (`pregunta`) y un ejemplo de 422 | Cómo comprobar que funciona |
| 12 | La consulta devolvió 6 campos y las cabeceras `X-StockIA-Modo` y `X-StockIA-Motor`, sin forma de saber si `cantidad: 12` y `fuente: inventario_simulado` eran lo correcto | El resultado esperado con un producto DEMO y el significado de cada campo | Cómo comprobar que funciona |
| 13 | Con el README mínimo, la suite completa dio 4 fallos (`test_verificar_entrega.py`, ENT-2 a ENT-5): esas pruebas comprueban el propio README. Parecía una instalación rota | Qué cubre cada grupo de pruebas y que algunas validan la documentación | Pruebas |
| 14 | Al probar Docker por intuición, `docker compose up -d --build` falló con `dockerDesktopLinuxEngine`, sin pista de la causa (motor detenido) | Síntomas habituales y su solución (Docker Desktop detenido, puerto ocupado, unhealthy) | Problemas frecuentes |
| 15 | La interfaz arrancó fuera de Docker, pero `POST /api/consulta` devolvió 502 `api_no_disponible`: su `API_URL` por defecto es `http://api:8000`, un nombre que solo existe en Compose | La variable `API_URL` de la interfaz y su valor fuera de Docker | Configuración |
| 16 | Nada indicaba qué no puede hacer StockIA. «Con inteligencia artificial» sugería un modelo real, pero Gemini no está integrado y el inventario es ficticio | Las limitaciones: Gemini, conector, inventario DEMO y detectores con límites | Limitaciones conocidas |
| 17 | `/salud` mostraba `respaldo_permitido: false` e `integracion_disponible: true` sin explicar por qué existe un respaldo ni qué pasa al pedir el motor real | Las decisiones técnicas: modo simulado, respaldo explícito, 503 visible, y su costo | Decisiones técnicas |

Recuento por sección (lo calcula `contar_friccion.py`):

- Configuración: 2.
- Requisitos: 2.
- Instalación: 2.
- Cómo comprobar que funciona: 3.
- Una cada una: Cómo arrancar, Estructura del repositorio, Cómo detener, Descripción, Pruebas, Problemas frecuentes, Limitaciones conocidas y Decisiones técnicas.
