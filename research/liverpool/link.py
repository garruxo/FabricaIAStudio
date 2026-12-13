"""Read-only AutoLink 3 client. Explicit enrollment; no production commands."""
import argparse
import hashlib
import hmac
import http.client
import json
import os
from pathlib import Path
import re
import secrets
import ssl
from node_status import snapshot
from diagnostic_bridge import read_diagnostics

def payload():
    s = snapshot()
    gpu = next(iter(s["gpu"]), {})
    memory = s["memory_bytes"]
    def mib(value):
        return value // 1048576 if value is not None else None
    return {"name": "PS4 Liverpool", "protocol": 3, "enroll": False,
            "platform": "Linux", "device_model": "PS4 Liverpool",
            "telemetry": {"cpu_temperature_c": max(s["temperature_c"].values(), default=None),
                          "ram_available_mb": mib(memory.get("MemAvailable")),
                          "ram_total_mb": mib(memory.get("MemTotal")),
                          "gpu_percent": gpu.get("busy_percent"),
                          "vram_total_mb": mib(gpu.get("vram_total_bytes")),
                          "vram_used_mb": mib(gpu.get("vram_used_bytes")),
                          "gpu_validated": 0, "thermal_review_pending": 1,
                          "production_enabled": 0, **read_diagnostics()}}

def identity(path, enroll):
    if not path.exists():
        if not enroll:
            raise ValueError("Enroll explicitly first")
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(secrets.token_hex(32))
    if path.stat().st_mode & 0o077:
        raise ValueError("Identity permissions must be private")
    key = path.read_text().strip()
    if not re.fullmatch(r"[a-f0-9]{64}", key):
        raise ValueError("Invalid identity")
    return key

def send(args, key, body):
    context = ssl.create_default_context(cafile=args.ca)
    conn = http.client.HTTPSConnection(args.host, args.port, timeout=10, context=context)
    try:
        conn.connect()
        pin = hashlib.sha256(conn.sock.getpeercert(binary_form=True)).hexdigest()
        if not hmac.compare_digest(pin, args.pin):
            raise ValueError("Certificate fingerprint mismatch")
        conn.request("POST", "/api/autolink/connect", json.dumps(body),
                     {"Authorization": "Bearer " + key, "Content-Type": "application/json"})
        response = conn.getresponse()
        raw = response.read(65537)
        if response.status != 200 or len(raw) > 65536:
            raise ValueError(f"AutoLink HTTP {response.status}")
        return json.loads(raw)
    finally:
        conn.close()

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--host")
    p.add_argument("--port", type=int, default=8443)
    p.add_argument("--ca")
    p.add_argument("--pin")
    p.add_argument("--enroll", action="store_true")
    p.add_argument("--renew")
    p.add_argument("--identity", type=Path, default=Path.home()/".config/genesis-liverpool/identity")
    a = p.parse_args()
    body = payload()
    if a.dry_run:
        print(json.dumps(body, indent=2))
        return
    if not a.host or not a.ca or not re.fullmatch(r"[a-f0-9]{64}", a.pin or ""):
        p.error("Verified host, CA file and SHA256 certificate pin required")
    if a.renew and (not a.enroll or not re.fullmatch(r"[a-f0-9]{32}", a.renew)):
        p.error("Renew requires explicit enrollment and a valid challenge")
    key = identity(a.identity, a.enroll)
    body["enroll"] = a.enroll
    if a.renew:
        body["renew"] = a.renew
    result = send(a, key, body)
    if a.enroll and result.get("status") == "offered":
        nonce = result.get("challenge", "")
        if not re.fullmatch(r"[a-f0-9]{32}", nonce):
            raise ValueError("Invalid challenge")
        body.pop("renew", None)
        body["activate"] = nonce
        result = send(a, key, body)
    if a.enroll and result.get("status") == "pending":
        nonce = result.get("challenge", "")
        if not re.fullmatch(r"[a-f0-9]{32}", nonce):
            raise ValueError("Invalid challenge")
        digest = hashlib.sha256(bytes.fromhex(key + a.pin + nonce)).digest()
        print(f"Local approval code: {int.from_bytes(digest[:4], 'big') % 100000000:08d}")
    print(json.dumps(result, indent=2))

if __name__ == "__main__":
    main()
