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


La compilación automatizada del APK se ejecuta en el flujo de GitHub Actions del repositorio.
