# GÉNESIS Center

## Compilación, firma y actualización

El workflow **GENESIS Center validation and APKs** comprueba el backend y
genera un ZIP por aplicación. Cada ZIP incluye el APK de diagnóstico, el
candidato sin firmar y SHA-256. El flujo de EVOLUTION genera candidatos
versionados mediante etiquetas estables. El workflow de esta rama es de
validación y no consume claves de producción.

Los identificadores son `com.fabrica.masterstudio` (MASTER) y
`com.fabrica.genesisnode` (NODE). Antes de actualizar un móvil físico, consulta
el paquete instalado y compara ambos APK usando Android SDK Build Tools:

```bash
pkg=com.fabrica.masterstudio
installed_path=$(adb shell pm path "$pkg" | sed -n 's/^package://p' | head -n 1 | tr -d '\r')
adb pull "$installed_path" installed.apk
apksigner verify --verbose --print-certs installed.apk
apksigner verify --verbose --print-certs genesis-master-signed.apk
aapt dump badging installed.apk | head -n 1
aapt dump badging genesis-master-signed.apk | head -n 1
```

Para NODE usa su identificador y nombre de APK. Comprueba el identificador,
la huella SHA-256 del firmante y un código de versión superior antes de publicar
o autorizar una actualización. Firma en Kali con la misma clave original.
Sigue [EVOLUTION](EVOLUTION.md) y el
[procedimiento de claves locales](EVOLUTION_KALI_KEYS.md) para versionar, firmar
y publicar el paquete verificable. EVOLUTION valida manifiesto, paquete y
compatibilidad con la aplicación instalada antes de abrir el instalador Android.

Si falta la clave original, conserva la instalación y la base de CENTRAL.
Android bloquea un APK con firmante distinto para el mismo paquete. La
migración requiere un paquete separado y nueva autorización AutoLink. Mantén
ambas instalaciones durante una transición y conserva en CENTRAL los
resultados, asignaciones y auditoría. La exportación de datos locales de la
aplicación antigua, así como la importación segura entre paquetes, sigue
pendiente. Los secretos de Android Keystore permanecen ligados a la instalación.

## Producción supervisada

En trabajo audiovisual distribuido, guion, audio y recursos requieren aprobación
por defecto antes del render. La petición inicial puede elegir el flujo automático
con `require_master_review: false`. Si MASTER rechaza un resultado revisado,
ese flujo termina con el motivo registrado. Revisar resultados de textos y de
motores Android compatibles crea una tarea nueva dirigida al mismo nodo, conserva
el historial y sigue requiriendo decisión humana para la versión revisada. Audio,
recursos y render necesitan una nueva orden explícita cuando cambian sus parámetros.

MASTER abre con un mapa interactivo de nodos conectados. Toca un nodo para ver
sus tareas, o el encabezado para abrir los módulos. El mapa consulta las tareas
del nodo seleccionado por HTTPS. MASTER verifica tamaño y
SHA-256 de los archivos de previsualización. El historial de memoria se mantiene
por nodo y tipo de trabajo. Los agentes Linux de texto reciben hasta tres
lecciones como contexto para su motor local. MASTER puede editar o eliminar
lecciones por la API; las decisiones originales permanecen en la auditoría.

SYNAPSE COUNCIL ejecuta revisiones internas de texto en agentes Linux de guion con
identidad SENTINEL activa. Excluye al autor original y registra una asignación por
revisor. Para recomendar un dictamen hacen falta al menos dos revisiones válidas,
unanimidad y todas las evaluaciones asignadas. Esta revisión comprueba estructura
y marcadores pendientes. La similitud semántica con el encargo, revisión
audiovisual y los modos de proveedor local, externo o combinado siguen pendientes.

Las propuestas de recompensa se limitan al responsable del resultado aprobado y
no conceden permisos. La solicitud iniciada por el agente, la valoración de costes
y el flujo de autorización de capacidades siguen pendientes.

## Alcance de validación

El flujo de revisión se prueba con registros temporales y rutas autenticadas. En
dispositivos físicos quedan pendientes la compatibilidad de firma con cada APK
instalado, la reproducción multimedia y la actualización conservando los datos.
El aviso en segundo plano, la recuperación de una espera de aprobación después
de reiniciar CENTRAL, las integraciones autorizadas de YouTube y TikTok, y el
render audiovisual completo en una red física quedan pendientes.

## GÉNESIS MASTER STUDIO (`/studio`)

Panel del cerebro máster (Packard Bell). Abre `http://<máster>:8000/studio` e introduce el token MASTER.
Muestra el proyecto actual (`shorts_workflows`), el flujo por etapas, los nodos del clúster alrededor del
cerebro (Poco, Realme, OPPO, Xiaomi, Lenovo T10, PS4 y HP 620; los no registrados salen como «Sin conectar»),
el vídeo final con su tira de fotogramas, el detalle del nodo, recursos medidos y tráfico Synapse.
Datos: `GET /api/studio/overview`, consultado cada 4 s (16 s con la pestaña oculta). Lo que no se mide se
muestra como «—»: nunca se inventan cifras. Las etapas «Animación» no existen en la fábrica actual.
