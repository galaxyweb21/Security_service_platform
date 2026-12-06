FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

# opencv-python-headless still needs a few shared libraries on slim images.
RUN apt-get update && apt-get install -y --no-install-recommends libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .
RUN useradd --create-home app && chown -R app /app
USER app

EXPOSE 8000
# Daphne serves HTTP and WebSockets. Terminate TLS at a reverse proxy in production.
CMD ["daphne", "-b", "0.0.0.0", "-p", "8000", "ghana_security_platform.asgi:application"]
