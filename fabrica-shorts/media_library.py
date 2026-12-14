"""Biblioteca del estudio: personajes narradores, voces (Edge-TTS, multilingüe) e imágenes (Pixabay).

Todo es reutilizable entre producciones. Nada se publica ni se gasta: Edge-TTS y Pixabay son gratuitos.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import time
import uuid
from pathlib import Path

import requests
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

import cluster

router = APIRouter(prefix="/api/studio/library", tags=["studio-biblioteca"], dependencies=[Depends(cluster.auth_master)])
SALIDA = Path(os.getenv("SALIDA_DIR", "./salida")).resolve()
LIB_DIR = SALIDA / "biblioteca"
CUSTOM_CHARACTERS = LIB_DIR / "personajes.json"

LANGUAGES = {"es": "español", "en": "inglés", "pt": "portugués", "fr": "francés", "it": "italiano",
             "de": "alemán", "ca": "catalán", "gl": "gallego", "eu": "euskera", "nl": "neerlandés",
             "ja": "japonés", "ko": "coreano", "zh": "chino", "ar": "árabe", "ru": "ruso", "hi": "hindi"}

# Narradores originales listos para usar; cada uno con voz, idioma y forma de hablar propios.
CHARACTERS = [
    {"handle": "lucas", "name": "Lucas", "lang": "es", "voice": "es-ES-AlvaroNeural",
     "tone": "divulgador curioso y cercano, frases cortas con datos sorprendentes", "genre": "curiosidades"},
    {"handle": "elvira", "name": "Elvira", "lang": "es", "voice": "es-ES-ElviraNeural",
     "tone": "narradora de misterios, pausada y con intriga", "genre": "misterio e historia"},
    {"handle": "jorge", "name": "Jorge", "lang": "es", "voice": "es-MX-JorgeNeural",
     "tone": "explica tecnología y trucos prácticos con energía", "genre": "tecnología"},
    {"handle": "dalia", "name": "Dalia", "lang": "es", "voice": "es-MX-DaliaNeural",
     "tone": "motivadora y positiva, consejos de vida y bienestar", "genre": "bienestar"},
    {"handle": "tomas", "name": "Tomás", "lang": "es", "voice": "es-AR-TomasNeural",
     "tone": "humor ligero y anécdotas, habla como un amigo", "genre": "humor y anécdotas"},
    {"handle": "salome", "name": "Salomé", "lang": "es", "voice": "es-CO-SalomeNeural",
     "tone": "cuenta historias de naturaleza y animales con calidez", "genre": "naturaleza"},
    {"handle": "max", "name": "Max", "lang": "en", "voice": "en-US-GuyNeural",
     "tone": "energetic storyteller for fun facts", "genre": "fun facts"},
    {"handle": "ava", "name": "Ava", "lang": "en", "voice": "en-US-JennyNeural",
     "tone": "calm and clear explainer", "genre": "explainers"},
    {"handle": "ines", "name": "Inês", "lang": "pt", "voice": "pt-BR-FranciscaNeural",
     "tone": "curiosidades com entusiasmo", "genre": "curiosidades"},
    {"handle": "camille", "name": "Camille", "lang": "fr", "voice": "fr-FR-YvetteNeural",
     "tone": "raconte l'histoire avec élégance", "genre": "histoire"},
    {"handle": "giulia", "name": "Giulia", "lang": "it", "voice": "it-IT-IsabellaNeural",
     "tone": "racconta curiosità con passione", "genre": "curiosità"},
    {"handle": "klaus", "name": "Klaus", "lang": "de", "voice": "de-DE-ChristophNeural",
     "tone": "erklärt Wissenschaft klar und ruhig", "genre": "Wissenschaft"},
]

PIXABAY_CATEGORIES = ("backgrounds", "fashion", "nature", "science", "education", "feelings", "health", "people",
                      "religion", "places", "animals", "industry", "computer", "food", "sports",
                      "transportation", "travel", "buildings", "business", "music")
CATEGORIES_ES = dict(zip(PIXABAY_CATEGORIES, ("fondos", "moda", "naturaleza", "ciencia", "educación", "emociones",
                                              "salud", "personas", "religión", "lugares", "animales", "industria",
                                              "informática", "comida", "deportes", "transporte", "viajes",
                                              "edificios", "negocios", "música")))
_voices_cache: dict = {"at": 0.0, "items": []}


def voices() -> list[dict]:
    """Todas las voces de Edge-TTS (unas 300, decenas de idiomas); se guardan en memoria 24 h."""
    if time.time() - _voices_cache["at"] > 86400 or not _voices_cache["items"]:
        import edge_tts
        raw = asyncio.run(edge_tts.list_voices())
        _voices_cache["items"] = sorted(
            ({"id": v["ShortName"], "locale": v["Locale"], "lang": v["Locale"].split("-")[0],
              "gender": "mujer" if v.get("Gender") == "Female" else "hombre",
              "styles": (v.get("VoiceTag") or {}).get("VoicePersonalities") or []} for v in raw),
            key=lambda v: (v["lang"] != "es", v["locale"], v["id"]))
        _voices_cache["at"] = time.time()
    return _voices_cache["items"]


def characters() -> list[dict]:
    custom = json.loads(CUSTOM_CHARACTERS.read_text(encoding="utf-8")) if CUSTOM_CHARACTERS.is_file() else []
    return CHARACTERS + [dict(c, custom=True) for c in custom]


def character(handle: str) -> dict | None:
    handle = (handle or "").lstrip("@").lower()
    return next((c for c in characters() if c["handle"] == handle), None)


def script_persona(handle: str, lang: str = "") -> str:
    """Instrucciones extra para el guion: quién narra y en qué idioma."""
    c = character(handle)
    lang = lang or (c["lang"] if c else "es")
    parts = []
    if c:
        parts.append(f'El narrador ("personaje") es {c["name"]}: {c["tone"]}. Usa "{c["name"]}" como personaje.')
    if lang != "es":
        parts.append(f"Escribe titulo, subtitulo, textos de las escenas y cta en {LANGUAGES.get(lang, lang)}; "
                     "las claves del JSON y las búsquedas siguen igual (búsquedas en inglés).")
    return "\n".join(parts)


def voice_for(handle: str = "", voice: str = "", lang: str = "", default: str = "es-ES-AlvaroNeural") -> str:
    known = {v["id"] for v in voices()}
    if voice in known:
        return voice
    c = character(handle)
    if c and c["voice"] in known:
        return c["voice"]
    lang = lang or (c["lang"] if c else "")
    if lang and lang != "es":
        return next((v["id"] for v in voices() if v["lang"] == lang), default)
    return default


# ── API ────────────────────────────────────────────────────────────────────
@router.get("")
def library_overview():
    return {"characters": characters(), "languages": LANGUAGES,
            "image_categories": CATEGORIES_ES, "images": saved_images(),
            "pixabay": bool(os.getenv("PIXABAY_API_KEY", "").strip())}


@router.get("/voices")
def list_voices(lang: str = ""):
    items = voices()
    return {"voices": [v for v in items if not lang or v["lang"] == lang], "total": len(items)}


SAMPLE_TEXT = {"es": "Hola, soy una de las voces de Génesis. Así sonaría tu vídeo.",
               "en": "Hi, I am one of the Genesis voices. This is how your video would sound.",
               "pt": "Olá, sou uma das vozes do Génesis. Assim soaria o seu vídeo.",
               "fr": "Bonjour, je suis l'une des voix de Genesis. Voici comment sonnerait votre vidéo."}


@router.get("/voices/preview")
def preview_voice(voice: str, text: str = ""):
    import edge_tts
    if voice not in {v["id"] for v in voices()}:
        raise HTTPException(404, "Voz desconocida.")
    out = LIB_DIR / "muestras" / f"{voice}.mp3"
    out.parent.mkdir(parents=True, exist_ok=True)
    text = text.strip()[:300] or SAMPLE_TEXT.get(voice.split("-")[0], SAMPLE_TEXT["en"])
    if text != SAMPLE_TEXT.get(voice.split("-")[0]) or not out.is_file():
        asyncio.run(edge_tts.Communicate(text, voice).save(str(out)))
    return FileResponse(out, media_type="audio/mpeg")


class Character(BaseModel):
    name: str = Field(min_length=2, max_length=28)
    voice: str = Field(pattern=r"^[a-z]{2,3}-[A-Za-z0-9-]+Neural$")
    tone: str = Field(min_length=3, max_length=200)
    genre: str = Field(default="", max_length=60)


@router.post("/characters", status_code=201)
def add_character(body: Character):
    handle = re.sub(r"[^a-z0-9]", "", body.name.lower()) or uuid.uuid4().hex[:6]
    if character(handle):
        raise HTTPException(409, "Ya hay un personaje con ese nombre.")
    custom = json.loads(CUSTOM_CHARACTERS.read_text(encoding="utf-8")) if CUSTOM_CHARACTERS.is_file() else []
    item = {"handle": handle, "name": body.name, "lang": body.voice.split("-")[0], "voice": body.voice,
            "tone": body.tone, "genre": body.genre}
    CUSTOM_CHARACTERS.parent.mkdir(parents=True, exist_ok=True)
    CUSTOM_CHARACTERS.write_text(json.dumps(custom + [item], ensure_ascii=False, indent=1), encoding="utf-8")
    return item


@router.delete("/characters/{handle}")
def delete_character(handle: str):
    custom = json.loads(CUSTOM_CHARACTERS.read_text(encoding="utf-8")) if CUSTOM_CHARACTERS.is_file() else []
    left = [c for c in custom if c["handle"] != handle]
    if len(left) == len(custom):
        raise HTTPException(404, "Solo se pueden borrar personajes creados por ti.")
    CUSTOM_CHARACTERS.write_text(json.dumps(left, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"deleted": handle}


@router.get("/images/search")
def search_images(q: str = "", category: str = "", orientation: str = "vertical", page: int = 1):
    key = os.getenv("PIXABAY_API_KEY", "").strip()
    if not key:
        raise HTTPException(409, "Falta PIXABAY_API_KEY en .env.")
    params = {"key": key, "q": q[:100], "image_type": "photo", "safesearch": "true", "per_page": 24,
              "page": max(1, min(20, page)), "orientation": orientation if orientation in {"vertical", "horizontal"} else "all"}
    if category in PIXABAY_CATEGORIES:
        params["category"] = category
    r = requests.get("https://pixabay.com/api/", params=params, timeout=(10, 30))
    r.raise_for_status()
    return {"total": r.json().get("totalHits", 0), "images": [
        {"id": h["id"], "preview": h.get("webformatURL"), "url": h.get("largeImageURL"), "tags": h.get("tags", ""),
         "author": h.get("user", ""), "size": [h.get("imageWidth"), h.get("imageHeight")]}
        for h in r.json().get("hits", [])]}


class SaveImage(BaseModel):
    id: int
    url: str = Field(pattern=r"^https://(cdn\.)?pixabay\.com/")
    category: str = Field(default="varias", pattern=r"^[a-záéíóúñ ]{1,30}$")
    tags: str = Field(default="", max_length=200)


@router.post("/images", status_code=201)
def save_image(body: SaveImage):
    """Pixabay no permite enlazar sus imágenes en caliente: se descargan a la biblioteca local."""
    folder = LIB_DIR / "imagenes" / body.category
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"pixabay-{body.id}.jpg"
    r = requests.get(body.url, timeout=(10, 60))
    r.raise_for_status()
    if not r.headers.get("content-type", "").startswith("image/") or len(r.content) > 25 << 20:
        raise HTTPException(422, "La descarga no es una imagen válida.")
    target.write_bytes(r.content)
    (folder / f"pixabay-{body.id}.txt").write_text(body.tags, encoding="utf-8")
    return {"saved": f"{body.category}/{target.name}"}


def saved_images() -> list[dict]:
    root = LIB_DIR / "imagenes"
    if not root.is_dir():
        return []
    return [{"path": f"{p.parent.name}/{p.name}", "category": p.parent.name,
             "tags": p.with_suffix(".txt").read_text(encoding="utf-8") if p.with_suffix(".txt").is_file() else ""}
            for p in sorted(root.glob("*/*.jpg"))]


@router.get("/images/file/{category}/{name}")
def image_file(category: str, name: str):
    target = (LIB_DIR / "imagenes" / category / name).resolve()
    if (LIB_DIR / "imagenes") not in target.parents or not target.is_file():
        raise HTTPException(404, "No existe.")
    return FileResponse(target, media_type="image/jpeg")


def images_for(query: str, limit: int = 1) -> list[Path]:
    """Imágenes de la biblioteca cuyas etiquetas encajan con la búsqueda (respaldo cuando no hay vídeo)."""
    words = {w for w in re.findall(r"[a-z]+", query.lower()) if len(w) > 2}
    scored = []
    for item in saved_images():
        hits = len(words & set(re.findall(r"[a-z]+", item["tags"].lower())))
        if hits:
            scored.append((-hits, item["path"]))
    return [LIB_DIR / "imagenes" / p for _, p in sorted(scored)[:limit]]
