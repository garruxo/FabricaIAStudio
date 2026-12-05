# Conectar nodos Senior y Junior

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
pip install requests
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
export NODE_ROLE="senior"
export NODE_CAPABILITIES="text,review,metadata,video,render"
export NODE_CAPACITY="4"
python node_agent.py
~~~

Para Junior:

~~~bash
export MASTER_API_URL="http://192.168.1.50:8080"
export MASTER_API_TOKEN="EL_MISMO_TOKEN_DEL_MASTER"
export NODE_NAME="junior-textos-01"
export NODE_ROLE="junior"
export NODE_CAPABILITIES="text,review,metadata"
export NODE_CAPACITY="1"
python node_agent.py
~~~

## Tipos de tarea

- `text`, `review`, `metadata`: Senior o Junior.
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
