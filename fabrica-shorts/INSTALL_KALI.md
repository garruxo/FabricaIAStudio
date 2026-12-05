# Instalación en Packard Bell con Kali Linux

Esta instalación usa el portátil como **servidor central ligero**: API, panel web, Redis privado y coordinación. Los nodos conectados realizan las tareas de IA, audio, descarga de recursos, montaje y render. No hace falta instalar Ollama en el Packard Bell.

## 1. Requisitos

- Kali Linux actualizado.
- Docker Engine y el complemento Docker Compose.
- Conexión Wi-Fi/LAN.
- Al menos 8 GB de RAM y espacio libre para el proyecto y los vídeos recibidos.

## 2. Instalar Docker si aún no está instalado

En una terminal:

```bash
sudo apt update
sudo apt install -y docker.io docker-compose-plugin git curl openssl
sudo systemctl enable --now docker
sudo usermod -aG docker "$USER"
```

Cierra la sesión de Kali y vuelve a entrar para aplicar el grupo Docker. Comprueba:

```bash
docker --version
docker compose version
docker info
```

Si ya tienes el repositorio descargado, actualízalo y cambia a la rama del PR (los cambios aún no están en `main`):

```bash
cd ~/FabricaIAStudio
git fetch origin
git checkout feature/distributed-factory-nodes
git pull origin feature/distributed-factory-nodes
cd fabrica-shorts
```

Si todavía no tienes el repositorio:

```bash
cd ~
git clone https://github.com/garruxo/FabricaIAStudio.git
cd FabricaIAStudio
git checkout feature/distributed-factory-nodes
cd fabrica-shorts
```

## 3. Preparar el servidor

```bash
cp .env.example .env
openssl rand -hex 32
```

Copia el token generado y colócalo en `MASTER_API_TOKEN=` dentro de `.env`. Deja `PEXELS_API_KEY=` vacío en el servidor central si quieres: la clave se configura en el nodo Senior que descargará los clips. Ollama y los modelos no son necesarios en el Packard Bell.

## 4. Crear el icono de acceso directo

```bash
bash scripts/install-kali.sh
```

El acceso se llamará **MASTER STUDIO AI** en el menú de aplicaciones de Kali. Puedes añadirlo al escritorio o a favoritos. Al abrirlo:
- Arranca Docker y los servicios de la centralita.
- Espera a que responda la API.
- Abre automáticamente el panel de la fábrica en el navegador.

Para apagar el servidor:

```bash
bash scripts/stop-factory.sh
```

## 5. Primera entrada

En el navegador local abre `http://127.0.0.1:8080/` e introduce el mismo `MASTER_API_TOKEN` guardado en `.env`. Desde otro equipo de la misma Wi-Fi utiliza la IP LAN del Packard Bell:

```bash
hostname -I
```

Ejemplo de dirección: `http://192.168.1.50:8080/` (usa la IP real que muestre tu Kali).

- Fábrica: `http://IP_DEL_PACKARD_BELL:8080/`
- Mapa de nodos: `http://IP_DEL_PACKARD_BELL:8080/network`
- Aplicación para registrar/preparar un nodo: `http://IP_DEL_PACKARD_BELL:8080/node`

No abras Redis 6379 al Wi-Fi ni al router. Solo la API 8080 debe estar accesible dentro de tu LAN privada. No publiques el servidor directamente en Internet.

## 6. Ollama es opcional

No instales Ollama en el Packard Bell para esta arquitectura. Instálalo en los nodos que tengan RAM/CPU suficientes y solo cuando quieras usar IA local. La app Nodo puede detectar el equipo y ofrecer instalar Ollama y un modelo compatible, con confirmación. Un nodo sin Ollama puede encargarse de funciones que no dependan de un modelo local si dispone de las herramientas correspondientes.

## 7. Comprobaciones y diagnóstico

```bash
docker compose ps
docker compose logs -f maestro
curl http://127.0.0.1:8080/health
```

Si el icono no abre el panel, arranca manualmente desde la carpeta `fabrica-shorts`:

```bash
docker compose up -d --build
```

La instalación crea el acceso directo; no configura por sí sola el agente de los otros dispositivos. Cada nodo debe tener su propio `node_agent.py` y un `NODE_ID` registrado en la central.
