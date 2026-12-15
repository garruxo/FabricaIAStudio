"""Render profesional de modelos de la biblioteca: «renderiza una rata en una calle».

Busca el modelo (primero en la biblioteca, luego en fuentes CC0), y si se pide un ambiente busca también
un HDRI. Empaqueta todo en un .zip del clúster, lo manda a un nodo con Blender (studio_pro.py) y lo guarda
como un objeto del asistente para que se vea en el chat y en la Biblioteca del panel.
"""
from __future__ import annotations

import hashlib
import json
import re
import time
import uuid
import zipfile
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

import agent_commands as ac
import cluster
import resource_hub as rh

router = APIRouter(prefix="/api/studio/render", tags=["studio-render"], dependencies=[Depends(cluster.auth_master)])
KIND = "render3d"
FORMATS = {"vertical": (540, 960), "horizontal": (960, 540), "cuadrado": (720, 720)}
QUALITY = {"rapida": 24, "normal": 48, "alta": 128}
SPLIT_RE = re.compile(r"\s+(?:en|sobre|con fondo de|con fondo|de fondo|y de fondo)\s+(?:(?:unas|unos|una|un|el|la|los|las)\b\s*)?", re.I)
LEAD_RE = re.compile(r"^\s*(?:render[ií]za(?:me)?|haz(?:me)? un render(?: de)?|render(?: de)?)\s+(?:(?:unas|unos|una|un|el|la|los|las)\b\s*)?", re.I)


class RenderRequest(BaseModel):
    texto: str = Field(min_length=2, max_length=300)
    formato: str = Field(default="horizontal", pattern="^(vertical|horizontal|cuadrado)$")
    calidad: str = Field(default="normal", pattern="^(rapida|normal|alta)$")
    angulo: float = Field(default=30, ge=-180, le=180)


def split_request(text: str) -> tuple[str, str]:
    """«renderiza una rata en una calle de noche» → («rata», «calle de noche»)."""
    rest = LEAD_RE.sub("", text.strip())
    parts = SPLIT_RE.split(rest, maxsplit=1)
    what = parts[0].strip(" .,")
    where = parts[1].strip(" .,") if len(parts) > 1 else ""
    return what, where


def bundle(model: dict, hdri: dict | None) -> tuple[str, str]:
    """Modelo (+HDRI) de la biblioteca en un .zip del clúster. Se reutiliza si ya existe el mismo."""
    files = []
    base = Path(model["principal"]).parent
    for rel in model.get("archivos") or [model["principal"]]:
        path = (rh.ROOT / rel).resolve()
        if rh.ROOT.resolve() not in path.parents or not path.is_file():
            raise HTTPException(409, f"Falta un archivo del modelo «{model['nombre']}» en la biblioteca.")
        files.append((path, str(Path(rel).relative_to(base))))
    if hdri:
        path = rh.file_path(hdri)
        if path:
            files.append((path, "hdri/" + path.name))
    digest = hashlib.sha256("|".join(f"{a}:{a.stat().st_size}:{b}" for a, b in files).encode()).hexdigest()
    name = f"estudio-{model['id']}.zip"
    with cluster.connect() as con:
        row = con.execute("SELECT id,path FROM files WHERE sha256=? AND name=?", (digest, name)).fetchone()
        if row and Path(row["path"]).is_file():
            return row["id"], name
        file_id = str(uuid.uuid4())
        cluster.FILES.mkdir(parents=True, exist_ok=True)
        target = cluster.FILES / file_id
        with zipfile.ZipFile(target, "w", zipfile.ZIP_STORED) as z:
            for path, arc in files:
                z.write(path, arc)
        con.execute("INSERT INTO files(id,name,path,size,sha256,created_at,task_id) VALUES(?,?,?,?,?,?,?)",
                    (file_id, name, str(target), target.stat().st_size, digest, time.time(), None))
        con.commit()
    return file_id, name


def start(model: dict, hdri: dict | None, params: dict, title: str) -> dict:
    node = ac.blender_node()
    if not node:
        raise HTTPException(503, "No hay ningún nodo conectado con Blender para renderizar.")
    file_id, name = bundle(model, hdri)
    task = cluster.submit_task(cluster.TaskSubmission(kind="render_3d", priority=3, payload={
        "file_id": file_id, "filename": name, "target_node_id": node, "estudio": params}))
    credit = f"{model['nombre']} · {model.get('autor') or 'autor desconocido'} ({model.get('licencia', '')})"
    if hdri:
        credit += f" · ambiente: {hdri['nombre']} ({hdri.get('licencia', '')})"
    asset_id, now = str(uuid.uuid4()), time.time()
    with ac.db() as con:
        con.execute("INSERT INTO agent_assets(id,kind,title,version,created_at,updated_at) VALUES(?,?,?,1,?,?)",
                    (asset_id, KIND, title, now, now))
        con.execute("""INSERT INTO agent_versions(asset_id,n,params,status,file,text,task_id,error,created_at)
                       VALUES(?,?,?,?,?,?,?,?,?)""", (asset_id, 1, json.dumps({"modelo": model["id"], "hdri": hdri and hdri["id"],
                       **params}, ensure_ascii=False), "pending", None, credit, task["task_id"], None, now))
        con.commit()
    return ac.load(asset_id)


@router.post("", status_code=201)
def render(body: RenderRequest):
    what, where = split_request(body.texto)
    if not what:
        raise HTTPException(422, "Dime qué quieres que renderice.")
    found = rh.find(what, "modelo")
    models = [r for r in found.get("recursos", []) if r.get("tipo") == "modelo" and r.get("principal")]
    if not models:
        raise HTTPException(404, f"No he encontrado ningún modelo 3D libre de «{what}». Prueba con otra palabra o súbelo por el chat.")
    hdri = None
    if where:
        envs = [r for r in rh.find(where, "hdri").get("recursos", []) if r.get("tipo") == "hdri"]
        hdri = envs[0] if envs else None
    w, h = FORMATS[body.formato]
    params = {"ancho": w, "alto": h, "muestras": QUALITY[body.calidad], "angulo": body.angulo}
    title = f"Render: {models[0]['nombre']}" + (f" en {hdri['nombre']}" if hdri else "")
    asset = start(models[0], hdri, params, title)
    return {"asset": asset, "modelo": models[0]["nombre"], "ambiente": hdri["nombre"] if hdri else None,
            "sin_ambiente": bool(where and not hdri)}
