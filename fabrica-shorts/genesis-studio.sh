#!/bin/bash
# Programa GÉNESIS: al abrir enciende Ollama, Docker y la fábrica; al cerrar la ventana lo apaga todo.
# Necesita una vez: sudo bash scripts/setup-genesis-sudo.sh (permiso acotado para systemctl).
cd ~/GENESIS/fabrica-shorts || exit 1
COMPOSE=(docker compose -f docker-compose.yml -f docker-compose.https.yml)
LOG=salida/genesis-studio.log
aviso() { notify-send "GÉNESIS" "$1" 2>/dev/null || true; echo "$(date '+%F %T') $1" >> "$LOG"; }

apagar() {
  aviso "Apagando la fábrica…"
  "${COMPOSE[@]}" down >> "$LOG" 2>&1
  sudo -n systemctl stop docker docker.socket >> "$LOG" 2>&1
  sudo -n systemctl stop ollama >> "$LOG" 2>&1
  aviso "Fábrica apagada."
}

sudo -n systemctl start ollama >> "$LOG" 2>&1
if ! docker info >/dev/null 2>&1; then
  aviso "Arrancando Docker…"
  if ! sudo -n systemctl start docker >> "$LOG" 2>&1; then
    notify-send -u critical "GÉNESIS" "No puedo arrancar Docker sin contraseña. Ejecuta una vez: sudo bash ~/GENESIS/fabrica-shorts/scripts/setup-genesis-sudo.sh" 2>/dev/null
    exit 1
  fi
  for _ in $(seq 1 30); do docker info >/dev/null 2>&1 && break; sleep 1; done
fi
trap apagar EXIT
aviso "Arrancando la fábrica…"
"${COMPOSE[@]}" up -d --build >> "$LOG" 2>&1
for _ in $(seq 1 90); do curl -fsS http://127.0.0.1:8080/health >/dev/null 2>&1 && break; sleep 2; done
# Taller 3D en el propio Kali (impresora FlashForge, OpenSCAD, PrusaSlicer, Blender): fuera de Docker.
if [ -f ~/.genesis-taller.env ]; then
  (set -a; . ~/.genesis-taller.env; set +a; exec python3 node_agent.py >> salida/taller-3d.log 2>&1) &
  TALLER=$!
fi
python3 genesis_studio.py
[ -n "$TALLER" ] && kill "$TALLER" 2>/dev/null
