"""Explicit analysis requests use only an operator-configured Ollama instance."""
import base64
import json
import os
import subprocess
from urllib.parse import urlsplit

from fastapi import HTTPException
import requests

FIELDS = ("forma", "colores_materiales", "vestuario_accesorios", "rasgos", "estilo",
          "expresiones", "posturas_movimientos", "escenas", "incertidumbres")
DEMUX = {"image/png": "png_pipe", "image/jpeg": "jpeg_pipe", "image/webp": "webp_pipe",
         "video/mp4": "mov", "video/quicktime": "mov", "video/webm": "matroska",
         "audio/mp4": "mov", "audio/mpeg": "mp3", "audio/wav": "wav"}


def frames(path, media):
    base = ["-protocol_whitelist", "file", "-f", DEMUX[media]]
    times = [0]
    if media.startswith("video/"):
        duration = subprocess.run(
            ["ffprobe", "-v", "error", *base, "-show_entries", "format=duration",
             "-of", "csv=p=0", str(path)], capture_output=True, check=True, timeout=12,
        ).stdout.strip()
        try:
            seconds = float(duration)
            if 1 < seconds < 86400:
                times = [seconds * ratio for ratio in (.15, .5, .85)]
        except ValueError:
            pass
    images = []
    for timestamp in times:
        jpeg = subprocess.run(
            ["ffmpeg", "-v", "error", "-ss", str(timestamp), *base, "-i", str(path), "-an",
             "-frames:v", "1", "-vf", "scale=768:768:force_original_aspect_ratio=decrease",
             "-threads", "1", "-c:v", "mjpeg", "-f", "image2pipe", "pipe:1"],
            capture_output=True, check=True, timeout=20,
        ).stdout
        if jpeg and len(jpeg) <= 1024**2:
            images.append(base64.b64encode(jpeg).decode("ascii"))
    if not images:
        raise HTTPException(422, "No se pudo extraer un fotograma válido.")
    return images


def analyze(references, directory):
    model = os.getenv("GENESIS_VISION_MODEL", "").strip()
    url = os.getenv("GENESIS_VISION_OLLAMA_URL", "").strip().rstrip("/")
    parsed = urlsplit(url)
    if not model or parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username:
        raise HTTPException(409, "No hay un motor Ollama de visión configurado. Las referencias siguen guardadas.")
    report = []
    with requests.Session() as session:
        session.trust_env = False
        for row in references:
            media = row["media_type"]
            path = directory / row["id"]
            if media == "text/plain":
                report.append({"archivo": row["name"], "extracto": path.read_text(encoding="utf-8")[:1800]})
                continue
            if not media.startswith(("image/", "video/")):
                report.append({"archivo": row["name"], "estado": "Sin análisis para este formato"})
                continue
            try:
                images = frames(path, media)
                prompt = ("Describe solo lo observable en los fotogramas, en español, sin identificar personas "
                          "ni inventar detalles. Devuelve un objeto JSON con cadenas para estos campos: "
                          + ", ".join(FIELDS) + ". Indica las incertidumbres.")
                with session.post(url + "/api/generate", json={
                    "model": model, "prompt": prompt, "images": images, "format": "json", "stream": False,
                    "options": {"num_predict": 650},
                }, timeout=(5, 65), allow_redirects=False, stream=True) as response:
                    response.raise_for_status()
                    if response.status_code != 200:
                        raise ValueError()
                    data = bytearray()
                    for chunk in response.iter_content(8192):
                        data.extend(chunk)
                        if len(data) > 1024**2:
                            raise ValueError()
                result = json.loads(json.loads(data)["response"])
                if not isinstance(result, dict):
                    raise ValueError()
                values = {key: result[key][:700] for key in FIELDS if isinstance(result.get(key), str) and result[key].strip()}
                if not values:
                    raise ValueError()
            except (OSError, requests.RequestException, subprocess.SubprocessError, ValueError, KeyError) as error:
                raise HTTPException(502, f"No se pudo analizar {row['name']} con el motor configurado.") from error
            report.append({"archivo": row["name"], "motor": model, "fotogramas": len(images), "ficha": values})
    if not any("ficha" in item or "extracto" in item for item in report):
        raise HTTPException(409, "No hay referencias con un tipo de análisis disponible.")
    return report
