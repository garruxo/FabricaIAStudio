"""Read-only inventory; installed tools are not validated production capabilities."""
import json
import shutil
from pathlib import Path

def inventory():
    tools = {}
    for name in ("ffmpeg", "ffprobe", "python3", "blender", "magick", "convert"):
        path = shutil.which(name)
        if name == "blender" and not path:
            candidate = Path.home() / "blender-4.5.17-linux-x64/blender"
            if candidate.is_file():
                path = str(candidate)
        tools[name] = {"path": path, "present": bool(path), "validated": False}
    return {"schema": 1, "node": "liverpool", "tools": tools,
            "production_enabled": False, "gpu_validated": False,
            "accepted_task_types": [], "state": "PROTECTED"}

if __name__ == "__main__":
    print(json.dumps(inventory(), indent=2))
