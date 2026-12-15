#!/usr/bin/env bash
# Publica la versión actual del agente en static/agente/ para que PS4, PCs y talleres se actualicen solos
# (node_agent.py compara el sha256 del manifest cada 5 minutos).
set -euo pipefail
cd "$(dirname "$0")/.."
FILES=(node_agent.py node_fabrication.py telemetry.py template_render.py agent_roles.py fabrication_presets.py character_blender.py node_onboarding.py character_acting.py character_accessories.py studio_pro.py)
mkdir -p static/agente
cp "${FILES[@]}" static/agente/
python3 - "${FILES[@]}" <<'EOF'
import hashlib, json, sys
from pathlib import Path
manifest = {name: hashlib.sha256(Path("static/agente", name).read_bytes()).hexdigest() for name in sys.argv[1:]}
Path("static/agente/manifest.json").write_text(json.dumps(manifest, indent=1) + "\n")
print("Agente publicado:", ", ".join(manifest))
EOF
