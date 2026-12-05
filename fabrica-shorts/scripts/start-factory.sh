#!/usr/bin/env bash
set -euo pipefail
APP_DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$APP_DIR"
if ! command -v docker >/dev/null 2>&1; then
  zenity --error --text="Docker no está instalado. Ejecuta scripts/install-kali.sh." 2>/dev/null || echo "Docker no está instalado."
  exit 1
fi
if ! docker info >/dev/null 2>&1; then
  if command -v systemctl >/dev/null 2>&1; then
    sudo systemctl start docker
  fi
fi
if [ ! -f .env ]; then
  cp .env.example .env
fi
if grep -q "^MASTER_API_TOKEN=CAMBIA_ESTE_TOKEN" .env || ! grep -q "^MASTER_API_TOKEN=." .env; then
  TOKEN="$(openssl rand -hex 32)"
  sed -i "s/^MASTER_API_TOKEN=.*/MASTER_API_TOKEN=$TOKEN/" .env
  chmod 600 .env
  echo "Se generó un token privado. Puedes consultarlo con: grep MASTER_API_TOKEN .env"
fi
docker compose up -d --build
for i in $(seq 1 60); do
  if curl -fsS http://127.0.0.1:8080/health >/dev/null 2>&1; then
    xdg-open http://127.0.0.1:8080/ >/dev/null 2>&1 || true
    exit 0
  fi
  sleep 2
done
echo "El servidor no respondió en 120 segundos. Revisa: docker compose logs --tail=100 maestro"
exit 1
