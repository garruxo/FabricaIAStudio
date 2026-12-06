# MASTER STUDIO AI — Escritorio independiente para Kali Linux

## Qué cambia

La aplicación se abre directamente con Python/Tkinter. No arranca Docker, Redis, FastAPI ni Ollama al iniciar. Los proyectos y las tareas preparadas se guardan localmente en `~/.local/share/master-studio-ai/studio.db`.

El servidor distribuido queda como servicio opcional dentro de **Centro de control**. Al activarlo, la aplicación ejecuta `docker compose up -d --build` en esta carpeta. Al detenerlo ejecuta `docker compose down`.

## Instalar

Desde la carpeta `fabrica-shorts`:

```bash
sudo apt update
sudo apt install -y python3 python3-tk
bash scripts/install-kali.sh
```

El instalador de compatibilidad `install-kali.sh` ya no sustituye el icono por un acceso directo que abre solo la web de Shorts. Ambos instaladores dejan el acceso directo principal apuntando a la aplicación Tkinter. Si conservas un icono anterior, vuelve a ejecutar el instalador.

Abre **MASTER STUDIO AI** desde el menú de aplicaciones o desde el escritorio.

## Uso independiente

- Resumen: departamentos y accesos de producción.
- Nueva tarea: guarda instrucciones localmente; no se envían a nodos mientras el servidor esté apagado.
- Proyectos: crea y conserva proyectos en la base de datos local.
- Centro de control: inicia/detiene el backend distribuido y abre el mapa web de nodos.

## Servidor distribuido

Para usar nodos Android/PC por Wi-Fi, Docker Engine y Docker Compose deben estar instalados y configurados. Prepara `.env` siguiendo `INSTALL_KALI.md`. Después inicia el servidor desde Centro de control.

La interfaz de escritorio es independiente, pero las operaciones remotas, la cola distribuida y el panel web siguen necesitando la API y Redis del backend existente. Ollama continúa siendo opcional y debe instalarse en nodos adecuados; no es requisito de la aplicación de escritorio.

## Diagnóstico

```bash
python3 desktop_app.py
```

Si Tkinter no está instalado: `sudo apt install -y python3-tk`.
