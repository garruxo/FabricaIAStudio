# MASTER STUDIO AI para Android

Aplicación Android nativa ligera que abre el panel central que sirve el PC Linux.

## Uso

1. Instala el APK debug generado por GitHub Actions.
2. El móvil y el servidor deben estar conectados a la misma Wi-Fi.
3. En la primera apertura, introduce la dirección del PC, por ejemplo http://192.168.1.20:8080.
4. El panel solicitará el token MASTER_API_TOKEN configurado en el servidor.

La aplicación guarda la dirección del servidor en el almacenamiento privado de Android. No contiene modelos de IA ni procesa vídeos: todo el trabajo se ejecuta en el PC central.

## Compilación local

Requiere JDK 17, Android SDK 35 y Gradle 8.7.

~~~bash
gradle --no-daemon :app:assembleDebug
~~~

APK: app/build/outputs/apk/debug/app-debug.apk

El APK de depuración es para pruebas e instalación manual. Para distribuirlo públicamente habrá que generar una versión release firmada con una clave privada propia.

## Publicar una actualización MASTER

El flujo `GENESIS MASTER signed release` se ejecuta a partir de una etiqueta
`genesis-master-vMAJOR.MINOR.PATCH` de la rama `feature/genesis-kali-neural`.
Por ejemplo, `genesis-master-v3.0.0` produce `versionCode=3000000`.
Solo etiqueta el commit que hayas aprobado para distribución.

Antes de publicar, inventaría el `versionCode` y la huella SHA-256 del certificado
del MASTER instalado en el POCO. El procedimiento de extracción está en
[aprovisionamiento y firma en Kali](../fabrica-shorts/EVOLUTION_KALI_KEYS.md).
Usa el almacén original cuya entrada privada coincida con esa huella. Si falta,
conserva la instalación del dispositivo y deja pendiente la publicación compatible.

Configura el entorno de GitHub Actions `genesis-master-release`, con revisores
obligatorios si el plan de GitHub lo permite. Añade estos valores en sus ajustes:

| Tipo | Nombre | Contenido |
| --- | --- | --- |
| Secret | `GENESIS_MASTER_KEYSTORE_B64` | Almacén original codificado en base64 |
| Secret | `GENESIS_MASTER_STORE_PASSWORD` | Contraseña del almacén original |
| Secret | `GENESIS_MASTER_KEY_ALIAS` | Alias de la clave de firma original |
| Secret | `GENESIS_MASTER_KEY_PASSWORD` | Contraseña de esa clave |
| Variable | `GENESIS_MASTER_INSTALLED_CERT_SHA256` | SHA-256 del certificado instalado, 64 caracteres hexadecimales sin separadores |
| Variable | `GENESIS_MASTER_INSTALLED_VERSION_CODE` | El mayor código de versión instalado que se pretende actualizar |
| Variable | `GENESIS_EVOLUTION_PUBLIC_PEM` | Clave **pública** del EVOLUTION de Kali ya en uso, si el repositorio no la incluye |

No uses una clave de depuración de Actions para una actualización. El flujo
ejecuta las pruebas del backend y Android, verifica el certificado y el
paquete `com.fabrica.masterstudio`, y publica el APK, `SHA256SUMS` y el informe
del firmante en Releases. MASTER muestra las novedades en **Buscar actualizaciones**.
La descarga debe pasar la comprobación SHA-256 y coincidir con la firma de la
app instalada antes de que se ofrezca abrir el instalador de Android.
El flujo de actualizaciones autorizadas desde Kali sigue accesible en Ajustes.
