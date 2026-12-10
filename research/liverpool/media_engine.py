"""Describe audiovisual operations without launching production."""
import json
from capabilities import inventory

OPERATIONS = {
    "media_probe": ("ffprobe", None),
    "video_encode": ("ffmpeg", "libx264"),
    "audio_mix": ("ffmpeg", "aac"),
    "render_scene": ("blender", None),
}

def catalog():
    tools = inventory()["tools"]
    return {"schema": 1, "node": "liverpool", "state": "PROTECTED",
            "production_enabled": False,
            "operations": [
                {"kind": kind, "engine": engine, "codec": codec,
                 "path": tools[engine]["path"],
                 "present": tools[engine]["present"],
                 "validated": False, "executable": False}
                for kind, (engine, codec) in OPERATIONS.items()
            ]}

if __name__ == "__main__":
    print(json.dumps(catalog(), indent=2))
