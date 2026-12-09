# MASTER STUDIO AI + Fábrica Distribuida de Shorts

Este módulo contiene la API de la centralita, la PWA de control móvil y el primer departamento de producción de vídeo.

## Arquitectura

- **PC Linux:** centralita ligera, API, Redis privado y panel de control; no necesita Ollama ni render local.
- **Android:** aplicación nativa MASTER STUDIO AI que se conecta al PC por Wi-Fi/LAN; la PWA web también está disponible.
- **API:** FastAPI en el puerto 8080.
- **Cola:** Redis + Celery.
- **IA de guion:** Ollama opcional en los nodos que ejecuten tareas de IA.
- **Voz:** Edge-TTS.
- **Subtítulos:** Faster-Whisper.
- **Montaje:** FFmpeg.
- **Vídeo de fondo:** Pexels.

El teléfono con credencial de rol MASTER puede emitir órdenes, consultar la actividad, gestionar nodos y modelos de IA, pausar o reanudar la cola y administrar autorizaciones. Los nodos colaboradores ejecutan las tareas asignadas; el trabajo pesado se realiza en los equipos de la red.

## Instalar en el PC

~~~bash
cp .env.example .env
~~~

La primera vez, MASTER STUDIO AI genera automáticamente el token maestro y lo guarda en `salida/.master_admin_token`. En el programa de escritorio, abre **Centro de control** y pulsa **Copiar token maestro de administración** para entrar en el panel. No hace falta editar el token a mano. Añade tu clave Pexels a PEXELS_API_KEY si usarás ese catálogo. Ollama es opcional y debe instalarse en los nodos de IA, no en la central.

~~~bash
mkdir -p salida
docker compose up -d --build
docker compose ps
~~~

El servicio se publica en la interfaz definida por API_BIND. Para control desde otros dispositivos de la misma red Wi-Fi, el ejemplo usa API_BIND=0.0.0.0. Mantén esa interfaz dentro de una LAN privada y no abras el puerto en el router.

## Conectar Android

1. En el PC, ejecuta hostname -I y anota la IP local.
2. Conecta el móvil a la misma Wi-Fi.
3. Abre http://IP_LOCAL_DEL_PC:8080 en Chrome.
4. Entra inicialmente en el panel con el token maestro que copias desde **Centro de control** en el programa de escritorio.
5. En **Dispositivos y autorizaciones**, introduce un nombre, la IP local del móvil y selecciona su rol.
6. Para el móvil principal, elige **MASTER · Control total**. Para un equipo colaborador, elige **Colaborador / Worker**.
7. Copia el token generado (solo se muestra una vez) y pégalo en Ajustes de la app Android junto a la IP del servidor. La app móvil de control requiere un token MASTER; un token Worker no puede administrar la producción ni las credenciales.
8. Puedes instalar el APK del artefacto de GitHub Actions. Como alternativa, abre el panel en Chrome; para una instalación PWA completa en LAN se recomienda HTTPS.

La PWA se sirve desde el propio servidor. El APK Android incluye una interfaz nativa (sin WebView) con inicio, órdenes, producción, nodos, gestión de IA y ajustes. Cada dispositivo tiene un token individual y un rol MASTER o Worker. Los tokens se almacenan como hash en SQLite y solo se muestran al crearlos; cada petición valida también la IP LAN registrada. Reserva una IP fija en el router. Si el Xiaomi ya tenía un token Worker, revócalo y crea uno nuevo con rol MASTER para habilitar el control completo.

## Funciones de la centralita

- Estado del servidor, mapa de red y conexión de nodos.
- Panel de departamentos y módulos previstos.
- Envío de trabajos a Fábrica Shorts IA.
- Seguimiento de tareas, nodos que aportan a cada Short y descarga de MP4.
- Herramientas de guion, audio, recursos, montaje, marketing e I+D con asignación a nodos.
- Acceso directo de escritorio para Kali: `bash scripts/install-kali.sh`.
- Mapa de nodos: `http://IP_DEL_SERVIDOR:8080/network`.
- Autenticación Bearer mediante token local.
- Gestión de dispositivos: crear credenciales individuales por IP/nombre con rol MASTER o Worker y revocarlas desde **Dispositivos y autorizaciones**. Solo el token maestro o un dispositivo con rol MASTER puede administrar credenciales.

Los módulos Cine, Guiones, Imagen y Audio se muestran como preparados, pero no se deben considerar departamentos funcionales hasta integrar sus motores.


## Control MASTER de producción

El dispositivo con rol **MASTER** tiene autoridad para administrar la producción: consultar nodos y tareas, asignar departamentos, crear órdenes, pausar o reanudar la cola, cancelar tareas que aún están en cola y reintentar tareas fallidas. Una tarea que ya está ejecutándose no se interrumpe a la fuerza. Los dispositivos Worker conservan permisos de comunicación y ejecución de tareas, pero no pueden administrar la centralita ni crear o revocar credenciales.

## Gestión de IA local y cloud

- Desde el panel web o la pestaña **IA** de la app Android MASTER se puede instalar/iniciar Ollama en nodos compatibles, descargar varios modelos locales en una sola orden y seleccionar el modelo activo de cada nodo.
- La fábrica comprueba RAM, CPU y espacio disponible antes de enviar una descarga. Los modelos se instalan en el nodo elegido, no en el servidor central por defecto.
- Para IA cloud se puede seleccionar OpenAI (GPT), Anthropic (Claude), Google (Gemini) o un endpoint propio compatible con OpenAI. Cada proveedor utiliza su formato y autenticación nativos; se configura el identificador exacto del modelo y la clave API. La clave se guarda en salida/.cloud_ai.json con permisos restrictivos y nunca se envía al agente Worker.
- Las órdenes de guion y texto pueden elegir IA local o cloud. El nodo ejecutor solicita la respuesta cloud a través de la centralita; la clave permanece en MASTER. La conexión se prueba desde **Probar conexión** antes de autorizar tareas.
- El uso de una API cloud es independiente de una suscripción de ChatGPT, Claude o Gemini: necesitas habilitar el acceso API y sus condiciones de facturación pueden ser distintas. El contenido de la tarea se envía al proveedor seleccionado. Revisa privacidad, límites y precios antes de activar la integración. Para IA local, el nodo solo se considera apto cuando Ollama está respondiendo, no solo instalado.

## Crear un Short

Desde el panel, abre **Fábrica Shorts IA**, escribe un tema y envíalo a producción. También está disponible la API:

~~~bash
curl -X POST http://127.0.0.1:8080/crear-short \
  -H "Authorization: Bearer $MASTER_API_TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{"tema":"Cinco curiosidades del océano"}'
~~~

La respuesta incluye job_id y task_id. La interfaz consulta el progreso y ofrece descargar el MP4 cuando termina.

## Seguridad

No uses el token de ejemplo. No publiques Redis ni la API en Internet. Si necesitas acceso fuera de casa, prepara una VPN y HTTPS antes de abrir el servicio a redes externas.

## Pruebas

~~~bash
python -m pip install -r requirements.txt pytest
pytest -q
~~~

## Nodos distribuidos Senior y Junior

La centralita expone una API autenticada para registrar nodos, asignar trabajos automáticamente y transferir archivos. Redis permanece interno y no se publica el puerto 6379. Consulta [NODE_SETUP.md](./NODE_SETUP.md) para instalar agentes en otros PCs y [CLUSTER_API.md](./CLUSTER_API.md) para la API.

- Junior: texto, revisión y metadatos.
- Senior: lo anterior más generación de audio y render de vídeo local con FFmpeg.
- Los archivos se transfieren por HTTP autenticado y se almacenan en `salida/cluster_files`.
- Pexels prioriza archivos de hasta 1080p y aplica un límite de descarga configurable.

El formulario principal de la app utiliza `/crear-short-distribuido`: MASTER crea una tarea de guion en un nodo con IA local, envía la locución a un nodo con motor de audio y encarga el render final a un nodo con FFmpeg. La centralita coordina, transfiere archivos y reúne el MP4 final. El estado de cada etapa se consulta desde el panel y el MP4 se guarda en `salida/<workflow_id>/SHORT_FINAL.mp4`. La ruta `/crear-short` y la cadena Celery original se conservan como modo heredado. Para el flujo distribuido hacen falta al menos un nodo con el departamento Guion asignado y un nodo Senior con Audio asignado; Pexels debe estar configurado en `.env`.


## Inteligencia dual y roles adaptativos

La arquitectura incorpora dos capas:

- **Factory Intelligence:** motor ligero en la centralita que inventaría nodos, analiza perfiles comunicados por los agentes y recomienda el mejor equipo para guion, audio, vídeo o render. El scheduler compara los nodos vivos compatibles por hardware y carga, en lugar de asignar por orden de llegada.
- **Node Intelligence:** el agente de cada dispositivo detecta CPU, RAM disponible, espacio libre, GPU NVIDIA cuando existe y herramientas instaladas (Ollama, FFmpeg, Edge-TTS). Envía el perfil a la central y ejecuta localmente las tareas que tiene disponibles.

Los roles `junior` y `senior` se mantienen por compatibilidad. Se añade `auto`: el dispositivo anuncia sus capacidades y la fábrica selecciona tareas según los recursos y herramientas. Los departamentos siguen siendo una política de autorización/asignación que se puede configurar desde la consola.

## Aplicación universal de nodo

- Consola central: `http://IP_DEL_SERVIDOR:8080/`
- Portal de gestión del nodo: `http://IP_DEL_SERVIDOR:8080/node`
- El portal funciona como interfaz web instalable en equipos y móviles compatibles.
- Para ejecutar tareas reales en segundo plano, cada equipo de cómputo debe instalar y mantener activo `node_agent.py`, junto con Ollama/FFmpeg/Edge-TTS según su función. Un navegador o WebView no puede ejecutar esos motores ni medir toda la telemetría del hardware.
- El portal web solo puede estimar recursos limitados del navegador; las métricas fiables llegan desde el agente.

Consulta [INSTALL_KALI.md](./INSTALL_KALI.md) para instalar el servidor en el Packard Bell y crear el icono de acceso directo. El mapa de red se abre en `/network`; el panel muestra conexiones, departamentos y las tareas asignadas a cada nodo.

Consulta [INTELLIGENCE.md](./INTELLIGENCE.md) para endpoints, criterios y limitaciones.


### Motores locales de la aplicación Nodo

La app Nodo ofrece instalación y estado de:
- Ollama (runtime local) y selección de un modelo Qwen3 ajustado a RAM/CPU/VRAM/espacio.
- Edge TTS para voces.
- FFmpeg para montaje y render de vídeo.
Las órdenes `node_setup` se enrutan exclusivamente al dispositivo cuyo `NODE_ID` coincide con el destino. Android/Termux admite FFmpeg mediante `pkg`; Ollama no se instala automáticamente allí porque no tiene un instalador oficial equivalente.


## Aplicación de escritorio independiente (Kali Linux)

La aplicación principal ya puede abrirse sin Docker ni servidor. Instala la interfaz de escritorio con:

~~~bash
sudo apt update
sudo apt install -y python3 python3-tk
cd ~/FabricaIAStudio/fabrica-shorts
bash scripts/install-desktop-kali.sh
~~~

Consulta [DESKTOP_KALI.md](./DESKTOP_KALI.md). El escritorio permite crear proyectos y guardar tareas localmente; el servidor distribuido, Redis y la conexión Android se activan bajo demanda desde **Centro de control**. Las tareas guardadas localmente todavía no se envían automáticamente a los nodos: para producción distribuida se usa el backend existente.

### Órdenes multimodales de MASTER

Abre **Órdenes MASTER** en el estudio de Kali o **Centro de producción — Órdenes MASTER**
en Android. Android también acepta imágenes y vídeos desde el menú **Compartir**.
Selecciona los archivos, escribe la instrucción y guarda el borrador. El selector
múltiple, el Photo Picker en Android 13+ y Compartir funcionan con los permisos
de cada archivo. El listado de órdenes en ambas aplicaciones consulta la misma
centralita; usa **Consultar progreso** para refrescar una orden abierta.
Para habilitar arrastrar y soltar en Kali, instala `tkinterdnd2` en el mismo
entorno Python desde el que ejecutas el escritorio. El selector funciona con Tk estándar.

Las referencias se almacenan en `salida/production_references` y la base de
producción conserva su relación con cada orden. Los límites de la centralita
son `GENESIS_REFERENCE_MAX_MB`, `GENESIS_ORDER_MAX_MB` y `GENESIS_ORDER_MAX_FILES`
(128 MiB por archivo, 384 MiB por orden y 12 archivos por defecto).
Android limita la preparación local a 128 MiB por archivo y 12 referencias.
Ambas aplicaciones verifican el SHA-256 cuando descargan una referencia.

Para analizar imágenes y vídeo, configura `GENESIS_VISION_OLLAMA_URL` con la URL
de una instancia local de confianza y `GENESIS_VISION_MODEL` con un modelo visual
ya instalado en esa instancia. Pulsa **Analizar referencias** para iniciar el análisis.
Los fotogramas se extraen con FFmpeg. Si falta el modelo, la orden conserva los
originales. Los guiones admiten planificación y producción mediante un nodo
Linux conectado con capacidad `script` y departamento Guion. La locución utiliza
un NODE Android que anuncia `node_audio` dentro del departamento Audio: lee el
texto de la orden y genera un WAV revisable. Revisa el plan antes de enviar.
Los demás tipos pueden guardarse como borrador con referencias.
PDF y un ejecutor 3D conectado a esta consola quedan pendientes.

### Herramientas locales de Kali

En **Órdenes MASTER**, **Imprimir PDF** usa una cola existente de CUPS
(`lp` y `lpstat`). Abre primero el PDF con el visor del sistema y pide
confirmación antes de enviarlo. **Capturar referencia** toma una foto de
`/dev/video0` con FFmpeg y permite revisarla antes de adjuntarla.
**Preparar soporte 3D** requiere Blender y genera un soporte de sobremesa
editable y un STL de 80 × 55 × 26 mm. Abre el STL en el laminador con el
perfil de la Adventurer 5M para comprobar las dimensiones y preparar el
envío manual.

**Hablar con GÉNESIS** ejecuta una consulta de cola en modo de solo lectura.
Requiere `arecord`, `aplay`, Piper, Ollama en el loopback de Kali y
`faster-whisper` en el mismo Python del escritorio. Configura
`GENESIS_VOICE_WHISPER_MODEL` como carpeta del modelo descargado,
`GENESIS_VOICE_PIPER_MODEL` como fichero ONNX y
`GENESIS_VOICE_OLLAMA_MODEL` como nombre de un modelo instalado localmente.
La grabación comienza al pulsar el botón y dura cinco segundos. Para
validar una instalación sin Internet, arranca Ollama en modo local y prueba
el micrófono, el altavoz y la consulta de cola con Internet desconectado.

El diálogo **Preparar soporte 3D** permite seleccionar la boquilla Quick Swap
(0,25, 0,4, 0,6 u 0,8 mm) y el material (PLA, PETG, TPU, PLA-CF o PETG-CF).
GÉNESIS mide el STL exportado y comprueba que quepa en los **220 × 220 × 220 mm**
de la Adventurer 5M en la orientación exportada. Guarda `soporte.json` junto
al STL y el diseño editable como ficha del trabajo. Los **600 mm/s**,
**20.000 mm/s²**, **280 °C** de extrusor y **110 °C** de cama son límites
de máquina. Aplica en el laminador los ajustes de tu boquilla y filamento.
La ficha JSON sirve como referencia para el envío manual.

### Motores multimedia

En MASTER Android, **Motores de este MASTER** genera tarjetas gráficas PNG,
tarjetas animadas MP4 (si el dispositivo anuncia el codificador compatible)
y locución WAV (requiere una voz española sin conexión instalada).
Puedes previsualizar y guardar el resultado para adjuntarlo a una orden.
NODE usa esos mismos motores para sus tareas locales y las órdenes
compatibles de la centralita. Ambos limitan la concurrencia local y
comprueban el estado térmico donde Android proporciona ese dato.

En Kali, adjunta un archivo local en **Órdenes MASTER**, selecciónalo y
pulsa **Preparar archivo multimedia**. FFmpeg genera una referencia PNG,
H.264/MP4 o PCM/WAV, conserva el original y añade el resultado a la selección
del borrador. El agente Linux mantiene el montaje y la exportación de
vídeo de los proyectos distribuidos. **Preparar soporte 3D** sigue usando
Blender para generar geometría editable y un STL.

Para adjuntar una vista del soporte, activa **Renderizar vista PNG de la
pieza con Blender** en el diálogo de la Adventurer 5M. Blender Cycles produce
una previsualización de 640 × 480 por CPU y la incorpora al borrador editable.
