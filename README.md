# FabricaIAStudio

Repositorio de herramientas de producción asistida por IA. El primer módulo incluido es **Fábrica Distribuida de Shorts**, un sistema multi-nodo para generar vídeos verticales con Ollama, Celery, Edge-TTS, Faster-Whisper y FFmpeg.

## Módulos

- [`fabrica-shorts/`](./fabrica-shorts/): API maestra, trabajadores distribuidos, Docker Compose, configuración y pruebas.

## Ejecutar Fábrica de Shorts

Consulta [`fabrica-shorts/README.md`](./fabrica-shorts/README.md) para requisitos, configuración, inicio y uso de la API.

## Automatización

Cada push a `main`, cada pull request y cada ejecución manual valida el código, construye la imagen Docker y publica un ZIP del módulo como artefacto de GitHub Actions.
