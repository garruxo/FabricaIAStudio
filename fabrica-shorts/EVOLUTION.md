# GENESIS EVOLUTION

EVOLUTION utiliza el panel **Neural Core → EVOLUTION** y el portal HTTPS de
CENTRAL. Descubre componentes al comprobar su versión con una credencial
autorizada. Cada entrada tiene sistema operativo, arquitectura, versión
instalada, versión estable compatible, modo, estado, progreso e historial.
SYNAPSE mide las descargas de GitHub y las entregas del portal con sus bytes
reales. La caché verificada se reutiliza sin generar tráfico artificial.

## Publicar una versión estable

1. Crea y guarda fuera de Git la clave privada RSA de publicación. Distribuye
   su clave pública por un canal de confianza. El primer APK estable instala
   esa clave pública en MASTER y NODE. En CENTRAL guárdala como
   `certificates/evolution-public.pem`. En Linux configura `public_key`
   con esa misma clave en un archivo protegido. Verifica su huella al
   aprovisionar cada entorno.
2. En GitHub crea el entorno protegido `genesis-stable` y configura
   `EVOLUTION_MANIFEST_PRIVATE_KEY`. Para APK configura también
   `EVOLUTION_ANDROID_KEYSTORE_B64`, `EVOLUTION_ANDROID_KEY_ALIAS`,
   `EVOLUTION_ANDROID_STORE_PASSWORD` y `EVOLUTION_ANDROID_KEY_PASSWORD`.
   Usa siempre la misma clave de firma de Android o el procedimiento oficial
   de rotación. Los APK de depuración tienen una firma distinta y no pueden
   convertirse en instalaciones estables conservando sus datos.
3. En una revisión validada de `feature/genesis-2.0`, crea y sube una etiqueta
   nueva `vMAJOR.MINOR.PATCH`. Esto inicia **GENESIS EVOLUTION stable release**
   sin depender de que el workflow esté en `main`. El número de compilación
   es `MAJOR × 1000000 + MINOR × 1000 + PATCH`. Para publicar únicamente ciertos
   componentes, usa un tag anotado cuyo asunto sea, por ejemplo,
   `components: node` o `components: central production`. Una vez habilitado
   GitHub para despacho manual del workflow, también se puede elegir un tag
   existente, el número de compilación y los componentes desde Actions.
4. Actions prueba el backend, compila los APK seleccionados, verifica sus
   firmas, empaqueta el código Linux, firma el manifiesto con SHA-256/RSA
   y publica GitHub Release. La firma incluye el commit, componente, plataforma,
   tamaño, huella y número de compilación. CENTRAL rechaza cambios de contenido
   para un tag ya registrado y los clientes rechazan instalar versiones anteriores
   por el canal normal de actualización.
5. CENTRAL consulta las Releases públicas recientes aproximadamente cada
   hora. También se puede pulsar **Consultar GitHub Releases**. Configura
   `GENESIS_EVOLUTION_REPOSITORY` para otra fuente GitHub pública de confianza.
   Una publicación independiente de NODE no reemplaza el catálogo previo de
   CENTRAL o de los agentes.

Si se pierde o se rota la clave del manifiesto, aprovisiona la clave nueva
por un canal de confianza antes de seguir publicando. Cambiar la clave pública
de un dispositivo es una operación de administración, separada del canal normal.

## Modos y mantenimiento

- **Manual**. El operador autoriza el paquete y el usuario o administrador
  inicia la descarga desde Android o ejecuta el cliente Linux con `--apply`.
- **Supervisada**. Una aprobación central habilita al cliente para preparar
  el paquete en su siguiente comprobación.
- **Automática**. El cliente prepara una actualización estable y compatible
  sin aprobación por versión. Android sigue mostrando el instalador del
  sistema y requiere confirmación del usuario.

Al solicitar el paquete, CENTRAL consulta las tareas en ejecución y reserva
el dispositivo frente a asignaciones nuevas. CENTRAL y producción requieren
drenar los flujos distribuidos, pausar la cola y confirmar que Celery no tenga
trabajo activo, reservado, programado o en espera. Pausa también cualquier
publicador externo que no pase por esta API. Mientras exista una reserva
global, la cola no puede reanudarse desde GENESIS.

Un paquete descargado no se considera instalado. Android confirma su versión
en la siguiente conexión posterior al arranque. Linux exige que la comprobación
de salud configurada termine correctamente. El operador puede cancelar una
actualización antes de aplicar. Si falla tras empezar a aplicar, conserva la
reserva hasta completar la recuperación local.

## Aprovisionamiento Linux, PS4, CENTRAL y producción

Usa un cliente independiente por componente. Para Linux y PS4 con Linux,
registra el agente por HTTPS con su credencial **worker individual**. Su
primera alta asocia la credencial con la identidad del agente. Si el agente
ya estaba registrado, conserva su ID y enlázalo mediante
`POST /api/evolution/bindings` con token de operador y el JSON
`{"credential_id":"ID de la credencial","node_id":"ID existente del agente"}`.
El token compartido anterior sigue siendo compatible con la cola, mientras
que EVOLUTION requiere la credencial individual para distribuir paquetes.
CENTRAL y producción usan un supervisor local con token de operador y los
identificadores `central` y `production`, respectivamente.

Prepara un directorio dedicado con un enlace `current` apuntando a la versión
actual. Cada servicio debe iniciarse desde `current`. Guarda configuración,
identidad, certificados, datos, modelos, entorno virtual y salidas fuera del
árbol de versiones y usa esas rutas persistentes en el servicio. En Compose,
mantén el nombre del proyecto y las rutas de volúmenes. Configura cada
servicio para construir desde su propia ruta `current` cuando deba actualizarse
de forma independiente. La primera adopción de este esquema requiere planificar
la ubicación de los datos existentes. Consulta también
[la actualización de Kali](UPGRADE_KALI_NEURAL.md).

Ejemplo del archivo local, con rutas y unidades propias de la instalación:

```json
{
  "url": "https://centralita.lan:8443",
  "ca": "/etc/genesis/ca.pem",
  "public_key": "/etc/genesis/evolution-public.pem",
  "root": "/srv/genesis/linux-agent",
  "component": "linux-agent",
  "device": "ID persistente del agente",
  "installed_build": 4,
  "backup": ["/etc/genesis/node.env", "/var/lib/genesis/node-id"],
  "idle": ["/usr/local/libexec/genesis-node-idle"],
  "quiesce": ["systemctl", "stop", "genesis-node"],
  "restart": ["systemctl", "start", "genesis-node"],
  "health": ["/usr/local/libexec/genesis-node-health"]
}
```

Los comandos se aprovisionan localmente y nunca se leen del manifiesto. El
comando `idle` debe fallar si no puede confirmar reposo. El comando `health`
debe verificar el proceso, su conectividad y la versión en ejecución. Para
servicios que usan Celery, adapta `evolution_guard.py --workers …` a los
nombres y colas reales. Usa `--workers none` solo en instalaciones que no
ejecuten producción Celery. Toma también una copia de Redis con el mecanismo
del volumen o del servicio cuando corresponda.

Ejecuta `python evolution_client.py --config /etc/genesis/evolution.json`
desde un servicio o temporizador local con
`GENESIS_EVOLUTION_TOKEN` en un archivo de entorno protegido. En el modo
manual añade `--apply` tras autorizar el paquete en el panel. El cliente
valida la firma y la huella, copia los datos configurados con permisos
privados, prepara una versión separada y cambia `current` de forma atómica.
Si la comprobación de salud falla, vuelve a la versión anterior y verifica
que arranque. Tras una interrupción recupera el registro local en la
siguiente ejecución. Las copias quedan en `backups/`. El rollback habitual
preserva los datos compartidos. Restaura una copia en una ventana de
mantenimiento solo si hubo cambios de datos incompatibles, guardando antes
el estado actual.

## Android

En MASTER abre **Ajustes → EVOLUTION** y en NODE usa **EVOLUTION** junto
a la conexión. La descarga prepara un archivo privado. El cliente verifica
la firma del manifiesto, la huella, el identificador de app, el número de
compilación y el certificado del APK instalado antes de abrir el instalador.
Con una actualización compatible firmada por la misma clave, Android
conserva el almacenamiento privado, las preferencias y Android Keystore.
EVOLUTION no exporta claves privadas de Keystore. Para recuperar un APK
problemático publica una corrección con número superior y la misma firma.
Si Android cancela la instalación, confirma la cancelación en EVOLUTION
antes de volver a aceptar tareas. Los respaldos del dispositivo dependen
de las opciones del propio sistema y de la app.

Las pruebas de integración cubren validación criptográfica, compatibilidad,
bloqueo durante tareas, entrega real de bytes, registro en SYNAPSE y
rollback Linux con comprobación de salud. La publicación y el despliegue
en hardware real necesitan las claves y los servicios del operador.
