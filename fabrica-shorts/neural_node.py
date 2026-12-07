"""Authenticated Android agent operations on the existing production queue."""
from contextlib import closing
import hashlib
import json
import os
import re
import time

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, Field

import autolink
import cluster
import synapse
import sentinel

router = APIRouter(prefix="/api/node/v2")
CAPABILITIES = cluster.ANDROID_TASKS


def identity(request: Request, authorization: str | None = Header(default=None)):
    if request.url.scheme != "https":
        raise HTTPException(403, "HTTPS requerido.")
    digest = autolink.digest_for(autolink.credential(authorization))
    node_id = "android-" + digest[:32]
    with closing(autolink.database()) as db:
        row = db.execute("SELECT approved FROM autolink WHERE id=? AND digest=?", (node_id, digest)).fetchone()
    if not row or row["approved"] != 1:
        raise HTTPException(403, "Nodo sin autorización.")
    sentinel.android_identity(request, node_id, digest)
    return node_id


class Profile(BaseModel):
    capabilities: set[str] = Field(max_length=4)


class Result(BaseModel):
    file_id: str = Field(pattern=r"^[a-f0-9-]{36}$")


@router.post("/profile")
def profile(body: Profile, node_id=Depends(identity)):
    if body.capabilities - CAPABILITIES:
        raise HTTPException(422, "Motor no reconocido.")
    with closing(cluster.connect()) as db, db:
        db.execute("UPDATE nodes SET capabilities=? WHERE id=?", (json.dumps(sorted(body.capabilities)), node_id))
        departments = db.execute("SELECT department FROM node_departments WHERE node_id=?", (node_id,)).fetchall()
    return {"departments": [row["department"] for row in departments]}


@router.get("/tasks/next")
def next_task(node_id=Depends(identity)):
    return synapse.OrderResponse(cluster.claim_for(node_id, android=True), node_id, "https")


def owned(task_id, node_id):
    with closing(cluster.connect()) as db:
        task = db.execute("SELECT * FROM tasks WHERE id=? AND assigned_node=?", (task_id, node_id)).fetchone()
    if not task or task["kind"] not in CAPABILITIES or task["status"] != "running" or not task["lease_until"] or task["lease_until"] < time.time():
        if sentinel.enabled():
            sentinel.deny(node_id, "foreign_task")
        raise HTTPException(409, "La tarea no está asignada a este dispositivo.")
    return task


@router.put("/tasks/{task_id}/file")
async def upload(task_id: str, request: Request, filename: str, node_id=Depends(identity)):
    if sentinel.enabled():
        with closing(cluster.connect()) as db:
            permitted = sentinel.owned(db, node_id, task_id)
        if not permitted:
            sentinel.deny(node_id, "foreign_task")
    owned(task_id, node_id)
    return await cluster.upload_file(request, filename, task_id)


@router.post("/tasks/{task_id}/complete")
def complete(task_id: str, body: Result, node_id=Depends(identity)):
    with closing(cluster.connect()) as db:
        prior = db.execute("SELECT status,result FROM tasks WHERE id=? AND assigned_node=?", (task_id, node_id)).fetchone()
        if prior and prior["status"] == "completed":
            if json.loads(prior["result"] or "{}").get("artifact", {}).get("file_id") == body.file_id:
                return {"ok": True, "status": "completed"}
    owned(task_id, node_id)
    with closing(cluster.connect()) as db:
        file = db.execute("SELECT id,name,size,sha256 FROM files WHERE id=? AND task_id=?",
                          (body.file_id, task_id)).fetchone()
    if not file:
        raise HTTPException(422, "Resultado no encontrado.")
    return cluster.complete_task(task_id, cluster.TaskCompletion(result={"artifact": {
        "file_id": file["id"], "filename": file["name"], "size": file["size"], "sha256": file["sha256"]
    }}), node_id)


@router.post("/tasks/{task_id}/fail")
def fail(task_id: str, node_id=Depends(identity)):
    owned(task_id, node_id)
    return cluster.fail_task(task_id, "El motor Android no pudo completar la tarea.", node_id)


@router.get("/master-apk")
def installer(node_id=Depends(identity)):
    import maestro

    path = maestro.SALIDA_DIR / "installers" / "genesis-master.apk"
    sha = os.getenv("GENESIS_MASTER_SHA256", "").strip().lower()
    if not re.fullmatch(r"[a-f0-9]{64}", sha) or not path.is_file():
        raise HTTPException(404, "El administrador aún no publicó un APK autorizado.")
    with path.open("rb") as source:
        if hashlib.file_digest(source, "sha256").hexdigest() != sha:
            raise HTTPException(409, "La huella del instalador no coincide.")
    return synapse.MeteredFile(path, origin=synapse.CENTRAL, destination=node_id, transport="https",
                              filename=path.name, media_type="application/vnd.android.package-archive",
                              headers={"X-APK-SHA256": sha, "Cache-Control": "no-store"})
