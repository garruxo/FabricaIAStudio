# Actualizar GENESIS CENTRAL en Kali

Usa el checkout existente de FabricaIAStudio y conserva la misma carpeta de
Compose, nombre de proyecto, configuración HTTPS y certificados. Los comandos
suponen un checkout limpio en la rama `feature/genesis-2.0`.

## Copia previa y despliegue

1. Revisa `git status --short --branch`. Si tienes cambios locales, consérvalos
   en un commit o en una copia antes de actualizar. Apunta la revisión de
   `git rev-parse HEAD`.
2. Detén el proyecto sin borrar los contenedores ni los volúmenes:

   ```bash
   cd fabrica-shorts
   docker compose -f docker-compose.yml -f docker-compose.https.yml stop
   ```

3. Guarda una copia privada de `.env`, `certificates/` y `salida/`. Al estar
   detenidos los servicios puedes copiar SQLite y sus archivos auxiliares de
   forma consistente. Conserva el volumen de Redis. Ejemplo para la instalación
   HTTPS estándar:

   ```bash
   umask 077
   tar -czf "../genesis-previo-$(date +%Y%m%d-%H%M%S).tar.gz" .env certificates salida
   git fetch origin feature/genesis-2.0
   git merge --ff-only FETCH_HEAD
   docker compose -f docker-compose.yml -f docker-compose.https.yml config --quiet
   docker compose -f docker-compose.yml -f docker-compose.https.yml up -d --build
   docker compose -f docker-compose.yml -f docker-compose.https.yml ps
   ```

   Si antes usabas el perfil `legacy-local`, añade `--profile legacy-local`
   a los mismos comandos Compose. Evita `down -v`. Para volver al binario
   anterior, usa la revisión anotada en un checkout separado y apunta al
   mismo proyecto y volumen. Restaura la copia previa solo si lo necesitas y
   después de respaldar el estado nuevo, porque la restauración descarta las
   tareas y autorizaciones creadas desde la copia.

## Puesta en marcha

- Abre `https://<centralita>:8443/neural` con un certificado de confianza y el
  token de operador existente. Si el puerto es distinto, usa el puerto
  configurado. El panel anterior sigue sirviendo el flujo de producción.
- Pulsa **Conectar** en MASTER o NODE. Autoriza la solicitud correspondiente
  en Kali con el código que muestra el móvil. La credencial de cada dispositivo
  queda guardada de forma cifrada en Android.
- En Neural Core, abre la ficha del NODE y asigna sus departamentos. **Audio y
  vídeo** habilita las órdenes de tarjeta PNG, tarjeta MP4 y voz WAV.
  **Guion** habilita texto si el móvil tiene un modelo compatible. El móvil
  debe habilitar **Aceptar tareas de la centralita** y permanecer visible.
- Para publicar MASTER, coloca el APK verificado en
  `salida/installers/genesis-master.apk`, ejecuta
  `sha256sum salida/installers/genesis-master.apk` y guarda el valor en
  `GENESIS_MASTER_SHA256` en `.env`. Recrea el servicio HTTPS con el comando
  de despliegue. NODE requiere una autorización vigente y verifica el hash
  antes de guardar el archivo elegido por el usuario.
- Los agentes Linux, también en una PS4 que ya ejecute Linux, conservan su
  registro y credenciales. Para cifrar el transporte usa
  `MASTER_API_URL=https://<centralita>:8443/agent` y un certificado cuyo
  nombre coincida. Configura `REQUESTS_CA_BUNDLE` si usas una CA privada.

## Alcance de los motores Android

Las tarjetas PNG y MP4 se renderizan en el dispositivo. Para WAV se necesita
una voz española sin conexión instalada. El texto usa un servicio Ollama que
ya esté ejecutándose en el propio dispositivo en `127.0.0.1:11434`. NODE
selecciona el modelo instalado que cabe según la RAM disponible y el espacio
libre. El usuario autoriza cada descarga del catálogo. La primera descarga
puede necesitar Internet, y el modelo instalado se ejecuta en local. NODE no
instala el runtime. El selector es orientativo y Android muestra las métricas
que puede medir, incluida la CPU de la app cuando hay dos muestras. La carga
de GPU y la CPU global no se estiman cuando Android no las expone.

Los APK de CI se firman con una clave de depuración. Para actualizar una app
instalada conservando sus datos, Android exige un APK firmado con la misma
clave que la instalación anterior. Con una firma diferente hace falta una
instalación limpia y una nueva vinculación.
