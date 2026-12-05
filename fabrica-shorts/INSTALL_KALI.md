# Instalación de MASTER STUDIO AI en Kali Linux

## 1. Aplicación principal (no necesita Docker)

La aplicación de escritorio se inicia de forma independiente. Para instalarla:

```bash
sudo apt update
sudo apt install -y git python3 python3-tk
cd ~
git clone -b feature/master-studio-desktop-independent https://github.com/garruxo/FabricaIAStudio.git
cd ~/FabricaIAStudio/fabrica-shorts
bash scripts/install-kali.sh
```

El instalador antiguo `install-kali.sh` ahora instala el mismo acceso directo del escritorio y ya no lo sustituye por un acceso directo que abre únicamente la web de Shorts. Si ya tenías un icono anterior, vuelve a ejecutar el instalador para actualizarlo.

Después abre **MASTER STUDIO AI** desde el menú de aplicaciones o desde el escritorio. También puedes probarla directamente con:

```bash
python3 desktop_app.py
```

No instala ni inicia Docker, Redis, Ollama o el servidor al abrir la aplicación. Proyectos y tareas preparadas se guardan en `~/.local/share/master-studio-ai/studio.db`.

## 2. Activar el servidor cuando lo necesites

El servidor solo es necesario para conectar móviles y nodos por Wi-Fi y para usar la cola de producción distribuida.

1. Instala Docker Engine y Docker Compose si todavía no están instalados.
2. En la carpeta `fabrica-shorts`, prepara el archivo `.env` siguiendo `INSTALL_KALI.md` o las variables de `.env.example`. Si no existe, la aplicación genera un token privado al pulsar Iniciar servidor.
3. Abre MASTER STUDIO AI.
4. Entra en **Centro de control** y pulsa **Iniciar servidor**.

Para detenerlo, pulsa **Detener servidor**. La aplicación de escritorio seguirá abierta.

## 3. Ollama

Ollama es opcional y no se instala en el Packard Bell como requisito de la centralita. Instálalo en los nodos que tengan recursos suficientes y que vayan a ejecutar modelos locales.

## 4. Funciones sin servidor

- Abrir y utilizar la interfaz principal.
- Consultar los departamentos disponibles.
- Crear proyectos locales.
- Preparar y guardar tareas localmente.
- Consultar las tareas guardadas.

Las tareas locales no se envían automáticamente a los nodos. Para la producción distribuida hay que activar el backend.

## 5. Funciones con servidor

- Conexión con nodos de la LAN.
- Panel web de red en `http://127.0.0.1:8080/network`.
- API y cola distribuida.
- Comunicación con la aplicación móvil.

Mantén el servidor dentro de una LAN privada. No publiques los puertos de la API o Redis directamente en Internet.

Consulta también [DESKTOP_KALI.md](./DESKTOP_KALI.md).
