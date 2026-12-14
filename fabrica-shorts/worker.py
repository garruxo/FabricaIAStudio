"""Workers de la Fábrica Distribuida de Shorts."""
from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import subprocess
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import edge_tts
import requests
from celery import Celery, signals
import synapse

from utils import format_timestamp, parse_script

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
log = logging.getLogger("fabrica")

REDIS_URL = os.getenv("REDIS_URL", "redis://127.0.0.1:6379/0")
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen2.5:7b")
PEXELS_API_KEY = os.getenv("PEXELS_API_KEY", "")
SALIDA_DIR = Path(os.getenv("SALIDA_DIR", "./salida")).resolve()
TTS_VOICE = os.getenv("TTS_VOICE", "es-ES-AlvaroNeural")
WHISPER_MODEL = os.getenv("WHISPER_MODEL", "base")
WHISPER_DEVICE = os.getenv("WHISPER_DEVICE", "cpu")
WHISPER_COMPUTE_TYPE = os.getenv("WHISPER_COMPUTE_TYPE", "int8")
PEXELS_MAX_HEIGHT = int(os.getenv("PEXELS_MAX_HEIGHT", "1080"))
PEXELS_MAX_WIDTH = int(os.getenv("PEXELS_MAX_WIDTH", "1920"))
PEXELS_MAX_DOWNLOAD_MB = int(os.getenv("PEXELS_MAX_DOWNLOAD_MB", "180"))
HTTP = requests.Session()

app = Celery("fabrica_shorts", broker=REDIS_URL, backend=REDIS_URL)
app.conf.update(
    task_track_started=True,
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    broker_connection_retry_on_startup=True,
    result_expires=86400,
    task_routes={
        "tareas.generar_guion": {"queue": "cerebro"},
        "tareas.generar_audio_y_subs": {"queue": "audio"},
        "tareas.renderizar_short": {"queue": "render"},
    },
)

_whisper: "WhisperModel | None" = None


@signals.task_prerun.connect
def record_production_start(sender=None, task_id=None, args=None, **_):
    if sender and sender.name.startswith("tareas.") and args:
        job = args[0]
        synapse.production(job.get("job_id") if isinstance(job, dict) else job,
                           sender.name.removeprefix("tareas."), "processing")


@signals.task_postrun.connect
def record_production_end(sender=None, task_id=None, args=None, state=None, **_):
    if sender and sender.name.startswith("tareas.") and args:
        job = args[0]
        synapse.production(job.get("job_id") if isinstance(job, dict) else job,
                           sender.name.removeprefix("tareas."), "processed" if state == "SUCCESS" else "error")


def job_dir(job_id: str) -> Path:
    if not re.fullmatch(r"[a-f0-9-]{8,36}", job_id):
        raise ValueError("Identificador de trabajo no válido")
    path = (SALIDA_DIR / job_id).resolve()
    if SALIDA_DIR not in path.parents:
        raise ValueError("Ruta de trabajo no permitida")
    path.mkdir(parents=True, exist_ok=True)
    return path


def _get_whisper() -> "WhisperModel":
    global _whisper
    if _whisper is None:
        # Import diferido: la central ligera (HP 620) no instala faster-whisper.
        from faster_whisper import WhisperModel
        _whisper = WhisperModel(
            WHISPER_MODEL,
            device=WHISPER_DEVICE,
            compute_type=WHISPER_COMPUTE_TYPE,
        )
    return _whisper


@app.task(
    name="tareas.generar_guion",
    queue="cerebro",
    autoretry_for=(requests.RequestException,),
    retry_backoff=True,
    retry_kwargs={"max_retries": 3},
)
def generar_guion(job_id: str, tema: str) -> dict[str, Any]:
    prompt = f"""Escribe un guion breve para un YouTube Short vertical de unos 45 segundos sobre: {tema}
Devuelve SOLO JSON válido con estas claves: titulo, locucion, busqueda_video.
No incluyas markdown ni texto fuera del JSON. El contenido debe ser original y apto para público general."""
    response = requests.post(
        f"{OLLAMA_URL}/api/generate",
        json={"model": OLLAMA_MODEL, "prompt": prompt, "stream": False, "format": "json"},
        timeout=(10, 180),
    )
    response.raise_for_status()
    body = response.json()
    if not isinstance(body, dict) or not isinstance(body.get("response"), str):
        raise ValueError("Respuesta inesperada de Ollama")
    datos = parse_script(body["response"])
    folder = job_dir(job_id)
    (folder / "guion.json").write_text(
        json.dumps(datos, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return {"job_id": job_id, "datos": datos}


@app.task(
    name="tareas.generar_audio_y_subs",
    queue="audio",
    autoretry_for=(requests.RequestException,),
    retry_backoff=True,
    retry_kwargs={"max_retries": 2},
)
def generar_audio_y_subs(payload: dict[str, Any]) -> dict[str, Any]:
    job_id = payload["job_id"]
    texto = payload["datos"]["locucion"]
    folder = job_dir(job_id)
    audio_path, srt_path = folder / "voz.mp3", folder / "subs.srt"

    async def create_audio() -> None:
        await edge_tts.Communicate(texto, TTS_VOICE, rate="+5%").save(str(audio_path))

    asyncio.run(create_audio())
    segments, _ = _get_whisper().transcribe(str(audio_path), word_timestamps=False)
    lines: list[str] = []
    for index, segment in enumerate(segments, start=1):
        lines.extend([
            str(index),
            f"{format_timestamp(segment.start)} --> {format_timestamp(segment.end)}",
            segment.text.strip().upper(),
            "",
        ])
    srt_path.write_text("\n".join(lines), encoding="utf-8")
    return payload


def _find_video_url(data: dict[str, Any]) -> str:
    """Elige primero un archivo vertical que no supere el límite configurado."""
    videos = data.get("videos") or []
    if not videos:
        raise ValueError("Pexels no encontró vídeos para la búsqueda")
    candidates = [
        item for video in videos for item in (video.get("video_files") or [])
        if isinstance(item.get("link"), str) and urlparse(item["link"]).scheme == "https"
        and isinstance(item.get("height"), int) and isinstance(item.get("width"), int)
    ]
    if not candidates:
        raise ValueError("Pexels no devolvió archivos de vídeo utilizables")
    within_limit = [
        item for item in candidates
        if item["height"] <= PEXELS_MAX_HEIGHT and item["width"] <= PEXELS_MAX_WIDTH
    ]
    pool = within_limit or candidates
    # Si no existe un formato dentro del límite, usa el archivo de menor
    # resolución disponible en vez de seleccionar por defecto el 4K más pesado.
    pool.sort(key=lambda item: (
        abs(item["width"] / max(item["height"], 1) - 9 / 16),
        item["width"] * item["height"],
        item["height"],
    ))
    return pool[0]["link"]

@app.task(
    name="tareas.renderizar_short",
    queue="render",
    autoretry_for=(requests.RequestException, subprocess.CalledProcessError),
    retry_backoff=True,
    retry_kwargs={"max_retries": 2},
)
def renderizar_short(payload: dict[str, Any]) -> dict[str, str]:
    if not PEXELS_API_KEY:
        raise RuntimeError("Falta configurar PEXELS_API_KEY")
    job_id = payload["job_id"]
    folder = job_dir(job_id)
    bg_path, out_path = folder / "fondo.mp4", folder / "SHORT_FINAL.mp4"
    search = requests.get(
        "https://api.pexels.com/videos/search",
        params={
            "query": payload["datos"]["busqueda_video"],
            "orientation": "portrait",
            "per_page": 1,
        },
        headers={"Authorization": PEXELS_API_KEY},
        timeout=(10, 30),
    )
    search.raise_for_status()
    video_url = _find_video_url(search.json())
    download = requests.get(video_url, timeout=(10, 90), stream=True)
    download.raise_for_status()
    max_bytes = PEXELS_MAX_DOWNLOAD_MB * 1024 * 1024
    declared_size = int(download.headers.get("Content-Length", "0") or 0)
    if declared_size > max_bytes:
        download.close()
        raise ValueError(f"Vídeo Pexels supera el límite de {PEXELS_MAX_DOWNLOAD_MB} MB")
    downloaded = 0
    try:
        with bg_path.open("wb") as target:
            for chunk in download.iter_content(chunk_size=1024 * 1024):
                if not chunk:
                    continue
                downloaded += len(chunk)
                if downloaded > max_bytes:
                    raise ValueError(f"Vídeo Pexels supera el límite de {PEXELS_MAX_DOWNLOAD_MB} MB")
                target.write(chunk)
    except Exception:
        bg_path.unlink(missing_ok=True)
        raise
    finally:
        download.close()

    style = (
        "FontName=Arial,FontSize=18,PrimaryColour=&H00FFFFFF,"
        "OutlineColour=&H00000000,BorderStyle=1,Outline=2,Alignment=2,MarginV=70"
    )
    subtitle_filter = f"subtitles='{folder / 'subs.srt'}':force_style='{style}'"
    command = [
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
        "-stream_loop", "-1", "-i", str(bg_path), "-i", str(folder / "voz.mp3"),
        "-vf",
        f"scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1,fps=30,format=yuv420p,{subtitle_filter}",
        "-map", "0:v:0", "-map", "1:a:0", "-c:v", "libx264", "-preset", "veryfast",
        "-crf", "23", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k",
        "-shortest", "-movflags", "+faststart", str(out_path),
    ]
    subprocess.run(command, check=True, timeout=900)
    return {"estado": "COMPLETADO", "archivo": str(out_path), "job_id": job_id}
