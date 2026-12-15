import json
import time
import zipfile

import pytest
from fastapi.testclient import TestClient

import agent_commands as ac
import cluster
import maestro
import node_fabrication as nf
import resource_hub as rh
import studio_render as sr
from test_neural_core import auth, portal  # noqa: F401


def test_split_request_separates_model_and_place():
    assert sr.split_request("renderiza una rata en una calle de noche") == ("rata", "calle de noche")
    assert sr.split_request("Renderízame un sofá") == ("sofá", "")
    assert sr.split_request("haz un render de una silla con fondo de bosque") == ("silla", "bosque")


def library(tmp_path, monkeypatch):
    root = tmp_path / "recursos"
    monkeypatch.setattr(rh, "ROOT", root)
    monkeypatch.setattr(rh, "CATALOG", root / "catalogo.json")
    model_dir = root / "polyhaven" / "street_rat"
    (model_dir / "textures").mkdir(parents=True)
    (model_dir / "street_rat_2k.gltf").write_text("{}")
    (model_dir / "street_rat.bin").write_bytes(b"\0" * 8)
    (model_dir / "textures" / "street_rat_diff_2k.jpg").write_bytes(b"jpg")
    (root / "polyhaven" / "street").mkdir(parents=True)
    (root / "polyhaven" / "street" / "street_1k.hdr").write_bytes(b"hdr")
    rh.add({"id": "ph-street_rat", "tipo": "modelo", "nombre": "Street Rat", "autor": "Sean Buckley", "licencia": "CC0 1.0",
            "etiquetas": ["rat"], "principal": "polyhaven/street_rat/street_rat_2k.gltf", "creado": time.time(),
            "archivos": ["polyhaven/street_rat/street_rat_2k.gltf", "polyhaven/street_rat/street_rat.bin",
                         "polyhaven/street_rat/textures/street_rat_diff_2k.jpg"]})
    rh.add({"id": "ph-street", "tipo": "hdri", "nombre": "Street", "licencia": "CC0 1.0", "etiquetas": ["street", "urban"],
            "principal": "polyhaven/street/street_1k.hdr", "archivos": ["polyhaven/street/street_1k.hdr"], "creado": time.time()})


def test_render_bundles_model_and_hdri_and_queues_task(portal, tmp_path, monkeypatch):  # noqa: F811
    library(tmp_path, monkeypatch)
    monkeypatch.setattr(ac, "blender_node", lambda: "nodo-blender")
    client = TestClient(maestro.app)
    head = auth(maestro.MASTER_API_TOKEN)
    r = client.post("/api/studio/render", headers=head, json={"texto": "renderiza una rata en una calle", "formato": "vertical"})
    assert r.status_code == 201, r.text
    d = r.json()
    assert d["modelo"] == "Street Rat" and d["ambiente"] == "Street" and d["asset"]["kind"] == "render3d"
    with cluster.connect() as db:
        task = db.execute("SELECT payload FROM tasks WHERE kind='render_3d'").fetchone()
        payload = json.loads(task["payload"])
        path = db.execute("SELECT path FROM files WHERE id=?", (payload["file_id"],)).fetchone()["path"]
    assert payload["target_node_id"] == "nodo-blender" and payload["estudio"] == {"ancho": 540, "alto": 960, "muestras": 48, "angulo": 30.0}
    assert sorted(zipfile.ZipFile(path).namelist()) == ["hdri/street_1k.hdr", "street_rat.bin", "street_rat_2k.gltf",
                                                        "textures/street_rat_diff_2k.jpg"]
    again = client.post("/api/studio/render", headers=head, json={"texto": "renderiza una rata en una calle", "formato": "vertical"})
    assert again.status_code == 201
    with cluster.connect() as db:
        ids = {json.loads(r["payload"])["file_id"] for r in db.execute("SELECT payload FROM tasks WHERE kind='render_3d'")}
        assert ids == {payload["file_id"]}                                     # el paquete se reutiliza


def test_render_without_blender_node_or_model(portal, tmp_path, monkeypatch):  # noqa: F811
    library(tmp_path, monkeypatch)
    monkeypatch.setattr(rh, "search_online", lambda *a, **k: [])
    client = TestClient(maestro.app)
    head = auth(maestro.MASTER_API_TOKEN)
    monkeypatch.setattr(ac, "blender_node", lambda: None)
    assert client.post("/api/studio/render", headers=head, json={"texto": "renderiza una rata"}).status_code == 503
    monkeypatch.setattr(ac, "blender_node", lambda: "nodo-blender")
    assert client.post("/api/studio/render", headers=head, json={"texto": "renderiza un dinosaurio"}).status_code == 404


def test_node_unpacks_bundle_safely(tmp_path):
    good = tmp_path / "ok.zip"
    with zipfile.ZipFile(good, "w") as z:
        z.writestr("rata.gltf", "{}")
        z.writestr("textures/a.jpg", "x")
        z.writestr("hdri/calle.hdr", "h")
    model, hdri = nf.unpack_bundle(good, tmp_path / "dentro")
    assert model.name == "rata.gltf" and hdri.name == "calle.hdr"
    bad = tmp_path / "malo.zip"
    with zipfile.ZipFile(bad, "w") as z:
        z.writestr("../fuera.gltf", "{}")
    with pytest.raises(ValueError):
        nf.unpack_bundle(bad, tmp_path / "dentro2")
    assert not (tmp_path / "fuera.gltf").exists()


def test_node_studio_params_whitelist():
    assert nf.studio_params({"ancho": 540, "muestras": 32, "hdri": "/etc/passwd", "fondo": 3, "angulo": True,
                             "desenfoque": 2.8}) == {"ancho": 540, "muestras": 32, "desenfoque": 2.8}
