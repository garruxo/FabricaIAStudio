"""Kali's HTTPS operator console, using the existing AutoLink and SYNAPSE state."""
import asyncio
from pathlib import Path
import secrets

from fastapi import APIRouter, Depends, HTTPException, Request, WebSocket
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from starlette.websockets import WebSocketDisconnect

import autolink
import cluster
import maestro
import master_link
import synapse

router = APIRouter()
STATIC = Path(__file__).absolute().parent / "static"
operator = Depends(maestro.require_kali_operator)


@router.get("/neural")
def panel():
    return FileResponse(STATIC / "neural.html", headers={"Cache-Control": "no-store",
        "Content-Security-Policy": "default-src 'self'; connect-src 'self' wss:; object-src 'none'; frame-ancestors 'none'"})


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


@router.post("/api/core/requests/node/{node_id}", dependencies=[operator])
def approve_node(node_id: str, body: NodeApproval):
    return autolink.approve_node(node_id, code=body.code)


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
