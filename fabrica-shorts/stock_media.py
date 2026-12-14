"""Clips de fondo de bancos gratuitos: Pixabay (preferido) y Pexels (respaldo).

Las claves se leen del entorno (PIXABAY_API_KEY, PEXELS_API_KEY). Sin ninguna, `available()` es False
y el short se monta con el fondo animado de la plantilla.
"""
from __future__ import annotations

import os
from pathlib import Path

import requests

MAX_MB = int(os.getenv("PEXELS_MAX_DOWNLOAD_MB", "180"))
PIXABAY_SIZES = ("large", "medium", "small")   # el de más resolución que no pase de 30 MB


def _key(name: str) -> str:
    return os.getenv(name, "").strip()


def available() -> bool:
    return bool(_key("PIXABAY_API_KEY") or _key("PEXELS_API_KEY"))


def provider_name() -> str:
    return "Pixabay" if _key("PIXABAY_API_KEY") else "Pexels" if _key("PEXELS_API_KEY") else ""


def _pixabay_urls(query: str) -> list[str]:
    response = requests.get("https://pixabay.com/api/videos/",
                            params={"key": _key("PIXABAY_API_KEY"), "q": query[:100], "per_page": 10,
                                    "safesearch": "true", "order": "popular"}, timeout=(10, 30))
    response.raise_for_status()
    urls = []
    for hit in response.json().get("hits", []):
        videos = hit.get("videos") or {}
        for size in PIXABAY_SIZES:
            item = videos.get(size) or {}
            limit = 30 << 20 if size == "large" else MAX_MB << 20   # el grande solo si no pesa demasiado
            if str(item.get("url", "")).startswith("https://") and 0 < int(item.get("size") or 0) <= limit:
                urls.append(item["url"])
                break
    return urls


def _pexels_urls(query: str) -> list[str]:
    response = requests.get("https://api.pexels.com/videos/search",
                            params={"query": query[:100], "orientation": "portrait", "per_page": 10},
                            headers={"Authorization": _key("PEXELS_API_KEY")}, timeout=(10, 30))
    response.raise_for_status()
    urls = []
    for video in response.json().get("videos", []):
        files = sorted((f for f in video.get("video_files", []) if str(f.get("link", "")).startswith("https://")
                        and int(f.get("height") or 0) <= 1920), key=lambda f: -int(f.get("height") or 0))
        if files:
            urls.append(files[0]["link"])
    return urls


def search(query: str) -> list[str]:
    """URLs de clips para la búsqueda, del mejor proveedor disponible."""
    urls: list[str] = []
    if _key("PIXABAY_API_KEY"):
        urls = _pixabay_urls(query)
    if not urls and _key("PEXELS_API_KEY"):
        urls = _pexels_urls(query)
    return urls


def download(url: str, target: Path) -> Path:
    max_bytes = MAX_MB << 20
    target.parent.mkdir(parents=True, exist_ok=True)
    with requests.get(url, stream=True, timeout=(10, 90)) as response:
        response.raise_for_status()
        total = 0
        try:
            with target.open("wb") as out:
                for chunk in response.iter_content(1 << 20):
                    total += len(chunk)
                    if total > max_bytes:
                        raise ValueError(f"El clip supera {MAX_MB} MB.")
                    out.write(chunk)
        except Exception:
            target.unlink(missing_ok=True)
            raise
    return target


def clips_for(queries: list[str], folder: Path, limit: int = 6) -> list[Path]:
    """Un clip distinto por búsqueda (sin repetir URL); se salta la búsqueda que no dé resultados."""
    used, out = set(), []
    for index, query in enumerate(q for q in queries if q.strip()):
        if len(out) >= limit:
            break
        try:
            url = next((u for u in search(query) if u not in used), None)
            if url:
                used.add(url)
                out.append(download(url, folder / f"clip{index}.mp4"))
        except (requests.RequestException, ValueError):
            continue
    return out
