# MASTER STUDIO AI

**Centralita local para coordinar departamentos de inteligencia artificial.**

El PC Linux es el nodo principal: ejecuta Ollama, Redis/Celery, los trabajadores, el almacenamiento y la producción. El móvil Android se conecta por la red local y funciona como panel de control; no procesa los vídeos.

## Arquitectura

- **Servidor central (PC Linux):** FastAPI, Ollama, Redis y trabajadores Celery.
- **Aplicación móvil:** PWA instalable desde el navegador Android. Se sirve desde el propio servidor.
- **Conexión:** LAN/Wi-Fi. La API se protege con un token configurado por el usuario.
- **Primer departamento operativo:** Fábrica Shorts IA.
- **Departamentos previstos:** cine, guiones, imagen y audio. Se muestran como módulos preparados, todavía no son motores de producción independientes.

## Inicio rápido

~~~bash
cd fabrica-shorts
cp .env.example .env
~~~

Edita .env y configura un token largo:

~~~bash
openssl rand -hex 32
~~~

Copia el resultado en MASTER_API_TOKEN. Configura también PEXELS_API_KEY para la producción de vídeos y comprueba que Ollama está instalado y responde en el PC.

~~~bash
ollama pull qwen2.5:7b
docker compose up -d --build
docker compose ps
~~~

Abre el panel desde el PC en http://127.0.0.1:8080. Desde un móvil conectado a la misma Wi-Fi, abre http://IP_LOCAL_DEL_PC:8080, introduce el mismo token y usa la opción **Instalar app** del navegador si está disponible.

Para conocer la IP local del PC en Linux:

~~~bash
hostname -I
~~~

## Seguridad

- Mantén el servidor dentro de una red privada y de confianza.
- Cambia el token de ejemplo antes de arrancar.
- No compartas el token ni lo subas al repositorio.
- No expongas directamente el puerto 8080 ni Redis a Internet.
- Para acceso remoto futuro, añade VPN, HTTPS y controles de acceso adicionales.

## Documentación

- [Instalación y uso de la centralita y la PWA](./fabrica-shorts/README.md)
- [Código de la API central](./fabrica-shorts/maestro.py)
- [Interfaz móvil](./fabrica-shorts/static/)

## Alcance actual

La PWA permite conectarse al servidor, consultar el estado de la centralita, ver departamentos, enviar temas a Fábrica Shorts IA, seguir trabajos y descargar MP4 terminados. Los departamentos adicionales son una estructura preparada para futuras integraciones. La PWA es instalable desde Android; no es todavía un APK nativo.

## Artefactos

GitHub Actions valida la sintaxis y las pruebas, construye la imagen Docker y empaqueta el proyecto ZIP como artefacto descargable.
