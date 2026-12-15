# GÉNESIS · Fábrica de vídeo IA con equipos que ibas a tirar

**Convierte un portátil viejo, varios móviles Android, un mini-PC y hasta una PS4 en un estudio de vídeo con IA que funciona en tu casa, sin nube y sin GPU obligatoria.**

> 🇬🇧 *GÉNESIS turns old laptops, Android phones, thin clients and even a PS4 into a private, self-hosted AI video factory. Each device gets only the jobs it can safely handle (script, voice, render), orchestrated from one dashboard. English docs coming soon.*

<!-- TODO: GIF del panel /studio con nodos trabajando y foto del montaje real -->

## Por qué existe

Casi todos tenemos un cajón con móviles y ordenadores que "ya no sirven". Por separado son lentos; juntos y bien organizados pueden escribir guiones, generar voces, renderizar y montar vídeos. GÉNESIS reparte **tareas distintas** entre equipos distintos según la RAM y la temperatura de cada uno, para que ninguno trabaje por encima de lo que aguanta.

## Cómo funciona

```
            ┌──────────────── Panel /studio + app Android ────────────────┐
            │                                                             │
   Servidor central (p. ej. HP t620, ~65 MB RAM)  ── API + cola de trabajos
            │
   ┌────────┼──────────────┬──────────────────┬───────────────────┐
 Cerebro máster       Móviles Android      Portátiles / PCs       PS4 (Linux)
 (Ollama: guiones)    (IA ligera, voz)     (voz, vídeo, render)   (render FFmpeg CPU)
```

- **Reparto por capacidad:** cada nodo declara RAM y tipo; recibe solo trabajos que puede asumir. Pausa térmica automática.
- **Sin límite de equipos:** conecta todos los nodos y servidores que quieras, gratis. Son tu equipo y tu servidor.
- **Auto-alta de nodos:** el agente comprueba Ollama y descarga el modelo que le cabe al equipo.
- **Cadena completa:** tema → guion (LLM local) → voz (TTS) → imágenes/vídeo de stock → subtítulos (Whisper) → montaje (FFmpeg) → MP4 listo.
- **Panel y app:** estado del clúster, telemetría por nodo, cola de trabajos, descargas y chat con la IA local.

## Estado del proyecto (honesto)

| Parte | Estado |
|---|---|
| Fábrica de Shorts (guion, voz, montaje) | Funciona |
| Clúster de nodos Senior/Junior, emparejamiento, panel /studio | Funciona |
| Servidor ligero en HP t620 (Debian 13 mínimo) | Funciona |
| App Android de obrero (GENESIS NODE) | Funciona |
| Nodo PS4 (render FFmpeg por CPU) | **Experimental**: la GPU no es estable en Linux |
| Departamentos de cine, animación 3D y audio | En desarrollo |

## Inicio rápido

Lo único exigente es **un equipo máster capaz de ejecutar una IA pequeña** (en nuestras pruebas, un portátil de 8 GB con un modelo de 3B). El resto pueden ser equipos antiguos de 4, 6 u 8 GB que por sí solos no podrían con la IA.

Requisitos del máster: Linux de 64 bits, Docker con Compose y [Ollama](https://ollama.com).

```bash
git clone https://github.com/garruxo/FabricaIAStudio.git
cd FabricaIAStudio/fabrica-shorts
cp .env.example .env          # pon un MASTER_API_TOKEN largo: openssl rand -hex 32
ollama pull qwen2.5:3b
docker compose up -d --build
```

Abre `http://127.0.0.1:8080/studio`. Desde otro equipo de la red: `http://IP_DEL_SERVIDOR:8080`.

Guías:
- [Servidor central ligero en HP t620](./fabrica-shorts/HP620_SERVIDOR.md)
- [Añadir nodos obreros](./fabrica-shorts/NODE_SETUP.md) · [Contrato de la API del clúster](./fabrica-shorts/CLUSTER_API.md)
- [Instalación en Kali / Debian de escritorio](./fabrica-shorts/INSTALL_KALI.md)

## Seguridad

Pensado para tu red local. Cambia el token, no expongas el puerto 8080 ni Redis a Internet y, para acceso remoto, usa VPN y HTTPS (`docker-compose.https.yml`).

## Ediciones

GÉNESIS es **open core**: el núcleo es libre y siempre lo será (fábrica, clúster, nodos, panel). La edición gratuita incluirá un paquete de bienvenida (2 personajes y un escenario) y permitirá importar o crear un personaje propio. Habrá una edición **Pro** opcional, activada con una clave firmada que se comprueba en tu equipo sin depender de ningún servidor externo, con paquetes de voces, personajes y escenarios, animación y render avanzados, y comodidades para quien quiere ahorrar tiempo. Las compras de Pro financian el desarrollo del núcleo abierto.

<!-- TODO: enlazar la página de Pro cuando exista -->

## Proyectos relacionados

GÉNESIS se inspira en y convive con: [exo](https://github.com/exo-explore/exo) (un LLM repartido entre varios dispositivos), [Flamenco](https://flamenco.blender.org) (granja de render de Blender) y [MoneyPrinterTurbo](https://github.com/harry0703/MoneyPrinterTurbo) (Shorts automáticos en un solo equipo). La diferencia: GÉNESIS reparte **trabajos distintos** entre hardware viejo y mezclado para producir el vídeo de principio a fin.

## Contribuir

Se agradecen pruebas en equipos raros (cuéntanos qué hardware has revivido), issues y PRs. Busca las etiquetas `good first issue`.

## Licencia

El núcleo de GÉNESIS se publica bajo [AGPL-3.0](./LICENSE). Puedes usarlo, estudiarlo, modificarlo y compartirlo; si lo ofreces como servicio a otros, debes publicar tus cambios. Las funciones y paquetes Pro tienen licencia propia y no forman parte de este repositorio.
