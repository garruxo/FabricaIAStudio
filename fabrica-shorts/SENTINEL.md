# GENESIS SENTINEL IMMUNE SYSTEM

## Alcance del perímetro

El archivo `docker-compose.sentinel.yml` activa la aplicación estricta.
La instalación anterior conserva su configuración hasta aplicar ese archivo.
En modo estricto, los agentes Linux solo entran por el portal HTTPS, con una
identidad individual revocable, caducidad de 1 a 90 días y un departamento
fijado en el alta. Una segunda asignación en el panel no amplía esa identidad.
Android NODE conserva la credencial de AutoLink, pero necesita un alta
SENTINEL separada y solo trabaja en su departamento autorizado.

MASTER conserva sus rutas de lectura y producción habituales mediante
AutoLink. La administración de credenciales requiere el operador de Kali.
SENTINEL se administra por consola local. Los agentes no tienen rutas
para emitir credenciales, editar la política ni aprobar actualizaciones.
La aprobación de EVOLUTION sigue siendo del operador y su verificación
criptográfica permanece en cada cliente.

La API comprueba identidad, departamento, tarea, asignación e intento.
Solo se entregan entradas que la orden referencia expresamente. Un cruce
de departamento exige una autorización local para **ese archivo y esa
tarea**. Resultados de otros intentos y archivos que pierden su integridad se
rechazan. Las subidas se limitan a formatos esperados, tamaño y comprobaciones
estructurales básicas. Son comprobaciones de formato, no análisis antimalware.

Cinco denegaciones atribuibles a una identidad en cinco minutos provocan
cuarentena. Se rechazan solicitudes posteriores y se liberan tareas en curso
con intentos disponibles. Una orden fijada a un destino concreto conserva
esa restricción. Revocar un Android también revoca la credencial de AutoLink.
Tras una cuarentena, Android necesita una nueva vinculación y Linux una
credencial nueva. El historial de incidentes y los estados de aislamiento
se publican en SYNAPSE LIVE y aparecen en Neural Core. Los APK existentes
siguen mostrando al nodo aislado como desconectado. No se modificaron.

## Despliegue por etapas

1. Trabaja primero en una copia de ensayo. Conserva el nombre del proyecto
   Compose, `.env`, `certificates/`, `salida/` y el volumen de Redis. Sigue
   la [guía de actualización de Kali](UPGRADE_KALI_NEURAL.md). Toma una copia
   coherente durante una ventana de mantenimiento. Guarda fuera del repo
   las claves de producción y la CA de agentes. La imagen excluye los
   certificados y secretos locales del contexto de construcción.
2. En la instalación anterior registra los agentes que se migrarán, anota
   sus IDs y asigna los departamentos. Para una máquina Linux con varios
   departamentos usa una instancia y una identidad por departamento, cada
   una con su usuario, directorio y credenciales. Para nuevos agentes utiliza
   `python sentinel_admin.py register-linux NOMBRE --department script` y
   configura el ID devuelto en el agente como `NODE_ID`.
   El ingreso estricto no acepta autorregistro Linux.
3. En Kali crea los archivos de Redis y del proxy en la ruta local ignorada
   por Git. Configura los UID/GID del override según los dueños reales de
   las rutas existentes. Da acceso de lectura solo al servicio pertinente.
   No uses permisos públicos para llaves ni secretos. Crea el PEM público de
   EVOLUTION mediante el [procedimiento local](EVOLUTION_KALI_KEYS.md) si aún
   no existe. No reemplaces el certificado TLS instalado.

   ```bash
   cd /ruta/a/FabricaIAStudio/fabrica-shorts
   umask 077
   install -d -m 700 sentinel-secrets
   test ! -e sentinel-secrets/redis-password && openssl rand -hex 32 > sentinel-secrets/redis-password
   test ! -e sentinel-secrets/proxy-secret && openssl rand -hex 32 > sentinel-secrets/proxy-secret
   test ! -e sentinel-secrets/redis.conf && {
     printf '%s\n' 'dir /data' 'appendonly yes' 'protected-mode yes' 'bind 0.0.0.0'
     printf 'requirepass %s\n' "$(cat sentinel-secrets/redis-password)"
   } > sentinel-secrets/redis.conf
   ```

   Añade `GENESIS_SENTINEL_REDIS_URL=redis://:<contraseña-local>@redis:6379/0`
   a tu `.env` protegido, sin imprimir la contraseña en pantalla. El servicio
   Redis debe poder leer `redis.conf` y `redis-password`, y el portal debe poder
   leer `proxy-secret`. Confirma la propiedad del volumen `/data` antes de
   iniciar Redis con el UID sin privilegios del override. Con SELinux, aplica
   también los contextos apropiados. La base no se publica como puerto de host.
4. Usa el [ejemplo Nginx](deploy/sentinel/nginx-agent.example.conf) para agentes
   Linux. Configura una **CA exclusiva de clientes**, certificados individuales
   y `GENESIS_SENTINEL_REQUIRE_MTLS=1`. Usa un nombre que coincida con el
   certificado HTTPS real al hablar con el portal. El archivo de cabecera de
   Nginx debe copiar el secreto local compartido. Nginx sobrescribe ambas
   cabeceras de afirmación, valida al cliente y verifica el TLS del portal.
   Comprueba la configuración con `sudo nginx -t` antes de recargar. NODE y
   MASTER siguen en el portal AutoLink de Android, separado del ingreso mTLS.

   ```bash
   sudo install -d -m 755 /etc/genesis
   sudo sh -c 'umask 077; p=$(cat "$1"); printf "proxy_set_header X-Genesis-Proxy \"%s\";\n" "$p" > /etc/genesis/sentinel-proxy-header.conf' sh \
     "$PWD/sentinel-secrets/proxy-secret"
   openssl x509 -in /ruta/al/certificado-del-agente.pem -noout -serial
   ```

5. Aprovisiona identidades desde la consola local apuntando al directorio
   **existente** de datos. En el caso de Linux, pasa el número de serie
   hexadecimal del certificado. Copia el token por un canal de administración
   al archivo de entorno del servicio, como `MASTER_API_TOKEN`. Configura
   `MASTER_API_URL=https://<ingreso-mTLS>:9443/agent`,
   `GENESIS_CLIENT_CERT`, `GENESIS_CLIENT_KEY` y `REQUESTS_CA_BUNDLE`. EVOLUTION
   puede usar el mismo certificado y token mediante `client_cert`,
   `client_key` y la credencial de su entorno local. En Android, aprueba primero
   AutoLink en Kali, asigna el departamento y después ejecuta el alta local.

   ```bash
   export SALIDA_DIR="$PWD/salida"
   python sentinel_admin.py enroll ID_LINUX --department script --serial SERIE_HEX \
     --days 30 --credential-file /ruta/privada/agente-script.token
   python sentinel_admin.py enroll ID_ANDROID --department audio --days 30
   ```

   Ejecuta la CLI con el intérprete del servicio o un entorno con los
   requisitos instalados. Las reemisiones Linux usan un archivo nuevo,
   para que no se sobrescriba una credencial por error. Después de verificar
   el servicio, retira la copia anterior del token.
6. Valida y aplica Compose durante la ventana prevista, sin activar el
   perfil `legacy-local`. Su despliegue anterior no tiene las garantías de
   aislamiento de los agentes estrictos. Si ya hay workers heredados activos,
   deténlos con su perfil antes de abrir el perímetro. No borres volúmenes.

   ```bash
   docker compose -f docker-compose.yml -f docker-compose.https.yml \
     -f docker-compose.sentinel.yml config --quiet
   docker compose -f docker-compose.yml -f docker-compose.https.yml \
     -f docker-compose.sentinel.yml up -d --build
   ```

7. Aplica aislamiento de clientes en Wi-Fi o VLAN privadas en el switch
   además del [ejemplo de filtrado](deploy/sentinel/router-nft.example.nft)
   para un router dedicado. Adapta interfaces e IP real y prueba primero
   con `nft -c -f <archivo-local>`. El firewall del router no controla dos
   equipos en el mismo segmento de capa 2. Abre al agente solo el destino y
   puerto asignados. Para Linux puedes usar [la unidad systemd](deploy/sentinel/agent@.service)
   y añadir `IPAddressAllow=<IP-CENTRAL>/32` en el drop-in del servicio. No
   concedas acceso al socket Docker, permisos de host ni dispositivos físicos
   por defecto. Un motor en otro servicio, como Ollama, necesita su propia
   política. Si varios departamentos comparten host, usa red aislada por
   instancia o máquinas separadas. Un usuario distinto en el mismo host no
   basta para segmentar la red. En PS4 aplica esto únicamente a Linux en
   espacio de usuario. Android usa su sandbox y los controles de la red.

## Cuarentena, auditoría y recuperación

```bash
export SALIDA_DIR="$PWD/salida"
python sentinel_admin.py revoke ID_NODO
python sentinel_admin.py grant-file ID_TAREA_EN_COLA ID_ARCHIVO_VERIFICADO
umask 077
BKP="/ruta/privada/sentinel-$(date -u +%Y%m%dT%H%M%SZ).sqlite3"
python sentinel_admin.py snapshot "$BKP" > "$BKP.anchor.json"
sha256sum "$BKP" "$BKP.anchor.json" > "$BKP.sha256"
python sentinel_admin.py verify "$BKP"
```

Guarda la copia, su suma y el ancla fuera del servidor, con acceso restringido.
Una cadena de hashes sola no protege frente a un administrador que reescriba
la base entera. Firma el ancla y las sumas fuera del host con una clave
dedicada a auditoría, distinta de las claves de EVOLUTION, Android y TLS.
Comprueba la firma y las sumas antes de restaurar. Esa copia SQLite no
incluye artefactos, modelos, certificados ni Redis. Respalda esos datos por
separado. Ensaya la restauración en otra ruta, repite la verificación y
comprueba las revocaciones antes de reabrir el acceso. Una copia antigua
puede preceder una revocación, por lo que hay que aplicar de nuevo las
bajas posteriores o reemitir credenciales antes de ponerla en servicio.

## Límites operativos

El punto de control de peticiones reside en el portal y comparte la base
SQLite del coordinador para aplicar las transiciones atómicas. La consola
de seguridad y el proxy son procesos separados, pero una toma de control
del portal, del host o del operador no se contiene mediante esta política.
La cuarentena corta accesos nuevos y libera las tareas reasignables.
La autorización del archivo se comprueba al abrir la descarga. El servidor
no revalida cada bloque ni corta el flujo al cambiar el estado del nodo.
El laboratorio confirmó que, tras entregar el primer bloque, una descarga
ya abierta pudo entregar todo el resto del archivo y quedó registrada como
completa, mientras otra solicitud del mismo nodo recibió HTTP 403. El riesgo
residual incluye todos los bytes restantes de cada respuesta ya autorizada,
además de los datos previamente recibidos. Reasignar una tarea no cierra
esas conexiones. Si un incidente exige detenerlas, el operador debe
interrumpir las conexiones activas desde el ingreso o aislar al equipo
en la red.
Los modelos reciben material no confiable como datos y resultados acotados.
Esto reduce la capacidad de ejecutar acciones y no demuestra que un modelo
ignore todas las instrucciones incrustadas. Usa revisión humana para
promover resultados y aislamiento de red para limitar acciones externas.

Consulta el [informe de laboratorio](SENTINEL_AUDIT.md) para reproducir los controles verificados.
