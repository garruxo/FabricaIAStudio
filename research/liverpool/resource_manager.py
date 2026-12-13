"""Read-only resource inventory. Never authorizes production."""
import json
import os
import shutil
from pathlib import Path

def disk(path):
    try:
        usage = shutil.disk_usage(path)
        return {"total_bytes": usage.total, "free_bytes": usage.free}
    except OSError:
        return None

def snapshot():
    memory = {}
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            key, _, value = line.partition(":")
            if key in ("MemTotal", "MemAvailable"):
                memory[key] = int(value.split()[0]) * 1024
    except (OSError, ValueError, IndexError):
        pass
    return {"schema": 1, "node": "liverpool",
            "logical_cpus": os.cpu_count(),
            "ram_total_bytes": memory.get("MemTotal"),
            "ram_available_bytes": memory.get("MemAvailable"),
            "persistent_storage": disk(Path.home()),
            "temporary_storage": disk("/dev/shm"),
            "production_enabled": False}

if __name__ == "__main__":
    print(json.dumps(snapshot(), indent=2))
