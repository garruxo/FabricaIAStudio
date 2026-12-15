import json
import time

from fastapi.testclient import TestClient

import agent_commands as ac
import cluster
import external_ai as ext
import maestro
import resource_hub as rh
from test_neural_core import auth, portal  # noqa: F401


def image(tmp_path, monkeypatch):
    root = tmp_path / "recursos"
    monkeypatch.setattr(rh, "ROOT", root)
    monkeypatch.setattr(rh, "CATALOG", root / "catalogo.json")
    (root / "subidos").mkdir(parents=True)
    (root / "subidos" / "rata.png").write_bytes(b"png")
    rh.add({"id": "img1", "tipo": "imagen", "nombre": "rata.png", "principal": "subidos/rata.png",
            "archivos": ["subidos/rata.png"], "creado": time.time()})
    rh.add({"id": "txt1", "tipo": "texto", "nombre": "guion.txt", "principal": "subidos/rata.png", "creado": time.time()})


def fake_trellis(space, images, out):
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(b"glTF" + b"\0" * 16)


def test_image_to_3d_runs_outside_saves_model_and_renders(portal, tmp_path, monkeypatch):  # noqa: F811
    image(tmp_path, monkeypatch)
    monkeypatch.setattr(ac, "blender_node", lambda: "nodo-blender")
    with ext.db() as con:
        con.execute("INSERT INTO external_jobs(id,capability,status,title,inputs,created_at) VALUES('j1','imagen_a_3d','running','Rata','[]',?)",
                    (time.time(),))
        con.commit()
    ext.run_image_to_3d("j1", [rh.ROOT / "subidos" / "rata.png"], "Rata urbana", True, caller=fake_trellis)
    job = ext.job("j1")
    assert job["status"] == "done" and job["service"] == "trellis-community/TRELLIS"
    model = rh.get(job["result"]["recurso"])
    assert model["tipo"] == "modelo" and model["aportado_por"].startswith("externo:") and "MIT" in model["licencia"]
    with cluster.connect() as db:
        payload = json.loads(db.execute("SELECT payload FROM tasks WHERE kind='render_3d'").fetchone()["payload"])
    assert payload["estudio"]["fondo"] == "#E9E9EC" and job["result"]["render"]


def test_quota_error_is_explained_and_recorded(portal, tmp_path, monkeypatch):  # noqa: F811
    image(tmp_path, monkeypatch)
    monkeypatch.delenv("HF_TOKEN", raising=False)
    calls = []

    def no_quota(space, images, out):
        calls.append(space)
        raise RuntimeError("You have exceeded your ZeroGPU quota")
    with ext.db() as con:
        con.execute("INSERT INTO external_jobs(id,capability,status,title,inputs,created_at) VALUES('j2','imagen_a_3d','running','R','[]',?)",
                    (time.time(),))
        con.commit()
    ext.run_image_to_3d("j2", [rh.ROOT / "subidos" / "rata.png"], "R", False, caller=no_quota)
    job = ext.job("j2")
    assert job["status"] == "error" and "cuota" in job["error"] and "HF_TOKEN" in job["error"]
    assert len(calls) == 1                     # sin cuota no se insiste con otros Spaces de la misma GPU gratuita


def test_endpoint_rules(portal, tmp_path, monkeypatch):  # noqa: F811
    image(tmp_path, monkeypatch)
    monkeypatch.setattr(ext.threading, "Thread", lambda **kw: type("T", (), {"start": lambda self: None})())
    client = TestClient(maestro.app)
    head = auth(maestro.MASTER_API_TOKEN)
    assert client.post("/api/studio/external/image-to-3d", headers=head, json={"recursos": ["txt1"]}).status_code == 422
    monkeypatch.setenv("GENESIS_EXTERNAL", "0")
    assert client.post("/api/studio/external/image-to-3d", headers=head, json={"recursos": ["img1"]}).status_code == 403
    monkeypatch.setenv("GENESIS_EXTERNAL", "1")
    r = client.post("/api/studio/external/image-to-3d", headers=head, json={"recursos": ["img1"], "nombre": "Rata"})
    assert r.status_code == 202 and r.json()["externo"] and "Hugging Face" in r.json()["aviso"]
    listed = client.get("/api/studio/external", headers=head).json()
    assert listed["activo"] and listed["trabajos"][0]["status"] == "running"
    assert client.get("/api/studio/external", headers={}).status_code in (401, 403)
