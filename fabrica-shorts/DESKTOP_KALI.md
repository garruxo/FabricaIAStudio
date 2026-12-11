# MASTER STUDIO AI en Kali

El mapa **RED NEURONAL GÉNESIS** se dibuja en un Canvas de Tkinter dentro
del estudio. Entra por el menú lateral o pulsa **ABRIR MAPA DE NODOS**
desde el centro de control. Usa la rueda para ampliar, arrastra para
desplazar y haz doble clic para restablecer la vista. Los nodos registrados
sin comunicación reciente siguen visibles, sin un enlace activo. Las
conexiones representan comunicación con CENTRAL, no tráfico directo
entre dispositivos. Las métricas se muestran cuando el agente las publica.

**SOLICITUDES PENDIENTES** se consulta cada cinco segundos y el contador
está disponible desde cualquier sección. Revisa la identidad y escribe
el código que muestra el dispositivo. Para MASTER se solicita además la
confirmación explícita del rol. El rechazo está disponible para peticiones
AutoLink 3. La autorización para producir con SENTINEL se mantiene aparte.

## Instalación y acceso directo

Con el cambio incorporado a `feature/genesis-center-hardening`, actualiza
el clon desde la carpeta raíz del repositorio:

```bash
git fetch origin
git switch feature/genesis-center-hardening
git pull --ff-only origin feature/genesis-center-hardening
sudo apt install python3 python3-tk
cd fabrica-shorts
bash scripts/install-desktop-kali.sh
```

El instalador actualiza `~/.local/share/applications/master-studio-ai.desktop`
y `MASTER-STUDIO-AI.desktop` en la carpeta de escritorio configurada. Ambos
ejecutan `scripts/run-desktop.sh`. El centro de control conserva los accesos
web separados para el panel principal y la gestión de tokens.

## Servicios

Configura Docker Engine y Compose v2 una sola vez. Usa una instalación local
rootless o los permisos que el administrador haya concedido a esa cuenta.
El estudio comprueba Docker y, si hace falta, intenta iniciar su unidad
de usuario y luego la de sistema mediante `systemctl --no-ask-password`.
Si no está permitido, informa del fallo y ofrece reintentar en el centro
de control. El estudio no modifica permisos del sistema ni para Docker.

Conserva `certificates/server.crt`, `certificates/server.key`, `.env`,
`salida/` y los volúmenes del proyecto `genesis2`. El puerto HTTP permanece
ligado a `127.0.0.1:18080`; HTTPS usa `10443` y Discovery utiliza UDP
`38421`. La interfaz utiliza el token de operador del contenedor maestro.
No se imprime ni se almacena otro token para el mapa.

Para un despliegue existente de SENTINEL, arranca el estudio con
`GENESIS_DESKTOP_SENTINEL=1` en el entorno del lanzador. Para usar workers
Celery locales en un despliegue compatible, configura
`COMPOSE_PROFILES=legacy-local` en `.env`. Los agentes remotos siguen
administrando sus propias conexiones y se reconectan con la autorización
existente cuando vuelven a estar disponibles.

Si ya hay contenedores de una versión anterior, actualiza sus imágenes
durante una ventana de mantenimiento. Cierra el estudio y confirma que no
haya trabajos activos. Conservar los volúmenes y archivos permite que
CENTRAL vuelva a usar las vinculaciones existentes:

```bash
export API_BIND=127.0.0.1 API_PORT=18080 GENESIS_HTTPS_PORT=10443
docker compose -p genesis2 -f docker-compose.yml -f docker-compose.https.yml build
docker compose -p genesis2 -f docker-compose.yml -f docker-compose.https.yml up -d
```

Incluye también `-f docker-compose.sentinel.yml` si administras ese perfil.
En el arranque diario el estudio conserva cualquier contenedor ya en marcha.
Comprueba la API, la salud de Redis y Compose y la respuesta real de UDP.
Reintenta hasta tres veces por arranque si un contenedor propio termina.
Para un servicio en marcha con fallo de salud, revisa el estado y usa las
acciones de mantenimiento del centro de control cuando la producción lo permita.

Al cerrar, se comprueba la cola distribuida y Celery. Una cola activa o
una comprobación inconclusa requiere confirmación. Puedes cerrar la interfaz
y dejar la infraestructura funcionando. La detención actúa por ID de
contenedor de esta sesión, conserva dependencias de contenedores compartidos
y no detiene Docker, otros proyectos ni nodos remotos. El bloqueo impide
abrir dos gestores bajo la misma cuenta. Las herramientas de administración
externas deben coordinar cambios de Compose con la sesión de escritorio.

## Diagnóstico

```bash
grep '^Exec=' ~/.local/share/applications/master-studio-ai.desktop
docker compose -p genesis2 -f docker-compose.yml -f docker-compose.https.yml ps
curl -fsS http://127.0.0.1:18080/health
```
