"""Inteligencia de fábrica: perfiles de hardware, recomendaciones y reparto explicable.

La central toma decisiones ligeras usando métricas comunicadas por cada nodo.
Los modelos generativos y el render siguen ejecutándose en los nodos trabajadores.
"""
from __future__ import annotations

import json
import time
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

import cluster

router = APIRouter(prefix="/api/intelligence", tags=["factory-intelligence"])


class Benchmark(BaseModel):
    serial_execution: bool = False
    cpu_cores: int = Field(default=1, ge=1, le=512)
    cpu_score: float = Field(default=1, ge=0, le=100000)
    ram_total_mb: int = Field(default=512, ge=128, le=2_000_000)
    ram_available_mb: int = Field(default=256, ge=0, le=2_000_000)
    gpu_available: bool = False
    gpu_name: str = ""
    vram_mb: int = Field(default=0, ge=0, le=2_000_000)
    disk_free_gb: float = Field(default=1, ge=0, le=10_000_000)
    network_mbps: float = Field(default=0, ge=0, le=1_000_000)
    capabilities: list[str] = Field(default_factory=list)
    tools: list[str] = Field(default_factory=list)
    load_percent: float = Field(default=0, ge=0, le=100)
    os: str = ""
    architecture: str = ""
    ollama_available: bool = False
    ollama_binary: bool = False
    installed_models: list[str] = Field(default_factory=list)
    recommended_model: str = ""
    model_options: list[dict[str, Any]] = Field(default_factory=list)
    selected_model: str = ""
    selection_reason: str = ""
    audio_engines: list[str] = Field(default_factory=list)
    video_engine: str = ""


TASK_REQUIREMENTS = {
    "text": {"ram": 700, "cpu": 1, "gpu": False, "tools": ["ollama"]},
    "script": {"ram": 1200, "cpu": 1, "gpu": False, "tools": ["ollama"]},
    "marketing": {"ram": 800, "cpu": 1, "gpu": False, "tools": ["ollama"]},
    "audio": {"ram": 1200, "cpu": 2, "gpu": False, "tools": ["edge-tts"]},
    "assets": {"ram": 512, "cpu": 1, "gpu": False, "tools": ["pexels"]},
    "video": {"ram": 1800, "cpu": 2, "gpu": False, "tools": ["ffmpeg"]},
    "render": {"ram": 2500, "cpu": 4, "gpu": False, "tools": ["ffmpeg"]},
    "review": {"ram": 500, "cpu": 1, "gpu": False, "tools": []},
    "metadata": {"ram": 256, "cpu": 1, "gpu": False, "tools": []},
    "development": {"ram": 1000, "cpu": 1, "gpu": False, "tools": ["ollama"]},
    "rnd": {"ram": 1200, "cpu": 1, "gpu": False, "tools": ["ollama"]},
    "organization": {"ram": 500, "cpu": 1, "gpu": False, "tools": ["ollama"]},
}


def _profile(node: dict[str, Any]) -> dict[str, Any]:
    meta = node.get("metadata") or {}
    hw = meta.get("benchmark") or {}
    return {"node_id": node["id"], "name": node["name"], "role": node["role"],
            "status": node["status"], "active_tasks": node["active_tasks"],
            "capacity": node["capacity"], "capabilities": node["capabilities"],
            "departments": meta.get("departments", []), "hardware": hw,
            "last_seen": node.get("last_seen", 0)}


def _score(node: dict[str, Any], kind: str) -> tuple[float, list[str]]:
    profile = _profile(node)
    hw = profile["hardware"]
    req = TASK_REQUIREMENTS.get(kind, TASK_REQUIREMENTS["review"])
    reasons: list[str] = []
    caps = set(profile["capabilities"])
    tools = set(hw.get("tools", []))
    departments = set(profile["departments"])
    required_tool = {"text": "ollama", "script": "ollama", "marketing": "ollama",
                     "development": "ollama", "rnd": "ollama",
                     "organization": "ollama", "audio": "edge-tts", "assets": "pexels",
                     "video": "ffmpeg", "render": "ffmpeg"}.get(kind)
    compatible = (kind in caps or
                  (kind in {"script","marketing","development","rnd","organization"} and "ollama" in tools) or
                  (kind == "assets" and ("video" in caps or "audio" in departments or "pexels" in tools)))
    if required_tool == "ollama" and not hw.get("ollama_available", False):
        compatible = False
    if hw and required_tool and required_tool not in tools:
        compatible = False
    if kind == "audio":
        compatible = compatible and ("audio" in caps or "audio" in departments or "edge-tts" in tools)
    if kind in {"video","render"}:
        compatible = compatible and ("video" in caps or "render" in caps or "ffmpeg" in tools)
    if not compatible:
        return -1, ["No declara capacidad o herramienta compatible"]
    ram = int(hw.get("ram_available_mb", 0))
    cores = int(hw.get("cpu_cores", 1))
    load = float(hw.get("load_percent", 0))
    gpu = bool(hw.get("gpu_available", False))
    score = 100.0
    if ram < req["ram"]:
        score -= min(55, (req["ram"] - ram) / max(req["ram"], 1) * 70)
        reasons.append("RAM disponible por debajo de lo recomendado")
    else:
        score += min(15, (ram - req["ram"]) / 1024 * 3)
        reasons.append("RAM suficiente")
    score += min(20, max(0, cores - req["cpu"]) * 3)
    if kind == "render" and gpu:
        score += 12
        reasons.append("Aceleración GPU disponible")
    score -= load * 0.55
    score -= max(0, int(profile["active_tasks"])) * 18
    score *= max(0.25, min(float(profile["capacity"]), 4.0)) / 1.5
    if profile["role"] == "junior" and kind in {"script", "marketing", "review", "metadata", "organization"}:
        score += 12
        reasons.append("Preferencia para tareas ligeras")
    reasons.append(f"Carga actual {load:.0f}%")
    return score, reasons


@router.get("/overview", dependencies=[Depends(cluster.auth)])
def intelligence_overview():
    with cluster.connect() as db:
        rows = db.execute("SELECT * FROM nodes ORDER BY name").fetchall()
        counts = db.execute("SELECT status,COUNT(*) n FROM tasks GROUP BY status").fetchall()
    nodes = [_profile(cluster._node(row)) for row in rows]
    return {"engine": "Factory Intelligence", "mode": "adaptive-capability-routing",
            "nodes": nodes, "task_counts": {r["status"]: r["n"] for r in counts},
            "principle": "roles are recommendations; hardware capabilities decide task eligibility"}


@router.post("/nodes/{node_id}/benchmark", dependencies=[Depends(cluster.auth)])
def save_benchmark(node_id: str, body: Benchmark):
    with cluster.connect() as db:
        row = db.execute("SELECT metadata FROM nodes WHERE id=?", (node_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Nodo desconocido")
        metadata = json.loads(row["metadata"] or "{}")
        metadata["benchmark"] = body.model_dump()
        metadata["benchmark"]["measured_at"] = time.time()
        db.execute("UPDATE nodes SET metadata=?,capacity=? WHERE id=?",
                   (json.dumps(metadata), max(0.1, min(4.0, body.cpu_cores / 4)), node_id))
        db.commit()
    return {"ok": True, "profile": body.model_dump()}


@router.get("/nodes/{node_id}/profile", dependencies=[Depends(cluster.auth)])
def node_profile(node_id: str):
    with cluster.connect() as db:
        row = db.execute("SELECT * FROM nodes WHERE id=?", (node_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Nodo desconocido")
    node = cluster._node(row)
    profile = _profile(node)
    if not profile["hardware"]:
        raise HTTPException(409, "El agente de este dispositivo todavía no ha publicado sus métricas reales.")
    return profile


@router.get("/recommend", dependencies=[Depends(cluster.auth)])
def recommend_node(kind: str = Query(..., min_length=2, max_length=40)):
    if kind not in TASK_REQUIREMENTS:
        raise HTTPException(422, "Tipo de tarea no reconocido")
    now = time.time()
    with cluster.connect() as db:
        rows = db.execute("SELECT * FROM nodes WHERE status!='offline' AND last_seen>?",
                          (now - 90,)).fetchall()
    ranked = []
    for row in rows:
        node = cluster._node(row)
        score, reasons = _score(node, kind)
        if score >= 0:
            ranked.append({"node_id": node["id"], "name": node["name"],
                           "role": node["role"], "score": round(score, 2),
                           "reasons": reasons, "active_tasks": node["active_tasks"]})
    ranked.sort(key=lambda item: item["score"], reverse=True)
    return {"task": kind, "recommended": ranked[0] if ranked else None, "candidates": ranked}


@router.get("/task-types", dependencies=[Depends(cluster.auth)])
def task_types():
    return {"tasks": [{"id": key, "requirements": value}
                      for key, value in TASK_REQUIREMENTS.items()]}
