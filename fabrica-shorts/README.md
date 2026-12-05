# MASTER STUDIO AI + Fábrica Distribuida de Shorts

Este módulo contiene la API de la centralita, la PWA de control móvil y el primer departamento de producción de vídeo.

## Arquitectura

- **PC Linux:** centralita ligera, API, Redis privado y panel de control; no necesita Ollama ni render local.
- **Android:** PWA que se conecta al PC por Wi-Fi/LAN.
- **API:** FastAPI en el puerto 8080.
- **Cola:** Redis + Celery.
- **IA de guion:** Ollama opcional en los nodos que ejecuten tareas de IA.
- **Voz:** Edge-TTS.
- **Subtítulos:** Faster-Whisper.
- **Montaje:** FFmpeg.
- **Vídeo de fondo:** Pexels.

El teléfono solo envía órdenes, consulta estados y descarga los resultados. El trabajo pesado se realiza en el PC.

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
5. En **Dispositivos y autorizaciones**, introduce un nombre y la IP local del móvil y pulsa **Crear token para este dispositivo**.
6. Copia el token generado (solo se muestra una vez) y pégalo en Ajustes de la app Android junto a la IP del servidor.
7. Puedes instalar el APK del artefacto de GitHub Actions. Como alternativa, abre el panel en Chrome; para una instalación PWA completa en LAN se recomienda HTTPS.

La PWA se sirve desde el propio servidor. Además, el APK Android incluye una interfaz nativa propia (sin WebView): panel de inicio, envío de órdenes, estado de conexión, vista de nodos y ajustes del servidor. Cada móvil o nodo puede tener un token individual, revocable desde el panel del PC. El token se almacena como hash en SQLite y solo se muestra durante su creación. Cada petición valida también la IP LAN registrada. Reserva una IP fija en el router para el móvil; si cambia, revoca el token anterior y crea uno nuevo para la IP actual. El móvil no necesita Ollama ni modelos locales.

## Funciones de la centralita

- Estado del servidor, mapa de red y conexión de nodos.
- Panel de departamentos y módulos previstos.
- Envío de trabajos a Fábrica Shorts IA.
- Seguimiento de tareas, nodos que aportan a cada Short y descarga de MP4.
- Herramientas de guion, audio, recursos, montaje, marketing e I+D con asignación a nodos.
- Acceso directo de escritorio para Kali: `bash scripts/install-kali.sh`.
- Mapa de nodos: `http://IP_DEL_SERVIDOR:8080/network`.
- Autenticación Bearer mediante token local.
- Gestión de dispositivos: crear credenciales individuales por IP/nombre y revocarlas desde **Dispositivos y autorizaciones**. Solo el token maestro puede administrar credenciales.

Los módulos Cine, Guiones, Imagen y Audio se muestran como preparados, pero no se deben considerar departamentos funcionales hasta integrar sus motores.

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
