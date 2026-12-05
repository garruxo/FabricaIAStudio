#!/usr/bin/env bash
set -euo pipefail
APP_DIR="$(cd "$(dirname "$0")/.." && pwd)"
DESKTOP_DIR="$HOME/.local/share/applications"
mkdir -p "$DESKTOP_DIR"
command -v docker >/dev/null 2>&1 || { echo "Instala Docker antes de continuar."; exit 1; }
command -v curl >/dev/null 2>&1 || { echo "Falta curl: sudo apt install curl"; exit 1; }
chmod +x "$APP_DIR/scripts/start-factory.sh" "$APP_DIR/scripts/stop-factory.sh"
cat > "$DESKTOP_DIR/master-studio-ai.desktop" <<EOF
[Desktop Entry]
Version=1.0
Type=Application
Name=MASTER STUDIO AI
Comment=Iniciar la centralita y abrir la fábrica de Shorts
Exec=bash "$APP_DIR/scripts/start-factory.sh"
Icon=$APP_DIR/static/icon.svg
Terminal=true
Categories=AudioVideo;Video;
StartupNotify=true
EOF
chmod 644 "$DESKTOP_DIR/master-studio-ai.desktop"
if command -v update-desktop-database >/dev/null 2>&1; then update-desktop-database "$DESKTOP_DIR" || true; fi
echo "Acceso directo instalado en el menú de aplicaciones."
echo "Puedes fijarlo al escritorio o a favoritos desde el menú de Kali."
echo "Al abrirlo se iniciará Docker Compose y se abrirá http://127.0.0.1:8080/"
