# Inteligencia dual y aplicación universal de nodos

## Dos inteligencias coordinadas

- **Factory Intelligence (central):** mantiene el inventario de nodos, analiza métricas, calcula idoneidad por tarea y explica sus recomendaciones. Su trabajo es ligero: no genera voz ni renderiza vídeo.
- **Node Intelligence (dispositivo):** descubre capacidades locales, informa de herramientas, ejecuta motores instalados (Ollama, FFmpeg, Edge-TTS, etc.) y devuelve artefactos y telemetría.

## Roles adaptativos

MASTER / SENIOR / JUNIOR son niveles orientativos, no compartimentos rígidos. La elegibilidad real depende de CPU, RAM disponible, GPU/VRAM, espacio libre, red, carga, capacidades y herramientas. Un nodo puede ser el mejor para guion y no serlo para render.

## Aplicación universal

- Consola central: `/`
- Portal de nodo: `/node`
- El portal de nodo es una interfaz de incorporación y perfilado. La ejecución de trabajos locales requiere el agente de nodo (`node_agent.py`) y los motores correspondientes instalados en el sistema.
- Un navegador móvil no puede medir de forma fiable la RAM libre, GPU, VRAM ni ejecutar FFmpeg/Ollama en segundo plano. Los datos del portal web son estimaciones; el agente nativo de cada sistema debe enviar las métricas reales.

## Endpoints

- `GET /api/intelligence/overview`
- `POST /api/intelligence/nodes/{node_id}/benchmark`
- `GET /api/intelligence/recommend?kind=render`
- `GET /api/intelligence/task-types`

La recomendación se explica con puntuación, carga y requisitos. La cola distribuida existente sigue siendo responsable de reclamar/ejecutar tareas; la integración del ranking en el scheduler de producción es una fase separada antes de considerarlo plenamente autónomo.

## Seguridad

No exponer Redis. Mantener el API en una LAN privada/VPN y usar tokens fuertes. No almacenar tokens de fábrica en dispositivos compartidos sin protección del sistema.
