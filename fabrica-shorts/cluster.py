"""API de nodos distribuidos: registro, asignación automática y transferencia de archivos.

Los nodos nunca acceden directamente a Redis. Toda comunicación pasa por la API
central autenticada. SQLite conserva el estado de coordinación en SALIDA_DIR.
"""
from __future__ import annotations

import asyncio
import hashlib
import ipaddress
import math
import json
import os
import re
import secrets
import sqlite3
import time
import uuid
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from starlette.concurrency import run_in_threadpool
from starlette.requests import ClientDisconnect

import synapse
import sentinel
from pydantic import BaseModel, Field

router = APIRouter(prefix="/api/cluster", tags=["cluster"])
TOKEN = os.getenv("MASTER_API_TOKEN", "").strip()
ROOT = Path(os.getenv("SALIDA_DIR", "./salida")).resolve()
DB = ROOT / "cluster.sqlite3"
FILES = ROOT / "cluster_files"
MAX_UPLOAD = int(os.getenv("CLUSTER_MAX_UPLOAD_MB", "512")) * 1024 * 1024
LEASE_SECONDS = int(os.getenv("CLUSTER_TASK_LEASE_SECONDS", "180"))
ALLOWED_ROLES = {"senior", "junior", "auto"}
DEPARTMENTS = {
    "audio": {"label": "Audio y vídeo", "tasks": {"audio", "assets", "video", "render"}, "tier": "senior"},
    "script": {"label": "Guion y redacción", "tasks": {"script"}, "tier": "junior"},
    "marketing": {"label": "Marketing", "tasks": {"marketing"}, "tier": "junior"},
    "development": {"label": "Desarrollo", "tasks": {"development"}, "tier": "junior"},
    "rnd": {"label": "I + D", "tasks": {"rnd"}, "tier": "junior"},
    "social": {"label": "SOCIAL · Redes sociales", "tasks": {"social"}, "tier": "junior"},
    "quality": {"label": "SENTINEL · Calidad", "tasks": {"quality"}, "tier": "junior"},
    "archive": {"label": "VAULT · Memoria creativa", "tasks": {"archive"}, "tier": "junior"},
    "organization": {"label": "Organización", "tasks": {"organization"}, "tier": "junior"},
    "fabricacion": {"label": "Impresión y 3D", "tasks": {"print_doc", "print_3d", "print_3d_control", "slice_3d", "render_3d", "model_3d"}, "tier": "junior"},
}
# Trabajos de impresión y 3D: siempre van dirigidos al nodo que tiene la impresora o la herramienta.
FABRICATION_TASKS = frozenset(DEPARTMENTS["fabricacion"]["tasks"])
JUNIOR_TASKS = {"text", "review", "metadata", "script", "marketing", "development", "rnd", "organization", "social", "quality", "archive", "node_setup"} | FABRICATION_TASKS
SENIOR_TASKS = JUNIOR_TASKS | {"audio", "assets", "video", "render"}

ANDROID_DEPARTMENTS = {"node_image": "audio", "node_video": "audio",
                       "node_audio": "audio", "node_text": "script"}
ANDROID_TASKS = frozenset(ANDROID_DEPARTMENTS)



def device_token_valid(raw_token: str, client_ip: str | None = None, required_role: str | None = None) -> bool:
    if not raw_token:
        return False
    digest = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
    with connect() as db:
        rows = db.execute(
            "SELECT id,ip_address,token_hash,role FROM device_tokens WHERE revoked_at IS NULL AND ip_address != 'AutoLink'"
        ).fetchall()
    for row in rows:
        if not secrets.compare_digest(digest, row["token_hash"]):
            continue
        if required_role and row["role"] != required_role:
            return False
        if client_ip:
            try:
                presented_ip = ipaddress.ip_address(client_ip)
                saved_ip = ipaddress.ip_address(row["ip_address"])
                if presented_ip != saved_ip:
                    return False
            except ValueError:
                return False
        return True
    return False


def auth(request: Request, authorization: str | None = Header(default=None)):
    if getattr(request.state, "sentinel_node", None):
        return True
    if getattr(request.state, "autolink_master", False):
        return True
    if not TOKEN:
        raise HTTPException(503, "Configura MASTER_API_TOKEN en el servidor.")
    supplied = authorization[7:].strip() if authorization and authorization.startswith("Bearer ") else ""
    if supplied and secrets.compare_digest(supplied, TOKEN):
        return True
    if not sentinel.enabled() and supplied and device_token_valid(supplied, request.client.host if request and request.client else None):
        return True
    raise HTTPException(401, "Token de dispositivo no válido o revocado.")


def auth_master(request: Request, authorization: str | None = Header(default=None)):
    if getattr(request.state, "autolink_master", False):
        return True
    if not TOKEN:
        raise HTTPException(503, "Configura el token maestro en el servidor.")
    supplied = authorization[7:].strip() if authorization and authorization.startswith("Bearer ") else ""
    if supplied and secrets.compare_digest(supplied, TOKEN):
        return True
    if supplied and device_token_valid(
        supplied, request.client.host if request and request.client else None, required_role="master"
    ):
        return True
    raise HTTPException(403, "Esta operación requiere un dispositivo con rol MASTER.")


def connect() -> sqlite3.Connection:
    ROOT.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DB, timeout=15)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("""CREATE TABLE IF NOT EXISTS device_tokens (
        id TEXT PRIMARY KEY, name TEXT NOT NULL, ip_address TEXT NOT NULL,
        token_hash TEXT NOT NULL, created_at REAL NOT NULL,
        last_used REAL, revoked_at REAL, role TEXT NOT NULL DEFAULT 'worker'
    )""")
    token_columns = {row["name"] for row in db.execute("PRAGMA table_info(device_tokens)").fetchall()}
    if "role" not in token_columns:
        db.execute("ALTER TABLE device_tokens ADD COLUMN role TEXT NOT NULL DEFAULT 'worker'")
    db.execute("""CREATE TABLE IF NOT EXISTS evolution_bindings (
        token TEXT PRIMARY KEY, device TEXT UNIQUE NOT NULL
    )""")
    db.execute("""CREATE TABLE IF NOT EXISTS evolution_holds (
        job TEXT PRIMARY KEY, device TEXT NOT NULL
    )""")
    db.execute("""CREATE TABLE IF NOT EXISTS nodes (
        id TEXT PRIMARY KEY, name TEXT NOT NULL, role TEXT NOT NULL,
        capabilities TEXT NOT NULL, capacity REAL NOT NULL DEFAULT 1,
        status TEXT NOT NULL DEFAULT 'online', last_seen REAL NOT NULL,
        active_tasks INTEGER NOT NULL DEFAULT 0, metadata TEXT NOT NULL DEFAULT '{}'
    )""")
    db.execute("""CREATE TABLE IF NOT EXISTS node_departments (
        node_id TEXT NOT NULL, department TEXT NOT NULL, assigned_at REAL NOT NULL,
        PRIMARY KEY(node_id, department)
    )""")
    db.execute("""CREATE TABLE IF NOT EXISTS tasks (
        id TEXT PRIMARY KEY, kind TEXT NOT NULL, payload TEXT NOT NULL,
        status TEXT NOT NULL, assigned_node TEXT, created_at REAL NOT NULL,
        updated_at REAL NOT NULL, lease_until REAL, attempts INTEGER NOT NULL DEFAULT 0,
        result TEXT, error TEXT
    )""")
    db.execute("""CREATE TABLE IF NOT EXISTS system_settings (
        key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_at REAL NOT NULL
    )""")
    db.execute("INSERT OR IGNORE INTO system_settings(key,value,updated_at) VALUES('queue_paused','false',?)",
               (time.time(),))
    db.execute("""CREATE TABLE IF NOT EXISTS files (
        id TEXT PRIMARY KEY, name TEXT NOT NULL, path TEXT NOT NULL,
        size INTEGER NOT NULL, sha256 TEXT NOT NULL, created_at REAL NOT NULL,
        task_id TEXT
    )""")
    db.execute("""CREATE TABLE IF NOT EXISTS shorts_workflows (
        id TEXT PRIMARY KEY, topic TEXT NOT NULL, status TEXT NOT NULL,
        stage TEXT NOT NULL, script_task_id TEXT, audio_task_id TEXT,
        assets_task_id TEXT, render_task_id TEXT, result TEXT, error TEXT,
        created_at REAL NOT NULL, updated_at REAL NOT NULL
    )""")
    workflow_columns = {row["name"] for row in db.execute("PRAGMA table_info(shorts_workflows)").fetchall()}
    if "assets_task_id" not in workflow_columns:
        db.execute("ALTER TABLE shorts_workflows ADD COLUMN assets_task_id TEXT")
    if "require_review" not in workflow_columns:      # se recuerda al reanudar tras reiniciar el máster
        db.execute("ALTER TABLE shorts_workflows ADD COLUMN require_review INTEGER NOT NULL DEFAULT 1")
    if "options" not in workflow_columns:             # personaje, voz e idioma de la producción
        db.execute("ALTER TABLE shorts_workflows ADD COLUMN options TEXT NOT NULL DEFAULT '{}'")
    db.execute("""CREATE TABLE IF NOT EXISTS master_task_reviews (
        task_id TEXT PRIMARY KEY, node_id TEXT, decision TEXT NOT NULL,
        feedback TEXT NOT NULL, updated_at REAL NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS node_review_memory (
        id INTEGER PRIMARY KEY AUTOINCREMENT, node_id TEXT NOT NULL,
        task_id TEXT NOT NULL, decision TEXT NOT NULL,
        feedback TEXT NOT NULL, created_at REAL NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS memory_changes (
        id INTEGER PRIMARY KEY, node_id TEXT NOT NULL, lesson_id INTEGER NOT NULL,
        action TEXT NOT NULL, at REAL NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS task_revisions (
        parent TEXT PRIMARY KEY, child TEXT NOT NULL UNIQUE)""")
    _ensure_council_tables(db)
    sentinel.schema(db)
    db.commit()
    return db


class NodeRegistration(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    role: str
    capabilities: list[str] = Field(default_factory=list, max_length=30)
    capacity: float = Field(default=1.0, ge=0.1, le=100)
    metadata: dict[str, Any] = Field(default_factory=dict)


class TaskSubmission(BaseModel):
    kind: str = Field(min_length=2, max_length=40)
    payload: dict[str, Any] = Field(default_factory=dict)
    priority: int = Field(default=5, ge=1, le=10)


class Heartbeat(BaseModel):
    active_tasks: int = Field(default=0, ge=0, le=100)
    status: str = Field(default="online", pattern="^(online|busy|offline)$")
    metadata: dict[str, Any] = Field(default_factory=dict)


class TaskCompletion(BaseModel):
    result: dict[str, Any] = Field(default_factory=dict)


def _node(row: sqlite3.Row) -> dict[str, Any]:
    return {**dict(row), "capabilities": json.loads(row["capabilities"]),
            "metadata": json.loads(row["metadata"])}


@router.get("/status", dependencies=[Depends(auth_master)])
def cluster_status():
    with connect() as db:
        nodes = db.execute("SELECT * FROM nodes ORDER BY role,name").fetchall()
        counts = db.execute("SELECT status,COUNT(*) n FROM tasks GROUP BY status").fetchall()
    return {"nodes": [_node(n) for n in nodes],
            "tasks": {r["status"]: r["n"] for r in counts},
            "scheduler": "automatic", "transport": "authenticated-api"}


@router.post("/nodes/register", dependencies=[Depends(auth)])
def register_http(body: NodeRegistration, request: Request, authorization: str | None = Header(default=None)):
    result = register_node(body)
    token = authorization[7:] if authorization and authorization.startswith("Bearer ") else ""
    if request.url.scheme == "https" and request.client and device_token_valid(token, request.client.host, "worker"):
        digest = hashlib.sha256(token.encode()).hexdigest()
        with connect() as db:
            db.execute("INSERT OR IGNORE INTO evolution_bindings VALUES(?,?)", (digest, result["node_id"]))
    return result


def register_node(body: NodeRegistration):
    role = body.role.lower()
    if role not in ALLOWED_ROLES:
        raise HTTPException(422, "El rol debe ser senior o junior.")
    caps = sorted(set(c.lower() for c in body.capabilities))
    allowed = SENIOR_TASKS if role in {"senior", "auto"} else JUNIOR_TASKS
    if not set(caps).issubset(allowed):
        raise HTTPException(422, f"Capacidades no permitidas para {role}.")
    node_id = str(uuid.uuid4())
    now = time.time()
    with connect() as db:
        db.execute("""INSERT INTO nodes(id,name,role,capabilities,capacity,last_seen,metadata)
                      VALUES(?,?,?,?,?,?,?)""",
                   (node_id, body.name, role, json.dumps(caps), body.capacity, now,
                    json.dumps(body.metadata)))
        # Un equipo que se vuelve a registrar (cambio de rol, reinstalación) conserva sus departamentos.
        db.execute("""INSERT OR IGNORE INTO node_departments(node_id,department,assigned_at)
                      SELECT ?,department,? FROM node_departments WHERE node_id=(
                        SELECT id FROM nodes WHERE name=? AND id!=? ORDER BY last_seen DESC LIMIT 1)""",
                   (node_id, now, body.name, node_id))
        db.commit()
    return {"node_id": node_id, "role": role, "status": "registered",
            "heartbeat_interval_seconds": 20}


@router.post("/nodes/{node_id}/heartbeat", dependencies=[Depends(auth)])
def heartbeat(node_id: str, body: Heartbeat):
    with connect() as db:
        if sentinel.enabled():
            db.execute("BEGIN IMMEDIATE")
            if not sentinel.active(db, node_id):
                raise HTTPException(403, "Identidad sin autorización vigente.")
        if body.metadata and not sentinel.enabled():
            cur = db.execute("""UPDATE nodes SET last_seen=?,status=?,active_tasks=?,metadata=?
                                WHERE id=?""",
                             (time.time(), body.status, body.active_tasks,
                              json.dumps(body.metadata), node_id))
        else:
            cur = db.execute("""UPDATE nodes SET last_seen=?,status=?,active_tasks=?
                                WHERE id=?""",
                             (time.time(), body.status, body.active_tasks, node_id))
        # Un agente de PC/PS4 que dice estar libre no está trabajando: si tenía tareas «running»
        # (se reinició a mitad), no se renuevan y vuelven a la cola al caducar el lease.
        idle_restart = body.active_tasks == 0 and not node_id.startswith("android-")
        if cur.rowcount and not idle_restart:
            # Heartbeats también renuevan el lease de las tareas largas
            # (descarga de modelos, síntesis de voz y render).
            now = time.time()
            db.execute("""UPDATE tasks SET lease_until=?,updated_at=?
                          WHERE assigned_node=? AND status='running'""",
                       (now + LEASE_SECONDS, now, node_id))
        db.commit()
        if not cur.rowcount:
            raise HTTPException(404, "Nodo desconocido.")
    return {"ok": True}


@router.post("/tasks", status_code=202, dependencies=[Depends(auth_master)])
def submit_task(body: TaskSubmission):
    kind = body.kind.lower()
    if kind not in SENIOR_TASKS | ANDROID_TASKS:
        raise HTTPException(422, "Tipo de tarea no reconocido.")
    task_id, now = str(uuid.uuid4()), time.time()
    payload = dict(body.payload)
    if payload.get("ai_provider") == "cloud":
        payload.update(ai_provider="local", ai_model="")
    payload["_priority"] = body.priority
    with connect() as db:
        db.execute("""INSERT INTO tasks(id,kind,payload,status,created_at,updated_at)
                      VALUES(?,?,?,'queued',?,?)""",
                   (task_id, kind, json.dumps(payload), now, now))
        db.commit()
    return {"task_id": task_id, "status": "queued", "kind": kind}


@router.get("/nodes/{node_id}/tasks/next", dependencies=[Depends(auth)])
def claim_order(node_id: str, request: Request):
    return synapse.OrderResponse(claim_task(node_id), node_id, request.url.scheme)


def claim_task(node_id: str):
    return claim_for(node_id)


REQUIRED_TOOL = {"text": "ollama", "script": "ollama", "marketing": "ollama",
                 "development": "ollama", "rnd": "ollama",
                 "organization": "ollama", "social": "ollama", "quality": "ollama", "archive": "ollama",
                 "audio": "edge-tts", "assets": "pexels", "video": "ffmpeg", "render": "ffmpeg",
                 "print_doc": "lp", "print_3d": "printer3d", "print_3d_control": "printer3d", "slice_3d": "prusa-slicer",
                 "render_3d": "blender", "model_3d": "openscad"}


def node_eligible(db, node, kind: str) -> bool:
    """¿Puede este nodo (no Android) ejecutar tareas de este tipo? Misma regla que usa el reparto."""
    role = node["role"]
    node_caps = set(json.loads(node["capabilities"]))
    if role == "junior" and kind not in JUNIOR_TASKS:
        return False
    if node_caps and kind not in node_caps and not (kind in {"assets", "render"} and "video" in node_caps):
        return False
    deps = {r["department"] for r in db.execute(
        "SELECT department FROM node_departments WHERE node_id=?", (node["id"],)).fetchall()}
    dep_tasks = set().union(*(DEPARTMENTS[d]["tasks"] for d in deps if d in DEPARTMENTS)) if deps else set()
    if kind not in {"text", "review", "metadata"} and kind not in dep_tasks:
        return False
    meta = json.loads(node["metadata"] or "{}")
    hw = meta.get("benchmark") if isinstance(meta, dict) else None
    hw = hw if isinstance(hw, dict) else {}
    reported_tools = hw.get("tools", [])
    tools = {tool for tool in reported_tools if isinstance(tool, str)} if isinstance(reported_tools, list) else set()
    required_tool = REQUIRED_TOOL.get(kind)
    if (required_tool == "ollama" or kind == "model_3d") and not hw.get("ollama_available", False):
        # No asignar IA local a un nodo cuyo servicio Ollama no responde.
        return False
    if hw and required_tool and required_tool not in tools:
        return False
    return True


def android_accepts(db, node_id: str, kind: str) -> bool:
    """Un móvil sin departamentos asignados acepta todo lo que anuncia; si tiene departamentos, solo esos."""
    deps = {r["department"] for r in db.execute("SELECT department FROM node_departments WHERE node_id=?", (node_id,))}
    return not deps or ANDROID_DEPARTMENTS[kind] in deps


TEXT_KINDS = {"script", "text", "metadata", "review"}
MASTER_NODE_HINTS = [h.strip().lower() for h in os.getenv("MASTER_NODE_NAMES", "kali,packard").split(",") if h.strip()]


def is_master_node(node) -> bool:
    """Nodos que corren en el propio máster (Packard Bell): último recurso para tareas de texto."""
    name = str(node["name"] or "").lower()
    return any(h in name for h in MASTER_NODE_HINTS)


def live_nodes_for(db, kind: str) -> list:
    """Nodos vivos ahora mismo capaces de un tipo de tarea (móviles incluidos para los motores node_*)."""
    android = kind in ANDROID_TASKS
    live = db.execute("SELECT * FROM nodes WHERE (id LIKE 'android-%')=? AND status!='offline' AND last_seen>?",
                      (android, time.time() - 90)).fetchall()
    if android:
        return [n for n in live if kind in json.loads(n["capabilities"]) and android_accepts(db, n["id"], kind)]
    return [n for n in live if node_eligible(db, n, kind)]


def kinds_without_node(db, kinds) -> list[str]:
    """Tipos de tarea para los que ahora mismo no hay ningún nodo vivo capaz."""
    return [k for k in dict.fromkeys(kinds) if not live_nodes_for(db, k)]


def claim_for(node_id: str, *, android=False):
    now = time.time()
    with connect() as db:
        node = db.execute("SELECT * FROM nodes WHERE id=?", (node_id,)).fetchone()
        if not node:
            raise HTTPException(404, "Nodo desconocido.")
        if sentinel.enabled() and not sentinel.active(db, node_id):
            return {"task": None}
        # AutoLink Linux nodes retain their pairing ID but must not claim Android jobs.
        metadata = json.loads(node["metadata"] or "{}")
        if metadata.get("platform") == "Linux" and metadata.get("autolink"):
            return {"task": None}
        if node_id.startswith("android-") != android:
            return {"task": None}
        if now - node["last_seen"] > 90:
            raise HTTPException(409, "Nodo sin heartbeat reciente.")
        queue_state = db.execute("SELECT value FROM system_settings WHERE key='queue_paused'").fetchone()
        if queue_state and queue_state["value"] == "true":
            return {"task": None, "paused": True}
        # Recupera tareas cuyo lease expiró tras una desconexión y libera
        # los contadores de carga de los nodos que las habían reclamado.
        expired = db.execute(
            "SELECT assigned_node,COUNT(*) n FROM tasks WHERE status='running' AND lease_until<? GROUP BY assigned_node",
            (now,),
        ).fetchall()
        for item in expired:
            if item["assigned_node"]:
                db.execute("UPDATE nodes SET active_tasks=MAX(0,active_tasks-?) WHERE id=?",
                           (item["n"], item["assigned_node"]))
        db.execute("""UPDATE tasks SET status='queued',assigned_node=NULL,lease_until=NULL,
                      updated_at=? WHERE status='running' AND lease_until<?""", (now, now))
        caps = set(json.loads(node["capabilities"]))
        assigned = {r["department"] for r in db.execute(
            "SELECT department FROM node_departments WHERE node_id=?", (node_id,)
        ).fetchall()}
        allowed = SENIOR_TASKS if node["role"] in {"senior", "auto"} else JUNIOR_TASKS
        department_tasks = set().union(*(DEPARTMENTS[d]["tasks"] for d in assigned if d in DEPARTMENTS)) if assigned else set()
        allowed = (allowed & {"text", "review", "metadata", "node_setup"}) | department_tasks
        db.execute("""UPDATE tasks SET payload=json_set(payload,'$.ai_provider','local','$.ai_model','') WHERE status='queued' AND json_extract(payload,'$.ai_provider')='cloud'""")
        db.commit()
        rows = db.execute("""SELECT * FROM tasks WHERE status='queued'
                             AND (kind IN ('node_image','node_video','node_audio','node_text'))=?
                             ORDER BY json_extract(payload,'$._priority') ASC,created_at ASC
                              LIMIT 100""", (android,)).fetchall()
        online_juniors = db.execute(
            "SELECT n.capabilities,n.active_tasks,GROUP_CONCAT(nd.department) AS departments FROM nodes n LEFT JOIN node_departments nd ON nd.node_id=n.id WHERE n.role='junior' AND n.id NOT LIKE 'android-%' AND n.status!='offline' AND n.last_seen>? GROUP BY n.id",
            (now - 90,),
        ).fetchall()
        def can_run(kind: str, payload: dict[str, Any]) -> bool:
            target = payload.get("target_node_id")
            if kind == "node_setup":
                return target == node_id
            if target:
                return target == node_id and (kind in caps or kind in FABRICATION_TASKS)
            return (not caps or kind in caps or
                    any(kind in DEPARTMENTS[d]["tasks"] for d in assigned if d in DEPARTMENTS) or
                    (kind in {"assets", "render"} and "video" in caps))
        # El nodo que consulta no gana por llegar primero: se compara con todos
        # los nodos vivos compatibles y se reserva el trabajo para el mejor perfil.
        live_nodes = db.execute(
            "SELECT * FROM nodes WHERE (id LIKE 'android-%')=? AND status!='offline' AND last_seen>?",
            (android, now - 90),
        ).fetchall()
        def routing_score(candidate_node, kind: str, task_payload: dict[str, Any] | None = None) -> float:
            if db.execute("SELECT 1 FROM evolution_holds WHERE device IN (?, '*')", (candidate_node["id"],)).fetchone():
                return -1
            if android:
                if candidate_node["active_tasks"] or kind not in json.loads(candidate_node["capabilities"]):
                    return -1
                if not android_accepts(db, candidate_node["id"], kind):
                    return -1
                metrics = json.loads(candidate_node["metadata"] or "{}").get("telemetry") or {}
                return min(100, metrics.get("ram_available_mb", 0) / 128)
            if kind == "node_setup":
                return 1000.0 if task_payload and task_payload.get("target_node_id") == candidate_node["id"] else -1
            if not node_eligible(db, candidate_node, kind):
                return -1
            meta = json.loads(candidate_node["metadata"] or "{}")
            hw = meta.get("benchmark") if isinstance(meta, dict) else None
            hw = hw if isinstance(hw, dict) else {}
            role = candidate_node["role"]

            def measured(key, fallback):
                value = hw.get(key)
                return value if type(value) in {int, float} and -10000000 <= value <= 10000000 and math.isfinite(value) else fallback
            score = 50.0 + min(25.0, measured("ram_available_mb", 0) / 1024 * 3)
            score += min(20.0, measured("cpu_cores", 1) * 2)
            if kind == "render" and hw.get("gpu_available"):
                score += 15
            score -= measured("load_percent", 0) * 0.6
            score -= int(candidate_node["active_tasks"]) * 20
            score += min(10.0, float(candidate_node["capacity"]) * 2)
            if role == "junior" and kind in JUNIOR_TASKS:
                score += 12
            if kind in TEXT_KINDS and is_master_node(candidate_node):
                score -= 60  # el Packard Bell es el cerebro: escribe solo si no hay otro nodo capaz
            return score
        chosen = None
        for candidate in rows:
            if sentinel.enabled() and not sentinel.eligible(db, node_id, candidate):
                continue
            kind = candidate["kind"]
            task_payload = json.loads(candidate["payload"])
            if task_payload.get("council_source") and not sentinel.enabled():
                continue
            targeted = task_payload.get("target_node_id") == node_id
            if android:
                if kind not in caps or (assigned and ANDROID_DEPARTMENTS[kind] not in assigned) or (task_payload.get("target_node_id") and not targeted):
                    continue
            elif (kind not in allowed and not (targeted and (kind in caps or kind in FABRICATION_TASKS))) or not can_run(kind, task_payload):
                continue
            candidates = ([other for other in live_nodes if sentinel.eligible(db, other["id"], candidate)]
                          if sentinel.enabled() else live_nodes)
            if task_payload.get("target_node_id"):
                ranked = [((routing_score(other, kind, task_payload) if android else 1000.0)
                           if other["id"] == task_payload.get("target_node_id") else -1,
                           other["id"]) for other in candidates]
            else:
                ranked = [(routing_score(other, kind, task_payload), other["id"]) for other in candidates]
            ranked = [(score, candidate_id) for score, candidate_id in ranked if score >= 0]
            # Si ningún nodo vivo cumple los requisitos (por ejemplo, Ollama
            # no está respondiendo), la tarea debe quedarse en cola. Antes,
            # una lista vacía saltaba la comprobación y permitía reclamarla.
            if not ranked:
                continue
            ranked.sort(key=lambda item: (-item[0], item[1]))
            if ranked[0][1] != node_id:
                continue
            chosen = candidate
            break
        if not chosen:
            return {"task": None}
        lease = now + LEASE_SECONDS
        if sentinel.enabled():
            db.execute("BEGIN IMMEDIATE")
            if not sentinel.eligible(db, node_id, chosen):
                return {"task": None}
        claimed = db.execute("""UPDATE tasks SET status='running',assigned_node=?,lease_until=?,
                      updated_at=?,attempts=attempts+1 WHERE id=? AND status='queued'
                      AND (?=0 OR NOT EXISTS (SELECT 1 FROM tasks WHERE assigned_node=? AND status='running'))
                      AND NOT EXISTS (SELECT 1 FROM evolution_holds WHERE device IN (?, '*'))""",
                   (node_id, lease, now, chosen["id"], android, node_id, node_id))
        if not claimed.rowcount:
            return {"task": None}
        db.execute("UPDATE nodes SET active_tasks=active_tasks+1 WHERE id=?", (node_id,))
        payload = json.loads(chosen["payload"])
        if chosen["kind"] in {"text", "script", "marketing", "development", "rnd",
                              "organization", "social", "quality", "archive"}:
            lessons = db.execute("""SELECT m.feedback FROM node_review_memory m
                                 JOIN tasks t ON t.id=m.task_id
                                 WHERE m.node_id=? AND t.kind=?
                                 ORDER BY m.id DESC LIMIT 3""", (node_id, chosen["kind"])).fetchall()
            payload["review_lessons"] = [lesson["feedback"][:1000] for lesson in lessons]
        db.commit()
        return {"task": {"task_id": chosen["id"], "kind": chosen["kind"],
                         "payload": payload, "lease_until": lease}}


@router.post("/tasks/{task_id}/complete", dependencies=[Depends(auth)])
def complete_task(task_id: str, body: TaskCompletion, x_node_id: str = Header(alias="X-Node-ID")):
    with connect() as db:
        if sentinel.enabled():
            db.execute("BEGIN IMMEDIATE")
            task = sentinel.owned(db, x_node_id, task_id)
            if not task:
                raise HTTPException(403, "La asignación ya no está autorizada.")
            if task["kind"] in sentinel.FILE_TYPES:
                artifact = body.result.get("artifact")
                file_id = artifact.get("file_id") if isinstance(artifact, dict) else None
                file = (sentinel.output_file(db, x_node_id, task, file_id)
                        if isinstance(file_id, str) and re.fullmatch(r"[a-f0-9-]{36}", file_id) else None)
                if not file:
                    raise HTTPException(422, "Resultado fuera del intento autorizado.")
                body = TaskCompletion(result={"artifact":{"file_id":file["id"], "filename":file["name"],
                                                            "sha256":file["sha256"], "size":file["size"]}})
            else:
                value = body.result.get("output")
                if task["kind"] == "review" and isinstance(body.result.get("review"), dict):
                    review = body.result["review"]
                    value = json.dumps({key: v for key, v in review.items()
                                        if key in {"length", "has_content", "contains_placeholder",
                                                   "script_fields_valid", "narration_words", "order_length"}
                                        and type(v) in {int, bool}})
                if task["kind"] == "metadata":
                    value = json.dumps({"node_id": x_node_id})
                if not isinstance(value, str) or len(value) > 16000:
                    raise HTTPException(422, "Resultado de texto no válido.")
                body = TaskCompletion(result={"output":value})
        row = db.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
        if not row or row["assigned_node"] != x_node_id or row["status"] != "running":
            raise HTTPException(409, "La tarea no pertenece a este nodo o ya no está activa.")
        db.execute("UPDATE tasks SET status='completed',result=?,updated_at=?,lease_until=NULL WHERE id=?",
                   (json.dumps(body.result), time.time(), task_id))
        db.execute("UPDATE nodes SET active_tasks=MAX(0,active_tasks-1) WHERE id=?", (x_node_id,))
        db.commit()
    synapse.production(task_id, row["kind"], "processed")
    return {"ok": True, "status": "completed"}


@router.post("/tasks/{task_id}/fail", dependencies=[Depends(auth)])
def fail_task(task_id: str, error: str = "worker_error",
              x_node_id: str = Header(alias="X-Node-ID")):
    with connect() as db:
        if sentinel.enabled():
            db.execute("BEGIN IMMEDIATE")
            if not sentinel.owned(db, x_node_id, task_id):
                raise HTTPException(403, "La asignación ya no está autorizada.")
            error = "worker_error"
        row = db.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
        if not row or row["assigned_node"] != x_node_id or row["status"] != "running":
            raise HTTPException(409, "La tarea no pertenece a este nodo o ya no está activa.")
        status = "queued" if row["attempts"] < 3 else "failed"
        db.execute("""UPDATE tasks SET status=?,error=?,assigned_node=NULL,lease_until=NULL,
                      updated_at=? WHERE id=?""",
                   (status, error[:1000], time.time(), task_id))
        db.execute("UPDATE nodes SET active_tasks=MAX(0,active_tasks-1) WHERE id=?", (x_node_id,))
        db.commit()
    return {"ok": True, "status": status}


@router.get("/tasks/{task_id}", dependencies=[Depends(auth)])
def task_status(task_id: str):
    with connect() as db:
        row = db.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Tarea no encontrada.")
    data = dict(row)
    data["payload"] = json.loads(data["payload"])
    data["result"] = json.loads(data["result"]) if data["result"] else None
    return data


def transfer_node(request, task_id, file_id=None):
    """Use a running assignment as evidence of the node on this file request."""
    if not task_id:
        return None
    with connect() as db:
        task = db.execute("SELECT assigned_node,payload FROM tasks WHERE id=? AND status='running'",
                          (task_id,)).fetchone()
    if not task or not task["assigned_node"]:
        return None
    hint = request.headers.get("x-node-id")
    if hint and hint != task["assigned_node"]:
        return None
    if file_id and (not hint or file_id not in (
            json.loads(task["payload"]).get(key) for key in ("video_file_id", "audio_file_id"))):
        return None
    return task["assigned_node"]


@router.put("/files", dependencies=[Depends(auth)])
async def upload_file(request: Request, filename: str, task_id: str | None = None):
    safe_name = Path(filename).name
    if not safe_name or safe_name in {".", ".."} or len(safe_name) > 180:
        raise HTTPException(400, "Nombre de archivo no válido.")
    declared = request.headers.get("content-length")
    if declared and not declared.isdigit():
        raise HTTPException(400, "Longitud no válida.")
    total = int(declared) if declared else None
    principal = getattr(request.state, "sentinel_node", None)
    if principal and (filename != safe_name or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,179}", safe_name)):
        raise HTTPException(400, "Nombre de archivo no permitido.")
    origin = principal or await run_in_threadpool(transfer_node, request, task_id)
    meter = await run_in_threadpool(synapse.Transfer, origin, synapse.CENTRAL, safe_name, total, task_id, request.url.scheme)
    file_id = str(uuid.uuid4())
    target = FILES / file_id
    digest = hashlib.sha256()
    try:
        if total is not None and total > MAX_UPLOAD:
            raise HTTPException(413, "Archivo superior al límite configurado.")
        FILES.mkdir(parents=True, exist_ok=True)
        with target.open("wb") as out:
            async for chunk in request.stream():
                if meter.bytes + len(chunk) > MAX_UPLOAD:
                    raise HTTPException(413, "Archivo superior al límite configurado.")
                digest.update(chunk)
                written = out.write(chunk)
                await run_in_threadpool(meter.advance, written)
        if not meter.bytes:
            raise HTTPException(400, "Archivo vacío.")
        with connect() as db:
            if principal:
                db.execute("BEGIN IMMEDIATE")
                task = sentinel.owned(db, principal, task_id)
                if not task:
                    raise HTTPException(403, "La asignación ya no está autorizada.")
                if (total is not None and total != meter.bytes) or not sentinel.media_valid(target, safe_name, task["kind"]):
                    raise HTTPException(422, "Formato o tamaño no válido para esta tarea.")
                db.execute("INSERT INTO sentinel_files VALUES(?,?,?,?,?)",
                           (file_id, principal, task_id, task["attempts"], sentinel.department(task)))
            db.execute("INSERT INTO files(id,name,path,size,sha256,created_at,task_id) VALUES(?,?,?,?,?,?,?)",
                       (file_id, safe_name, str(target), meter.bytes, digest.hexdigest(), time.time(), task_id))
            db.commit()
    except BaseException as exc:
        target.unlink(missing_ok=True)
        meter.finish("cancelled" if isinstance(exc, (asyncio.CancelledError, ClientDisconnect)) else "error")
        if principal and isinstance(exc, HTTPException) and exc.status_code == 422:
            await run_in_threadpool(sentinel.deny, principal, "invalid_artifact", 422)
        raise
    meter.total = meter.bytes
    await run_in_threadpool(meter.finish, "complete")
    return {"file_id": file_id, "filename": safe_name, "size": meter.bytes,
            "sha256": digest.hexdigest(), "task_id": task_id}


@router.get("/files/{file_id}", dependencies=[Depends(auth)])
def download_file(file_id: str, request: Request, task_id: str | None = None):
    if not re.fullmatch(r"[a-f0-9-]{36}", file_id):
        raise HTTPException(400, "Identificador no válido.")
    with connect() as db:
        row = db.execute("SELECT * FROM files WHERE id=?", (file_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Archivo no encontrado.")
    path = Path(row["path"]).resolve()
    if FILES not in path.parents or not path.is_file():
        raise HTTPException(404, "Archivo no disponible.")
    if sentinel.enabled():
        with path.open("rb") as source:
            if path.stat().st_size != row["size"] or hashlib.file_digest(source, "sha256").hexdigest() != row["sha256"]:
                raise HTTPException(409, "La integridad del archivo no verifica.")
    return synapse.MeteredFile(path, filename=row["name"], media_type="application/octet-stream",
                              origin=synapse.CENTRAL, destination=transfer_node(request, task_id, file_id),
                              task_id=task_id, transport=request.url.scheme)


class DepartmentAssignment(BaseModel):
    departments: list[str] = Field(default_factory=list, max_length=9)


class WorkTaskSubmission(BaseModel):
    department: str
    title: str = Field(min_length=2, max_length=160)
    instructions: str = Field(min_length=3, max_length=12000)
    context: str = Field(default="", max_length=12000)
    priority: int = Field(default=5, ge=1, le=10)
    ai_provider: str = Field(default="local", pattern="^(local|cloud)$")
    ai_model: str = Field(default="", max_length=120)


@router.get("/departments", dependencies=[Depends(auth_master)])
def list_departments():
    with connect() as db:
        nodes = db.execute("SELECT * FROM nodes ORDER BY name").fetchall()
        assignments = db.execute("SELECT node_id,department FROM node_departments").fetchall()
    assigned = {}
    for item in assignments:
        assigned.setdefault(item["node_id"], []).append(item["department"])
    return {
        "departments": [{"id": key, **value} for key, value in DEPARTMENTS.items()],
        "nodes": [{**_node(n), "departments": assigned.get(n["id"], [])} for n in nodes],
    }


@router.put("/nodes/{node_id}/departments", dependencies=[Depends(auth_master)])
def assign_departments(node_id: str, body: DepartmentAssignment):
    selected = sorted(set(body.departments))
    unknown = set(selected) - set(DEPARTMENTS)
    if unknown:
        raise HTTPException(422, "Departamento desconocido.")
    with connect() as db:
        node = db.execute("SELECT * FROM nodes WHERE id=?", (node_id,)).fetchone()
        if not node:
            raise HTTPException(404, "Nodo desconocido.")
        if node["role"] == "junior" and "audio" in selected and not node_id.startswith("android-"):
            raise HTTPException(422, "Audio requiere un nodo Senior.")
        db.execute("DELETE FROM node_departments WHERE node_id=?", (node_id,))
        db.executemany("INSERT INTO node_departments(node_id,department,assigned_at) VALUES(?,?,?)",
                       [(node_id, dep, time.time()) for dep in selected])
        db.commit()
    return {"node_id": node_id, "departments": selected, "assigned": True}


@router.post("/work/tasks", status_code=202, dependencies=[Depends(auth_master)])
def create_department_task(body: WorkTaskSubmission):
    if body.department not in DEPARTMENTS:
        raise HTTPException(422, "Departamento no reconocido.")
    if body.ai_provider == "cloud":
        body = body.model_copy(update={"ai_provider": "local", "ai_model": ""})
    kind = "audio" if body.department == "audio" else next(iter(DEPARTMENTS[body.department]["tasks"]))
    task_id, now = str(uuid.uuid4()), time.time()
    payload = {"title": body.title, "instructions": body.instructions,
               "context": body.context, "_priority": body.priority,
               "department": body.department, "ai_provider": body.ai_provider,
               "ai_model": body.ai_model}
    with connect() as db:
        db.execute("""INSERT INTO tasks(id,kind,payload,status,created_at,updated_at)
                      VALUES(?,?,?,'queued',?,?)""",
                   (task_id, kind, json.dumps(payload), now, now))
        db.commit()
    return {"task_id": task_id, "status": "queued", "department": body.department, "kind": kind}


@router.get("/work/tasks", dependencies=[Depends(auth_master)])
def list_department_tasks(limit: int = 50, node_id: str | None = None):
    limit = max(1, min(limit, 100))
    with connect() as db:
        rows = db.execute("""SELECT t.*, r.parent AS revision_of, m.decision AS master_decision,
                             m.feedback AS master_feedback FROM tasks t
                             LEFT JOIN task_revisions r ON r.child=t.id
                             LEFT JOIN master_task_reviews m ON m.task_id=t.id
                             WHERE (? IS NULL OR t.assigned_node=? OR
                                  (t.status='queued' AND json_extract(t.payload,'$.target_node_id')=?))
                             ORDER BY t.created_at DESC LIMIT ?""",
                          (node_id, node_id, node_id, limit)).fetchall()
    return {"tasks": [{**dict(row), "payload": json.loads(row["payload"]),
                       "result": json.loads(row["result"]) if row["result"] else None}
                      for row in rows]}


# Revisión humana de resultados. La decisión no borra el resultado original.
class MasterReview(BaseModel):
    decision: str
    feedback: str = Field(default="", max_length=4000)


@router.post("/work/tasks/{task_id}/review", dependencies=[Depends(auth_master)])
def review_completed_work(task_id: str, body: MasterReview):
    if body.decision not in {"approved", "revise", "rejected"}:
        raise HTTPException(422, "Decisión no válida.")
    if body.decision != "approved" and not body.feedback.strip():
        raise HTTPException(422, "Indica el motivo de revisión o rechazo.")
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        task = db.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
        if task is None:
            raise HTTPException(404, "Tarea inexistente.")
        if task["status"] != "completed":
            raise HTTPException(409, "Solo pueden revisarse tareas terminadas.")
        node_id = task["assigned_node"] if "assigned_node" in task.keys() else None
        previous = db.execute("SELECT decision FROM master_task_reviews WHERE task_id=?", (task_id,)).fetchone()
        if previous is not None:
            raise HTTPException(409, "Esta tarea ya tiene una decisión. No se sobrescribe.")
        now = time.time()
        revision = None
        if body.decision == "revise":
            if not node_id or task["kind"] == "node_setup":
                raise HTTPException(409, "Esta tarea no admite revisiones ejecutables.")
            revision = str(uuid.uuid4())
            payload = json.loads(task["payload"])
            if task["kind"] in {"audio", "video", "render", "assets", "metadata", "review"}:
                raise HTTPException(422, "Este motor requiere una nueva orden con parámetros explícitos.")
            prompt_key = "instruction" if task["kind"] in ANDROID_TASKS else "instructions"
            original = payload.get(prompt_key) or payload.get("text") or ""
            prompt = f"{original}\n\nCorrección de MASTER:\n{body.feedback.strip()}"
            if task["kind"] in ANDROID_TASKS and len(prompt) > 4000:
                raise HTTPException(422, "La instrucción revisada supera el límite del motor.")
            payload.update({prompt_key: prompt, "target_node_id": node_id})
            db.execute("""INSERT INTO tasks(id,kind,payload,status,created_at,updated_at)
                          VALUES(?,?,?,'queued',?,?)""",
                       (revision, task["kind"], json.dumps(payload), now, now))
            db.execute("INSERT INTO task_revisions VALUES(?,?)", (task_id, revision))
        db.execute("INSERT INTO master_task_reviews VALUES(?,?,?,?,?)",
                   (task_id, node_id, body.decision, body.feedback.strip(), now))
        if body.decision != "approved" and node_id:
            db.execute("INSERT INTO node_review_memory(node_id,task_id,decision,feedback,created_at) VALUES(?,?,?,?,?)",
                       (node_id, task_id, body.decision, body.feedback.strip(), now))
        db.commit()
    return {"ok": True, "task_id": task_id, "decision": body.decision,
            "revision_task_id": revision, "feedback_saved": bool(node_id and body.decision != "approved")}


@router.get("/work/reviews", dependencies=[Depends(auth_master)])
def list_master_reviews():
    with connect() as db:
        rows = db.execute("SELECT * FROM master_task_reviews ORDER BY updated_at DESC LIMIT 200").fetchall()
    return {"reviews": [dict(row) for row in rows]}


@router.get("/nodes/{node_id}/review-memory", dependencies=[Depends(auth_master)])
def node_review_memory(node_id: str):
    with connect() as db:
        rows = db.execute("SELECT id,task_id,decision,feedback,created_at FROM node_review_memory WHERE node_id=? ORDER BY created_at DESC LIMIT 50", (node_id,)).fetchall()
    return {"node_id": node_id, "lessons": [dict(row) for row in rows]}


class LessonCorrection(BaseModel):
    feedback: str = Field(min_length=1, max_length=4000)


@router.put("/nodes/{node_id}/review-memory/{lesson_id}", dependencies=[Depends(auth_master)])
def edit_lesson(node_id: str, lesson_id: int, body: LessonCorrection):
    if not body.feedback.strip():
        raise HTTPException(422, "Escribe la corrección de la lección.")
    return change_lesson(node_id, lesson_id, feedback=body.feedback.strip())


@router.delete("/nodes/{node_id}/review-memory/{lesson_id}", dependencies=[Depends(auth_master)])
def delete_lesson(node_id: str, lesson_id: int):
    return change_lesson(node_id, lesson_id)


def change_lesson(node_id, lesson_id, *, feedback=None):
    with connect() as db:
        if feedback is None:
            result = db.execute("DELETE FROM node_review_memory WHERE id=? AND node_id=?", (lesson_id, node_id))
        else:
            result = db.execute("UPDATE node_review_memory SET feedback=? WHERE id=? AND node_id=?",
                                (feedback, lesson_id, node_id))
        if not result.rowcount:
            raise HTTPException(404, "Lección inexistente para este nodo.")
        db.execute("INSERT INTO memory_changes(node_id,lesson_id,action,at) VALUES(?,?,?,?)",
                   (node_id, lesson_id, "delete" if feedback is None else "edit", time.time()))
        db.commit()
    return {"ok": True}


# Consejo previo al render: registra evaluaciones, sin conceder privilegios ni iniciar render.
class PreRenderPolicy(BaseModel):
    reviewer: str = "local"
    external_provider: str | None = None

class RewardProposal(BaseModel):
    node_id: str
    requested_capability: str = Field(min_length=3, max_length=160)
    justification: str = Field(min_length=8, max_length=2000)

def _ensure_council_tables(db):
    db.execute("""CREATE TABLE IF NOT EXISTS prerender_reviews (
        task_id TEXT PRIMARY KEY, reviewer TEXT NOT NULL, provider TEXT,
        status TEXT NOT NULL DEFAULT 'pending', created_at REAL NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS council_votes (
        task_id TEXT NOT NULL, node_id TEXT NOT NULL, verdict TEXT NOT NULL,
        reasoning TEXT NOT NULL, created_at REAL NOT NULL,
        PRIMARY KEY(task_id,node_id))""")
    db.execute("""CREATE TABLE IF NOT EXISTS council_assignments (
        source_task TEXT NOT NULL, reviewer TEXT NOT NULL, review_task TEXT UNIQUE NOT NULL,
        PRIMARY KEY(source_task,reviewer))""")
    db.execute("""CREATE TABLE IF NOT EXISTS reward_proposals (
        id TEXT PRIMARY KEY, task_id TEXT NOT NULL, node_id TEXT NOT NULL,
        requested_capability TEXT NOT NULL, justification TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'pending', created_at REAL NOT NULL)""")

@router.post("/work/tasks/{task_id}/prerender", dependencies=[Depends(auth_master)])
def configure_prerender_review(task_id: str, body: PreRenderPolicy):
    if body.reviewer not in {"local", "external", "both", "none"}:
        raise HTTPException(422, "Revisor no válido.")
    if body.reviewer in {"external", "both"} and not body.external_provider:
        raise HTTPException(422, "Selecciona un proveedor externo.")
    with connect() as db:
        _ensure_council_tables(db)
        task = db.execute("SELECT id FROM tasks WHERE id=?", (task_id,)).fetchone()
        if not task:
            raise HTTPException(404, "Tarea inexistente.")
        db.execute("""INSERT INTO prerender_reviews(task_id,reviewer,provider,status,created_at)
            VALUES(?,?,?,?,?) ON CONFLICT(task_id) DO UPDATE SET reviewer=excluded.reviewer,
            provider=excluded.provider,status='pending'""",
            (task_id, body.reviewer, body.external_provider, "pending", time.time()))
        db.commit()
    return {"task_id": task_id, "status": "pending", "render_authorized": False}

@router.post("/work/tasks/{task_id}/council", status_code=202, dependencies=[Depends(auth_master)])
def assign_council(task_id: str):
    if not sentinel.enabled():
        raise HTTPException(409, "El consejo requiere identidades de nodo verificadas por SENTINEL.")
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        source = db.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
        if not source or source["kind"] not in {"script", "text"} or source["status"] != "completed":
            raise HTTPException(409, "Selecciona un resultado de texto completo del departamento de guion.")
        policy = db.execute("SELECT reviewer FROM prerender_reviews WHERE task_id=?", (task_id,)).fetchone()
        if not policy or policy["reviewer"] not in {"none", "local"}:
            raise HTTPException(409, "Configura revisión interna o local para este resultado.")
        output = json.loads(source["result"] or "{}").get("output")
        if not isinstance(output, str) or not output.strip() or len(output) > 16000:
            raise HTTPException(422, "Este resultado no contiene texto evaluable.")
        now = time.time()
        payload = json.loads(source["payload"])
        original = str(payload.get("instructions") or payload.get("text") or "")[:4000]
        if policy["reviewer"] == "local":
            raise HTTPException(409, "El adaptador del consejo con IA local aún no está disponible.")
        candidates = db.execute("""SELECT id,capabilities FROM nodes WHERE
                                id NOT LIKE 'android-%' AND status!='offline' AND last_seen>?
                                AND id!=? AND NOT EXISTS (SELECT 1 FROM evolution_holds WHERE device IN (nodes.id,'*'))
                                ORDER BY active_tasks,id""", (now - 90, source["assigned_node"] or "")).fetchall()
        assignments = []
        for candidate in candidates:
            node_id = candidate["id"]
            body = {"text":output, "original_order":original, "source_kind":source["kind"],
                    "target_node_id":node_id, "council_source":task_id, "_priority":2}
            if "review" not in json.loads(candidate["capabilities"]) or not sentinel.eligible(
                    db, node_id, {"kind":"review", "payload":json.dumps(body)}):
                continue
            existing = db.execute("SELECT review_task FROM council_assignments WHERE source_task=? AND reviewer=?",
                                  (task_id, node_id)).fetchone()
            if existing:
                assignments.append(existing["review_task"])
                continue
            review_id = str(uuid.uuid4())
            db.execute("INSERT INTO council_assignments VALUES(?,?,?)", (task_id, node_id, review_id))
            db.execute("""INSERT INTO tasks(id,kind,payload,status,created_at,updated_at)
                          VALUES(?,'review',?,'queued',?,?)""", (review_id, json.dumps(body), now, now))
            assignments.append(review_id)
        if not assignments:
            raise HTTPException(409, "No hay revisores elegibles conectados.")
        return {"assignments": assignments, "render_authorized": False}


@router.get("/work/tasks/{task_id}/council", dependencies=[Depends(auth_master)])
def council_report(task_id: str):
    with connect() as db:
        policy = db.execute("SELECT * FROM prerender_reviews WHERE task_id=?", (task_id,)).fetchone()
        rows = db.execute("""SELECT a.reviewer AS node_id,t.status,t.result FROM council_assignments a
                          JOIN tasks t ON t.id=a.review_task WHERE a.source_task=?
                          ORDER BY a.reviewer""", (task_id,)).fetchall()
    votes = []
    for row in rows:
        if row["status"] != "completed":
            continue
        result = json.loads(row["result"] or "{}")
        checks = json.loads(result.get("output") or "{}")
        if not isinstance(checks.get("has_content"), bool) or not isinstance(checks.get("contains_placeholder"), bool):
            continue
        verdict = "pass" if (checks["has_content"] and not checks["contains_placeholder"]
                             and checks.get("script_fields_valid", True)) else "revise"
        votes.append({"node_id":row["node_id"], "verdict":verdict, "evidence":checks})
    verdicts = {vote["verdict"] for vote in votes}
    recommendation = next(iter(verdicts)) if len(votes) >= 2 and len(votes) == len(rows) and len(verdicts) == 1 else None
    return {"review": dict(policy) if policy else None, "votes": votes, "assigned":len(rows),
            "disagreement":len(verdicts)>1, "recommendation":recommendation,
            "render_authorized": False, "master_decision_required": True}


@router.post("/work/tasks/{task_id}/rewards", dependencies=[Depends(auth_master)])
def propose_node_reward(task_id: str, body: RewardProposal):
    with connect() as db:
        _ensure_council_tables(db)
        db.execute("BEGIN IMMEDIATE")
        approved = db.execute("""SELECT 1 FROM master_task_reviews WHERE task_id=?
                              AND node_id=? AND decision='approved'""", (task_id, body.node_id)).fetchone()
        if not approved:
            raise HTTPException(409, "La tarea debe estar aprobada por MASTER.")
        previous = db.execute("SELECT id FROM reward_proposals WHERE task_id=? AND node_id=?",
                              (task_id, body.node_id)).fetchone()
        if previous:
            raise HTTPException(409, "Ya existe una propuesta para este resultado.")
        reward_id = str(uuid.uuid4())
        db.execute("""INSERT INTO reward_proposals
            (id,task_id,node_id,requested_capability,justification,status,created_at)
            VALUES(?,?,?,?,?,'pending',?)""",
            (reward_id,task_id,body.node_id,body.requested_capability,body.justification,time.time()))
        db.commit()
    return {"proposal_id": reward_id, "status": "pending_master_approval",
            "capability_granted": False}
