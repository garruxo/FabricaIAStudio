"""Apartado de impresoras y fabricación 3D del panel studio.

El máster no imprime: reparte el trabajo al nodo que tiene la impresora (CUPS), la impresora 3D
(FlashForge Adventurer 5M nativa u OctoPrint), el laminador (PrusaSlicer), OpenSCAD o Blender. Lo que se muestra sale de lo que cada nodo
detecta y comunica en su latido; si nadie lo tiene, se dice.
"""
from __future__ import annotations

import hashlib
import json
import re
import threading
import time
import uuid
from contextlib import closing
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

import agent_roles
import cluster

router = APIRouter(prefix="/api/studio", tags=["studio-fabricacion"], dependencies=[Depends(cluster.auth_master)])
UPLOAD_EXTENSIONS = {".pdf", ".png", ".jpg", ".jpeg", ".txt", ".stl", ".3mf", ".obj", ".gcode"}
MAX_UPLOAD_BYTES = 200 * 1024 * 1024
LIVE_SECONDS = 90
CHAIN_TIMEOUT = 3 * 3600
CHAIN_POLL = 5
ACTIONS = {"print_doc": "lp", "print_3d": "printer3d", "slice_3d": "prusa-slicer", "render_3d": "blender",
           "slice_and_print": "prusa-slicer", "model_3d": "openscad", "print_3d_control": "printer3d"}
FAB_KINDS = ("print_doc", "print_3d", "print_3d_control", "slice_3d", "render_3d", "model_3d")


def _live_nodes(db) -> list[dict]:
    rows = db.execute("SELECT id,name,metadata FROM nodes WHERE id NOT LIKE 'android-%' AND status!='offline' AND last_seen>?",
                      (time.time() - LIVE_SECONDS,)).fetchall()
    out = []
    for row in rows:
        bench = (json.loads(row["metadata"] or "{}").get("benchmark") or {})
        fab = bench.get("fabrication")
        tools = bench.get("tools") or []
        if "octoprint" in tools and "printer3d" not in tools:
            tools = [*tools, "printer3d"]      # agentes antiguos solo anunciaban «octoprint»
        if isinstance(fab, dict) and "printer_3d" not in fab:
            fab = {**fab, "printer_3d": fab.get("octoprint")}
        out.append({"id": row["id"], "name": row["name"], "tools": tools,
                    "fabrication": fab if isinstance(fab, dict) else None})
    return out


@router.get("/printers")
def printers():
    """Impresoras y herramientas 3D que los nodos conectados han detectado de verdad."""
    with closing(cluster.connect()) as db:
        nodes = _live_nodes(db)
    return {"nodes": nodes,
            "reporting": [n["name"] for n in nodes if n["fabrication"] is not None],
            "cups": [{"node_id": n["id"], "node": n["name"], **p} for n in nodes if n["fabrication"] for p in n["fabrication"]["cups"]],
            "printers_3d": [{"node_id": n["id"], "node": n["name"], **n["fabrication"]["printer_3d"]}
                            for n in nodes if n["fabrication"] and n["fabrication"].get("printer_3d")],
            "openscad": [{"node_id": n["id"], "node": n["name"]} for n in nodes
                         if n["fabrication"] and n["fabrication"].get("openscad")],
            "slicers": [{"node_id": n["id"], "node": n["name"], "profile": n["fabrication"].get("slicer_profile")}
                        for n in nodes if n["fabrication"] and n["fabrication"].get("slicer")],
            "blender": [{"node_id": n["id"], "node": n["name"]} for n in nodes if n["fabrication"] and n["fabrication"].get("blender")]}


@router.post("/upload", status_code=201)
async def upload(request: Request, filename: str):
    """Sube un archivo del panel (documento, modelo 3D o gcode) al almacén del máster."""
    name = Path(filename).name
    if not re.fullmatch(r"[\w .()\-]{1,120}", name) or Path(name).suffix.lower() not in UPLOAD_EXTENSIONS:
        raise HTTPException(422, "Archivo no admitido: PDF, imagen, texto, STL, 3MF, OBJ o GCODE.")
    cluster.FILES.mkdir(parents=True, exist_ok=True)
    file_id = str(uuid.uuid4())
    target, digest, size = cluster.FILES / file_id, hashlib.sha256(), 0
    try:
        with target.open("wb") as out:
            async for chunk in request.stream():
                size += len(chunk)
                if size > MAX_UPLOAD_BYTES:
                    raise HTTPException(413, "El archivo supera 200 MB.")
                digest.update(chunk)
                out.write(chunk)
    except BaseException:
        target.unlink(missing_ok=True)
        raise
    if not size:
        target.unlink(missing_ok=True)
        raise HTTPException(422, "El archivo está vacío.")
    with closing(cluster.connect()) as db, db:
        db.execute("INSERT INTO files(id,name,path,size,sha256,created_at,task_id) VALUES(?,?,?,?,?,?,NULL)",
                   (file_id, name, str(target), size, digest.hexdigest(), time.time()))
    return {"file_id": file_id, "filename": name, "size": size}


class FabricationJob(BaseModel):
    action: str = Field(pattern="^(print_doc|print_3d|slice_3d|render_3d|slice_and_print|model_3d|print_3d_control)$")
    file_id: str = Field(default="", pattern=r"^([a-f0-9-]{36})?$")
    prompt: str = Field(default="", max_length=1500)          # model_3d: descripción de la pieza
    turntable: bool = False                                    # render_3d: vídeo de 360° en vez de imagen
    control: str = Field(default="", pattern="^(|pause|continue|cancel)$")
    node_id: str = Field(min_length=3, max_length=80)
    printer: str = Field(default="", max_length=120)
    copies: int = Field(default=1, ge=1, le=20)
    print_node_id: str = Field(default="", max_length=80)     # para laminar en un nodo e imprimir en otro
    material: str = Field(default="PLA", pattern="^(PLA|PETG|TPU)$")            # laminado: preajustes
    quality: str = Field(default="estandar", pattern="^(borrador|estandar|fino)$")
    infill: int = Field(default=0, ge=0, le=100)               # 0 = el del perfil (15 %)
    supports: bool = False
    brim: float = Field(default=0, ge=0, le=20)
    library: str = Field(default="", pattern="^[a-z_]{0,40}$")  # model_3d: modelo base de la biblioteca
    params: dict[str, float] = Field(default_factory=dict)


@router.get("/fabrication/library")
def fabrication_library():
    """Preajustes de laminado de la Adventurer 5M y biblioteca de modelos base."""
    import fabrication_presets
    return fabrication_presets.catalog()


def _node_with(db, node_id: str, tool: str) -> dict:
    node = next((n for n in _live_nodes(db) if n["id"] == node_id), None)
    if not node:
        raise HTTPException(409, "Ese nodo no está conectado ahora mismo.")
    if tool not in node["tools"]:
        raise HTTPException(409, f"El nodo {node['name']} no tiene disponible: {tool}.")
    return node


def _submit(kind: str, file_id: str, filename: str, node_id: str, **extra) -> str:
    payload = {"file_id": file_id, "filename": filename, "target_node_id": node_id, **extra}
    return cluster.submit_task(cluster.TaskSubmission(kind=kind, payload=payload, priority=3))["task_id"]


def _slice_then_print(slice_id: str, print_node: str):
    """Espera al laminado y manda el gcode resultante a la impresora 3D."""
    deadline = time.time() + CHAIN_TIMEOUT
    while time.time() < deadline:
        with closing(cluster.connect()) as db:
            row = db.execute("SELECT status,result FROM tasks WHERE id=?", (slice_id,)).fetchone()
        if not row or row["status"] in {"failed", "cancelled"}:
            return
        if row["status"] == "completed":
            art = (json.loads(row["result"] or "{}").get("artifact") or {})
            if art.get("file_id"):
                _submit("print_3d", art["file_id"], art.get("filename") or "modelo.gcode", print_node, start=True,
                        chained_from=slice_id)
            return
        time.sleep(CHAIN_POLL)


@router.post("/fabrication/jobs", status_code=201)
def create_job(body: FabricationJob):
    if body.action in {"model_3d", "print_3d_control"}:
        with closing(cluster.connect()) as db:
            _node_with(db, body.node_id, ACTIONS[body.action])
        if body.action == "model_3d":
            if body.library:
                import fabrication_presets
                if body.library not in fabrication_presets.LIBRARY:
                    raise HTTPException(404, "Ese modelo no está en la biblioteca.")
                payload = {"target_node_id": body.node_id, "library": body.library, "params": body.params,
                           "prompt": "Biblioteca: " + fabrication_presets.LIBRARY[body.library]["title"]}
            elif len(body.prompt.strip()) < 5:
                raise HTTPException(422, "Describe la pieza que quieres imprimir.")
            else:
                payload = {"target_node_id": body.node_id, "prompt": body.prompt.strip()}
        else:
            if not body.control:
                raise HTTPException(422, "Indica pausar, reanudar o cancelar.")
            payload = {"target_node_id": body.node_id, "control": body.control}
        task = cluster.submit_task(cluster.TaskSubmission(kind=body.action, payload=payload, priority=2))
        return {"task_id": task["task_id"]}
    if not body.file_id:
        raise HTTPException(422, "Falta el archivo.")
    with closing(cluster.connect()) as db:
        file_row = db.execute("SELECT name FROM files WHERE id=?", (body.file_id,)).fetchone()
        if not file_row:
            raise HTTPException(404, "Archivo no encontrado.")
        node = _node_with(db, body.node_id, ACTIONS[body.action])
        if body.action == "print_doc" and body.printer not in {p["name"] for p in node["fabrication"]["cups"]}:
            raise HTTPException(409, "Esa impresora no está configurada en el nodo elegido.")
        if body.action in {"print_3d", "slice_and_print"}:
            printer_node = _node_with(db, body.print_node_id or body.node_id, "printer3d")
            state = printer_node["fabrication"].get("printer_3d") or {}
            if not state.get("connected"):
                raise HTTPException(409, "La impresora 3D no está conectada ahora mismo: " + str(state.get("state") or "sin configurar"))
            if state.get("idle") is False:
                raise HTTPException(409, f"La impresora 3D está ocupada ({state.get('state')}).")
    name = file_row["name"]
    if body.action == "print_doc":
        return {"task_id": _submit("print_doc", body.file_id, name, body.node_id, printer=body.printer, copies=body.copies)}
    if body.action == "slice_and_print":
        task_id = _submit("slice_3d", body.file_id, name, body.node_id, **_slice_opts(body))
        threading.Thread(target=_slice_then_print, args=(task_id, body.print_node_id or body.node_id), daemon=True).start()
        return {"task_id": task_id, "then": "print_3d"}
    extra = _slice_opts(body) if body.action == "slice_3d" else {}
    return {"task_id": _submit(body.action, body.file_id, name, body.node_id, start=True, turntable=body.turntable, **extra)}


def _slice_opts(body: FabricationJob) -> dict:
    return {"material": body.material, "quality": body.quality, "infill": body.infill,
            "supports": body.supports, "brim": body.brim}


@router.get("/fabrication/jobs")
def list_jobs():
    with closing(cluster.connect()) as db:
        rows = db.execute("""SELECT t.id,t.kind,t.status,t.payload,t.result,t.error,t.updated_at,n.name AS node
                             FROM tasks t LEFT JOIN nodes n ON n.id=t.assigned_node
                             WHERE t.kind IN ('print_doc','print_3d','print_3d_control','slice_3d','render_3d','model_3d')
                             ORDER BY t.created_at DESC LIMIT 30""").fetchall()
    jobs = []
    for r in rows:
        payload, result = json.loads(r["payload"] or "{}"), json.loads(r["result"] or "{}")
        jobs.append({"id": r["id"], "kind": r["kind"], "status": r["status"],
                     "file": payload.get("filename") or (payload.get("prompt") or payload.get("control") or "")[:80],
                     "size_mm": result.get("size_mm"),
                     "printer": payload.get("printer"), "node": r["node"], "error": r["error"],
                     "artifact": result.get("artifact"), "updated_at": r["updated_at"]})
    return {"jobs": jobs}


@router.get("/agents")
def agents():
    """Roles e instrucciones de trabajo de los agentes (mismo archivo que usan los nodos)."""
    return agent_roles.overview()
