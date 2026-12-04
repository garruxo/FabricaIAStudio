# Fábrica Distribuida de Shorts con IA

Sistema multi-nodo para producir vídeos verticales: Ollama genera el guion, Edge-TTS crea la voz, Faster-Whisper genera subtítulos y FFmpeg monta el MP4. Celery distribuye las etapas entre trabajadores independientes.

## Requisitos

- Docker Engine y Docker Compose v2.
- Ollama ejecutándose en el equipo anfitrión y un modelo descargado (por defecto `qwen2.5:7b`).
- Una clave de API de Pexels para obtener el vídeo de fondo.
- Conexión a Internet para Edge-TTS, Pexels y la descarga inicial del modelo Whisper.

## Inicio rápido

```bash
cp .env.example .env
# Edita .env y añade PEXELS_API_KEY
# Comprueba que Ollama responde en http://localhost:11434
# Descarga el modelo elegido: ollama pull qwen2.5:7b
mkdir -p salida
docker compose up -d --build
docker compose ps
```

La API queda publicada únicamente en `127.0.0.1:8080` por defecto. Documentación interactiva: `http://127.0.0.1:8080/docs`.

## Crear un vídeo

```bash
curl -X POST http://127.0.0.1:8080/crear-short \
  -H 'Content-Type: application/json' \
  -d '{"tema":"Cinco curiosidades del océano"}'
```

La respuesta incluye `job_id` y `task_id`. Consulta el avance con:

```bash
curl http://127.0.0.1:8080/trabajos/TASK_ID
curl http://127.0.0.1:8080/nodos
```

Los MP4 terminados se guardan en `salida/<job_id>/SHORT_FINAL.mp4`.

## Nodos adicionales

Para añadir máquinas de audio o renderizado, instala Docker y usa la misma imagen/código, con el mismo `REDIS_URL` y el volumen compartido de `salida`. Arranca solo la cola asignada:

```bash
celery -A worker worker --loglevel=INFO -Q audio -n audio@%h --concurrency=1
celery -A worker worker --loglevel=INFO -Q render -n render@%h --concurrency=1
```

No expongas Redis ni la API a Internet sin autenticación, TLS y reglas de red adecuadas. En una red LAN, limita el acceso a dispositivos de confianza.

## Desarrollo y pruebas

```bash
python -m pip install -r requirements.txt pytest
pytest -q
```

El primer uso de Faster-Whisper descarga el modelo seleccionado. En equipos con poca RAM, conserva `WHISPER_MODEL=base` o prueba `tiny`.
