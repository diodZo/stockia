# StockIA — interfaz web de demostración (Bloque 38). Contexto de construcción: interfaz/
#
# Misma imagen base fijada que la API (ver Dockerfile de la raíz): Python 3.11.18 sobre Debian 13.
FROM python:3.11.18-slim-trixie

# Sin .pyc, logs sin búfer, pip sin caché. No se declara ninguna clave: la interfaz no usa Gemini.
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_ROOT_USER_ACTION=ignore

WORKDIR /app

# 1) Dependencias de ejecución primero (capa reutilizable mientras requirements.txt no cambie).
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 2) Solo el código de la interfaz, propiedad de root y de solo lectura para la cuenta de ejecución.
COPY interfaz_web/ interfaz_web/

# 3) Cuenta sin privilegios (mismo UID que la API, cuentas independientes por contenedor).
RUN useradd --system --uid 10001 --user-group --no-create-home --shell /usr/sbin/nologin app
USER app

EXPOSE 8080

# Salud PROPIA de la interfaz: /salud responde sin consultar la API.
HEALTHCHECK --interval=5s --timeout=3s --start-period=5s --retries=3 \
    CMD ["python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:8080/salud', timeout=2)"]

# 0.0.0.0 dentro del contenedor; la publicación en el anfitrión se limita a 127.0.0.1 (compose.yaml).
CMD ["uvicorn", "interfaz_web.main:app", "--host", "0.0.0.0", "--port", "8080"]
