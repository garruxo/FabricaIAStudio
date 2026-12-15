# IA en cada nodo y especialidad por nodo

Objetivo: que cada equipo de GÉNESIS (PC, PS4 y móviles) tenga su propia IA local cuando pueda,
y que cada uno se dedique a lo que mejor hace.

## Qué hay hoy

- **PCs y PS4 (Linux):** el auto-onboarding mide la RAM, el disco y la CPU de cada equipo, instala Ollama y baja el
  modelo que le cabe (de `qwen3:0.6b` a `qwen3:14b`).
- **Móviles (APK GENESIS NODE):** el rol se elige por RAM total (7 GB o más: IA ligera; 5 GB o más: voz y vídeo;
  menos: tareas simples). La APK ya sabe usar una IA local, pero solo si el móvil tiene Ollama en Termux
  (`127.0.0.1:11434`), con `qwen2.5:0.5b`, `1.5b` o `3b` según la RAM libre.
- **Personalidad de la IA por tarea:** `agent_roles.PROMPTS` da a cada tipo de tarea su forma de trabajar
  (guionista, marketing, calidad…). La IA de un nodo usa la del tipo de tarea que le toca.
- **Lo que falta:** ningún móvil conectado tiene IA local todavía. Los móviles no informan de su RAM total ni de
  su modelo, así que el máster no puede decidir por ellos.

## Hecho en esta fase (aditivo)

`node_specialties.py` propone la especialidad de cada nodo a partir de lo que ha medido de verdad:

| Nodo | Propuesta |
|---|---|
| Taller 3D (Kali) | Impresión y 3D (Blender), guion y marketing (qwen2.5:3b) |
| Kali · cerebro IA | Guion, audio y vídeo, marketing |
| PS4 Render | Audio y vídeo (FFmpeg, 8 núcleos), 3D (Blender) |
| Móviles | Audio, imagen y vídeo; guion si tienen IA local |

- `GET /api/studio/specialties`: propuesta por nodo con el motivo.
- `POST /api/studio/specialties/{nodo}/apply`: añade esas especialidades al nodo. Nunca quita las que ya tiene.

## Siguientes pasos

1. **IA en los móviles sin APK nueva (Termux).** En cada móvil se instala Termux, se ejecuta `pkg install ollama`,
   luego `ollama serve` y se baja el modelo (`ollama pull qwen2.5:0.5b`, o `1.5b` si hay 6 GB o más). La APK
   actual ya lo detecta y anuncia `node_text`. Coste: un paso manual por móvil.
2. **APK 2.1 (decisión del usuario).**
   - Enviar al máster la RAM total, el modelo del móvil y si tiene IA.
   - Bajar el umbral de «IA ligera» a 6 GB, para que el Mi Note 10 Lite pueda tener IA con `qwen2.5:0.5b`.
   - Tarea nueva `node_search`: el móvil busca en fuentes libres (Poly Haven, ambientCG, Wikimedia) y comparte lo
     que encuentra con la biblioteca de recursos.
3. **IA dentro de la APK, sin Termux (más adelante).** Un motor integrado (llama.cpp o el LLM Inference de Google
   AI Edge con un modelo de unos 1B). Hace la APK más grande y la primera descarga del modelo pesa unos 0,5-1 GB.
4. **Especialidad automática al conectar.** Cuando la persona lo apruebe, aplicar la propuesta a los nodos nuevos
   que aún no tengan ninguna especialidad.

## Límites honestos

- Un móvil con 6-8 GB puede con modelos de 0,5B a 1,5B: textos cortos, títulos, ideas y resúmenes. Para guiones
  largos siguen mejor el Kali o el Taller.
- La IA local no «ve» imágenes ni vídeos. Para eso haría falta un modelo de visión (por ejemplo `qwen2.5vl:3b` o
  `moondream`) en un equipo con RAM suficiente.

## Diseño de la APK 2.1: la IA se instala desde la propia app

Lo que pide la persona: que el móvil tenga su IA sin Termux ni comandos, instalada y gestionada por la app GENESIS NODE.

**Cómo funcionaría**
1. Al abrir la app, mide la RAM total, la RAM libre, el disco, la CPU y la temperatura. Elige el modelo que le cabe:
   - 8 GB o más: un modelo de unos 1,5B.
   - 6 GB: uno de 0,5B a 1B.
   - Menos de 6 GB: sin IA, solo voz, imagen y vídeo.
2. Descarga el modelo **del máster**, no de internet: el máster lo baja una vez y lo sirve a todos los móviles por
   la red local (todo local). La app comprueba el sha256 antes de usarlo.
3. Ejecuta el modelo dentro de la app, con un motor integrado:
   - **Opción A, llama.cpp** (licencia MIT), con modelos GGUF como Qwen2.5 0.5B/1.5B (Apache 2.0, se pueden bajar sin
     cuenta). Funciona en casi cualquier Android ARM64 por CPU. Es la más abierta.
   - **Opción B, LiteRT-LM de Google** (el sucesor del LLM Inference de MediaPipe), con Gemma 3 1B. Es más rápida en
     móviles modernos (usa GPU), pero Gemma tiene sus propias condiciones de uso y la descarga en Hugging Face
     pide aceptarlas con una cuenta.
4. Informa al máster en cada latido de la RAM, el modelo y si la IA está lista. Con eso GÉNESIS le asigna la
   especialidad solo (guion corto, títulos, búsqueda de recursos).
5. Tarea nueva `node_search`: el móvil busca en fuentes libres y lo comparte con la biblioteca común.

**Límites técnicos**
- La APK pasa de unos pocos MB a unos 15-30 MB por el motor. El modelo (300-1000 MB) se baja aparte, la primera vez.
- Android puede cerrar la app si se queda sin memoria. La IA se carga solo para cada tarea y se libera al terminar.
- Velocidad orientativa en CPU: un modelo de 0,5B saca varias palabras por segundo; uno de 1,5B, menos. Vale para
  textos cortos, no para guiones largos.
- El móvil se calienta: la app ya para cuando Android avisa de temperatura moderada, y seguirá haciéndolo.
- Compilar la APK con llama.cpp necesita el NDK de Android en el Kali (hay SDK; falta comprobar el NDK).

**Recomendación:** opción A (llama.cpp + Qwen2.5), servida desde el máster.
