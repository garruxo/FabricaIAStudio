"""Apartado de impresoras y fabricación 3D del panel studio.

El máster no imprime: reparte el trabajo al nodo que tiene la impresora (CUPS), la impresora 3D
(OctoPrint), el laminador (PrusaSlicer) o Blender. Lo que se muestra sale de lo que cada nodo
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

import cluster

router = APIRouter(prefix="/api/studio", tags=["studio-fabricacion"], dependencies=[Depends(cluster.auth_master)])
UPLOAD_EXTENSIONS = {".pdf", ".png", ".jpg", ".jpeg", ".txt", ".stl", ".3mf", ".obj", ".gcode"}
MAX_UPLOAD_BYTES = 200 * 1024 * 1024
LIVE_SECONDS = 90
CHAIN_TIMEOUT = 3 * 3600
CHAIN_POLL = 5
ACTIONS = {"print_doc": "lp", "print_3d": "octoprint", "slice_3d": "prusa-slicer", "render_3d": "blender",
           "slice_and_print": "prusa-slicer"}


def _live_nodes(db) -> list[dict]:
    rows = db.execute("SELECT id,name,metadata FROM nodes WHERE id NOT LIKE 'android-%' AND status!='offline' AND last_seen>?",
                      (time.time() - LIVE_SECONDS,)).fetchall()
    out = []
    for row in rows:
        bench = (json.loads(row["metadata"] or "{}").get("benchmark") or {})
        fab = bench.get("fabrication")
        out.append({"id": row["id"], "name": row["name"], "tools": bench.get("tools") or [],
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
            "printers_3d": [{"node_id": n["id"], "node": n["name"], **n["fabrication"]["octoprint"]}
                            for n in nodes if n["fabrication"] and n["fabrication"].get("octoprint")],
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
    action: str = Field(pattern="^(print_doc|print_3d|slice_3d|render_3d|slice_and_print)$")
    file_id: str = Field(pattern=r"^[a-f0-9-]{36}$")
    node_id: str = Field(min_length=3, max_length=80)
    printer: str = Field(default="", max_length=120)
    copies: int = Field(default=1, ge=1, le=20)
    print_node_id: str = Field(default="", max_length=80)     # para laminar en un nodo e imprimir en otro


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
    with closing(cluster.connect()) as db:
        file_row = db.execute("SELECT name FROM files WHERE id=?", (body.file_id,)).fetchone()
        if not file_row:
            raise HTTPException(404, "Archivo no encontrado.")
        node = _node_with(db, body.node_id, ACTIONS[body.action])
        if body.action == "print_doc" and body.printer not in {p["name"] for p in node["fabrication"]["cups"]}:
            raise HTTPException(409, "Esa impresora no está configurada en el nodo elegido.")
        if body.action in {"print_3d", "slice_and_print"}:
            printer_node = _node_with(db, body.print_node_id or body.node_id, "octoprint")
            if not (printer_node["fabrication"]["octoprint"] or {}).get("connected"):
                raise HTTPException(409, "La impresora 3D no está conectada a OctoPrint ahora mismo.")
    name = file_row["name"]
    if body.action == "print_doc":
        return {"task_id": _submit("print_doc", body.file_id, name, body.node_id, printer=body.printer, copies=body.copies)}
    if body.action == "slice_and_print":
        task_id = _submit("slice_3d", body.file_id, name, body.node_id)
        threading.Thread(target=_slice_then_print, args=(task_id, body.print_node_id or body.node_id), daemon=True).start()
        return {"task_id": task_id, "then": "print_3d"}
    return {"task_id": _submit(body.action, body.file_id, name, body.node_id, start=True)}


@router.get("/fabrication/jobs")
def list_jobs():
    with closing(cluster.connect()) as db:
        rows = db.execute("""SELECT t.id,t.kind,t.status,t.payload,t.result,t.error,t.updated_at,n.name AS node
                             FROM tasks t LEFT JOIN nodes n ON n.id=t.assigned_node
                             WHERE t.kind IN ('print_doc','print_3d','slice_3d','render_3d')
                             ORDER BY t.created_at DESC LIMIT 30""").fetchall()
    jobs = []
    for r in rows:
        payload, result = json.loads(r["payload"] or "{}"), json.loads(r["result"] or "{}")
        jobs.append({"id": r["id"], "kind": r["kind"], "status": r["status"], "file": payload.get("filename"),
                     "printer": payload.get("printer"), "node": r["node"], "error": r["error"],
                     "artifact": result.get("artifact"), "updated_at": r["updated_at"]})
    return {"jobs": jobs}
