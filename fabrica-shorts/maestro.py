"""API HTTP del nodo maestro."""
import uuid
from typing import Annotated

from celery import chain
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from worker import app as celery_app, generar_guion, generar_audio_y_subs, renderizar_short

app = FastAPI(
    title="Fábrica Distribuida de Shorts",
    version="1.1.0",
    description="Orquesta guion, voz, subtítulos y renderizado mediante nodos Celery.",
)


class ShortRequest(BaseModel):
    tema: Annotated[
        str,
        Field(min_length=3, max_length=500, examples=["Curiosidades del océano"]),
    ]


@app.get("/health")
def health():
    return {"estado": "ok", "servicio": "maestro"}


@app.post("/crear-short", status_code=202)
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
        raise HTTPException(
            status_code=503, detail="No se pudo enviar el trabajo a la cola"
        ) from exc
    return {"job_id": job_id, "task_id": result.id, "estado": "EN_COLA"}


@app.get("/trabajos/{task_id}")
def estado_trabajo(task_id: str):
    if len(task_id) > 100 or not task_id.strip():
        raise HTTPException(status_code=400, detail="Identificador de tarea no válido")
    result = celery_app.AsyncResult(task_id)
    response = {"task_id": task_id, "estado": result.state}
    if result.successful():
        response["resultado"] = result.result
    elif result.failed():
        response["error"] = "La tarea ha fallado. Consulta los registros del trabajador."
    return response


@app.get("/nodos")
def estado_nodos():
    try:
        inspector = celery_app.control.inspect(timeout=2)
        active = inspector.active_queues() or {}
        return {"total_nodos_conectados": len(active), "detalle_nodos": active}
    except Exception as exc:
        raise HTTPException(
            status_code=503, detail="No se pudo consultar Redis o los trabajadores"
        ) from exc
