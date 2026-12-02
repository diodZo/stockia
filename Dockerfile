# StockIA — primera imagen contenerizada (Bloque 37).
#
# Imagen base con versión explícita: Python 3.11.18 sobre Debian 13 (trixie), variante slim.
# - 3.11 es la versión del material del curso; la suite completa (pytest y unittest) se ejecutó
#   dentro de esta misma imagen base con resultados idénticos a los de Python 3.13.5 en Windows.
# - Se fija parche y distribución (no "3.11-slim", nunca "latest") para que una reconstrucción
#   futura no cambie de Python ni de Debian sin que nadie lo decida. El digest resuelto se
#   registra en docs/informe_bloque_37.md (una etiqueta puede volver a publicarse).
FROM python:3.11.18-slim-trixie

# Ejecución segura y reproducible: sin .pyc en la imagen, salida sin búfer (logs inmediatos),
# pip sin caché ni comprobación de versión. No se declara ninguna clave: StockIA funciona en
# MODO DEMO sin credenciales de IA.
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_ROOT_USER_ACTION=ignore

WORKDIR /app

# 1) Primero las dependencias de EJECUCIÓN: esta capa solo se invalida si cambia requirements.txt.
#    requirements-dev.txt (pytest, httpx2) no entra en la imagen.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 2) Después, únicamente el código del servicio. Queda propiedad de root y solo lectura para la
#    cuenta de ejecución: el proceso no puede modificar su propio código.
COPY servicio/ servicio/

# 3) Cuenta sin privilegios, sin shell de inicio de sesión ni directorio personal.
RUN useradd --system --uid 10001 --user-group --no-create-home --shell /usr/sbin/nologin app
USER app

EXPOSE 8000

# Comprobación real: pide /salud al propio servicio; urlopen falla con cualquier estado no 2xx.
HEALTHCHECK --interval=5s --timeout=3s --start-period=5s --retries=3 \
    CMD ["python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/salud', timeout=2)"]

# Dentro del contenedor Uvicorn debe escuchar en 0.0.0.0 para recibir el tráfico del puerto
# publicado. La exposición real la decide "docker run": publicar solo en 127.0.0.1 (ver README).
CMD ["uvicorn", "servicio.main:app", "--host", "0.0.0.0", "--port", "8000"]
