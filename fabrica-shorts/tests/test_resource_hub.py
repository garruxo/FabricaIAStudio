import json
import time

from fastapi.testclient import TestClient

import cluster
import maestro
import resource_hub as rh
from test_neural_core import auth, portal  # noqa: F401

NODE = "0f0e0d0c-0b0a-4908-8706-050403020100"
PH_ASSETS = {"street_rat": {"name": "Street Rat", "tags": ["rat", "rodent"], "categories": ["animals"],
                            "authors": {"Sean Buckley": "All"}, "download_count": 10},
             "decorative_book_set_01": {"name": "Books", "tags": ["decorative"], "categories": [], "authors": {}},
             "WoodenChair_01": {"name": "Wooden Chair 01", "tags": ["chair", "wood"], "categories": ["furniture"],
                                "authors": {"Jake Mobley": "All"}, "download_count": 5}}


def fake_json(url, ttl=3600):
    if "api.polyhaven.com/assets" in url:
        return PH_ASSETS if "models" in url else {}
    if "ambientcg.com" in url:
        return {"foundAssets": []}
    raise AssertionError(url)


def setup(tmp_path, monkeypatch):
    monkeypatch.setattr(rh, "ROOT", tmp_path / "recursos")
    monkeypatch.setattr(rh, "CATALOG", tmp_path / "recursos" / "catalogo.json")
    monkeypatch.setattr(rh, "_get_json", fake_json)


def test_spanish_search_matches_whole_words_only(tmp_path, monkeypatch):
    setup(tmp_path, monkeypatch)
    found = rh.search_online("una rata")
    assert [f["id_fuente"] for f in found] == ["street_rat"]          # «rat» no casa con «decorative»
    assert found[0]["licencia"] == "CC0 1.0" and found[0]["autor"] == "Sean Buckley"
    assert [f["id_fuente"] for f in rh.search_online("silla de madera")] == ["WoodenChair_01"]


def test_downloads_only_from_free_sources(tmp_path, monkeypatch):
    setup(tmp_path, monkeypatch)
    for bad in ("http://dl.polyhaven.org/x", "https://evil.example.com/x", "https://polyhaven.org.evil.com/x"):
        try:
            rh._download(bad, tmp_path / "x", [0])
            raise AssertionError("descarga permitida: " + bad)
        except rh.HTTPException as exc:
            assert exc.status_code == 400
    try:
        rh.fetch("sketchfab", "abc")
        raise AssertionError("fuente no permitida")
    except rh.HTTPException as exc:
        assert exc.status_code == 400


def test_chat_upload_and_node_share(tmp_path, monkeypatch, portal):  # noqa: F811
    setup(tmp_path, monkeypatch)
    with cluster.connect() as db:
        db.execute("INSERT INTO nodes(id,name,role,capabilities,capacity,status,last_seen,active_tasks,metadata) "
                   "VALUES(?,?,?,?,?,?,?,?,?)", (NODE, "PS4 Render", "senior", '["render"]', 1, "online", time.time(), 0, "{}"))
        db.commit()
    client = TestClient(maestro.app)
    head = auth(maestro.MASTER_API_TOKEN)
    up = client.put("/api/studio/resources/upload", headers=head, params={"filename": "ratas.png", "nota": "ratas hip hop"},
                    content=b"\x89PNG-fake")
    assert up.status_code == 201 and up.json()["tipo"] == "imagen" and up.json()["aportado_por"] == "chat"
    note = client.put("/api/studio/resources/upload", headers=head, params={"filename": "idea.txt"}, content="rata con gorra".encode())
    assert note.json()["texto"] == "rata con gorra"
    assert client.put("/api/studio/resources/upload", headers=head, params={"filename": "x.exe"}, content=b"MZ").status_code == 415
    assert client.get(f"/api/studio/resources/{up.json()['id']}/file", headers=head).content == b"\x89PNG-fake"
    shared = client.put(f"/api/cluster/resources/{NODE}/share", headers=head, params={"filename": "fondo.jpg"}, content=b"jpg")
    assert shared.status_code == 201 and shared.json()["aportado_por"] == NODE
    assert client.get(f"/api/cluster/resources/{NODE}/shared", headers=head).json()["archivos"][0]["nombre"] == "fondo.jpg"
    assert client.put("/api/cluster/resources/11111111-1111-1111-1111-111111111111/share", headers=head,
                      params={"filename": "a.jpg"}, content=b"j").status_code == 404
    listing = client.get("/api/studio/resources", headers=head, params={"q": "rata"}).json()
    assert {r["nombre"] for r in listing["recursos"]} >= {"ratas.png", "idea.txt"}
    assert client.get("/api/studio/resources/find", headers=head, params={"q": "ratas"}).json()["origen"] == "biblioteca"
    assert client.get("/api/studio/resources", params={"q": "x"}).status_code in (401, 403)
