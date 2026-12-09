# Conectar nodos Auto, Senior y Junior

La comunicación es exclusivamente mediante la API autenticada del MASTER. Los nodos no necesitan Redis ni acceso directo a la base de datos central.

## Requisitos

- Python 3.11 o superior.
- Acceso LAN/Wi-Fi a la centralita.
- FFmpeg en nodos Senior que vayan a renderizar.
- Token MASTER_API_TOKEN idéntico al configurado en el servidor.

## Instalar agente

Copia la carpeta `fabrica-shorts` al dispositivo o clona el repositorio. En cada dispositivo:

~~~bash
cd fabrica-shorts
python3 -m venv .venv
source .venv/bin/activate
pip install requests psutil
~~~

En nodos Senior que generen audio, instala además `edge-tts`:

~~~bash
pip install edge-tts
~~~

En Senior instala FFmpeg:

~~~bash
sudo apt update && sudo apt install -y ffmpeg
~~~

Configura variables de entorno (sustituye IP y token):

~~~bash
export MASTER_API_URL="http://192.168.1.50:8080"
export MASTER_API_TOKEN="EL_MISMO_TOKEN_DEL_MASTER"
export NODE_NAME="senior-edicion-01"
export NODE_ROLE="auto"
export NODE_CAPABILITIES="text,review,metadata,audio,video,render,script,marketing,development,rnd,organization"
export NODE_CAPACITY="4"
export PEXELS_API_KEY="TU_CLAVE_PEXELS"  # necesario para búsqueda/descarga de recursos
export PEXELS_MAX_HEIGHT="1080"
export PEXELS_MAX_WIDTH="1920"
export PEXELS_MAX_DOWNLOAD_MB="180"
python node_agent.py
~~~

Para Junior:

~~~bash
export MASTER_API_URL="http://192.168.1.50:8080"
export MASTER_API_TOKEN="EL_MISMO_TOKEN_DEL_MASTER"
export NODE_NAME="junior-textos-01"
export NODE_ROLE="junior"
export NODE_CAPABILITIES="text,review,metadata,script,marketing,development,rnd,organization"
export NODE_CAPACITY="1"
python node_agent.py
~~~

## Tipos de tarea

- `text`, `review`, `metadata`: Senior o Junior.
- `assets`: Senior/Auto con `PEXELS_API_KEY`, busca y descarga el clip en el propio nodo.
- `video` y `render`: Senior; requiere los identificadores de un vídeo MP4 y un audio.
- Los archivos se transfieren por PUT/GET HTTP a la API; no se comparte Redis ni un volumen de disco entre dispositivos.

## Enviar una tarea de texto

~~~bash
curl -X POST "$MASTER_API_URL/api/cluster/tasks" \
  -H "Authorization: Bearer $MASTER_API_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"kind":"text","priority":2,"payload":{"text":"Preparar una introducción sobre el océano"}}'
~~~

Consultar nodos y cola:

~~~bash
curl "$MASTER_API_URL/api/cluster/status" \
  -H "Authorization: Bearer $MASTER_API_TOKEN"
~~~

## Enviar render a Senior

Primero carga el vídeo y el audio:

~~~bash
VIDEO_ID=$(curl -s -X PUT "$MASTER_API_URL/api/cluster/files?filename=source.mp4" \
  -H "Authorization: Bearer $MASTER_API_TOKEN" \
  -H "Content-Type: application/octet-stream" --data-binary @source.mp4 | python -c 'import json,sys;print(json.load(sys.stdin)["file_id"])')
AUDIO_ID=$(curl -s -X PUT "$MASTER_API_URL/api/cluster/files?filename=voice.mp3" \
  -H "Authorization: Bearer $MASTER_API_TOKEN" \
  -H "Content-Type: application/octet-stream" --data-binary @voice.mp3 | python -c 'import json,sys;print(json.load(sys.stdin)["file_id"])')
~~~

Después crea el trabajo:

~~~bash
curl -X POST "$MASTER_API_URL/api/cluster/tasks" \
  -H "Authorization: Bearer $MASTER_API_TOKEN" \
  -H "Content-Type: application/json" \
  -d "{\"kind\":\"render\",\"payload\":{\"video_file_id\":\"$VIDEO_ID\",\"audio_file_id\":\"$AUDIO_ID\"}}"
~~~

El scheduler asigna tareas de render solo a Senior. El resultado contiene el identificador del MP4 renderizado en el almacenamiento central.

## Seguridad y límites

- No abras el puerto 6379: permanece interno en Docker.
- No expongas el puerto 8080 directamente a Internet.
- Para redes no confiables usa VPN y HTTPS.
- El límite de subida por defecto es 512 MB; configura CLUSTER_MAX_UPLOAD_MB.
- Los nodos usan el token compartido de la centralita. Trátalo como una credencial privada.
- El scheduler recupera tareas con lease expirado y reintenta fallos hasta tres intentos.



## Departamentos y asignación desde la app

Después de registrar un nodo, abre MASTER STUDIO AI y entra en **Asignación de departamentos**. Puedes asignar varios departamentos al mismo dispositivo y repartir un departamento entre varios dispositivos:

- **Audio**: requiere nodo Senior; genera voz y permite renderizar audio/vídeo.
- **Guion**, **Marketing**, **Desarrollo**, **I + D** y **Organización**: tareas de texto con Ollama en el propio nodo.
- Las tareas se crean desde **Crear tarea especializada**. El coordinador las deja en cola y selecciona automáticamente un nodo que tenga el departamento asignado y esté disponible.
- Para un mismo departamento, conecta dos o más nodos y asigna ese departamento a cada uno. El scheduler reparte la cola entre los disponibles.

Ejemplo de configuración de un nodo trabajador:

    export MASTER_API_URL="http://IP_DEL_PC_CENTRAL:8080"
    export MASTER_API_TOKEN="EL_MISMO_TOKEN_CONFIGURADO_EN_EL_SERVIDOR"
    export NODE_ROLE="junior"
    export NODE_NAME="Nodo-Marketing"
    export NODE_CAPABILITIES="text,review,metadata,marketing,script"
    export OLLAMA_URL="http://127.0.0.1:11434"
    export OLLAMA_MODEL="qwen2.5:3b"
    python node_agent.py

Usa NODE_ROLE=auto para que la fábrica elija trabajos según el perfil; NODE_ROLE=senior y NODE_ROLE=junior se mantienen por compatibilidad. El agente publica automáticamente CPU, RAM disponible, espacio libre, herramientas detectadas y GPU NVIDIA si está disponible. La central compara estos datos y la carga para decidir qué nodo debe reclamar cada trabajo. El modelo Ollama debe estar descargado y el servicio accesible desde ese nodo. Si el trabajador no tiene Ollama instalado o accesible, las tareas de texto fallarán y volverán a la cola hasta alcanzar el límite de intentos.

**Red local:** el servidor debe publicar la API en la LAN. Usa API_BIND=0.0.0.0 en el archivo .env del servidor y conecta desde los dispositivos con la IP privada del PC y el puerto configurado. No publiques el servicio directamente en Internet.

## Producción completa de Shorts con MASTER

El formulario principal de Fábrica Shorts IA usa ahora /crear-short-distribuido. El flujo es:

1. MASTER pone el guion en la cola y un nodo con el departamento Guion lo genera mediante Ollama.
2. MASTER valida el JSON del guion y manda la locución a un Senior con Audio asignado.
3. MASTER busca y descarga el vídeo vertical desde Pexels, aplicando los límites de resolución y tamaño configurados.
4. Un Senior con Audio asignado recibe el vídeo y el audio, crea los subtítulos y renderiza el MP4 con FFmpeg.
5. El MP4 vuelve a MASTER, que lo guarda en salida/<workflow_id>/SHORT_FINAL.mp4. El panel muestra las etapas y permite descargarlo.

Para que funcione, asigna Guion a al menos un Junior o Senior y Audio a al menos un Senior. El PC central necesita PEXELS_API_KEY en su .env. Los nodos de texto necesitan Ollama y un modelo descargado; los Senior necesitan edge-tts y FFmpeg. Si no hay un nodo compatible, la tarea espera en cola hasta que haya uno disponible o se agote el tiempo configurado.


## Aplicación universal y vinculación del agente

Abre `http://IP_DEL_PC_CENTRAL:8080/node` desde el dispositivo que quieras incorporar. El portal registra el nodo en modo `auto`, muestra su identificador y permite consultar su perfil. Para convertirlo en trabajador real:

1. Instala el agente y los motores que correspondan en ese equipo.
2. Copia el identificador que muestra la aplicación.
3. Configura `export NODE_ID="IDENTIFICADOR_MOSTRADO"` junto con MASTER_API_URL y MASTER_API_TOKEN.
4. Arranca `python node_agent.py`.

El portal web es la interfaz común de gestión; el agente local es quien ejecuta las tareas y publica la telemetría real. En Android/iOS el navegador no puede ejecutar FFmpeg u Ollama como servicio del sistema.


## Estudio de motores locales (aplicación Nodo)

En `/node`, cada dispositivo muestra tres motores independientes:

- **Inteligencia local:** el agente consulta CPU, núcleos, RAM disponible, GPU/VRAM detectada y espacio libre. Compara los modelos del catálogo local con el presupuesto de recursos y propone un tamaño adecuado. No descarga ningún modelo al abrir la app: la instalación se inicia desde el botón de confirmación.
- **Motor de audio:** Edge TTS se instala en el dispositivo mediante el agente y genera archivos de voz MP3. Requiere conexión a Internet para sintetizar voces.
- **Motor de vídeo:** FFmpeg se detecta o se instala con el gestor de paquetes compatible. El render y montaje se ejecutan en el nodo, nunca en la central.

### Primera vinculación

1. Abre `http://IP_DEL_PC_CENTRAL:8080/node` en el dispositivo y registra el nodo.
2. Copia el `NODE_ID` que aparece en la tarjeta Identidad del nodo.
3. En el mismo dispositivo, inicia el agente con ese ID:

~~~bash
export MASTER_API_URL="http://IP_DEL_PC_CENTRAL:8080"
export MASTER_API_TOKEN="EL_TOKEN_DE_LA_FABRICA"
export NODE_ID="UUID_COPIADO_DE_LA_APP"
export NODE_ROLE="auto"
python node_agent.py
~~~

4. Vuelve a la app Nodo y pulsa **Volver a medir**. Cuando aparezca **AGENTE ACTIVO**, el perfil procede del sistema real y se habilitan las instalaciones.
5. Si Ollama no está instalado, pulsa **Instalar motor Ollama**. Después elige el modelo recomendado e instala solo ese modelo. La recomendación se calcula de nuevo en cada dispositivo.
6. Instala el motor de voces y FFmpeg desde sus respectivas tarjetas cuando el sistema lo permita.

El instalador de Ollama está habilitado para Linux, macOS con Homebrew y Windows con winget. Si el sistema no tiene el gestor o permisos necesarios, la app informa del paso manual; no intenta elevar privilegios sin autorización. Android no tiene un instalador Ollama oficial equivalente: el nodo puede participar en tareas compatibles, pero la IA local requiere un runtime Android específico antes de habilitar modelos.

**Importante:** el perfilado del navegador es solo orientativo. La decisión final y la instalación se ejecutan en el agente del propio dispositivo. No se descargan modelos grandes sin pulsar el botón de instalación.

## Vincular GENESIS NODE para Android con AutoLink 2.0

Arranca la centralita con la configuración HTTPS existente:

```bash
docker compose -f docker-compose.yml -f docker-compose.https.yml up -d --build
```

El servicio de descubrimiento usa la red del anfitrión Linux. El teléfono y
la centralita deben estar en la misma LAN IPv4 con difusión UDP al puerto
38421. El teléfono también necesita acceso al puerto HTTPS de la centralita
(8443 por defecto). Conserva el certificado instalado en
`certificates/server.crt` y la configuración actual de MASTER.

1. Abre GENESIS NODE y pulsa **Conectar**.
2. En MASTER abre **Nodos → Aprobar nuevos nodos**. Comprueba el código de ocho
   cifras en ambos dispositivos antes de pulsar **El código coincide**.
3. NODE aparece en la topología y vuelve a conectarse al abrir la aplicación,
   incluso si cambia la IP de la centralita. Mientras NODE está abierto,
   envía señales de presencia; tras 90 segundos sin ellas aparece desconectado.

Cada vinculación crea una credencial propia para la presencia del dispositivo.
Android la guarda cifrada con Android Keystore y la centralita conserva su
hash. Los motores Android siguen funcionando localmente. Los agentes de
producción conservan su propio registro y reciben las tareas distribuidas.

MASTER puede revocar el acceso desde la ficha del nodo. Para volver a
vincularlo o para cambiar de certificado, selecciona **Conectar → Olvidar
vinculación** y repite la aprobación. Tras renovar el certificado, reinicia
`portal_https` y `autolink_discovery`.

### Primera conexión de GENESIS MASTER

1. Arranca `maestro`, `portal_https` y `autolink_discovery` con los mismos
   archivos Compose indicados arriba. Abre el panel web de Kali e inicia sesión
   con el token de la centralita.
2. En la app MASTER, pulsa **Conectar**. El móvil descubre la centralita y
   muestra un código de ocho cifras.
3. En Kali abre **Dispositivos y autorizaciones → Vincular GENESIS MASTER**.
   Selecciona la solicitud del móvil, introduce el código que muestra el
   dispositivo y confirma **Conceder rol MASTER**.

MASTER recibe su credencial individual por HTTPS y la guarda cifrada con
Android Keystore. Se reconecta automáticamente, aunque cambie la IP. Puedes
revocar el acceso desde **Dispositivos y autorizaciones**. Las instalaciones
anteriores que ya tengan una URL y un token guardados siguen usando esos datos.

### NEURAL LIVE NETWORK y SYNAPSE LIVE

Actualiza la centralita y su portal HTTPS con los servicios Compose indicados
arriba. En MASTER, abre **Nodos** tras vincularlo con AutoLink. Una instalación
anterior puede usar **Ajustes → Conectar con AutoLink** sin borrar los datos
guardados. SYNAPSE utiliza un WebSocket cifrado con el mismo certificado y
credencial autorizados en la vinculación.

Para que los agentes Python también transfieran por HTTPS, configura su URL
base como `https://<centralita>:8443/agent` y usa un certificado válido para
esa dirección. Si la CA es privada, configura `REQUESTS_CA_BUNDLE` con su
certificado. La autorización del agente y las URLs anteriores siguen siendo
válidas. Los agentes actualizados identifican la tarea y su registro al
descargar archivos, de modo que SYNAPSE puede atribuir la ruta.

El mapa coloca el pulso según el cociente entre bytes observados y bytes
totales. Si falta el total, el flujo aparece en la lista de transferencias
hasta que se conoce su tamaño. Las descargas miden bytes enviados al
transporte HTTP, no una confirmación de persistencia en el dispositivo.
Las copias de disco realmente realizadas se muestran como **Copia local**.
El procesamiento y las señales de presencia se registran aparte. Un rango
HTTP simple muestra los bytes del rango. Las respuestas multipartes siguen
disponibles y quedan fuera de la visualización del progreso.

Los sensores que el sistema no expone muestran **No disponible**. El historial
de transferencias y etapas es acotado y se recupera al volver a abrir el mapa.

## Distribución según recursos

Los agentes intercambian órdenes y resultados mediante la centralita. Cada
nodo anuncia sus herramientas y los departamentos aprobados. Para decidir
entre nodos compatibles, la cola compara RAM disponible, núcleos, carga y
trabajos activos. Las tareas audiovisuales también requieren espacio libre
cuando el nodo informa de esa medida. Una asignación manual respeta las
mismas comprobaciones de motor y recursos.

El agente Python ejecuta una tarea a la vez. Limita los hilos de FFmpeg
y del Ollama local a la mitad de los núcleos disponibles, con un mínimo
de uno y un máximo predeterminado de cuatro. Puedes ajustar el límite con
`NODE_WORK_THREADS` sin exceder los núcleos disponibles del proceso.
Un Ollama remoto mantiene su propia configuración de hilos. En Android
siguen activos la comprobación térmica y el límite de una tarea simultánea.
Para PS4 se usa el agente Python si la consola ya ejecuta Linux compatible.
