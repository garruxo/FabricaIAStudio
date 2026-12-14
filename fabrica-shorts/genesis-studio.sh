#!/bin/bash
cd ~/GENESIS/fabrica-shorts
docker compose -f docker-compose.yml -f docker-compose.https.yml up -d >/dev/null 2>&1
exec python3 genesis_studio.py
