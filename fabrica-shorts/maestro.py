"""API HTTP de la centralita MASTER STUDIO AI."""
import os
import re
import secrets
import uuid
from pathlib import Path
from typing import Annotated

from celery import chain
from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from worker import app as celery_app, generar_guion, generar_audio_y_subs, renderizar_short

BASE_DIR = Path(__file__).resolve().parent
SALIDA_DIR = Path(os.getenv("SALIDA_DIR", "./salida")).resolve()
MASTER_API_TOKEN = os.getenv("MASTER_API_TOKEN", "").strip()

app = FastAPI(
    title="MASTER STUDIO AI",
    version="1.0.0",
    description="Centralita local para coordinar departamentos y trabajadores de IA.",
)
app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")


class ShortRequest(BaseModel):
    tema: Annotated[str, Field(min_length=3, max_length=500)]


def require_master_token(authorization: str | None = Header(default=None)):
    """Protege operaciones y datos de control con un token configurado por el usuario."""
    if not MASTER_API_TOKEN:
        raise HTTPException(
            status_code=503,
            detail="Centralita sin configurar: define MASTER_API_TOKEN en el archivo .env y reinicia.",
        )
    expected = f"Bearer {MASTER_API_TOKEN}"
    if not authorization or not secrets.compare_digest(authorization, expected):
        raise HTTPException(status_code=401, detail="Token no válido o ausente.")
    return True


@app.get("/", include_in_schema=False)
def panel_principal():
    return FileResponse(BASE_DIR / "static" / "index.html")


@app.get("/health")
def health():
    return {"estado": "ok", "servicio": "master-studio-ai"}


@app.get("/api/estado", dependencies=[Depends(require_master_token)])
def estado_centralita():
    try:
        inspector = celery_app.control.inspect(timeout=2)
        ping = inspector.ping() or {}
        active = inspector.active_queues() or {}
        nodos = sorted(set(ping) | set(active))
        redis_ok = bool(celery_app.backend.client.ping())
        return {
            "centralita": "ONLINE",
            "redis": "ONLINE" if redis_ok else "OFFLINE",
            "nodos_conectados": len(nodos),
            "nodos": nodos,
            "departamentos": [
                {"id": "shorts", "nombre": "Fábrica Shorts IA", "estado": "DISPONIBLE", "tipo": "produccion"},
                {"id": "cine", "nombre": "Estudio de cine", "estado": "PREPARADO", "tipo": "modulo"},
                {"id": "guion", "nombre": "Laboratorio de guiones", "estado": "PREPARADO", "tipo": "modulo"},
                {"id": "imagen", "nombre": "Estudio de imagen", "estado": "PREPARADO", "tipo": "modulo"},
                {"id": "audio", "nombre": "Estudio de audio", "estado": "PREPARADO", "tipo": "modulo"},
            ],
        }
    except Exception:
        return {
            "centralita": "ONLINE",
            "redis": "SIN_CONEXION",
            "nodos_conectados": 0,
            "nodos": [],
            "departamentos": [
                {"id": "shorts", "nombre": "Fábrica Shorts IA", "estado": "SIN_CONEXION", "tipo": "produccion"},
            ],
        }


@app.post("/crear-short", status_code=202, dependencies=[Depends(require_master_token)])
def lanzar_produccion(request: ShortRequest):
    job_id = str(uuid.uuid4())
    workflow = chain(
        generar_guion.s(job_id, request.tema.strip()),
        generar_audio_y_subs.s(),
        renderizar_short.s(),
    )
    try:
        result = workflow.apply_async()
    except Exception as exc:
        raise HTTPException(status_code=503, detail="No se pudo enviar el trabajo a la cola.") from exc
    return {"job_id": job_id, "task_id": result.id, "estado": "EN_COLA"}


@app.get("/trabajos/{task_id}", dependencies=[Depends(require_master_token)])
def estado_trabajo(task_id: str):
    if len(task_id) > 100 or not task_id.strip():
        raise HTTPException(status_code=400, detail="Identificador de tarea no válido.")
    result = celery_app.AsyncResult(task_id)
    response = {"task_id": task_id, "estado": result.state}
    if result.successful():
        response["resultado"] = result.result
    elif result.failed():
        response["error"] = "La tarea ha fallado. Consulta los registros del trabajador."
    return response


@app.get("/nodos", dependencies=[Depends(require_master_token)])
def estado_nodos():
    try:
        inspector = celery_app.control.inspect(timeout=2)
        active = inspector.active_queues() or {}
        return {"total_nodos_conectados": len(active), "detalle_nodos": active}
    except Exception as exc:
        raise HTTPException(status_code=503, detail="No se pudo consultar Redis o los trabajadores.") from exc


@app.get("/descargas/{job_id}", dependencies=[Depends(require_master_token)])
def descargar_short(job_id: str):
    if not re.fullmatch(r"[a-f0-9-]{8,36}", job_id):
        raise HTTPException(status_code=400, detail="Identificador no válido.")
    target = (SALIDA_DIR / job_id / "SHORT_FINAL.mp4").resolve()
    if SALIDA_DIR not in target.parents or not target.is_file():
        raise HTTPException(status_code=404, detail="El vídeo todavía no está disponible.")
    return FileResponse(target, media_type="video/mp4", filename=f"short-{job_id}.mp4")

# Distributed mobile jobs: persisted in the existing Redis service.
import json
import hashlib
from fastapi import Request
from fastapi.responses import Response

class NodeRegistration(BaseModel):
    nombre: str = Field(min_length=1,max_length=80)
    rol: str = Field(pattern="^(audio|video|master)$")

class MobileJob(BaseModel):
    nodo: str
    tipo: str = Field(pattern="^(audio|video)$")
    texto: str = Field(min_length=1,max_length=2000)

def mobile_db():
    return celery_app.backend.client

def node_auth(node_id, authorization):
    raw = mobile_db().get("studio:node:" + node_id)
    if not raw:
        raise HTTPException(401,"Nodo desconocido")
    node = json.loads(raw)
    token = (authorization or "").removeprefix("Bearer ")
    if not secrets.compare_digest(hashlib.sha256(token.encode()).hexdigest(),node["hash"]):
        raise HTTPException(401,"Token incorrecto")
    return node

@app.post("/api/mobile/nodes",dependencies=[Depends(require_master_token)])
def register_node(body: NodeRegistration):
    node_id = uuid.uuid4().hex
    token = secrets.token_urlsafe(32)
    mobile_db().set("studio:node:"+node_id,json.dumps(dict(nombre=body.nombre,rol=body.rol,hash=hashlib.sha256(token.encode()).hexdigest())))
    return {"id":node_id,"token":token}

@app.get("/api/mobile/nodes",dependencies=[Depends(require_master_token)])
def list_mobile_nodes():
    db=mobile_db()
    result=[]
    for key in db.scan_iter(match="studio:node:*"):
        raw=db.get(key)
        if raw:
            node=json.loads(raw)
            node.pop("hash",None)
            node["id"]=key.decode().split(":")[-1]
            node["online"]=bool(db.exists("studio:online:"+node["id"]))
            result.append(node)
    return result

@app.post("/api/mobile/jobs",dependencies=[Depends(require_master_token)])
def create_mobile_job(body: MobileJob):
    db=mobile_db()
    raw=db.get("studio:node:"+body.nodo)
    if not raw or json.loads(raw)["rol"] not in (body.tipo,"master"):
        raise HTTPException(400,"Nodo incompatible")
    job=uuid.uuid4().hex
    data=dict(id=job,nodo=body.nodo,tipo=body.tipo,texto=body.texto,estado="EN_COLA")
    db.set("studio:job:"+job,json.dumps(data))
    db.rpush("studio:queue:"+body.nodo,job)
    return data

@app.get("/api/mobile/nodes/{node_id}/next")
def next_mobile_job(node_id: str, authorization: str | None=Header(default=None)):
    node_auth(node_id,authorization)
    db=mobile_db()
    db.setex("studio:online:"+node_id,20,"1")
    job=db.lindex("studio:queue:"+node_id,0)
    if not job:
        return Response(status_code=204)
    data=json.loads(db.get("studio:job:"+job.decode()))
    data["estado"]="EJECUTANDO"
    db.set("studio:job:"+data["id"],json.dumps(data))
    return data

@app.put("/api/mobile/nodes/{node_id}/jobs/{job_id}")
async def finish_mobile_job(node_id: str,job_id: str,request: Request,authorization: str | None=Header(default=None)):
    node_auth(node_id,authorization)
    db=mobile_db()
    raw=db.get("studio:job:"+job_id)
    if not raw:
        raise HTTPException(404)
    data=json.loads(raw)
    if data["nodo"]!=node_id or data["estado"]!="EJECUTANDO":
        raise HTTPException(409)
    folder=SALIDA_DIR/job_id
    folder.mkdir(parents=True,exist_ok=True)
    suffix=".wav" if data["tipo"]=="audio" else ".mp4"
    temp=folder/"upload.tmp"
    size=0
    try:
        with temp.open("wb") as out:
            async for chunk in request.stream():
                size+=len(chunk)
                if size>100*1024*1024:
                    raise HTTPException(413)
                out.write(chunk)
        if size<44:
            raise HTTPException(400,"Archivo vacío")
        temp.replace(folder/("resultado"+suffix))
    finally:
        temp.unlink(missing_ok=True)
    data["estado"]="COMPLETADO"
    db.set("studio:job:"+job_id,json.dumps(data))
    db.lrem("studio:queue:"+node_id,0,job_id)
    return data

@app.get("/api/mobile/jobs/{job_id}",dependencies=[Depends(require_master_token)])
def mobile_job_status(job_id: str):
    raw=mobile_db().get("studio:job:"+job_id)
    if not raw:
        raise HTTPException(404)
    return json.loads(raw)

@app.get("/api/mobile/jobs/{job_id}/file",dependencies=[Depends(require_master_token)])
def mobile_job_file(job_id: str):
    data=mobile_job_status(job_id)
    if data["estado"]!="COMPLETADO":
        raise HTTPException(409)
    suffix=".wav" if data["tipo"]=="audio" else ".mp4"
    return FileResponse(SALIDA_DIR/data["id"]/("resultado"+suffix),filename="resultado"+suffix)
