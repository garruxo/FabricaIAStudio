# GÉNESIS · Fábrica distribuida de vídeo y 3D

**GÉNESIS convierte los aparatos que ya tienes en casa (PCs viejos, una PS4, móviles Android, un HP como servidor) en una sola fábrica de producción con IA.** Cada equipo aporta lo que puede hacer sin forzarlo, y el conjunto sigue funcionando aunque alguno se apague.

La idea es aprovechar a la vez el hardware antiguo y el moderno. Un portátil de 2010 sin AVX escribe guiones con un modelo pequeño, una PS4 con Linux renderiza vídeo con FFmpeg, un móvil pone la voz y el PC más capaz hace de cerebro. Ningún equipo tiene que hacerlo todo.

## Cómo está organizado

```
                 ┌──────────────────────────────┐
   Panel web ───►│  MÁSTER (cerebro)            │◄─── App Android MASTER
   /studio       │  FastAPI · cola · decisiones │
                 │  Factory Intelligence        │
                 └──────────────┬───────────────┘
                     API autenticada /api/cluster/*
        ┌──────────────┬────────┴───────┬──────────────────┐
   PC Kali (guion)   PS4 (render)   Móviles (voz,     Otros PCs / HP
   Ollama local      FFmpeg         clips, telemetría) (lo que anuncien)
```

- **Máster.** Recibe las órdenes, reparte el trabajo y reúne el resultado. Corre en Docker (`fabrica-shorts/docker-compose.yml`) con la API FastAPI en el puerto 8080, Redis privado y el portal HTTPS (8443) para los móviles. No renderiza ni genera voz: coordina.
- **Servidor ligero opcional (HP 620).** Puede llevar solo la API y Redis mientras el PC más potente se conecta como nodo cerebro. Ver [HP620_SERVIDOR.md](./fabrica-shorts/HP620_SERVIDOR.md).
- **Nodos obreros.** Cualquier equipo con `node_agent.py` (Linux, PS4 con Linux, Termux) o con la app **GENESIS NODE** (Android). Al arrancar, cada uno mide su CPU, RAM, disco y GPU, detecta las herramientas que tiene (Ollama, FFmpeg, Edge-TTS, Blender, PrusaSlicer, CUPS…) y se lo comunica al máster.

## Cómo se reparte el trabajo

- **Por capacidad, no por orden de llegada.** La Factory Intelligence del máster compara los nodos vivos que pueden hacer cada tipo de tarea y elige según su hardware y su carga. Los roles `junior`, `senior` y `auto` y los departamentos (guion, audio, render…) limitan lo que acepta cada nodo.
- **Cada fase usa el primer motor disponible.** Un short pasa por guion → voz → recursos → render. Cada fase busca un nodo vivo que sepa hacerla y, si no lo hay, lo indica en el panel en vez de fallar en silencio. Cada fase puede pedir tu revisión antes de seguir.
- **Las tareas dirigidas van a su equipo.** Imprimir, laminar o renderizar en Blender se envían solo al nodo que tiene esa herramienta.
- **Se reanuda.** Si el máster se reinicia, las producciones continúan desde la fase en la que estaban.

## Cuidar los equipos

- **Guardián térmico en la PS4.** El agente lee la temperatura y pausa el trabajo al llegar a `PS4_MAX_TEMP_C` (75 °C por defecto).
- **Sin descargas a ciegas.** Antes de instalar un modelo de IA en un nodo se comprueban la RAM, la CPU y el espacio libre, y se propone un tamaño adecuado. En Android no se instala Ollama automáticamente.
- **Telemetría a la vista.** El panel muestra la CPU, la RAM, la temperatura y la tarea de cada nodo, incluido el progreso del render en vivo.
- **Actualización del agente.** Los nodos descargan las versiones nuevas desde el máster (`static/agente/manifest.json`) sin reinstalar a mano.

## Qué produce hoy

- **Shorts verticales** de 1080×1920. Llevan guion por escenas (Ollama local), voz (Edge-TTS), fondos de stock (Pexels o Pixabay) y montaje con plantilla gráfica en FFmpeg.
- **Personajes 3D** sacados de un kit CC0 con rig y animaciones (low-poly, cartoon, robots, fantasía, criaturas, animales y blocky). Se personalizan y se renderizan en Blender Cycles por CPU. Ver [PERSONAJES_3D.md](./fabrica-shorts/PERSONAJES_3D.md).
- **Taller de fabricación:** impresión de documentos (CUPS), laminado (PrusaSlicer) e impresión 3D (OctoPrint) en el nodo que tenga la impresora.
- **Asistente del panel:** pides las cosas en lenguaje natural («crea un personaje pirata que baile», «haz una voz que diga…») y el agente las convierte en tareas para los nodos.

## Paneles y apps

- **GÉNESIS MASTER STUDIO** (`http://IP_DEL_MASTER:8080/studio`): escenario con el cerebro y los nodos conectados, flujo de producción, render en vivo, recursos del clúster, biblioteca, impresoras y agentes. El cerebro late mientras hay trabajo en marcha.
- **App Android MASTER** (`android-master/`): control completo desde el móvil con un token de rol MASTER.
- **App Android NODE** (`android-node/`): convierte el móvil en obrero. Se empareja con un código de 8 cifras desde la sección Nodos del panel.

## Inicio rápido (máster)

```bash
cd fabrica-shorts
cp .env.example .env          # añade PEXELS_API_KEY o PIXABAY_API_KEY si vas a usar fondos de stock
mkdir -p salida
docker compose up -d --build
```

La primera vez se genera el token maestro en `salida/.master_admin_token`. Abre `http://127.0.0.1:8080/studio` y entra con él. Para añadir nodos, sigue [NODE_SETUP.md](./fabrica-shorts/NODE_SETUP.md).

## Seguridad

- Todo funciona dentro de tu red local. No abras a Internet los puertos 8080 y 8443 ni el de Redis. Si necesitas acceso desde fuera, usa una VPN.
- Cada dispositivo tiene su propio token con rol MASTER o Worker, que se guarda como hash y se puede revocar desde el panel.
- Las claves de IA en la nube se quedan en el máster y nunca se envían a los nodos.

## Documentación

| Tema | Archivo |
|---|---|
| Centralita, API y app Android | [fabrica-shorts/README.md](./fabrica-shorts/README.md) |
| Conectar nodos | [NODE_SETUP.md](./fabrica-shorts/NODE_SETUP.md) |
| API del clúster | [CLUSTER_API.md](./fabrica-shorts/CLUSTER_API.md) |
| Inteligencia dual y roles | [INTELLIGENCE.md](./fabrica-shorts/INTELLIGENCE.md) |
| Agentes y su reparto | [AGENTES.md](./fabrica-shorts/AGENTES.md) |
| Personajes 3D | [PERSONAJES_3D.md](./fabrica-shorts/PERSONAJES_3D.md) |
| Blender para los agentes | [BLENDER_AGENTES.md](./fabrica-shorts/BLENDER_AGENTES.md) |
| HP 620 como servidor | [HP620_SERVIDOR.md](./fabrica-shorts/HP620_SERVIDOR.md) |
| Instalar en Kali | [INSTALL_KALI.md](./fabrica-shorts/INSTALL_KALI.md) |
| Actualizaciones (Evolution) | [EVOLUTION.md](./fabrica-shorts/EVOLUTION.md) |
| Perímetro de seguridad (Sentinel) | [SENTINEL.md](./fabrica-shorts/SENTINEL.md) |

## Límites conocidos

- La GPU de la PS4 no se usa: renderiza por CPU con FFmpeg.
- Los móviles aportan voz, clips cortos y telemetría. No ejecutan modelos grandes ni renders pesados.
- Blender corre solo en los nodos que lo tienen instalado. Por ahora los personajes salen como imágenes fijas; la animación vendrá después.
- Los departamentos de cine, imagen y audio avanzado todavía no son motores independientes.
