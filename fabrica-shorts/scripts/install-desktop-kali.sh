#!/usr/bin/env bash
set -euo pipefail
APP_DIR="$(cd "$(dirname "$0")/.." && pwd)"
DESKTOP_DIR="$HOME/.local/share/applications"
# Respeta el nombre real de la carpeta de escritorio (Desktop, Escritorio, etc.).
if command -v xdg-user-dir >/dev/null 2>&1; then
  USER_DESKTOP="$(xdg-user-dir DESKTOP 2>/dev/null || true)"
else
  USER_DESKTOP=""
fi
if [[ -z "$USER_DESKTOP" || "$USER_DESKTOP" == "$HOME" ]]; then
  USER_DESKTOP="$HOME/Desktop"
fi
mkdir -p "$DESKTOP_DIR" "$HOME/.local/bin" "$USER_DESKTOP"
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
cp "$DESKTOP_DIR/master-studio-ai.desktop" "$USER_DESKTOP/MASTER-STUDIO-AI.desktop"
chmod +x "$USER_DESKTOP/MASTER-STUDIO-AI.desktop"
if command -v gio >/dev/null 2>&1; then gio set "$USER_DESKTOP/MASTER-STUDIO-AI.desktop" metadata::trusted true 2>/dev/null || true; fi
if command -v update-desktop-database >/dev/null 2>&1; then update-desktop-database "$DESKTOP_DIR" || true; fi
echo "Instalación completada."
echo "Acceso directo creado en: $USER_DESKTOP/MASTER-STUDIO-AI.desktop"
echo "También aparece en el menú de aplicaciones como MASTER STUDIO AI."
echo "La aplicación principal no necesita Docker, Redis, Ollama ni Internet."
