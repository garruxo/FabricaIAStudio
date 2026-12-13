# HP 620 como servidor central (perfil ligero)

Papel de cada equipo:
- **HP 620**: servidor que conecta a todos. Ejecuta solo la API (FastAPI) y Redis.
- **Packard Bell**: cerebro máster (Ollama y decisiones). Se conecta al HP como nodo.
- **Obreros** (PS4 y demás): reciben trabajos del HP por `/api/cluster/*` y devuelven resultados.

El HP no ejecuta Ollama, Whisper ni render. En prueba, la central consume unos 65 MB de RAM
(API ~58 MB + Redis ~5 MB) y la imagen ocupa ~300 MB.

## 1. Hardware
- RAM 2 GB + 4 GB = 6 GB. Funciona con módulos distintos; requiere SO de **64 bits**.
- Recomendado: SSD (aunque sea pequeño) y cable Ethernet.

## 2. Instalar Debian 13 mínimo
1. Descarga `debian-13-amd64-netinst.iso` de debian.org y grábala en un USB (balenaEtcher o Rufus).
2. Arranca el HP desde el USB (F9 en el arranque) y elige "Install" (no gráfico).
3. En "Selección de programas" marca **solo** "servidor SSH" y "utilidades estándar". Sin escritorio.
4. Al terminar, fija una IP estática en el router (reserva DHCP) para el HP.

## 3. Instalar la central
```bash
sudo apt-get install -y git
git clone https://github.com/garruxo/FabricaIAStudio.git
cd FabricaIAStudio/fabrica-shorts
bash scripts/install-hp620.sh 192.168.1.X   # IP del Packard Bell (opcional)
```
El script instala Docker, crea 2 GB de swap, genera el token, abre el puerto 8080 solo
a la red local y arranca `docker-compose.hp620.yml`. Se reinicia solo tras un apagado.

## 4. Conectar el Packard Bell y los obreros
En cada equipo, según `NODE_SETUP.md`:
```bash
export MASTER_API_URL="http://IP_DEL_HP:8080"
export MASTER_API_TOKEN="(el de .env del HP)"
```

## Mantenimiento
- Estado: `sudo docker compose -f docker-compose.hp620.yml ps`
- Registros: `sudo docker compose -f docker-compose.hp620.yml logs -f maestro`
- Actualizar: `git pull && sudo docker compose -f docker-compose.hp620.yml up -d --build`
