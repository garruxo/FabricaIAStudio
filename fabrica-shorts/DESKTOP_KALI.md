# MASTER STUDIO AI — instalación en Kali Linux

La aplicación de escritorio se abre con Python/Tkinter. Al abrirla inicia los servicios de GÉNESIS 2.0 mediante Docker Compose, con proyecto aislado `genesis2`. La fábrica antigua `fabrica-shorts` no se modifica.

## Actualizar un clon existente

Desde la carpeta del repositorio (no desde `fabrica-shorts`):

```bash
git fetch origin
git switch feature/genesis-center-hardening
git pull --ff-only origin feature/genesis-center-hardening
cd fabrica-shorts
sudo apt install -y python3 python3-tk
bash scripts/install-desktop-kali.sh
```

El instalador escribe el acceso del menú `~/.local/share/applications/master-studio-ai.desktop` y el acceso de escritorio `MASTER-STUDIO-AI.desktop`. Ambos ejecutan el script local `scripts/run-desktop.sh`, que abre `desktop_app.py`. No abre directamente una URL antigua.

## Requisitos para el servidor

Docker Engine y Docker Compose v2 deben estar instalados, con permisos de Docker para el usuario actual. Los certificados `certificates/server.crt` y `certificates/server.key` deben existir antes de arrancar HTTPS. La aplicación usa los puertos locales `127.0.0.1:18080` (panel web) y `10443` (HTTPS), y conserva la configuración y los datos del proyecto `genesis2`. Comprueba que esos puertos no estén ocupados por otro servicio.

## Tres botones del Centro de control

- Abrir fábrica: `http://127.0.0.1:18080/`
- Abrir mapa de nodos: `http://127.0.0.1:18080/network`
- Gestionar dispositivos y crear tokens: `http://127.0.0.1:18080/#device-management`

El acceso a las API protegidas requiere autenticación. La interfaz se puede abrir sin servidor, pero los tres botones requieren que GÉNESIS esté iniciado.

## Diagnóstico sin modificar servicios

```bash
grep '^Exec=' ~/.local/share/applications/master-studio-ai.desktop
docker compose -p genesis2 -f docker-compose.yml -f docker-compose.https.yml ps
curl -I http://127.0.0.1:18080/
curl -I http://127.0.0.1:18080/network
curl -I http://127.0.0.1:18080/
```

Si el escritorio no arranca, ejecuta `python3 desktop_app.py` desde `fabrica-shorts` para ver el error. Evita cerrar la aplicación durante una producción activa: el cierre detiene los servicios `maestro`, `redis` y `portal_https` del proyecto `genesis2`.
