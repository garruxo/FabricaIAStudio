"""Agente por comandos de GÉNESIS: hace SOLO lo que se pide y permite iterar sobre el resultado.

"haz una voz que diga ..." genera solo esa voz; "más lento" crea la versión 2 de esa misma voz;
"deshaz" vuelve a la anterior. El short completo solo se lanza si se pide de forma explícita.

La intención se saca con reglas en español (fiables y al instante). El modelo local solo se consulta
cuando la frase no encaja en ninguna regla, y siempre se pide confirmación antes de ejecutar.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import time
import unicodedata
import uuid
from pathlib import Path
from typing import Any

import requests
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

import character_kit as ckit
import character_wizard as wizard
import cluster
import media_library as lib

router = APIRouter(prefix="/api/studio/agent", tags=["studio-agente"], dependencies=[Depends(cluster.auth_master)])
OUT = Path(os.getenv("SALIDA_DIR", "./salida")).resolve() / "agente"

TYPES = {"voz": "voz", "imagen": "imagen", "guion": "guion", "personaje": "personaje (narrador)",
         "personaje3d": "personaje 3D", "short": "short completo"}
NOT_YET = {"animacion": "La animación de personajes es la fase 4 y es muy pesada para este equipo. "
                        "No lanzo ningún short por esto."}


# ── Intérprete ───────────────────────────────────────────────────────────
def norm(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.lower())
    return re.sub(r"\s+", " ", "".join(c for c in text if not unicodedata.combining(c))).strip()


def has(t: str, *words: str) -> bool:
    return any(re.search(r"(?<![a-z0-9])" + w + r"(?![a-z0-9])", t) for w in words)


CREATE = r"(haz|hazme|hacer|crea|creame|crear|genera|generame|generar|quiero|necesito|dame|ponme|prepara|preparame|escribe|escribeme|busca|buscame|disena|disename)"
EDIT = r"(cambia|cambiale|cambialo|cambiala|pon|ponle|ponla|quita|quitale|hazla|hazlo|que sea|mas|menos|otra|otro|ahora|en vez de|sustituye)"
UNDO = r"(deshaz|deshacer|vuelve atras|la anterior|version anterior|anterior version)"
REVIEW = r"(revisa|revisalo|revisala|ensename|ensenamelo|muestrame|muestramelo|ver|escuchar|escuchalo)"


KEYWORDS = [  # (tipo, patrón); gana la palabra que aparece antes en la frase
    ("short", r"shorts?|video (?:completo|entero)|produccion (?:completa|entera)"),
    ("voz", r"voz|voces|narracion|locucion|audio|que diga|leeme|lee|dime|di"),
    ("imagen", r"imagen|imagenes|foto|fotos|fondo|ilustracion"),
    ("guion", r"guion|guiones|texto|historia"),
    ("personaje", r"personajes?|narrador|narradora|presentador|presentadora|muneco|avatar"),
    ("short", r"videos?"),
]


def detect_type(t: str) -> str | None:
    hits = []
    for kind, pat in KEYWORDS:
        m = re.search(r"(?<![a-z0-9])(?:" + pat + r")(?![a-z0-9])", t)
        if m:
            hits.append((m.start(), kind))
    if not hits:
        return None
    kind = min(hits)[1]
    if kind == "personaje" and has(t, "animado", "animada", "animacion", "animar"):
        return "animacion"
    if kind == "personaje" and (re.search(r"(?<![a-z0-9])(3d|tres d)(?![a-z0-9])", t) or
                                not has(t, "narrador", "narradora", "presentador", "presentadora", "voz", "locutor", "locutora", "que hable")):
        return "personaje3d"   # «crea un personaje» = personaje 3D del kit; el narrador solo si se nombra voz/narrador
    return kind


def quoted(raw: str) -> str:
    m = re.search(r"[\"“«']([^\"”»']{2,})[\"”»']", raw) or re.search(r"(?:que diga|diciendo|di|dime|lee|texto)\s*:?\s*(.{3,})$", raw, re.I | re.S)
    if not m:
        m = re.search(r":\s*(.{3,})$", raw, re.S)
    return m.group(1).strip() if m else ""


def find_narrator(t: str) -> dict | None:
    for c in lib.characters():
        if has(t, norm(c["name"]), c["handle"]):
            return c
    return None


LANG_WORDS = {"ingles": "en", "espanol": "es", "castellano": "es", "portugues": "pt", "frances": "fr",
              "italiano": "it", "aleman": "de", "catalan": "ca", "gallego": "gl", "euskera": "eu"}


def voice_params(t: str, raw: str, base: dict | None = None) -> dict:
    p = dict(base or {"texto": "", "voz": "es-ES-AlvaroNeural", "rate": 0, "pitch": 0, "narrador": ""})
    text = quoted(raw)
    if text:
        p["texto"] = text[:1500]
    c = find_narrator(t)
    if c:
        p.update(voz=c["voice"], narrador=c["handle"])
    for w, code in LANG_WORDS.items():
        if has(t, "en " + w) and not c:
            p["voz"] = lib.voice_for(lang=code)
    if has(t, "mujer", "femenina", "chica"):
        p["voz"] = _gender_voice(p["voz"], "mujer")
    elif has(t, "hombre", "masculina", "chico"):
        p["voz"] = _gender_voice(p["voz"], "hombre")
    step = 25 if has(t, "mucho") else 12
    if re.search(r"mas (lent|despacio|pausad)|menos rapid", t):
        p["rate"] = max(-50, p["rate"] - step)
    if re.search(r"mas rapid|menos lent|mas deprisa", t):
        p["rate"] = min(50, p["rate"] + step)
    if re.search(r"mas grave|mas profund|menos agud", t):
        p["pitch"] = max(-40, p["pitch"] - step)
    if re.search(r"mas agud|menos grave", t):
        p["pitch"] = min(40, p["pitch"] + step)
    return p


def _gender_voice(current: str, gender: str) -> str:
    locale = "-".join(current.split("-")[:2])
    items = lib.voices()
    return next((v["id"] for v in items if v["locale"] == locale and v["gender"] == gender),
                next((v["id"] for v in items if v["lang"] == locale[:2] and v["gender"] == gender), current))


def subject(raw: str) -> str:
    m = re.search(r"\b(?:sobre|acerca de|de|del|con)\s+(.{2,})$", raw, re.I | re.S)
    text = re.sub(r"[,.;]?\s*(y\s+)?(rev[ií]s|ens[eé]ñ|mu[eé]str)\w*.*$", "", m.group(1) if m else "", flags=re.I | re.S)
    return text.strip(" .,!?¿¡")[:200]


def interpret(raw: str, current: dict | None) -> dict:
    t = norm(raw)
    kind = detect_type(t)
    creating = bool(re.search(r"^(oye |vale |por favor )?" + CREATE + r"\b", t)) or bool(re.search(r"\b" + CREATE + r"\b", t) and kind)
    if current and re.search(UNDO, t):
        return {"action": "undo", "asset_id": current["id"], "summary": f"Volver a la versión anterior de «{current['title']}»."}
    if current and re.search(r"^" + REVIEW + r"\b", t) and not creating:
        return {"action": "show", "asset_id": current["id"], "summary": f"Enseñar «{current['title']}» (versión {current['version']})."}
    if kind in NOT_YET:
        return {"action": "unavailable", "summary": NOT_YET[kind]}
    editing = current and re.search(r"(^|\b)" + EDIT + r"\b", t) and (kind in (None, current["kind"]))
    if editing and not (creating and kind):
        return edit_intent(current, t, raw)
    if not kind:
        return {"action": "chat", "summary": ""}
    if kind == "short":
        topic = subject(raw) or re.sub(r"^\W*\w+\s+", "", raw.strip())
        return {"action": "short", "params": {"tema": topic[:500], "require_master_review": True},
                "summary": f"Lanzar la PRODUCCIÓN COMPLETA de un short sobre «{topic[:80]}» (guion, voz, imágenes y render), parando para revisión antes de publicar."}
    if kind == "personaje3d" and not any(c.get("listo") for c in ckit.catalog()):
        return {"action": "unavailable", "summary": "El kit de personajes 3D aún no está preparado en este máster "
                                                    "(scripts/kit_personajes.py). No lanzo ningún short por esto."}
    if kind == "personaje3d" and wizard.wants_guide(raw):
        n = wizard.count(raw)
        return {"action": "guided", "kind": kind, "count": n,
                "summary": f"Te pregunto paso a paso cómo quieres {'el personaje' if n == 1 else f'cada uno de los {n} personajes'}."}
    params = new_params(kind, t, raw)
    return {"action": "create", "kind": kind, "params": params, "summary": describe(kind, params, new=True)}


def character_params(raw: str, base: dict | None = None, prev: dict | None = None) -> dict:
    """Personaje 3D: base del kit + variación sacada de la frase. En una edición se conserva lo ya elegido."""
    if base is None:
        base, _ = ckit.choose_base(raw)
    p = ckit.variation(raw, base, seed=int(time.time()))
    if prev:
        keep = dict(prev.get("render") or {})
        said = {k: v for k, v in p.items() if v != ckit.variation("", base).get(k)}
        if said.get("colores"):
            said["colores"] = {**keep.get("colores", {}), **said["colores"]}
        p = {**keep, **said}
    return {"base": base["id"], "nombre": base["nombre"], "estilo": base["estilo"], "descripcion": raw.strip()[:300], "render": p}


def new_params(kind: str, t: str, raw: str) -> dict:
    if kind == "voz":
        p = voice_params(t, raw)
        if not p["texto"]:
            p["texto"] = lib.SAMPLE_TEXT.get(p["voz"][:2], lib.SAMPLE_TEXT["es"])
        return p
    if kind == "imagen":
        return {"busqueda": re.sub(r"^(un|una|unos|unas|el|la|los|las)\s+", "", subject(raw), flags=re.I) or "paisaje", "indice": 0}
    if kind == "guion":
        return {"tema": subject(raw) or raw.strip()[:200], "ajustes": [], "duracion": 30}
    if kind == "personaje3d":
        return character_params(raw)
    if kind == "personaje":
        m = re.search(r"(?:llamad[oa]|que se llame|de nombre)\s+([A-Za-zÁÉÍÓÚÑáéíóúñ]{2,28})", raw)
        p = voice_params(t, raw)
        return {"nombre": m.group(1).capitalize() if m else "Nuevo personaje", "voz": p["voz"],
                "tono": subject(raw) if has(t, "que sea", "tono") else "cercano y claro", "rate": p["rate"], "pitch": p["pitch"]}
    return {}


def edit_intent(cur: dict, t: str, raw: str) -> dict:
    kind, p = cur["kind"], dict(cur["params"])
    if kind == "voz":
        p = voice_params(t, raw, p)
    elif kind == "imagen":
        new = subject(raw)
        if new and not has(t, "otra", "otro"):
            p.update(busqueda=new, indice=0)
        else:
            p["indice"] = p.get("indice", 0) + 1
    elif kind == "guion":
        p["ajustes"] = (p.get("ajustes") or []) + [raw.strip()[:300]]
        if re.search(r"mas corto|mas breve", t):
            p["duracion"] = max(10, p.get("duracion", 30) - 10)
        if re.search(r"mas largo", t):
            p["duracion"] = min(90, p.get("duracion", 30) + 15)
    elif kind == "personaje3d":
        base, score = ckit.choose_base(raw)
        switch = has(t, "otro personaje", "cambia a", "cambialo por", "en vez de", "que sea un", "que sea una") and score >= 3
        p = character_params(raw, base if switch else ckit.get(p["base"]) or base, None if switch else p)
    elif kind == "personaje":
        vp = voice_params(t, raw, {"texto": "", "voz": p["voz"], "rate": p.get("rate", 0), "pitch": p.get("pitch", 0), "narrador": ""})
        p.update(voz=vp["voz"], rate=vp["rate"], pitch=vp["pitch"])
        m = re.search(r"(?:llamad[oa]|que se llame|nombre)\s+([A-Za-zÁÉÍÓÚÑáéíóúñ]{2,28})", raw)
        if m:
            p["nombre"] = m.group(1).capitalize()
        if has(t, "tono", "que sea", "caracter"):
            p["tono"] = raw.strip()[:200]
    if p == cur["params"]:
        return {"action": "chat", "summary": ""}
    return {"action": "edit", "asset_id": cur["id"], "kind": kind, "params": p,
            "summary": f"Cambiar solo «{cur['title']}»: {diff(cur['params'], p)} (versión {cur['version'] + 1})."}


def diff(a: dict, b: dict) -> str:
    names = {"render": "aspecto/pose", "base": "personaje base", "rate": "velocidad", "pitch": "tono de voz", "voz": "voz", "texto": "texto", "busqueda": "búsqueda",
             "indice": "otra imagen", "ajustes": "nuevo ajuste", "duracion": "duración", "nombre": "nombre", "tono": "carácter"}
    return ", ".join(names.get(k, k) for k in b if a.get(k) != b.get(k)) or "sin cambios"


def describe(kind: str, p: dict, new: bool) -> str:
    if kind == "voz":
        return f"Crear SOLO una voz ({p['voz']}) que diga: «{p['texto'][:90]}». Sin vídeo ni imágenes."
    if kind == "imagen":
        return f"Buscar SOLO una imagen de «{p['busqueda']}» (Pixabay) y guardarla en la biblioteca."
    if kind == "guion":
        return f"Escribir SOLO un guion de ~{p['duracion']} s sobre «{p['tema'][:80]}». Sin voz ni vídeo."
    if kind == "personaje3d":
        base = ckit.get(p["base"]) or {"nombre": p["nombre"], "estilo": p["estilo"]}
        return ckit.describe(base, p["render"])
    if kind == "personaje":
        return f"Crear SOLO un personaje narrador «{p['nombre']}» con la voz {p['voz']} y una muestra de cómo habla."
    return "Crear " + TYPES.get(kind, kind)


def llm_guess(raw: str) -> str | None:
    """Respaldo: el modelo local elige UNA palabra de una lista cerrada. Nunca ejecuta nada por sí solo."""
    options = ["voz", "imagen", "guion", "personaje", "personaje3d", "short", "charla"]
    try:
        r = requests.post(os.getenv("OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/") + "/api/chat", timeout=(5, 90),
                          json={"model": os.getenv("OLLAMA_MODEL", "qwen2.5:3b"), "stream": False,
                                "options": {"num_predict": 6, "temperature": 0},
                                "messages": [{"role": "system", "content": "Clasifica la petición. Responde solo una palabra de: " + ", ".join(options)},
                                             {"role": "user", "content": raw[:400]}]})
        word = norm(r.json()["message"]["content"]).split()[0].strip(".,")
    except Exception:
        return None
    return word if word in options and word != "charla" else None


# ── Objetos editables con versiones ──────────────────────────────────────
def db():
    con = cluster.connect()
    con.execute("""CREATE TABLE IF NOT EXISTS agent_assets(id TEXT PRIMARY KEY, kind TEXT NOT NULL, title TEXT NOT NULL,
                   version INTEGER NOT NULL DEFAULT 1, created_at REAL NOT NULL, updated_at REAL NOT NULL)""")
    con.execute("""CREATE TABLE IF NOT EXISTS agent_versions(asset_id TEXT NOT NULL, n INTEGER NOT NULL, params TEXT NOT NULL,
                   status TEXT NOT NULL, file TEXT, text TEXT, task_id TEXT, error TEXT, created_at REAL NOT NULL,
                   PRIMARY KEY(asset_id, n))""")
    return con


def load(asset_id: str, n: int | None = None) -> dict:
    with db() as con:
        a = con.execute("SELECT * FROM agent_assets WHERE id=?", (asset_id,)).fetchone()
        if not a:
            raise HTTPException(404, "Objeto desconocido.")
        v = con.execute("SELECT * FROM agent_versions WHERE asset_id=? AND n=?", (asset_id, n or a["version"])).fetchone()
        if v and v["status"] == "pending" and v["task_id"]:
            v = refresh(con, v)
        total = con.execute("SELECT MAX(n) FROM agent_versions WHERE asset_id=?", (asset_id,)).fetchone()[0]
    return {"id": a["id"], "kind": a["kind"], "title": a["title"], "version": a["version"], "versions": total,
            "params": json.loads(v["params"]), "status": v["status"], "text": v["text"], "error": v["error"],
            "file": f"/api/studio/agent/assets/{a['id']}/file?v={v['n']}" if v["file"] else None}


def refresh(con, v):
    t = con.execute("SELECT status,result FROM tasks WHERE id=?", (v["task_id"],)).fetchone()
    if not t or t["status"] not in {"completed", "failed"}:
        return v
    res = json.loads(t["result"] or "{}")
    art = res.get("artifact") if isinstance(res.get("artifact"), dict) else None
    if art or t["status"] == "failed" and "render_3d" in (con.execute("SELECT kind FROM tasks WHERE id=?", (v["task_id"],)).fetchone() or {"kind": ""})["kind"]:
        ok = t["status"] == "completed" and art and art.get("file_id")
        con.execute("UPDATE agent_versions SET status=?,file=?,error=? WHERE asset_id=? AND n=?",
                    ("done" if ok else "error", "cluster:" + art["file_id"] if ok else None,
                     None if ok else (res.get("error") or "El nodo no pudo renderizar el personaje."), v["asset_id"], v["n"]))
        con.commit()
        return con.execute("SELECT * FROM agent_versions WHERE asset_id=? AND n=?", (v["asset_id"], v["n"])).fetchone()
    text = next((str(res[k]) for k in ("text", "content", "script", "output", "result") if res.get(k)), "")
    status, err = ("done", None) if t["status"] == "completed" and text else ("error", res.get("error") or "El nodo no devolvió texto.")
    con.execute("UPDATE agent_versions SET status=?,text=?,error=? WHERE asset_id=? AND n=?", (status, text, err, v["asset_id"], v["n"]))
    con.commit()
    return con.execute("SELECT * FROM agent_versions WHERE asset_id=? AND n=?", (v["asset_id"], v["n"])).fetchone()


def kit_file(char: dict) -> tuple[str, str]:
    """El .glb del kit como archivo del clúster (los nodos solo bajan archivos de cluster.FILES). Se reutiliza por sha256."""
    import hashlib
    import shutil
    path = (ckit.KIT_DIR / char["glb"]).resolve()
    if ckit.KIT_DIR.resolve() not in path.parents or not path.is_file():
        raise HTTPException(409, f"Falta el archivo del personaje «{char['nombre']}» en el kit.")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    name = f"{char['id']}.glb"
    with cluster.connect() as con:
        row = con.execute("SELECT id,path FROM files WHERE sha256=? AND name=?", (digest, name)).fetchone()
        if row and Path(row["path"]).is_file():
            return row["id"], name
        file_id = str(uuid.uuid4())
        cluster.FILES.mkdir(parents=True, exist_ok=True)
        target = cluster.FILES / file_id
        shutil.copyfile(path, target)
        con.execute("INSERT INTO files(id,name,path,size,sha256,created_at,task_id) VALUES(?,?,?,?,?,?,?)",
                    (file_id, name, str(target), target.stat().st_size, digest, time.time(), None))
        con.commit()
    return file_id, name


def blender_node() -> str | None:
    """Nodo conectado con Blender; primero los Kali/PC (más rápidos que la PS4 en Cycles CPU)."""
    import studio_fabrication as fab
    with cluster.connect() as con:
        nodes = [n for n in fab._live_nodes(con) if "blender" in n["tools"]]
    nodes.sort(key=lambda n: ("ps4" in n["name"].lower(), n["name"]))
    return nodes[0]["id"] if nodes else None


def produce(asset_id: str, n: int, kind: str, p: dict, prev: dict | None) -> dict:
    """Ejecuta SOLO el paso de este objeto. Devuelve status/file/text/task_id."""
    folder = OUT / asset_id
    folder.mkdir(parents=True, exist_ok=True)
    if kind in {"voz", "personaje"}:
        import edge_tts
        text = p.get("texto") or f"Hola, soy {p['nombre']}. Así sonaré en tus vídeos."
        out = folder / f"v{n}.mp3"
        asyncio.run(edge_tts.Communicate(text, p["voz"], rate=f"{p.get('rate', 0):+d}%", pitch=f"{p.get('pitch', 0):+d}Hz").save(str(out)))
        return {"status": "done", "file": out.name}
    if kind == "imagen":
        found = lib.search_images(q=p["busqueda"], page=1 + p.get("indice", 0) // 24)
        hits = found["images"]
        if not hits:
            return {"status": "error", "error": "Pixabay no tiene imágenes para esa búsqueda."}
        hit = hits[p.get("indice", 0) % 24 % len(hits)]
        saved = lib.save_image(lib.SaveImage(id=hit["id"], url=hit["url"], category="agente", tags=hit["tags"][:200]))
        return {"status": "done", "file": "lib:" + saved["saved"], "text": f"{hit['tags']} · autor: {hit['author']} (Pixabay)"}
    if kind == "guion":
        ctx = f"Versión anterior:\n{prev['text']}" if prev and prev.get("text") else ""
        extra = ("\nAjustes pedidos: " + "; ".join(p["ajustes"])) if p.get("ajustes") else ""
        task = cluster.create_department_task(cluster.WorkTaskSubmission(
            department="script", title=f"Guion: {p['tema'][:120]}",
            instructions=f"Escribe un guion en español de unos {p['duracion']} segundos para un vídeo corto sobre: {p['tema']}. "
                         f"Solo el texto que se narra, con gancho inicial y cierre.{extra}", context=ctx))
        return {"status": "pending", "task_id": task["task_id"]}
    if kind == "personaje3d":
        char = ckit.get(p["base"])
        if not char or not char.get("listo"):
            return {"status": "error", "error": "Ese personaje no está en el kit preparado."}
        node = blender_node()
        if not node:
            return {"status": "error", "error": "No hay ningún nodo conectado con Blender para renderizar el personaje."}
        file_id, name = kit_file(char)
        task = cluster.submit_task(cluster.TaskSubmission(kind="render_3d", priority=3, payload={
            "file_id": file_id, "filename": name, "target_node_id": node, "character": p["render"]}))
        return {"status": "pending", "task_id": task["task_id"],
                "text": f"{char['nombre']} · {char['estilo']} · {char['autor']} ({char['licencia']})"}
    raise HTTPException(422, "Tipo no soportado.")


def save_version(asset_id: str, n: int, p: dict, r: dict):
    with db() as con:
        con.execute("""INSERT INTO agent_versions(asset_id,n,params,status,file,text,task_id,error,created_at)
                       VALUES(?,?,?,?,?,?,?,?,?)""", (asset_id, n, json.dumps(p, ensure_ascii=False), r["status"], r.get("file"),
                                                       r.get("text"), r.get("task_id"), r.get("error"), time.time()))
        con.execute("UPDATE agent_assets SET version=?,updated_at=? WHERE id=?", (n, time.time(), asset_id))
        con.commit()


# ── API ──────────────────────────────────────────────────────────────────
class InterpretRequest(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
    current: str | None = Field(default=None, pattern=r"^[a-f0-9-]{36}$")
    use_ai: bool = True


@router.post("/interpret")
def api_interpret(body: InterpretRequest):
    cur = load(body.current) if body.current else None
    intent = interpret(body.text, cur)
    if intent["action"] == "chat" and body.use_ai and re.search(CREATE, norm(body.text)):
        guess = llm_guess(body.text)
        if guess:
            intent = interpret(f"{body.text} ({guess})", None) if guess != "short" else interpret("short " + body.text, None)
            intent["guessed"] = True
            intent["summary"] = "Creo que pides esto: " + intent["summary"]
    return intent


class GuidedRequest(BaseModel):
    answers: dict[str, str] = Field(default_factory=dict)


@router.get("/character/steps")
def api_character_steps():
    """Preguntas de la creación guiada de personajes (tipo, aspecto, ánimo, cuerpo, movimiento, color, fondo)."""
    return {"steps": wizard.steps()}


@router.post("/character/guided")
def api_character_guided(body: GuidedRequest):
    """Respuestas elegidas → la misma intención de crear que una frase escrita (se confirma antes de hacer nada)."""
    try:
        base_id, phrase = wizard.compose(body.answers)
    except (ValueError, StopIteration) as exc:
        raise HTTPException(422, str(exc) or "Respuestas no válidas.")
    params = character_params(phrase, ckit.get(base_id))
    return {"action": "create", "kind": "personaje3d", "params": params, "summary": describe("personaje3d", params, new=True)}


class RunRequest(BaseModel):
    action: str = Field(pattern="^(create|edit|undo)$")
    kind: str | None = None
    asset_id: str | None = Field(default=None, pattern=r"^[a-f0-9-]{36}$")
    params: dict[str, Any] = Field(default_factory=dict)


@router.post("/run")
def api_run(body: RunRequest):
    if body.action == "undo":
        cur = load(body.asset_id)
        if cur["version"] <= 1:
            raise HTTPException(409, "Ya estás en la primera versión.")
        with db() as con:
            con.execute("UPDATE agent_assets SET version=version-1,updated_at=? WHERE id=?", (time.time(), body.asset_id))
            con.commit()
        return load(body.asset_id)
    if body.action == "create":
        if body.kind not in {"voz", "imagen", "guion", "personaje", "personaje3d"}:
            raise HTTPException(422, "Ese tipo aún no se puede crear.")
        asset_id, now = str(uuid.uuid4()), time.time()
        p = body.params
        title = {"voz": "Voz", "imagen": "Imagen", "guion": "Guion", "personaje": "Narrador",
                 "personaje3d": "Personaje 3D"}[body.kind] + ": " + \
            str(p.get("texto") or p.get("busqueda") or p.get("tema") or p.get("nombre") or "")[:50]
        with db() as con:
            con.execute("INSERT INTO agent_assets(id,kind,title,version,created_at,updated_at) VALUES(?,?,?,0,?,?)",
                        (asset_id, body.kind, title, now, now))
            con.commit()
        save_version(asset_id, 1, p, produce(asset_id, 1, body.kind, p, None))
        return load(asset_id)
    cur = load(body.asset_id)
    n = cur["versions"] + 1          # una edición sobre una versión deshecha crea una rama nueva al final
    save_version(cur["id"], n, body.params, produce(cur["id"], n, cur["kind"], body.params, cur))
    return load(cur["id"])


@router.get("/assets")
def api_assets(limit: int = 20):
    with db() as con:
        ids = [r["id"] for r in con.execute("SELECT id FROM agent_assets ORDER BY updated_at DESC LIMIT ?", (max(1, min(limit, 100)),))]
    return {"assets": [load(i) for i in ids]}


@router.get("/assets/{asset_id}")
def api_asset(asset_id: str, v: int | None = None):
    return load(asset_id, v)


@router.get("/assets/{asset_id}/file")
def api_file(asset_id: str, v: int):
    if not re.fullmatch(r"[a-f0-9-]{36}", asset_id):
        raise HTTPException(400, "Identificador no válido.")
    with db() as con:
        row = con.execute("SELECT file FROM agent_versions WHERE asset_id=? AND n=?", (asset_id, v)).fetchone()
    if not row or not row["file"]:
        raise HTTPException(404, "Sin archivo.")
    if row["file"].startswith("cluster:"):
        with db() as con:
            f = con.execute("SELECT path FROM files WHERE id=?", (row["file"][8:],)).fetchone()
        path = Path(f["path"]).resolve() if f else Path("/nonexistent")
        if cluster.FILES.resolve() not in path.parents:
            raise HTTPException(400, "Ruta no válida.")
    elif row["file"].startswith("lib:"):
        path = (lib.LIB_DIR / "imagenes" / row["file"][4:]).resolve()
        if not path.is_relative_to(lib.LIB_DIR):
            raise HTTPException(400, "Ruta no válida.")
    else:
        path = OUT / asset_id / Path(row["file"]).name
    if not path.is_file():
        raise HTTPException(404, "El archivo ya no existe.")
    return FileResponse(path)
