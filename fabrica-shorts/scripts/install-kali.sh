#!/usr/bin/env bash
# Compatibilidad: el antiguo instalador sobrescribía el acceso directo MASTER
# para abrir solo la fábrica web. Ahora ambos comandos instalan el escritorio
# MASTER STUDIO AI y el servidor se controla desde su Centro de control.
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
exec bash "$SCRIPT_DIR/install-desktop-kali.sh" "$@"
