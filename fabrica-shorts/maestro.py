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
from cluster import router as cluster_router

BASE_DIR = Path(__file__).resolve().parent
SALIDA_DIR = Path(os.getenv("SALIDA_DIR", "./salida")).resolve()
MASTER_API_TOKEN = os.getenv("MASTER_API_TOKEN", "").strip()

app = FastAPI(
    title="MASTER STUDIO AI",
    version="1.1.0",
    description="Centralita local para coordinar departamentos y trabajadores de IA.",
)
app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")
app.include_router(cluster_router)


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
