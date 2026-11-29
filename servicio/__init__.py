"""Servicio HTTP de StockIA (Bloque 35, hito H1).

Tres capas:
    esquemas.py  contratos Pydantic de entrada y salida
    logica.py    interpretación de preguntas e inventario DEMO (sin FastAPI)
    main.py      aplicación FastAPI: endpoints, OpenAPI y delegación a la lógica
"""

VERSION = "0.1.0"
