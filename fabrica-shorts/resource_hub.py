"""Biblioteca de recursos de GÉNESIS: lo que busca el máster, lo que aportan los nodos y lo que se adjunta en el chat.

Tres entradas, un solo catálogo (salida/biblioteca/recursos/catalogo.json):
- Búsqueda autónoma en fuentes libres sin cuenta (Poly Haven y ambientCG, todo CC0). Se guarda autor,
  licencia y página de origen de cada recurso.
- Aportaciones de los nodos: cada obrero puede subir lo que tenga en su carpeta compartida.
- Adjuntos del chat: imágenes, vídeo, audio, texto y archivos que el usuario da como referencia.
Todo se queda en local; nada se publica.
"""
from __future__ import annotations

import io
import json
import os
import re
import threading
import time
import uuid
import zipfile
from pathlib import Path
from urllib.parse import urlparse

import requests
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel

import cluster

router = APIRouter(prefix="/api/studio/resources", tags=["studio-recursos"], dependencies=[Depends(cluster.auth_master)])
node_router = APIRouter(prefix="/api/cluster/resources", tags=["cluster-recursos"], dependencies=[Depends(cluster.auth)])

SALIDA = Path(os.getenv("SALIDA_DIR", "./salida")).resolve()
ROOT = SALIDA / "biblioteca" / "recursos"
CATALOG = ROOT / "catalogo.json"
MAX_UPLOAD = int(os.getenv("RESOURCE_MAX_UPLOAD_MB", "200")) * 1024 * 1024        # por archivo (chat o nodo)
MAX_NODE_TOTAL = int(os.getenv("RESOURCE_MAX_NODE_GB", "2")) * 1024 ** 3          # lo que guarda el máster de cada nodo
MAX_FETCH = int(os.getenv("RESOURCE_MAX_FETCH_MB", "150")) * 1024 * 1024          # por descarga de una fuente libre
AGENT = {"User-Agent": "GENESIS-studio/1.0 (recursos CC0)"}
ALLOWED_HOSTS = ("polyhaven.org", "polyhaven.com", "ambientcg.com")
_lock = threading.Lock()
_cache: dict[str, tuple[float, dict]] = {}

KINDS = {   # extensión → tipo
    "imagen": (".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"),
    "video": (".mp4", ".webm", ".mov", ".mkv"),
    "audio": (".mp3", ".wav", ".ogg", ".m4a", ".flac"),
    "texto": (".txt", ".md", ".json", ".csv", ".srt"),
    "modelo": (".glb", ".gltf", ".fbx", ".obj", ".blend", ".stl", ".3mf"),
    "archivo": (".pdf", ".zip", ".hdr", ".exr", ".svg"),
}
# Las fuentes libres están en inglés: palabras frecuentes en español → inglés.
WORDS_ES = {"rata": "rat", "raton": "mouse", "silla": "chair", "mesa": "table", "madera": "wood", "gorra": "cap",
            "tela": "fabric", "ropa": "fabric", "cuero": "leather", "ladrillo": "brick", "suelo": "floor",
            "cielo": "sky", "ciudad": "city", "calle": "street", "arbol": "tree", "roca": "rock", "piedra": "stone",
            "hierba": "grass", "cesped": "grass", "zapatilla": "shoe", "zapato": "shoe", "pelo": "hair",
            "pelaje": "fur", "metal": "metal", "oro": "gold", "hormigon": "concrete", "asfalto": "asphalt",
            "pared": "wall", "noche": "night", "atardecer": "sunset", "playa": "beach", "bosque": "forest",
            "planta": "plant", "lampara": "lamp", "coche": "car", "caja": "box", "barril": "barrel",
            "sofa": "sofa", "cama": "bed", "estanteria": "shelf", "botella": "bottle", "nieve": "snow",
            "arena": "sand", "agua": "water", "baldosa": "tiles", "azulejo": "tiles", "alfombra": "carpet",
            "interior": "indoor", "exterior": "outdoor", "estudio": "studio"}


def kind_of(name: str) -> str | None:
    ext = Path(name).suffix.lower()
    return next((k for k, exts in KINDS.items() if ext in exts), None)


def norm(text: str) -> str:
    t = text.lower()
    for a, b in zip("áéíóúüñ", "aeiouun"):
        t = t.replace(a, b)
    return t


def terms(query: str) -> list[str]:
    words = [w for w in re.findall(r"[a-z0-9]+", norm(query)) if len(w) > 2]
    return list(dict.fromkeys(WORDS_ES.get(w, w) for w in words))


# ---------- catálogo ----------

def catalog() -> list[dict]:
    try:
        return json.loads(CATALOG.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return []


def _save(items: list[dict]):
    ROOT.mkdir(parents=True, exist_ok=True)
    tmp = CATALOG.with_suffix(".tmp")
    tmp.write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(CATALOG)


def add(entry: dict) -> dict:
    with _lock:
        items = catalog()
        items = [e for e in items if e["id"] != entry["id"]] + [entry]
        _save(items)
    return entry


def get(resource_id: str) -> dict | None:
    return next((e for e in catalog() if e["id"] == resource_id), None)


def search_local(query: str = "", kind: str = "") -> list[dict]:
    words = terms(query) + [w for w in re.findall(r"[a-z0-9]+", norm(query)) if len(w) > 2]
    out = []
    for e in catalog():
        if kind and e.get("tipo") != kind:
            continue
        hay = norm(" ".join([e.get("nombre", ""), e.get("nota", ""), " ".join(e.get("etiquetas", [])), e.get("texto", "")[:2000]]))
        if not words or any(w in hay for w in words):
            out.append(e)
    return sorted(out, key=lambda e: -e.get("creado", 0))


def file_path(entry: dict) -> Path | None:
    main = entry.get("principal")
    if not main:
        return None
    path = (ROOT / main).resolve()
    return path if path.is_file() and ROOT.resolve() in path.parents else None


# ---------- búsqueda en fuentes libres (CC0, sin cuenta) ----------

def _get_json(url: str, ttl: float = 3600) -> dict:
    hit = _cache.get(url)
    if hit and time.time() - hit[0] < ttl:
        return hit[1]
    r = requests.get(url, headers=AGENT, timeout=25)
    r.raise_for_status()
    data = r.json()
    _cache[url] = (time.time(), data)
    return data


def search_polyhaven(words: list[str], kind: str, limit: int) -> list[dict]:
    ph_type = {"modelo": "models", "textura": "textures", "hdri": "hdris"}[kind]
    assets = _get_json(f"https://api.polyhaven.com/assets?t={ph_type}")
    scored = []
    for slug, a in assets.items():
        hay = norm(" ".join([slug, a.get("name", ""), " ".join(a.get("tags", [])), " ".join(a.get("categories", []))]))
        score = sum(bool(re.search(r"\b" + re.escape(w) + r"(?:s|es)?\b", hay)) for w in words)   # «rat» no debe casar con «decorative»
        if score:
            scored.append((score, a.get("download_count", 0), slug, a))
    scored.sort(key=lambda s: (-s[0], -s[1]))
    scored = [x for x in scored if x[0] == scored[0][0]] if scored else []   # solo los que casan con más palabras
    return [{"fuente": "polyhaven", "id_fuente": slug, "tipo": kind, "puntos": score, "nombre": a.get("name", slug),
             "autor": ", ".join(a.get("authors", {}).keys()), "licencia": "CC0 1.0",
             "web": f"https://polyhaven.com/a/{slug}", "miniatura": a.get("thumbnail_url", ""),
             "etiquetas": a.get("tags", [])[:12]} for _, _, slug, a in scored[:limit]]


def search_ambientcg(words: list[str], limit: int) -> list[dict]:
    q = " ".join(words)
    data = _get_json(f"https://ambientcg.com/api/v2/full_json?q={requests.utils.quote(q)}&type=Material"
                     f"&limit={limit}&include=tagData,previewData")
    out = []
    for a in data.get("foundAssets", [])[:limit]:
        prev = a.get("previewImage", {}) or {}
        out.append({"fuente": "ambientcg", "id_fuente": a["assetId"], "tipo": "textura", "puntos": len(words),
                    "nombre": a.get("displayName", a["assetId"]), "autor": "ambientCG (Lennart Demes)",
                    "licencia": "CC0 1.0", "web": f"https://ambientcg.com/view?id={a['assetId']}",
                    "miniatura": prev.get("256-PNG") or prev.get("128-PNG") or "", "etiquetas": a.get("tags", [])[:12]})
    return out


def search_online(query: str, kind: str = "", limit: int = 8) -> list[dict]:
    words = terms(query)
    if not words:
        return []
    kinds = [kind] if kind in ("modelo", "textura", "hdri") else ["modelo", "textura", "hdri"]
    out, errors = [], []
    for k in kinds:
        try:
            out += search_polyhaven(words, k, limit)
        except requests.RequestException as exc:
            errors.append(f"Poly Haven: {exc.__class__.__name__}")
    if "textura" in kinds:
        try:
            out += search_ambientcg(words, limit)
        except requests.RequestException as exc:
            errors.append(f"ambientCG: {exc.__class__.__name__}")
    out.sort(key=lambda x: -x.get("puntos", 0))
    if errors and not out:
        raise HTTPException(502, "No se pudo consultar las fuentes libres: " + "; ".join(errors))
    return out


def _download(url: str, target: Path, budget: list[int]):
    host = urlparse(url).hostname or ""
    if urlparse(url).scheme != "https" or not any(host == h or host.endswith("." + h) for h in ALLOWED_HOSTS):
        raise HTTPException(400, "Origen de descarga no permitido.")
    target.parent.mkdir(parents=True, exist_ok=True)
    with requests.get(url, headers=AGENT, timeout=60, stream=True) as r:
        r.raise_for_status()
        with target.open("wb") as out:
            for chunk in r.iter_content(1 << 16):
                budget[0] += len(chunk)
                if budget[0] > MAX_FETCH:
                    raise HTTPException(413, "El recurso supera el límite de descarga.")
                out.write(chunk)


def _safe_rel(rel: str) -> str:
    parts = [p for p in Path(rel).parts if p not in ("", ".", "..", "/")]
    if not parts:
        raise HTTPException(400, "Ruta no válida.")
    return str(Path(*parts))


def fetch_polyhaven(slug: str, kind: str) -> dict:
    if not re.fullmatch(r"[A-Za-z0-9_\-]{1,80}", slug):
        raise HTTPException(400, "Recurso no válido.")
    info = _get_json(f"https://api.polyhaven.com/info/{slug}")
    files = _get_json(f"https://api.polyhaven.com/files/{slug}")
    folder = ROOT / "polyhaven" / slug
    budget, saved, main = [0], [], ""
    if kind == "modelo":
        res = files.get("gltf", {})
        pick = res.get("2k") or res.get("1k") or next(iter(res.values()), None)
        if not pick:
            raise HTTPException(404, "Ese modelo no tiene versión glTF.")
        gltf = pick["gltf"]
        main = f"polyhaven/{slug}/{Path(gltf['url']).name}"
        _download(gltf["url"], ROOT / main, budget)
        saved.append(main)
        for rel, f in gltf.get("include", {}).items():
            rel = f"polyhaven/{slug}/{_safe_rel(rel)}"
            _download(f["url"], ROOT / rel, budget)
            saved.append(rel)
    elif kind == "hdri":
        hdr = files.get("hdri", {}).get("1k", {}).get("hdr")
        if not hdr:
            raise HTTPException(404, "Ese HDRI no está disponible.")
        main = f"polyhaven/{slug}/{Path(hdr['url']).name}"
        _download(hdr["url"], ROOT / main, budget)
        saved.append(main)
    else:   # textura: color, normal y rugosidad a 1k
        for key in ("Diffuse", "nor_gl", "Rough", "AO", "Displacement"):
            f = files.get(key, {}).get("1k", {}).get("jpg") or files.get(key, {}).get("1k", {}).get("png")
            if f:
                rel = f"polyhaven/{slug}/{Path(f['url']).name}"
                _download(f["url"], ROOT / rel, budget)
                saved.append(rel)
        if not saved:
            raise HTTPException(404, "Esa textura no tiene archivos a 1k.")
        main = saved[0]
    return add({"id": f"ph-{slug}".lower(), "tipo": kind, "nombre": info.get("name", slug), "fuente": "polyhaven",
                "autor": ", ".join(info.get("authors", {}).keys()), "licencia": "CC0 1.0",
                "web": f"https://polyhaven.com/a/{slug}", "etiquetas": info.get("tags", [])[:16],
                "archivos": saved, "principal": main, "bytes": budget[0], "aportado_por": "máster", "creado": time.time()})


def fetch_ambientcg(asset: str) -> dict:
    if not re.fullmatch(r"[A-Za-z0-9_\-]{1,80}", asset):
        raise HTTPException(400, "Recurso no válido.")
    data = _get_json(f"https://ambientcg.com/api/v2/full_json?id={asset}&include=downloadData,tagData")
    found = data.get("foundAssets", [])
    if not found:
        raise HTTPException(404, "No existe ese recurso en ambientCG.")
    a = found[0]
    downloads = [d for f in a.get("downloadFolders", {}).values() for c in f.get("downloadFiletypeCategories", {}).values()
                 for d in c.get("downloads", [])]
    pick = next((d for d in downloads if d.get("attribute") == "1K-JPG"), None) or (downloads[0] if downloads else None)
    if not pick:
        raise HTTPException(404, "Ese recurso no tiene descarga.")
    budget, folder = [0], ROOT / "ambientcg" / asset
    zip_path = folder / f"{asset}.zip"
    _download(pick.get("fullDownloadPath") or pick["downloadLink"], zip_path, budget)
    saved = []
    with zipfile.ZipFile(zip_path) as z:
        for member in z.infolist():
            name = Path(member.filename).name
            if member.is_dir() or not kind_of(name) or member.file_size > MAX_FETCH:
                continue
            (folder / name).write_bytes(z.read(member))
            saved.append(f"ambientcg/{asset}/{name}")
    zip_path.unlink(missing_ok=True)
    main = next((s for s in saved if "color" in s.lower()), saved[0] if saved else "")
    return add({"id": f"acg-{asset}".lower(), "tipo": "textura", "nombre": a.get("displayName", asset),
                "fuente": "ambientcg", "autor": "ambientCG (Lennart Demes)", "licencia": "CC0 1.0",
                "web": f"https://ambientcg.com/view?id={asset}", "etiquetas": a.get("tags", [])[:16],
                "archivos": saved, "principal": main, "bytes": budget[0], "aportado_por": "máster", "creado": time.time()})


def fetch(source: str, source_id: str, kind: str = "modelo") -> dict:
    if source == "polyhaven":
        if kind not in ("modelo", "textura", "hdri"):
            raise HTTPException(400, "Tipo no válido.")
        return fetch_polyhaven(source_id, kind)
    if source == "ambientcg":
        return fetch_ambientcg(source_id)
    raise HTTPException(400, "Fuente no permitida: solo Poly Haven y ambientCG (CC0, sin cuenta).")


def find(query: str, kind: str = "", auto: bool = True) -> dict:
    """Lo que hace GÉNESIS solo: primero mira lo que ya tiene; si no hay nada, busca en las fuentes libres y trae lo mejor."""
    local = search_local(query, kind)
    if local or not auto:
        return {"origen": "biblioteca", "recursos": local[:12]}
    online = search_online(query, kind, limit=4)
    if not online:
        return {"origen": "ninguno", "recursos": []}
    best = online[0]
    return {"origen": best["fuente"], "recursos": [fetch(best["fuente"], best["id_fuente"], best["tipo"])],
            "otras_opciones": online[1:6]}


# ---------- subidas: adjuntos del chat y aportaciones de los nodos ----------

async def store_upload(request: Request, filename: str, origin: str, note: str = "", node_id: str = "") -> dict:
    safe = Path(filename).name
    if not safe or len(safe) > 160 or safe.startswith("."):
        raise HTTPException(400, "Nombre de archivo no válido.")
    kind = kind_of(safe)
    if not kind:
        raise HTTPException(415, "Tipo de archivo no admitido.")
    declared = request.headers.get("content-length")
    if declared and (not declared.isdigit() or int(declared) > MAX_UPLOAD):
        raise HTTPException(413, "Archivo demasiado grande.")
    rid = uuid.uuid4().hex[:12]
    rel = f"{'nodos/' + node_id[:36] if node_id else 'subidos'}/{rid}{Path(safe).suffix.lower()}"
    target = ROOT / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    size = 0
    try:
        with target.open("wb") as out:
            async for chunk in request.stream():
                size += len(chunk)
                if size > MAX_UPLOAD:
                    raise HTTPException(413, "Archivo demasiado grande.")
                out.write(chunk)
        if not size:
            raise HTTPException(400, "Archivo vacío.")
    except BaseException:
        target.unlink(missing_ok=True)
        raise
    entry = {"id": rid, "tipo": kind, "nombre": safe, "nota": note[:500], "fuente": origin,
             "autor": "usuario" if origin == "chat" else f"nodo {node_id[:8]}", "licencia": "propia",
             "etiquetas": terms(Path(safe).stem + " " + note)[:12], "archivos": [rel], "principal": rel,
             "bytes": size, "aportado_por": node_id or "chat", "creado": time.time()}
    if kind == "texto":
        entry["texto"] = target.read_text(encoding="utf-8", errors="replace")[:6000]
    return add(entry)


class FetchRequest(BaseModel):
    fuente: str
    id_fuente: str
    tipo: str = "modelo"


@router.get("")
def list_resources(q: str = "", tipo: str = ""):
    items = search_local(q, tipo)
    return {"recursos": items[:200], "total": len(catalog()),
            "por_origen": {o: sum(1 for e in catalog() if e.get("aportado_por", "").startswith(o) or e.get("fuente") == o)
                           for o in ("máster", "chat", "polyhaven", "ambientcg")}}


@router.get("/search")
def search(q: str, tipo: str = "", online: bool = True):
    return {"biblioteca": search_local(q, tipo)[:20], "libres": search_online(q, tipo) if online else []}


@router.post("/fetch", status_code=201)
def fetch_resource(body: FetchRequest):
    return fetch(body.fuente, body.id_fuente, body.tipo)


@router.get("/find")
def find_resource(q: str, tipo: str = ""):
    return find(q, tipo)


@router.put("/upload", status_code=201)
async def upload(request: Request, filename: str, nota: str = ""):
    """Adjuntos del chat: referencias del usuario (imagen, vídeo, audio, texto o archivo)."""
    return await store_upload(request, filename, "chat", nota)


@router.get("/{resource_id}")
def resource(resource_id: str):
    entry = get(resource_id)
    if not entry:
        raise HTTPException(404, "No existe ese recurso.")
    return entry


@router.get("/{resource_id}/file")
def resource_file(resource_id: str):
    entry = get(resource_id)
    path = file_path(entry) if entry else None
    if not path:
        raise HTTPException(404, "Ese recurso no tiene archivo.")
    return FileResponse(path)


@node_router.put("/{node_id}/share", status_code=201)
async def node_share(node_id: str, request: Request, filename: str, nota: str = ""):
    """Un nodo aporta un archivo de su carpeta compartida a la biblioteca común."""
    if not re.fullmatch(r"[a-f0-9-]{36}", node_id):
        raise HTTPException(400, "Nodo no válido.")
    with cluster.connect() as db:
        if not db.execute("SELECT 1 FROM nodes WHERE id=?", (node_id,)).fetchone():
            raise HTTPException(404, "Nodo desconocido.")
    used = sum(e.get("bytes", 0) for e in catalog() if e.get("aportado_por") == node_id)
    if used >= MAX_NODE_TOTAL:
        raise HTTPException(507, "Este nodo ya llenó su cupo en la biblioteca.")
    return await store_upload(request, filename, "nodo", nota, node_id)


@node_router.get("/{node_id}/shared")
def node_shared(node_id: str):
    """Lo que este nodo ya aportó (nombre y tamaño), para no subirlo dos veces."""
    return {"archivos": [{"nombre": e["nombre"], "bytes": e.get("bytes", 0)}
                         for e in catalog() if e.get("aportado_por") == node_id]}
