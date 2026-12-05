# MASTER STUDIO AI

**Centralita local para coordinar departamentos de inteligencia artificial.**

El PC Linux es el nodo principal: ejecuta Ollama, Redis/Celery, los trabajadores, el almacenamiento y la producción. El móvil Android se conecta por la red local y funciona como panel de control; no procesa los vídeos.

## Arquitectura

- **Servidor central (PC Linux):** FastAPI, Ollama, Redis y trabajadores Celery.
- **Aplicación móvil:** PWA móvil servida desde el propio servidor y APK Android nativo que se conecta a él.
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

Abre el panel desde el PC en http://127.0.0.1:8080. Desde un móvil conectado a la misma Wi-Fi, instala el APK del artefacto de GitHub Actions o abre http://IP_LOCAL_DEL_PC:8080 en Chrome. En el APK, introduce esa dirección al iniciar y después el token del servidor.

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

La PWA permite conectarse al servidor, consultar el estado de la centralita, ver departamentos, enviar temas a Fábrica Shorts IA, seguir trabajos y descargar MP4 terminados. Los departamentos adicionales son una estructura preparada para futuras integraciones. El repositorio incluye un proyecto Android nativo y un flujo de GitHub Actions que genera un APK de depuración. La PWA también está disponible desde el navegador; para instalarla como PWA completa por LAN se recomienda configurar HTTPS.

## Artefactos

GitHub Actions valida el backend, construye la imagen Docker, empaqueta el proyecto ZIP y genera el APK Android como artefactos descargables.

## Arquitectura distribuida (rama de desarrollo)

Se está desarrollando el registro de nodos Senior/Junior, asignación automática por capacidades, transferencia de archivos mediante API autenticada y límites de resolución/tamaño para Pexels. Redis sigue privado dentro de Docker. Consulta [guía de nodos](./fabrica-shorts/NODE_SETUP.md) y [contrato de API](./fabrica-shorts/CLUSTER_API.md).

Nota: el flujo actual de creación de Shorts sigue utilizando Celery en el servidor central; la cola distribuida permite delegar tareas especializadas, pero la migración de la cadena integral de producción aún es una fase posterior.
