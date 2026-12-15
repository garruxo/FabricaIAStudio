import json
import time

from fastapi.testclient import TestClient

import cluster
import maestro
import node_specialties as ns
from test_neural_core import auth, portal  # noqa: F401


def node(nid, name, role, caps, bench):
    return {"id": nid, "name": name, "role": role, "capabilities": json.dumps(caps),
            "metadata": json.dumps({"benchmark": bench}), "status": "online", "last_seen": time.time()}


def deps(n):
    return [s["department"] for s in ns.suggest(n)]


def test_suggestions_follow_measured_hardware():
    taller = node("t", "Taller 3D", "junior", [], {"tools": ["blender", "ffmpeg"], "ollama_available": True,
                                                    "selected_model": "qwen2.5:3b", "ram_total_mb": 7600})
    ps4 = node("p", "PS4 Render", "senior", ["render"], {"tools": ["ffmpeg", "blender"], "cpu_cores": 8})
    small = node("s", "PC viejo", "junior", [], {"tools": [], "ollama_available": True, "selected_model": "qwen3:0.6b"})
    phone = node("android-1", "Android", "junior", ["node_text", "node_audio"], {})
    assert deps(taller)[0] == "fabricacion" and "script" in deps(taller) and "audio" not in deps(taller)
    assert deps(ps4)[0] == "audio" and "script" not in deps(ps4)
    assert deps(small) == ["social", "organization"]
    assert deps(phone) == ["script", "audio"]
    assert deps(node("x", "Sin nada", "junior", [], {})) == []


def test_apply_only_adds(portal):  # noqa: F811
    with cluster.connect() as db:
        db.execute("INSERT INTO nodes(id,name,role,capabilities,capacity,status,last_seen,active_tasks,metadata) VALUES(?,?,?,?,?,?,?,?,?)",
                   ("n-1", "Taller", "junior", "[]", 1, "online", time.time(), 0,
                    json.dumps({"benchmark": {"tools": ["blender", "ffmpeg"], "ollama_available": True, "selected_model": "qwen2.5:3b"}})))
        db.execute("INSERT INTO node_departments(node_id,department,assigned_at) VALUES('n-1','rnd',0)")
        db.commit()
    client = TestClient(maestro.app)
    head = auth(maestro.MASTER_API_TOKEN)
    listed = client.get("/api/studio/specialties", headers=head).json()["nodos"]
    assert any(n["id"] == "n-1" and n["propuestas"] for n in listed)
    done = client.post("/api/studio/specialties/n-1/apply", headers=head).json()
    assert "rnd" in done["departamentos"] and "fabricacion" in done["añadidos"] and "audio" not in done["departamentos"]
    assert client.post("/api/studio/specialties/n-1/apply", headers=head).json()["añadidos"] == []
    assert client.post("/api/studio/specialties/nada/apply", headers=head).status_code == 404


def test_genesis_applies_specialties_by_itself(portal):  # noqa: F811
    with cluster.connect() as db:
        db.execute("INSERT INTO nodes(id,name,role,capabilities,capacity,status,last_seen,active_tasks,metadata) VALUES(?,?,?,?,?,?,?,?,?)",
                   ("n-2", "PS4", "senior", '["render"]', 1, "online", time.time(), 0,
                    json.dumps({"benchmark": {"tools": ["ffmpeg"], "cpu_cores": 8}})))
        db.commit()
    assert ns.auto_apply_all().get("PS4") == ["audio"]
    assert "PS4" not in ns.auto_apply_all()          # la segunda vez no añade nada
