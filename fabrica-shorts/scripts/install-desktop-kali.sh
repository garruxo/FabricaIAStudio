#!/usr/bin/env bash
set -euo pipefail
APP_DIR="$(cd "$(dirname "$0")/.." && pwd)"
DESKTOP_DIR="$HOME/.local/share/applications"
mkdir -p "$DESKTOP_DIR" "$HOME/.local/bin" "$HOME/Desktop"
command -v python3 >/dev/null 2>&1 || { echo "Falta Python 3: sudo apt install python3"; exit 1; }
python3 -c "import tkinter" >/dev/null 2>&1 || { echo "Falta Tkinter: sudo apt install python3-tk"; exit 1; }
chmod +x "$APP_DIR/desktop_app.py" "$APP_DIR/scripts/run-desktop.sh"
cat > "$DESKTOP_DIR/master-studio-ai.desktop" <<EOF
[Desktop Entry]
Version=1.0
Type=Application
Name=MASTER STUDIO AI
Comment=Estudio de producción independiente; servidor opcional
Exec="$APP_DIR/scripts/run-desktop.sh"
Path=$APP_DIR
Icon=applications-multimedia
Terminal=false
Categories=AudioVideo;Video;Development;
StartupNotify=true
EOF
cp "$DESKTOP_DIR/master-studio-ai.desktop" "$HOME/Desktop/MASTER-STUDIO-AI.desktop"
chmod +x "$HOME/Desktop/MASTER-STUDIO-AI.desktop"
if command -v gio >/dev/null 2>&1; then gio set "$HOME/Desktop/MASTER-STUDIO-AI.desktop" metadata::trusted true 2>/dev/null || true; fi
if command -v update-desktop-database >/dev/null 2>&1; then update-desktop-database "$DESKTOP_DIR" || true; fi
echo "Instalación completada. Abre MASTER STUDIO AI desde el menú o escritorio."
echo "La aplicación principal no necesita Docker, Redis, Ollama ni Internet."
