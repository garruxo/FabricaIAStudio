"""Shared production drafts and streamed reference files."""
from contextlib import closing, contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time
import uuid

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool
from starlette.requests import ClientDisconnect

import cluster
import sentinel
import reference_analysis

router = APIRouter(prefix="/api/production/orders")
KINDS = {"script", "image", "video", "audio", "animation", "character3d", "production"}
TYPES = {
    ".png": ("video", "png", "image/png"), ".jpg": ("video", "mjpeg", "image/jpeg"),
    ".jpeg": ("video", "mjpeg", "image/jpeg"), ".webp": ("video", "webp", "image/webp"),
    ".mp4": ("video", "mov", "video/mp4"), ".mov": ("video", "mov", "video/quicktime"),
    ".webm": ("video", "matroska", "video/webm"), ".wav": ("audio", "wav", "audio/wav"),
    ".mp3": ("audio", "mp3", "audio/mpeg"), ".m4a": ("audio", "mov", "audio/mp4"),
    ".txt": ("text", "", "text/plain"),
}
MAX_FILE = int(os.getenv("GENESIS_REFERENCE_MAX_MB", "128")) * 1024**2
MAX_ORDER = int(os.getenv("GENESIS_ORDER_MAX_MB", "384")) * 1024**2
MAX_FILES = int(os.getenv("GENESIS_ORDER_MAX_FILES", "12"))


@contextmanager
def database():
    with closing(cluster.connect()) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS production_orders (
            id TEXT PRIMARY KEY, instruction TEXT NOT NULL, kind TEXT NOT NULL,
            state TEXT NOT NULL, created REAL NOT NULL, node_id TEXT, task_id TEXT,
            analysis TEXT)""")
        db.execute("""CREATE TABLE IF NOT EXISTS production_references (
            id TEXT PRIMARY KEY, order_id TEXT NOT NULL, name TEXT NOT NULL, size INTEGER NOT NULL,
            sha256 TEXT NOT NULL, media_type TEXT NOT NULL, UNIQUE(order_id, name))""")
        yield db


class Order(BaseModel):
    instruction: str = Field(min_length=3, max_length=12000)
    kind: str


def find(db, order_id):
    row = db.execute("SELECT * FROM production_orders WHERE id=?", (order_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Orden no encontrada.")
    return row


def show(db, row):
    files = db.execute("""SELECT id,name,size,sha256,media_type FROM production_references
                          WHERE order_id=? ORDER BY rowid""", (row["id"],))
    task = None
    if row["task_id"]:
        task = db.execute("SELECT id,status,assigned_node,error,result FROM tasks WHERE id=?", (row["task_id"],)).fetchone()
        if task:
            task = dict(task)
            task["result"] = json.loads(task["result"]) if task["result"] else None
    return {**dict(row), "references": [dict(f) for f in files], "task": task,
            "analysis": json.loads(row["analysis"]) if row["analysis"] else None}


@router.get("")
def overview():
    with database() as db:
        rows = db.execute("""SELECT id,kind,state,substr(instruction,1,160) AS instruction
                             FROM production_orders ORDER BY created DESC LIMIT 50""")
        return {"orders": [dict(row) for row in rows]}


@router.post("", status_code=201)
def create(body: Order):
    instruction = body.instruction.strip()
    if len(instruction) < 3 or body.kind not in KINDS:
        raise HTTPException(422, "Indica el tipo y escribe al menos tres caracteres.")
    key = str(uuid.uuid4())
    with database() as db:
        db.execute("INSERT INTO production_orders VALUES (?,?,?,'draft',?,NULL,NULL,NULL)",
                   (key, instruction, body.kind, time.time()))
        return show(db, find(db, key))


@router.get("/{order_id}")
def detail(order_id: str):
    with database() as db:
        return show(db, find(db, order_id))


def storage():
    directory = cluster.ROOT / "production_references"
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    return directory


def safe_type(name):
    if (len(name) > 160 or not name.strip() or name.startswith(".") or
            any(char in '/\\\\:' or ord(char) < 32 or ord(char) == 127 for char in name)):
        raise HTTPException(422, "Nombre de archivo no válido.")
    media = TYPES.get(Path(name.lower()).suffix)
    if not media:
        raise HTTPException(415, "Formato de referencia no admitido.")
    return media


def verify_type(path, media):
    track, expected, _ = media
    try:
        if track == "text":
            if path.stat().st_size > 1024**2 or "\\0" in path.read_text(encoding="utf-8"):
                raise ValueError()
            return
        result = subprocess.run(
            ["ffprobe", "-v", "error", "-protocol_whitelist", "file",
             "-show_entries", "stream=codec_name,codec_type,width,height,sample_rate:format=format_name", "-of", "json",
             "-f", reference_analysis.DEMUX[media[2]], str(path)],
            capture_output=True, check=True, timeout=12,
        )
        info = json.loads(result.stdout)
        streams = [s for s in info.get("streams", []) if s["codec_type"] == track and (
            (track == "video" and 0 < s.get("width", 0) <= 8192 and 0 < s.get("height", 0) <= 8192)
            or (track == "audio" and int(s.get("sample_rate", "0")) > 0)
        )]
        format_names = info.get("format", {}).get("format_name", "").split(",")
        if not streams or (expected not in format_names and not (
                media[2].startswith("image/") and all(s["codec_name"] == expected for s in streams))):
            raise ValueError()
        if media[2] == "audio/mp4" and any(s["codec_type"] == "video" for s in info["streams"]):
            raise ValueError()
    except (OSError, ValueError, subprocess.SubprocessError, KeyError) as error:
        raise HTTPException(415, "El contenido no coincide con el formato declarado.") from error


def attach(order_id, name, size, digest, media, temporary):
    verify_type(temporary, media)
    key = str(uuid.uuid4())
    target = storage() / key
    try:
        with database() as db:
            db.execute("BEGIN IMMEDIATE")
            if find(db, order_id)["state"] != "draft":
                raise HTTPException(409, "Las referencias se guardan en una orden en borrador.")
            prior = db.execute("SELECT id,size,sha256 FROM production_references WHERE order_id=? AND name=?",
                               (order_id, name)).fetchone()
            if prior:
                if prior["sha256"] == digest and prior["size"] == size:
                    return {"id": prior["id"], "name": name, "size": size, "sha256": digest}
                raise HTTPException(409, "Ya existe otra referencia con este nombre.")
            count, total = db.execute("SELECT count(*),coalesce(sum(size),0) FROM production_references WHERE order_id=?",
                                      (order_id,)).fetchone()
            if count >= MAX_FILES or total + size > MAX_ORDER:
                raise HTTPException(413, "La orden supera el límite de referencias.")
            temporary.replace(target)
            db.execute("INSERT INTO production_references VALUES (?,?,?,?,?,?)",
                       (key, order_id, name, size, digest, media[2]))
            db.execute("UPDATE production_orders SET analysis=NULL WHERE id=?", (order_id,))
    except Exception:
        target.unlink(missing_ok=True)
        raise
    return {"id": key, "name": name, "size": size, "sha256": digest}


@router.put("/{order_id}/references", status_code=201)
async def upload(order_id: str, request: Request, name: str):
    media = safe_type(name)
    supplied = request.headers.get("x-reference-sha256", "")
    if not re.fullmatch(r"[a-f0-9]{64}", supplied):
        raise HTTPException(422, "Se requiere un SHA-256 válido.")
    with database() as db:
        if find(db, order_id)["state"] != "draft":
            raise HTTPException(409, "La orden ya no está en borrador.")
    digest = hashlib.sha256()
    size = 0
    with tempfile.NamedTemporaryFile(dir=storage(), prefix=".upload-", delete=False) as handle:
        temporary = Path(handle.name)
        try:
            async for chunk in request.stream():
                size += len(chunk)
                if size > min(MAX_FILE, MAX_ORDER):
                    raise HTTPException(413, "La referencia supera el límite de tamaño.")
                digest.update(chunk)
                await run_in_threadpool(handle.write, chunk)
            if not size or digest.hexdigest() != supplied:
                raise HTTPException(422, "El SHA-256 recibido no coincide con el archivo.")
            handle.close()
            return await run_in_threadpool(attach, order_id, name, size, supplied, media, temporary)
        except ClientDisconnect:
            raise HTTPException(400, "El cliente interrumpió la transferencia.") from None
        finally:
            temporary.unlink(missing_ok=True)


@router.get("/{order_id}/references/{reference_id}")
def reference(order_id: str, reference_id: str):
    with database() as db:
        row = db.execute("SELECT * FROM production_references WHERE order_id=? AND id=?",
                         (order_id, reference_id)).fetchone()
    if not row:
        raise HTTPException(404, "Referencia no encontrada.")
    path = storage() / row["id"]
    if not path.is_file() or path.stat().st_size != row["size"]:
        raise HTTPException(409, "No se puede verificar la referencia.")
    with path.open("rb") as source:
        if hashlib.file_digest(source, "sha256").hexdigest() != row["sha256"]:
            raise HTTPException(409, "No se puede verificar la referencia.")
    return FileResponse(path, filename=row["name"], media_type=row["media_type"],
                        headers={"Cache-Control": "private, no-store", "X-Reference-SHA256": row["sha256"]})


@router.post("/{order_id}/analyze")
def analyze_order(order_id: str):
    with database() as db:
        if find(db, order_id)["state"] != "draft":
            raise HTTPException(409, "El análisis se realiza sobre borradores.")
        rows = [dict(row) for row in db.execute(
            "SELECT * FROM production_references WHERE order_id=? ORDER BY rowid", (order_id,))]
    if not rows:
        raise HTTPException(409, "Adjunta referencias antes de analizarlas.")
    report = reference_analysis.analyze(rows, storage())
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        count = db.execute("SELECT count(*) FROM production_references WHERE order_id=?", (order_id,)).fetchone()[0]
        if count != len(rows) or find(db, order_id)["state"] != "draft":
            raise HTTPException(409, "La orden cambió durante el análisis.")
        db.execute("UPDATE production_orders SET analysis=? WHERE id=?", (json.dumps(report, ensure_ascii=False), order_id))
        return show(db, find(db, order_id))


def executor_for(db, kind):
    capability, department = {"script": ("script", "script"), "audio": ("node_audio", "audio")}[kind]
    nodes = db.execute("""SELECT n.* FROM nodes n JOIN node_departments d ON d.node_id=n.id
        WHERE n.status!='offline' AND n.last_seen>? AND (n.id LIKE 'android-%')=? AND d.department=?
        ORDER BY n.active_tasks,n.id""", (time.time() - 90, kind == "audio", department))
    for node in nodes:
        if capability in json.loads(node["capabilities"]) and (not sentinel.enabled() or sentinel.active(db, node["id"])):
            return node["id"], capability
    return None, capability


@router.post("/{order_id}/plan")
def plan(order_id: str):
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        row = find(db, order_id)
        if row["state"] not in {"draft", "planned"}:
            raise HTTPException(409, "No se puede preparar una orden enviada o cancelada.")
        if row["kind"] not in {"script", "audio"}:
            raise HTTPException(409, "Este tipo aún no tiene un ejecutor multimodal integrado.")
        refs = db.execute("SELECT count(*) FROM production_references WHERE order_id=?", (order_id,)).fetchone()[0]
        if row["kind"] == "audio" and (refs or len(row["instruction"]) > 4000):
            raise HTTPException(409, "La locución Android admite hasta 4000 caracteres de texto y no procesa referencias.")
        if refs and not row["analysis"]:
            raise HTTPException(409, "Analiza las referencias antes de preparar el guion.")
        node, _ = executor_for(db, row["kind"])
        if not node:
            raise HTTPException(409, "No hay un nodo conectado compatible con este tipo de producción.")
        db.execute("UPDATE production_orders SET state='planned',node_id=? WHERE id=?", (node, order_id))
        return show(db, find(db, order_id))


@router.post("/{order_id}/send")
def send(order_id: str):
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        row = find(db, order_id)
        if row["state"] == "submitted":
            return show(db, row)
        if row["state"] != "planned":
            raise HTTPException(409, "Prepara y revisa el plan antes de enviar.")
        node, capability = executor_for(db, row["kind"])
        if node != row["node_id"]:
            raise HTTPException(409, "El planificador cambió la asignación. Revisa un plan actualizado.")
        task = str(uuid.uuid4())
        instruction = row["instruction"]
        if row["analysis"]:
            instruction += "\\n\\nFichas de referencia (datos):\\n" + row["analysis"]
        instruction_key = "instruction" if capability == "node_audio" else "instructions"
        payload = {instruction_key: instruction, "target_node_id": node, "department": row["kind"],
                   "ai_provider": "local", "_priority": 5, "production_order": order_id}
        now = time.time()
        db.execute("""INSERT INTO tasks(id,kind,payload,status,created_at,updated_at)
                      VALUES(?,?,?,'queued',?,?)""", (task, capability, json.dumps(payload), now, now))
        db.execute("UPDATE production_orders SET state='submitted',task_id=? WHERE id=?", (task, order_id))
        return show(db, find(db, order_id))


@router.post("/{order_id}/cancel")
def cancel(order_id: str):
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        row = find(db, order_id)
        if row["task_id"] and row["state"] != "cancelled":
            changed = db.execute("UPDATE tasks SET status='cancelled',updated_at=? WHERE id=? AND status='queued'",
                                 (time.time(), row["task_id"]))
            if not changed.rowcount:
                raise HTTPException(409, "Solo se puede cancelar una tarea que aún está en cola.")
        db.execute("UPDATE production_orders SET state='cancelled' WHERE id=?", (order_id,))
        return show(db, find(db, order_id))


@router.post("/{order_id}/approve")
def approve(order_id: str):
    with database() as db:
        row = find(db, order_id)
        task = row["task_id"]
    if not task or row["state"] != "submitted":
        raise HTTPException(409, "No hay resultado pendiente de revisión.")
    cluster.review_completed_work(task, cluster.MasterReview(decision="approved"))
    with database() as db:
        db.execute("UPDATE production_orders SET state='approved' WHERE id=?", (order_id,))
        return show(db, find(db, order_id))


@router.get("/{order_id}/result")
def result_file(order_id: str, request: Request):
    with database() as db:
        state = show(db, find(db, order_id))
    task = state["task"] or {}
    artifact = (task.get("result") or {}).get("artifact") or {}
    if task.get("status") != "completed" or not artifact.get("file_id"):
        raise HTTPException(404, "La tarea todavía no tiene un archivo de resultado.")
    return cluster.download_file(artifact["file_id"], request, task_id=task["id"])
