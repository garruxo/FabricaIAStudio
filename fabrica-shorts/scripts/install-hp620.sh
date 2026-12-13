#!/usr/bin/env bash
# Instala la central ligera (API + Redis) en el HP 620 con Debian 13 mínimo (sin escritorio).
# Uso (como usuario con sudo):  bash scripts/install-hp620.sh [IP_DEL_PACKARD_BELL]
set -euo pipefail
APP_DIR="$(cd "$(dirname "$0")/.." && pwd)"
PB_IP="${1:-}"
cd "$APP_DIR"

if [ "$(uname -m)" != "x86_64" ]; then
  echo "Hace falta un sistema de 64 bits (x86_64) para usar los 6 GB de RAM." >&2
  exit 1
fi

sudo apt-get update
sudo apt-get install -y --no-install-recommends ca-certificates curl git openssl ufw

if ! command -v docker >/dev/null 2>&1; then
  curl -fsSL https://get.docker.com | sudo sh
fi
sudo systemctl enable --now docker
sudo usermod -aG docker "$USER" || true

# Swap pequeño de seguridad (el HP 620 suele tener HDD; evita cuelgues por falta de RAM).
if ! swapon --show | grep -q .; then
  sudo fallocate -l 2G /swapfile && sudo chmod 600 /swapfile
  sudo mkswap /swapfile && sudo swapon /swapfile
  echo "/swapfile none swap sw 0 0" | sudo tee -a /etc/fstab >/dev/null
fi
echo "vm.swappiness=10" | sudo tee /etc/sysctl.d/99-hp620.conf >/dev/null
sudo sysctl --system >/dev/null

[ -f .env ] || cp .env.example .env
if ! grep -qE "^MASTER_API_TOKEN=[0-9a-f]{64}$" .env; then
  sed -i "s/^MASTER_API_TOKEN=.*/MASTER_API_TOKEN=$(openssl rand -hex 32)/" .env
fi
if [ -n "$PB_IP" ]; then
  sed -i "s#^OLLAMA_URL=.*#OLLAMA_URL=http://$PB_IP:11434#" .env
fi
chmod 600 .env

# Cortafuegos: SSH y API solo desde la red local.
sudo ufw allow OpenSSH
sudo ufw allow from 192.168.0.0/16 to any port 8080 proto tcp
sudo ufw --force enable

mkdir -p salida
sudo docker compose -f docker-compose.hp620.yml up -d --build

for _ in $(seq 1 60); do
  if curl -fsS http://127.0.0.1:8080/health >/dev/null 2>&1; then
    IP="$(hostname -I | awk '{print $1}')"
    echo "Central lista en http://$IP:8080"
    echo "Token para los nodos: grep MASTER_API_TOKEN $APP_DIR/.env"
    exit 0
  fi
  sleep 2
done
echo "La API no respondió. Revisa: sudo docker compose -f docker-compose.hp620.yml logs" >&2
exit 1
