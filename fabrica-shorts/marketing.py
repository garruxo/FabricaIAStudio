"""Sala de marketing y redes: borradores por plataforma, aprobación y publicación.

Nada se publica sin que el usuario apruebe el borrador y pulse «Publicar». Las cuentas las conecta el propio
usuario (OAuth); las credenciales se guardan solo en este equipo (salida/marketing, permisos 600).
YouTube publica por la API oficial. TikTok, Instagram y Facebook: borrador + paquete para subir a mano
hasta que se conecten sus APIs (ver ACCOUNTS_HELP).
"""
from __future__ import annotations

import io
import json
import os
import re
import secrets
import threading
import time
import unicodedata
import uuid
import zipfile
from pathlib import Path
from urllib.parse import urlencode

import requests
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, StreamingResponse
from pydantic import BaseModel, Field

import cluster

SALIDA = Path(os.getenv("SALIDA_DIR", "./salida")).resolve()
MK_DIR = SALIDA / "marketing"
YT_FILE = MK_DIR / "youtube.json"
PLATFORMS = {"youtube": "YouTube Shorts", "tiktok": "TikTok", "instagram": "Instagram Reels", "facebook": "Facebook Reels"}
YT_SCOPE = "https://www.googleapis.com/auth/youtube.upload https://www.googleapis.com/auth/youtube.readonly"
ACCOUNTS_HELP = {
    "youtube": "Crea un proyecto en console.cloud.google.com, activa «YouTube Data API v3», crea un ID de cliente "
               "OAuth de tipo «Aplicación web» con el URI de redirección que se muestra aquí, y pega el ID y el secreto.",
    "tiktok": "Publicación directa: requiere una app en developers.tiktok.com con «Content Posting API»; sin la "
              "auditoría de TikTok los vídeos solo pueden quedar privados. Mientras tanto: descarga el paquete y súbelo desde la app.",
    "instagram": "Requiere cuenta profesional de Instagram vinculada a una página de Facebook y una app de Meta "
                 "(Graph API). Mientras tanto: descarga el paquete y súbelo desde la app.",
    "facebook": "Requiere una página de Facebook y una app de Meta (Graph API). Mientras tanto: descarga el paquete.",
}

router = APIRouter(prefix="/api/studio/marketing", tags=["studio-marketing"], dependencies=[Depends(cluster.auth_master)])
public_router = APIRouter(prefix="/api/studio/marketing")     # solo el retorno de OAuth (lo abre el navegador)
_oauth_states: dict[str, float] = {}


def _db():
    db = cluster.connect()
    db.execute("""CREATE TABLE IF NOT EXISTS marketing_posts (
        id TEXT PRIMARY KEY, workflow_id TEXT NOT NULL, platform TEXT NOT NULL, title TEXT NOT NULL,
        description TEXT NOT NULL, hashtags TEXT NOT NULL, privacy TEXT NOT NULL DEFAULT 'private',
        status TEXT NOT NULL DEFAULT 'draft', result TEXT, error TEXT, created_at REAL NOT NULL,
        updated_at REAL NOT NULL)""")
    return db


def _private_write(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")
    path.chmod(0o600)


def _yt() -> dict:
    data = json.loads(YT_FILE.read_text(encoding="utf-8")) if YT_FILE.is_file() else {}
    data.setdefault("client_id", os.getenv("YOUTUBE_CLIENT_ID", "").strip())
    data.setdefault("client_secret", os.getenv("YOUTUBE_CLIENT_SECRET", "").strip())
    return data


def _slug(word: str) -> str:
    plain = unicodedata.normalize("NFKD", word).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]", "", plain)


def _workflow(workflow_id: str) -> tuple[dict, dict, Path]:
    with cluster.connect() as db:
        row = db.execute("SELECT * FROM shorts_workflows WHERE id=?", (workflow_id,)).fetchone()
        task = db.execute("SELECT result FROM tasks WHERE id=?", (row["script_task_id"],)).fetchone() if row else None
    video = SALIDA / workflow_id / "SHORT_FINAL.mp4"
    if not row or row["status"] != "COMPLETED" or not video.is_file():
        raise HTTPException(409, "Ese vídeo no está terminado.")
    script = {}
    try:
        from utils import parse_script
        script = parse_script(json.loads(task["result"] or "{}").get("output", "")) if task else {}
    except Exception:
        pass
    return dict(row), script, video


def drafts_for(row: dict, script: dict) -> dict[str, dict]:
    """Textos de partida por plataforma, sacados del guion (sin inventar datos). Se editan antes de aprobar."""
    titulo = (script.get("titulo") or row["topic"]).strip()
    title_case = titulo[:1].upper() + titulo[1:].lower() if titulo.isupper() else titulo
    hook = (script.get("escenas") or [{}])[0].get("texto") or row["topic"]
    words = []
    for e in script.get("escenas") or []:
        words += [_slug(w) for w in (e.get("etiqueta") or "").split() if len(_slug(w)) > 3]
    tags = list(dict.fromkeys(words))[:5]
    cta = script.get("cta") or ""
    return {
        "youtube": {"title": f"{title_case} #Shorts"[:100],
                    "description": "\n\n".join(x for x in (script.get("subtitulo"), hook, cta) if x),
                    "hashtags": " ".join(["#shorts"] + [f"#{t}" for t in tags])},
        "tiktok": {"title": title_case[:90], "description": f"{hook} {cta}".strip(),
                   "hashtags": " ".join(f"#{t}" for t in tags[:5])},
        "instagram": {"title": title_case[:90], "description": f"{hook}\n\n{cta}".strip(),
                      "hashtags": " ".join(["#reels"] + [f"#{t}" for t in tags])},
        "facebook": {"title": title_case[:90], "description": f"{hook}\n\n{cta}".strip(),
                     "hashtags": " ".join(f"#{t}" for t in tags[:3])},
    }


def _post(post_id: str) -> dict:
    with _db() as db:
        row = db.execute("SELECT * FROM marketing_posts WHERE id=?", (post_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Borrador no encontrado.")
    return dict(row)


# ── Borradores y aprobación ──────────────────────────────────────────────
@router.get("")
def overview():
    with cluster.connect() as db:
        videos = db.execute("""SELECT id,topic,updated_at FROM shorts_workflows WHERE status='COMPLETED'
                               ORDER BY updated_at DESC LIMIT 30""").fetchall()
    with _db() as db:
        posts = [dict(r) for r in db.execute("SELECT * FROM marketing_posts ORDER BY created_at DESC LIMIT 200")]
    yt = _yt()
    return {"platforms": PLATFORMS, "videos": [dict(v) for v in videos if (SALIDA / v["id"] / "SHORT_FINAL.mp4").is_file()],
            "posts": posts, "help": ACCOUNTS_HELP,
            "accounts": {"youtube": {"configured": bool(yt.get("client_id") and yt.get("client_secret")),
                                     "connected": bool(yt.get("refresh_token")), "channel": yt.get("channel", ""),
                                     "redirect_uri": yt.get("redirect_uri", "")},
                         "tiktok": {"connected": False}, "instagram": {"connected": False}, "facebook": {"connected": False}}}


class DraftRequest(BaseModel):
    workflow_id: str = Field(pattern=r"^[a-f0-9-]{36}$")
    platforms: list[str] = Field(default_factory=lambda: ["youtube", "tiktok"], max_length=4)


@router.post("/drafts", status_code=201)
def create_drafts(body: DraftRequest):
    row, script, _ = _workflow(body.workflow_id)
    texts, now, ids = drafts_for(row, script), time.time(), []
    with _db() as db:
        for platform in dict.fromkeys(body.platforms):
            if platform not in PLATFORMS:
                raise HTTPException(422, f"Plataforma desconocida: {platform}")
            post_id = str(uuid.uuid4())
            t = texts[platform]
            db.execute("""INSERT INTO marketing_posts(id,workflow_id,platform,title,description,hashtags,created_at,updated_at)
                          VALUES(?,?,?,?,?,?,?,?)""", (post_id, body.workflow_id, platform, t["title"], t["description"],
                                                       t["hashtags"], now, now))
            ids.append(post_id)
        db.commit()
    return {"posts": ids}


class DraftEdit(BaseModel):
    title: str = Field(min_length=1, max_length=100)
    description: str = Field(default="", max_length=4900)
    hashtags: str = Field(default="", max_length=500)
    privacy: str = Field(default="private", pattern="^(private|unlisted|public)$")


@router.put("/posts/{post_id}")
def edit_post(post_id: str, body: DraftEdit):
    if _post(post_id)["status"] not in {"draft", "approved", "failed"}:
        raise HTTPException(409, "Ya publicado: no se puede editar.")
    with _db() as db:
        db.execute("""UPDATE marketing_posts SET title=?,description=?,hashtags=?,privacy=?,status='draft',
                      updated_at=? WHERE id=?""", (body.title, body.description, body.hashtags, body.privacy,
                                                   time.time(), post_id))
        db.commit()
    return _post(post_id)


@router.post("/posts/{post_id}/approve")
def approve_post(post_id: str):
    if _post(post_id)["status"] != "draft":
        raise HTTPException(409, "Solo se aprueban borradores.")
    with _db() as db:
        db.execute("UPDATE marketing_posts SET status='approved',updated_at=? WHERE id=?", (time.time(), post_id))
        db.commit()
    return _post(post_id)


@router.delete("/posts/{post_id}")
def delete_post(post_id: str):
    if _post(post_id)["status"] in {"publishing", "published"}:
        raise HTTPException(409, "Ya publicado: bórralo desde la propia plataforma.")
    with _db() as db:
        db.execute("DELETE FROM marketing_posts WHERE id=?", (post_id,))
        db.commit()
    return {"deleted": post_id}


@router.get("/posts/{post_id}/package")
def package(post_id: str):
    """Vídeo + textos listos para subir a mano (TikTok, Instagram, Facebook o YouTube)."""
    post = _post(post_id)
    _, _, video = _workflow(post["workflow_id"])
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as z:
        z.write(video, "video.mp4")
        z.writestr("texto.txt", f"{post['title']}\n\n{post['description']}\n\n{post['hashtags']}\n")
    buf.seek(0)
    name = f"{post['platform']}-{_slug(post['title'])[:40] or 'video'}.zip"
    return StreamingResponse(buf, media_type="application/zip", headers={"Content-Disposition": f'attachment; filename="{name}"'})


# ── Publicación (solo tras aprobar) ──────────────────────────────────────
@router.post("/posts/{post_id}/publish", status_code=202)
def publish(post_id: str):
    post = _post(post_id)
    if post["status"] != "approved":
        raise HTTPException(409, "Primero revisa y aprueba el borrador.")
    if post["platform"] != "youtube":
        raise HTTPException(409, f"{PLATFORMS[post['platform']]} aún no tiene publicación directa: descarga el paquete. "
                                 + ACCOUNTS_HELP[post["platform"]])
    if not _yt().get("refresh_token"):
        raise HTTPException(409, "Conecta tu canal de YouTube primero.")
    with _db() as db:
        db.execute("UPDATE marketing_posts SET status='publishing',error=NULL,updated_at=? WHERE id=?", (time.time(), post_id))
        db.commit()
    threading.Thread(target=_publish_youtube, args=(post_id,), daemon=True).start()
    return {"status": "publishing"}


def _yt_access_token() -> str:
    yt = _yt()
    r = requests.post("https://oauth2.googleapis.com/token", data={
        "client_id": yt["client_id"], "client_secret": yt["client_secret"],
        "refresh_token": yt["refresh_token"], "grant_type": "refresh_token"}, timeout=30)
    if r.status_code != 200:
        raise RuntimeError("YouTube rechazó la sesión; vuelve a conectar el canal.")
    return r.json()["access_token"]


def _publish_youtube(post_id: str) -> None:
    post = _post(post_id)
    try:
        _, _, video = _workflow(post["workflow_id"])
        token = _yt_access_token()
        tags = [t.lstrip("#") for t in post["hashtags"].split() if t.startswith("#")][:15]
        meta = {"snippet": {"title": post["title"], "description": f"{post['description']}\n\n{post['hashtags']}".strip(),
                            "tags": tags, "categoryId": "22"},
                "status": {"privacyStatus": post["privacy"], "selfDeclaredMadeForKids": False}}
        start = requests.post("https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status",
                              headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json",
                                       "X-Upload-Content-Type": "video/mp4",
                                       "X-Upload-Content-Length": str(video.stat().st_size)},
                              data=json.dumps(meta), timeout=60)
        if start.status_code != 200 or "Location" not in start.headers:
            raise RuntimeError(f"YouTube no aceptó la subida ({start.status_code}): {start.text[:300]}")
        with video.open("rb") as data:
            done = requests.put(start.headers["Location"], headers={"Authorization": f"Bearer {token}",
                                                                   "Content-Type": "video/mp4"}, data=data, timeout=1800)
        if done.status_code not in {200, 201}:
            raise RuntimeError(f"La subida falló ({done.status_code}): {done.text[:300]}")
        video_id = done.json()["id"]
        result = {"url": f"https://youtube.com/shorts/{video_id}", "video_id": video_id, "privacy": post["privacy"]}
        with _db() as db:
            db.execute("UPDATE marketing_posts SET status='published',result=?,updated_at=? WHERE id=?",
                       (json.dumps(result), time.time(), post_id))
            db.commit()
    except Exception as exc:
        with _db() as db:
            db.execute("UPDATE marketing_posts SET status='failed',error=?,updated_at=? WHERE id=?",
                       (str(exc)[:800], time.time(), post_id))
            db.commit()


# ── Conexión de la cuenta de YouTube (OAuth del propio usuario) ──────────
class YoutubeClient(BaseModel):
    client_id: str = Field(min_length=10, max_length=200, pattern=r"^[\w.-]+\.apps\.googleusercontent\.com$")
    client_secret: str = Field(min_length=10, max_length=200)
    redirect_uri: str = Field(pattern=r"^https?://[\w.:-]+/api/studio/marketing/youtube/callback$")


@router.post("/youtube/client")
def youtube_client(body: YoutubeClient):
    data = _yt() | body.model_dump()
    _private_write(YT_FILE, data)
    return {"configured": True}


@router.get("/youtube/connect")
def youtube_connect():
    yt = _yt()
    if not (yt.get("client_id") and yt.get("redirect_uri")):
        raise HTTPException(409, "Primero guarda el ID y el secreto de cliente de Google.")
    state = secrets.token_urlsafe(24)
    _oauth_states[state] = time.time()
    url = "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode({
        "client_id": yt["client_id"], "redirect_uri": yt["redirect_uri"], "response_type": "code",
        "scope": YT_SCOPE, "access_type": "offline", "prompt": "consent", "state": state})
    return {"url": url}


@router.post("/youtube/disconnect")
def youtube_disconnect():
    data = _yt()
    data.pop("refresh_token", None)
    data.pop("channel", None)
    _private_write(YT_FILE, data)
    return {"connected": False}


@public_router.get("/youtube/callback", response_class=HTMLResponse)
def youtube_callback(request: Request, code: str = "", state: str = "", error: str = ""):
    issued = _oauth_states.pop(state, 0)
    if error or not code or time.time() - issued > 900:
        return HTMLResponse("<h2>No se conectó YouTube.</h2><p>Vuelve a intentarlo desde GÉNESIS.</p>", status_code=400)
    yt = _yt()
    r = requests.post("https://oauth2.googleapis.com/token", data={
        "code": code, "client_id": yt["client_id"], "client_secret": yt["client_secret"],
        "redirect_uri": yt["redirect_uri"], "grant_type": "authorization_code"}, timeout=30)
    if r.status_code != 200 or "refresh_token" not in r.json():
        return HTMLResponse("<h2>Google no devolvió el permiso.</h2><p>Vuelve a intentarlo.</p>", status_code=400)
    yt["refresh_token"] = r.json()["refresh_token"]
    try:
        me = requests.get("https://www.googleapis.com/youtube/v3/channels?part=snippet&mine=true",
                          headers={"Authorization": f"Bearer {r.json()['access_token']}"}, timeout=30).json()
        yt["channel"] = me["items"][0]["snippet"]["title"]
    except Exception:
        yt["channel"] = "conectado"
    _private_write(YT_FILE, yt)
    return HTMLResponse(f"<h2>Canal «{yt['channel']}» conectado a GÉNESIS.</h2><p>Ya puedes cerrar esta pestaña.</p>")
