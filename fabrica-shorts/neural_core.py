"""Kali's HTTPS operator console, using the existing AutoLink and SYNAPSE state."""
import asyncio
from contextlib import closing
import io
import json
import os
import time
from urllib.parse import urlsplit
from pathlib import Path
import secrets

from fastapi import APIRouter, Depends, HTTPException, Request, WebSocket
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
from starlette.websockets import WebSocketDisconnect

import autolink
import cluster
import maestro
import master_link
import synapse
import pairing
import sentinel

router = APIRouter()
STATIC = Path(__file__).absolute().parent / "static"
operator = Depends(maestro.require_kali_operator)


@router.get("/neural")
def panel():
    return FileResponse(STATIC / "neural.html", headers={"Cache-Control": "no-store",
        "Content-Security-Policy": "default-src 'self'; img-src 'self' blob:; connect-src 'self' wss:; object-src 'none'; frame-ancestors 'none'"})


@router.get("/neural/{asset}")
def asset(asset: str):
    if asset not in {"neural.css", "neural.js"}:
        raise HTTPException(404)
    return FileResponse(STATIC / asset)


def authorized(value):
    return bool(value and secrets.compare_digest(value, "Bearer " + maestro.MASTER_API_TOKEN))


@router.websocket("/api/core/live")
async def core_live(socket: WebSocket):
    if socket.url.scheme != "wss" or socket.headers.get("origin") != f"https://{socket.url.netloc}":
        await socket.close(code=1008)
        return
    await socket.accept()
    try:
        message = await asyncio.wait_for(socket.receive_json(), timeout=5)
        token = message.get("authorization") if isinstance(message, dict) else None
        if not isinstance(token, str) or not authorized(token):
            await socket.close(code=1008)
            return
    except (TimeoutError, ValueError, WebSocketDisconnect):
        if socket.client_state.name != "DISCONNECTED":
            await socket.close(code=1008)
        return
    await synapse.stream(socket, authorized, maestro.synapse_topology, browser_credential=token)


@router.get("/api/core/requests", dependencies=[operator])
def requests():
    return {"masters": master_link.pending()["requests"], "nodes": autolink.pending_nodes()["requests"],
            "devices": maestro.list_device_tokens()["devices"]}


class NodeApproval(BaseModel):
    code: str = Field(pattern=r"^[0-9]{8}$")
    challenge: str | None = Field(default=None, pattern=r"^[a-f0-9]{32}$")


class Rejection(BaseModel):
    challenge: str = Field(pattern=r"^[a-f0-9]{32}$")


def reject_pairing(role, device, body):
    if role not in {"node", "master"}:
        raise HTTPException(404)
    opener = autolink.database if role == "node" else master_link.database
    with closing(opener()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        pairing.reject(db, role, device, body.challenge, time.time())
    return {"ok": True}


@router.post("/api/core/requests/{role}/{device}/reject", dependencies=[operator])
def reject_request(role: str, device: str, body: Rejection):
    return reject_pairing(role, device, body)


@router.get("/api/core/pairing/qr", dependencies=[operator])
def pairing_qr(request: Request):
    import qrcode
    import qrcode.image.svg

    origin = urlsplit(os.getenv("GENESIS_PORTAL_ORIGIN", str(request.base_url)))
    if origin.scheme != "https" or not origin.hostname or origin.username or origin.password:
        raise HTTPException(503, "Configura el origen HTTPS de AutoLink.")
    authority = origin.netloc if origin.port else f"{origin.netloc}:443"
    address = f"https://{authority}#{request.app.state.autolink_fingerprint}"
    image = qrcode.make(address, image_factory=qrcode.image.svg.SvgPathImage)
    buffer = io.BytesIO()
    image.save(buffer)
    return Response(buffer.getvalue(), media_type="image/svg+xml",
                    headers={"Cache-Control":"no-store", "X-Pairing-Address":address})


# A MASTER session may review NODE requests only. Kali still grants MASTER and
# SENTINEL production access remains a distinct local authorization.
def mobile_role(request):
    if not getattr(request.state, "autolink_master", False):
        raise HTTPException(403, "Se requiere una sesión MASTER autorizada.")


def mobile_requests(request: Request):
    mobile_role(request)
    return {"requests":[entry for entry in autolink.pending_nodes()["requests"] if "challenge" in entry]}


def mobile_approve(node_id: str, body: NodeApproval, request: Request):
    mobile_role(request)
    if body.challenge is None:
        raise HTTPException(422, "Se requiere una solicitud AutoLink 3.")
    return autolink.approve_node(node_id, code=body.code, challenge=body.challenge)


def mobile_reject(node_id: str, body: Rejection, request: Request):
    mobile_role(request)
    return reject_pairing("node", node_id, body)


@router.post("/api/core/requests/node/{node_id}", dependencies=[operator])
def approve_node(node_id: str, body: NodeApproval):
    return autolink.approve_node(node_id, code=body.code, challenge=body.challenge)


@router.post("/api/core/requests/master/{device_id}", dependencies=[operator])
def approve_master(device_id: str, body: master_link.Approval):
    return master_link.approve(device_id, body)


@router.delete("/api/core/devices/{device_id}", dependencies=[operator])
def revoke(device_id: str):
    if device_id.startswith("android-"):
        return autolink.revoke_node(device_id)
    return maestro.revoke_device_token(device_id)


@router.put("/api/core/nodes/{node_id}/departments", dependencies=[operator])
def departments(node_id: str, body: cluster.DepartmentAssignment):
    return cluster.assign_departments(node_id, body)


class NodeOrder(BaseModel):
    kind: str
    instruction: str = Field(min_length=1, max_length=1500)
    node_id: str | None = None


@router.post("/api/core/orders", status_code=202, dependencies=[operator])
def order(body: NodeOrder):
    if body.kind not in cluster.ANDROID_TASKS:
        raise HTTPException(422, "Motor no reconocido.")
    if body.node_id and not body.node_id.startswith("android-"):
        raise HTTPException(422, "Selecciona un dispositivo Android.")
    return cluster.submit_task(cluster.TaskSubmission(kind=body.kind, payload={
        "instruction": body.instruction, "target_node_id": body.node_id
    }))


def require_mobile_engine(db, node_id: str, kind: str):
    department = cluster.ANDROID_DEPARTMENTS.get(kind)
    if not department or not node_id.startswith("android-"):
        raise HTTPException(422, "Indica un motor y un nodo compatibles.")
    node = db.execute(
        """SELECT n.capabilities FROM nodes n JOIN node_departments d ON d.node_id=n.id
           WHERE n.id=? AND d.department=? AND n.status!='offline' AND n.last_seen>?""",
        (node_id, department, time.time() - 90),
    ).fetchone()
    if not node or kind not in json.loads(node["capabilities"]):
        raise HTTPException(409, "El nodo ya no está disponible para este motor.")
    if sentinel.enabled() and not sentinel.active(db, node_id):
        raise HTTPException(409, "El nodo necesita autorización vigente.")


def mobile_order(body: NodeOrder, request: Request):
    mobile_role(request)
    instruction = body.instruction.strip()
    if not instruction or not body.node_id:
        raise HTTPException(422, "Indica un nodo y una instrucción.")
    with closing(cluster.connect()) as db:
        require_mobile_engine(db, body.node_id, body.kind)
    return order(body.model_copy(update={"instruction": instruction}))


class OrderUpdate(BaseModel):
    instruction: str = Field(min_length=1, max_length=1500)
    node_id: str = Field(min_length=1, max_length=100)
    priority: int = Field(ge=1, le=10)


def update_mobile_order(task_id: str, body: OrderUpdate, request: Request):
    mobile_role(request)
    instruction = body.instruction.strip()
    if not instruction:
        raise HTTPException(422, "Indica una instrucción.")
    with closing(cluster.connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        task = db.execute("SELECT kind, status, payload FROM tasks WHERE id=?", (task_id,)).fetchone()
        if task is None:
            raise HTTPException(404, "Tarea no encontrada.")
        if task["status"] != "queued":
            raise HTTPException(409, "Solo se pueden reasignar o editar tareas en cola.")
        require_mobile_engine(db, body.node_id, task["kind"])
        payload = json.loads(task["payload"])
        payload.update(instruction=instruction, target_node_id=body.node_id, _priority=body.priority)
        db.execute("UPDATE tasks SET payload=?, updated_at=? WHERE id=?",
                   (json.dumps(payload), time.time(), task_id))
    return {"task_id": task_id, "status": "queued", "node_id": body.node_id}


def mobile_artifact(task_id: str, request: Request):
    mobile_role(request)
    return artifact(task_id, request)


@router.get("/api/core/tasks/{task_id}/artifact", dependencies=[operator])
def artifact(task_id: str, request: Request):
    data = cluster.task_status(task_id)
    file_id = (data.get("result") or {}).get("artifact", {}).get("file_id")
    if not file_id:
        raise HTTPException(404, "La tarea todavía no tiene un resultado.")
    response = cluster.download_file(file_id, request)
    response.destination = "production-client"
    response.task_id = task_id
    return response
