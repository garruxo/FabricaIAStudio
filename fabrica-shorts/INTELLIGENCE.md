# Inteligencia dual y aplicación universal de nodos

## Dos inteligencias coordinadas

- **Factory Intelligence (central):** mantiene el inventario de nodos, analiza métricas, calcula idoneidad por tarea y explica sus recomendaciones. Su trabajo es ligero: no genera voz ni renderiza vídeo.
- **Node Intelligence (dispositivo):** descubre capacidades locales, informa de herramientas, ejecuta motores instalados (Ollama, FFmpeg, Edge-TTS, etc.) y devuelve artefactos y telemetría.

## Roles adaptativos

MASTER / SENIOR / JUNIOR son niveles orientativos, no compartimentos rígidos. La elegibilidad real depende de CPU, RAM disponible, GPU/VRAM, espacio libre, red, carga, capacidades y herramientas. Un nodo puede ser el mejor para guion y no serlo para render.

## Aplicación universal

- Consola central: `/`
- Portal de nodo: `/node`
- El portal de nodo es una interfaz de incorporación, estudio de motores y perfilado. La ejecución de trabajos locales requiere el agente de nodo (`node_agent.py`) y los motores correspondientes instalados en el sistema.
- El agente compara CPU, RAM disponible, GPU/VRAM detectada y disco libre para recomendar un modelo Qwen3 de tamaño compatible. El modelo no se preinstala: el usuario confirma la descarga en la app.
- El motor de audio instala Edge TTS para generar voces (requiere Internet). El motor de vídeo detecta o instala FFmpeg; Android/Termux usa `pkg install ffmpeg`.
- Ollama puede instalarse desde la app en Linux, macOS con Homebrew y Windows con winget. Android/Termux no recibe un instalador Ollama no compatible: puede ejecutar audio/vídeo local y delegar IA a nodos con runtime compatible.
- Un navegador móvil no puede medir de forma fiable RAM libre, GPU o VRAM ni ejecutar FFmpeg/Ollama en segundo plano. El agente del sistema operativo envía las métricas reales.

## Endpoints

- `GET /api/intelligence/overview`
- `POST /api/intelligence/nodes/{node_id}/benchmark`
- `GET /api/intelligence/recommend?kind=render`
- `GET /api/intelligence/task-types`

La recomendación se explica con puntuación, carga y requisitos. La cola distribuye las tareas de producción según capacidades y herramientas; las órdenes de instalación se dirigen exclusivamente al nodo seleccionado.

## Seguridad

No exponer Redis. Mantener el API en una LAN privada/VPN y usar tokens fuertes. No almacenar tokens de fábrica en dispositivos compartidos sin protección del sistema.
