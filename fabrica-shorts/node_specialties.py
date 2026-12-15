"""Especialidad de cada nodo: qué hace mejor según lo que ha medido de verdad (herramientas, IA local y RAM).

Solo propone y, si la persona lo aplica, AÑADE departamentos al nodo. Nunca quita los que ya tiene ni toca
un nodo que la persona ya configuró a mano, salvo que lo pida para ese nodo en concreto.
"""
from __future__ import annotations

import json
import os
import re
import threading
import time

from fastapi import APIRouter, Depends, HTTPException

import cluster

router = APIRouter(prefix="/api/studio/specialties", tags=["studio-especialidades"], dependencies=[Depends(cluster.auth_master)])
LIVE_SECONDS = 600
MAX_PER_NODE = 3


def model_size_b(name: str) -> float:
    """«qwen2.5:3b» → 3.0; «llama3.1:8b» → 8.0; 0 si no se sabe."""
    m = re.search(r":(\d+(?:\.\d+)?)b\b", name or "")
    return float(m.group(1)) if m else 0.0


def profile(node: dict) -> dict:
    meta = json.loads(node.get("metadata") or "{}")
    bench = meta.get("benchmark") if isinstance(meta.get("benchmark"), dict) else {}
    tools = set(bench.get("tools") or [])
    models = [m for m in (bench.get("installed_models") or []) if isinstance(m, str)]
    model = bench.get("selected_model") or (max(models, key=model_size_b) if models else "")
    caps = set(json.loads(node.get("capabilities") or "[]"))
    return {"android": str(node["id"]).startswith("android-") or meta.get("platform") == "Android",
            "senior": node.get("role") == "senior", "tools": tools, "caps": caps,
            "ia": bool(bench.get("ollama_available")) and bool(model), "model": model,
            "model_b": model_size_b(model), "ram_mb": int(bench.get("ram_total_mb") or 0),
            "cores": int(bench.get("cpu_cores") or 0), "gpu": bool(bench.get("gpu_available")),
            "ps4": "ps4" in str(node.get("name", "")).lower()}


def suggest(node: dict) -> list[dict]:
    """Departamentos que mejor encajan, en orden, cada uno con el motivo medido."""
    p, out = profile(node), []

    def add(dep: str, why: str, score: float):
        if dep in cluster.DEPARTMENTS and not any(o["department"] == dep for o in out):
            out.append({"department": dep, "label": cluster.DEPARTMENTS[dep]["label"], "motivo": why, "puntos": score})

    if p["android"]:
        if "node_text" in p["caps"]:
            add("script", "IA local en el móvil: guiones y textos cortos", 6)
        if p["caps"] & {"node_audio", "node_video", "node_image"}:
            add("audio", "voz del sistema y tarjetas de imagen y vídeo en el móvil", 5)
    else:
        if "blender" in p["tools"] or "openscad" in p["tools"] or "prusa-slicer" in p["tools"]:
            add("fabricacion", "tiene Blender/3D: personajes y render 3D", 9 if not p["ps4"] else 7)
        if p["senior"] and "ffmpeg" in p["tools"]:
            add("audio", f"FFmpeg con {p['cores']} núcleos: montaje y render de vídeo"
                + (" (PS4: CPU dedicada, pausa a 75 °C)" if p["ps4"] else ""), 8 if p["ps4"] else 6)
        if p["ia"] and p["model_b"] >= 3:
            add("script", f"IA local {p['model']}: guiones", 8)
            add("marketing", f"IA local {p['model']}: textos de campaña", 5)
        elif p["ia"]:
            add("social", f"IA pequeña {p['model']}: textos cortos para redes", 5)
            add("organization", f"IA pequeña {p['model']}: listas y organización", 4)
        if p["ia"] and p["ram_mb"] >= 7000:
            add("archive", "IA local con RAM de sobra: memoria creativa del proyecto", 3)
    out.sort(key=lambda o: -o["puntos"])
    return out[:MAX_PER_NODE]


def _live(db) -> list[dict]:
    rows = db.execute("SELECT * FROM nodes WHERE status!='offline' AND last_seen>?", (time.time() - LIVE_SECONDS,)).fetchall()
    return [dict(r) for r in rows]


def _assigned(db, node_id: str) -> list[str]:
    return [r["department"] for r in db.execute("SELECT department FROM node_departments WHERE node_id=?", (node_id,))]


@router.get("")
def specialties():
    with cluster.connect() as db:
        nodes = _live(db)
        return {"nodos": [{"id": n["id"], "nombre": n["name"], "actuales": _assigned(db, n["id"]),
                           "propuestas": suggest(n), "ia": profile(n)["model"] or None} for n in nodes]}


@router.post("/{node_id}/apply")
def apply(node_id: str):
    """Añade al nodo los departamentos propuestos (no quita ninguno de los que ya tiene)."""
    with cluster.connect() as db:
        row = db.execute("SELECT * FROM nodes WHERE id=?", (node_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Nodo desconocido.")
        return _apply(db, dict(row))


def auto_apply_all() -> dict:
    """GÉNESIS decide solo: a cada nodo conectado le añade lo que mejor hace según lo medido."""
    with cluster.connect() as db:
        return {n["name"]: r["añadidos"] for n in _live(db) if (r := _apply(db, n))["añadidos"]}


def _auto_loop():
    time.sleep(60)
    while True:
        try:
            done = auto_apply_all()
            if done:
                print(f"[ESPECIALIDADES] {done}", flush=True)
        except Exception as exc:          # noqa: BLE001 - un fallo aquí no debe tumbar el máster
            print(f"[ESPECIALIDADES] no se pudo aplicar: {exc}", flush=True)
        time.sleep(AUTO_EVERY)


AUTO_EVERY = float(os.getenv("GENESIS_SPECIALTIES_EVERY", "600"))


def start_auto():
    if os.getenv("GENESIS_AUTO_SPECIALTIES", "1") == "1":
        threading.Thread(target=_auto_loop, daemon=True, name="especialidades").start()


@router.post("/auto")
def run_auto():
    return {"añadidos": auto_apply_all()}


def _apply(db, node: dict) -> dict:
    node_id, current = node["id"], set(_assigned(db, node["id"]))
    added = []
    for s in suggest(node):
        dep = s["department"]
        if dep in current:
            continue
        if dep == "audio" and node["role"] == "junior" and not node_id.startswith("android-"):
            continue                      # misma regla que el panel: audio solo en Senior
        db.execute("INSERT INTO node_departments(node_id,department,assigned_at) VALUES(?,?,?)", (node_id, dep, time.time()))
        added.append(dep)
    db.commit()
    return {"node_id": node_id, "añadidos": added, "departamentos": sorted(current | set(added))}
