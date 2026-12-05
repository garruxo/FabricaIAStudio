"""Agente de nodo Senior/Junior. Solo necesita acceso HTTP a la centralita."""
from __future__ import annotations

import argparse
import hashlib
import os
import platform
import socket
import subprocess
import time
from pathlib import Path

import requests

API = os.getenv("MASTER_API_URL", "http://127.0.0.1:8080").rstrip("/")
TOKEN = os.getenv("MASTER_API_TOKEN", "")
NODE_ID = os.getenv("NODE_ID", "")
ROLE = os.getenv("NODE_ROLE", "junior").lower()
NAME = os.getenv("NODE_NAME", socket.gethostname())
CAPABILITIES = [x.strip() for x in os.getenv(
    "NODE_CAPABILITIES", "text,review,metadata" if ROLE == "junior"
    else "text,review,metadata,audio,video,render,short_pipeline"
).split(",") if x.strip()]
WORK_DIR = Path(os.getenv("NODE_WORK_DIR", "./node_work")).resolve()
POLL_SECONDS = float(os.getenv("NODE_POLL_SECONDS", "3"))
SESSION = requests.Session()
SESSION.headers.update({"Authorization": f"Bearer {TOKEN}"})


def api(method: str, path: str, **kwargs):
    response = SESSION.request(method, API + path, timeout=(10, 180), **kwargs)
    response.raise_for_status()
    return response


def register():
    global NODE_ID
    info = {"platform": platform.platform(), "python": platform.python_version(),
            "processor": platform.processor(), "cpu_count": os.cpu_count()}
    data = api("POST", "/api/cluster/nodes/register", json={
        "name": NAME, "role": ROLE, "capabilities": CAPABILITIES,
        "capacity": float(os.getenv("NODE_CAPACITY", "1")), "metadata": info
    }).json()
    NODE_ID = data["node_id"]
    print(f"[NODE] {NAME} registrado como {ROLE}: {NODE_ID}", flush=True)


def fetch_file(file_id: str, filename: str) -> Path:
    WORK_DIR.mkdir(parents=True, exist_ok=True)
    path = WORK_DIR / Path(filename).name
    response = api("GET", f"/api/cluster/files/{file_id}", stream=True)
    digest = hashlib.sha256()
    with path.open("wb") as out:
        for chunk in response.iter_content(1024 * 1024):
            if chunk:
                digest.update(chunk)
                out.write(chunk)
    return path


def upload_file(path: Path, task_id: str) -> dict:
    with path.open("rb") as source:
        response = api("PUT", "/api/cluster/files",
                       params={"filename": path.name, "task_id": task_id},
                       data=source, headers={"Content-Type": "application/octet-stream"})
    return response.json()


def execute(task: dict) -> dict:
    kind, payload = task["kind"], task["payload"]
    if kind == "text":
        text = str(payload.get("text", ""))
        if not text:
            raise ValueError("La tarea text requiere payload.text")
        return {"text": text, "characters": len(text), "processed_by": NAME}
    if kind == "review":
        text = str(payload.get("text", ""))
        checks = {"has_content": bool(text.strip()), "length": len(text),
                  "contains_placeholder": any(x in text.lower() for x in ("todo", "lorem ipsum", "[insert"))}
        return {"review": checks, "processed_by": NAME}
    if kind == "metadata":
        return {"node": NAME, "role": ROLE, "platform": platform.platform(),
                "capabilities": CAPABILITIES}
    if kind in {"video", "render"}:
        if ROLE != "senior":
            raise RuntimeError("Renderizado reservado a nodos Senior.")
        video_id, audio_id = payload.get("video_file_id"), payload.get("audio_file_id")
        if not video_id or not audio_id:
            raise ValueError("Render requiere video_file_id y audio_file_id.")
        video = fetch_file(video_id, "source.mp4")
        audio = fetch_file(audio_id, "voice.mp3")
        output = WORK_DIR / f"{task['task_id']}-render.mp4"
        command = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                   "-stream_loop", "-1", "-i", str(video), "-i", str(audio),
                   "-vf", "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920",
                   "-map", "0:v:0", "-map", "1:a:0", "-c:v", "libx264",
                   "-preset", "veryfast", "-crf", "23", "-c:a", "aac",
                   "-shortest", "-movflags", "+faststart", str(output)]
        subprocess.run(command, check=True, timeout=900)
        return {"artifact": upload_file(output, task["task_id"]), "processed_by": NAME}
    if kind == "audio":
        raise RuntimeError("El módulo de audio dedicado aún debe instalarse en este nodo.")
    if kind == "short_pipeline":
        raise RuntimeError("La cadena integral de Shorts se mantiene en el worker de fábrica; usa tareas video/render.")
    raise ValueError(f"Tipo de tarea no implementado: {kind}")


def main():
    if not TOKEN:
        raise SystemExit("Falta MASTER_API_TOKEN.")
    if ROLE not in {"senior", "junior"}:
        raise SystemExit("NODE_ROLE debe ser senior o junior.")
    if ROLE == "junior" and any(c in CAPABILITIES for c in ("video", "render", "short_pipeline")):
        raise SystemExit("Un Junior no puede anunciar capacidades de vídeo.")
    register()
    last_heartbeat = 0.0
    while True:
        try:
            if time.time() - last_heartbeat > 20:
                api("POST", f"/api/cluster/nodes/{NODE_ID}/heartbeat",
                    json={"active_tasks": 0, "status": "online"})
                last_heartbeat = time.time()
            task = api("GET", f"/api/cluster/nodes/{NODE_ID}/tasks/next").json().get("task")
            if not task:
                time.sleep(POLL_SECONDS)
                continue
            try:
                result = execute(task)
                api("POST", f"/api/cluster/tasks/{task['task_id']}/complete",
                    headers={"X-Node-ID": NODE_ID}, json={"result": result})
            except Exception as exc:
                api("POST", f"/api/cluster/tasks/{task['task_id']}/fail",
                    headers={"X-Node-ID": NODE_ID}, params={"error": str(exc)[:900]})
                print(f"[TASK ERROR] {exc}", flush=True)
        except requests.RequestException as exc:
            print(f"[API] Sin conexión: {exc}", flush=True)
            time.sleep(5)


if __name__ == "__main__":
    main()
