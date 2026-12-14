#!/usr/bin/env bash
# Configuración ÚNICA: permite que el programa GÉNESIS arranque y apague Docker y Ollama sin pedir
# contraseña. La regla solo cubre estos comandos exactos; cualquier otro sudo sigue pidiendo clave.
# Uso (una sola vez):  sudo bash ~/GENESIS/fabrica-shorts/scripts/setup-genesis-sudo.sh
set -euo pipefail
[ "$(id -u)" -eq 0 ] || { echo "Ejecútalo con sudo."; exit 1; }
USER_NAME="${SUDO_USER:-papi}"
SC="$(command -v systemctl)"
RULE="/etc/sudoers.d/genesis-studio"
TMP="$(mktemp)"
cat > "$TMP" <<EOF
# GÉNESIS: el programa de escritorio enciende y apaga la fábrica.
$USER_NAME ALL=(root) NOPASSWD: $SC start docker, $SC stop docker docker.socket, $SC start ollama, $SC stop ollama
EOF
visudo -cf "$TMP" >/dev/null
install -m 0440 "$TMP" "$RULE"
rm -f "$TMP"
# Docker ya no arranca solo al encender el equipo: lo enciende el programa GÉNESIS.
systemctl disable docker docker.socket >/dev/null 2>&1 || true
echo "Listo. Abre el icono GÉNESIS: arranca Docker y la fábrica, y al cerrarlo se apaga todo."
