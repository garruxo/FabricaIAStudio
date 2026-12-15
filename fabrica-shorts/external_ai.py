"""Servicios externos gratuitos: lo que GÉNESIS no puede hacer en casa, lo pide fuera y lo deja anotado.

Regla: primero los medios locales (nodos). Solo si ningún nodo puede, y la persona lo tiene activado
(GENESIS_EXTERNAL=1), se usa un servicio libre de fuera, hoy Spaces de Hugging Face con licencia MIT.
Cada uso queda registrado (qué salió, a qué servicio y cuándo) y el panel lo muestra.

Capacidad disponible: «imagen_a_3d» (TRELLIS, de Microsoft, MIT): una o varias vistas de un personaje
→ modelo .glb con texturas, que se guarda en la biblioteca y se puede renderizar en el estudio de casa.
"""
from __future__ import annotations

import json
import os
import shutil
import threading
import time
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

import cluster
import resource_hub as rh

router = APIRouter(prefix="/api/studio/external", tags=["studio-externo"], dependencies=[Depends(cluster.auth_master)])

SERVICES = {
    "imagen_a_3d": [
        {"space": "trellis-community/TRELLIS", "modelo": "TRELLIS (Microsoft)", "licencia": "MIT"},
        {"space": "Bavith/TRELLIS", "modelo": "TRELLIS (Microsoft)", "licencia": "MIT"},
    ],
}
LOCAL_CAPABILITY = {"imagen_a_3d": "image_to_3d"}
MAX_IMAGES = 4
TIMEOUT_S = 900


def enabled() -> bool:
    return os.getenv("GENESIS_EXTERNAL", "1") == "1"


def token() -> str | None:
    return os.getenv("HF_TOKEN") or None


def db():
    con = cluster.connect()
    con.execute("""CREATE TABLE IF NOT EXISTS external_jobs(id TEXT PRIMARY KEY, capability TEXT NOT NULL, service TEXT,
                   status TEXT NOT NULL, title TEXT NOT NULL, inputs TEXT NOT NULL, result TEXT, error TEXT,
                   created_at REAL NOT NULL, finished_at REAL)""")
    return con


def local_node(capability: str) -> str | None:
    """Nodo de casa que sabe hacer esto (p. ej. un PC con GPU grande). Hoy no hay ninguno, pero se mira siempre primero."""
    cap = LOCAL_CAPABILITY.get(capability)
    with cluster.connect() as con:
        for row in con.execute("SELECT id,capabilities FROM nodes WHERE status!='offline' AND last_seen>?", (time.time() - 600,)):
            if cap in json.loads(row["capabilities"] or "[]"):
                return row["id"]
    return None


def friendly(exc: Exception) -> str:
    text = str(exc)
    if "quota" in text.lower():
        hint = "" if token() else " Con una clave gratuita de Hugging Face (HF_TOKEN en el .env) hay más cuota."
        return "Hugging Face ha agotado por hoy la cuota gratuita de GPU." + hint
    return "El servicio externo falló: " + text[:300]


def call_trellis(space: str, images: list[Path], out: Path):
    from gradio_client import Client, handle_file          # solo hace falta si se usa fuera
    client = Client(space, hf_token=token(), verbose=False)
    client.predict(api_name="/start_session")
    pre = [client.predict(image=handle_file(str(p)), api_name="/preprocess_image") for p in images]
    multi = [{"image": handle_file(p), "caption": None} for p in pre] if len(pre) > 1 else []
    result = client.predict(image=handle_file(pre[0]), multiimages=multi, seed=1234, ss_guidance_strength=7.5,
                            ss_sampling_steps=12, slat_guidance_strength=3.0, slat_sampling_steps=12,
                            multiimage_algo="multidiffusion" if multi else "stochastic", mesh_simplify=0.9,
                            texture_size=2048, api_name="/generate_and_extract_glb")
    glb = result[2] if isinstance(result[2], str) else (result[2] or {}).get("path")
    if not glb or not Path(glb).is_file():
        raise RuntimeError("El servicio no devolvió ningún modelo.")
    out.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(glb, out)


def _finish(job_id: str, status: str, service: str | None, result: dict | None, error: str | None):
    with db() as con:
        con.execute("UPDATE external_jobs SET status=?,service=?,result=?,error=?,finished_at=? WHERE id=?",
                    (status, service, json.dumps(result, ensure_ascii=False) if result else None, error, time.time(), job_id))
        con.commit()


def run_image_to_3d(job_id: str, images: list[Path], title: str, render: bool, caller=call_trellis):
    last = "No hay servicios configurados."
    for svc in SERVICES["imagen_a_3d"]:
        out = rh.ROOT / "generados" / job_id / "modelo.glb"
        try:
            caller(svc["space"], images, out)
        except Exception as exc:          # noqa: BLE001 - se prueba el siguiente servicio y se anota el motivo
            last = friendly(exc)
            if "cuota" in last:
                break
            continue
        entry = rh.add({"id": f"gen-{job_id[:12]}", "tipo": "modelo", "nombre": title, "fuente": "huggingface",
                        "autor": f"generado con {svc['modelo']} a partir de tus imágenes", "licencia": f"generado ({svc['licencia']})",
                        "etiquetas": [w for w in rh.terms(title)] + ["generado", "imagen a 3d"],
                        "archivos": [f"generados/{job_id}/modelo.glb"], "principal": f"generados/{job_id}/modelo.glb",
                        "bytes": out.stat().st_size, "aportado_por": f"externo: {svc['space']}", "creado": time.time()})
        result = {"recurso": entry["id"], "servicio": svc["space"]}
        if render:
            try:
                import studio_render
                asset = studio_render.start(entry, None, {"ancho": 540, "alto": 960, "muestras": 48, "angulo": 20,
                                                          "fondo": "#E9E9EC"}, f"Render: {title}")
                result["render"] = asset["id"]
            except HTTPException as exc:
                result["render_error"] = exc.detail
        _finish(job_id, "done", svc["space"], result, None)
        return
    _finish(job_id, "error", None, None, last)


class ImageTo3D(BaseModel):
    recursos: list[str] = Field(min_length=1, max_length=MAX_IMAGES)
    nombre: str = Field(default="Modelo desde imagen", min_length=1, max_length=80)
    renderizar: bool = True


def jobs(limit: int = 30) -> list[dict]:
    with db() as con:
        rows = con.execute("SELECT * FROM external_jobs ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
    return [{**dict(r), "inputs": json.loads(r["inputs"]), "result": json.loads(r["result"]) if r["result"] else None} for r in rows]


@router.get("")
def status():
    return {"activo": enabled(), "clave_hf": bool(token()),
            "servicios": {k: [s["space"] for s in v] for k, v in SERVICES.items()}, "trabajos": jobs()}


@router.get("/jobs/{job_id}")
def job(job_id: str):
    found = next((j for j in jobs(200) if j["id"] == job_id), None)
    if not found:
        raise HTTPException(404, "Trabajo desconocido.")
    return found


@router.post("/image-to-3d", status_code=202)
def image_to_3d(body: ImageTo3D):
    images = []
    for rid in body.recursos:
        entry = rh.get(rid)
        path = rh.file_path(entry) if entry else None
        if not entry or entry.get("tipo") != "imagen" or not path:
            raise HTTPException(422, "Solo se pueden convertir imágenes de la biblioteca.")
        images.append(path)
    node = local_node("imagen_a_3d")
    if node:
        raise HTTPException(409, "Hay un nodo de casa que puede hacerlo; el reparto local aún no está implementado.")
    if not enabled():
        raise HTTPException(403, "GÉNESIS no tiene medios en casa para esto y el uso de servicios externos está desactivado.")
    job_id = str(uuid.uuid4())
    with db() as con:
        con.execute("INSERT INTO external_jobs(id,capability,service,status,title,inputs,created_at) VALUES(?,?,?,?,?,?,?)",
                    (job_id, "imagen_a_3d", SERVICES["imagen_a_3d"][0]["space"], "running", body.nombre,
                     json.dumps(body.recursos), time.time()))
        con.commit()
    threading.Thread(target=run_image_to_3d, args=(job_id, images, body.nombre, body.renderizar), daemon=True,
                     name=f"externo-{job_id[:8]}").start()
    return {"id": job_id, "externo": True, "servicio": SERVICES["imagen_a_3d"][0]["space"],
            "aviso": "No hay GPU en casa para esto: tus imágenes salen a Hugging Face (TRELLIS, MIT) y el modelo vuelve a la biblioteca."}
