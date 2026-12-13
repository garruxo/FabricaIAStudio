"""Read-only Liverpool telemetry. No task execution or GPU initialization."""
import json
from pathlib import Path
from datetime import datetime, timezone

def number(path):
    try:
        return int(path.read_text().strip())
    except (OSError, ValueError):
        return None

def snapshot():
    sensors = {}
    for h in Path("/sys/class/hwmon").glob("hwmon*"):
        try:
            name = (h / "name").read_text().strip()
        except OSError:
            continue
        for p in h.glob("temp*_input"):
            value = number(p)
            if value is not None:
                sensors[f"{name}/{h.name}/{p.name}"] = value / 1000
    memory = {}
    for line in Path("/proc/meminfo").read_text().splitlines():
        key, value = line.split(":", 1)
        if key in ("MemTotal", "MemAvailable"):
            memory[key] = int(value.split()[0]) * 1024
    gpu = []
    for card in Path("/sys/class/drm").glob("card*"):
        device = card / "device"
        if not (device / "mem_info_vram_total").exists():
            continue
        gpu.append({"card": card.name,
                    "vram_total_bytes": number(device / "mem_info_vram_total"),
                    "vram_used_bytes": number(device / "mem_info_vram_used"),
                    "busy_percent": number(device / "gpu_busy_percent")})
    return {"schema": 1, "node": "liverpool", "timestamp": datetime.now(timezone.utc).isoformat(),
            "state": "PROTECTED", "production_enabled": False,
            "gpu_validated": False, "thermal_review_pending": True,
            "temperature_c": sensors, "memory_bytes": memory, "gpu": gpu}

if __name__ == "__main__":
    print(json.dumps(snapshot(), indent=2))
