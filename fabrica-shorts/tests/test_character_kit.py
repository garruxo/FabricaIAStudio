import json
import time

from fastapi.testclient import TestClient

import agent_commands as ac
import character_kit as ck
import cluster
import maestro
import node_fabrication as nf
from test_neural_core import auth, portal  # noqa: F401

READY = [dict(k, listo=True, glb=f"{k['estilo']}/{k['id']}.glb", miniatura=f"{k['estilo']}/{k['id']}.png",
              animaciones=["Idle", "Wave", "Dance", "Run", "Victory"], texturas=False, autor="Quaternius",
              licencia="CC0 1.0") for k in ck.KIT]


def test_kit_is_varied_and_cc0_only():
    styles = {k["estilo"] for k in ck.KIT}
    assert {"lowpoly", "cartoon", "fantasia", "robot", "criatura", "animal", "blocky"} <= styles
    assert len(ck.KIT) >= 60 and len({k["id"] for k in ck.KIT}) == len(ck.KIT)
    assert all(k["fuente"] in ck.SOURCES for k in ck.KIT)
    assert not any("mixamo" in json.dumps(s).lower() or "sketchfab" in json.dumps(s).lower() for s in ck.SOURCES.values())


def test_choose_base_matches_spanish_description():
    assert ck.choose_base("crea un personaje pirata", READY)[0]["id"].startswith("pirata")
    assert ck.choose_base("quiero un robot gigante", READY)[0]["estilo"] == "robot"
    assert ck.choose_base("un caballero cartoon", READY)[0]["id"] == "caballero-cartoon"
    assert ck.choose_base("una doctora de hospital", READY)[0]["id"] == "medica"
    assert ck.choose_base("un dragón", READY)[0]["estilo"] == "criatura"


def test_variation_reads_pose_colors_shape_and_camera():
    base = READY[0]
    p = ck.variation("que salude, con la ropa roja, cabezón, de perfil y fondo de noche, horizontal", base)
    assert p["animacion"] == "Wave" and p["colores"]["ropa"] == ck.COLORS["roja"]
    assert p["cabeza"] > 1 and p["angulo"] == "perfil" and p["fondo"] == ck.BACKGROUNDS["noche"]
    assert (p["ancho_px"], p["alto_px"]) == (640, 360)
    assert ck.variation("", base)["animacion"] == "Idle"


def test_create_character_is_3d_not_short_or_narrator(monkeypatch):
    monkeypatch.setattr(ck, "catalog", lambda: READY)
    intent = ac.interpret("crea un personaje pirata que baile", None)
    assert intent["action"] == "create" and intent["kind"] == "personaje3d"
    assert intent["params"]["base"].startswith("pirata") and intent["params"]["render"]["animacion"] == "Dance"
    assert "short" not in intent["summary"].lower().replace("sin short", "")
    assert ac.interpret("crea un personaje narrador con voz grave", None)["kind"] == "personaje"
    edit = ac.interpret("ahora ponle la ropa azul", {"id": "x", "kind": "personaje3d", "title": "P", "version": 1,
                                                       "params": intent["params"]})
    assert edit["action"] == "edit" and edit["params"]["render"]["colores"]["ropa"] == ck.COLORS["azul"]
    assert edit["params"]["render"]["animacion"] == "Dance"     # lo no pedido se conserva


def test_without_kit_nothing_is_launched(monkeypatch):
    monkeypatch.setattr(ck, "catalog", lambda: [dict(k, listo=False) for k in ck.KIT])
    assert ac.interpret("crea un personaje vikingo", None)["action"] == "unavailable"


def test_node_filters_character_params():
    p = nf.character_params({"animacion": "Wave", "colores": {"ropa": "#ff0000", "x": "javascript:"}, "cabeza": 9,
                             "ancho_px": 99999, "muestras": 1, "malicioso": "import os"})
    assert p["colores"] == {"ropa": "#ff0000"} and p["cabeza"] == 2.0
    assert p["ancho_px"] == 1920 and p["muestras"] == 4 and "malicioso" not in p


def test_run_character_sends_render_task_to_blender_node(portal, tmp_path, monkeypatch):
    kit_dir = tmp_path / "kit"
    (kit_dir / "lowpoly").mkdir(parents=True)
    (kit_dir / "lowpoly" / "pirata.glb").write_bytes(b"glTF-fake")
    monkeypatch.setattr(ck, "KIT_DIR", kit_dir)
    monkeypatch.setattr(ck, "catalog", lambda: READY)
    monkeypatch.setattr(ac, "OUT", tmp_path / "agente")
    with cluster.connect() as db:
        db.execute("INSERT INTO nodes(id,name,role,capabilities,capacity,status,last_seen,active_tasks,metadata) "
                   "VALUES(?,?,?,?,?,?,?,?,?)", ("kali-1", "Taller 3D (Kali)", "senior", '["render_3d"]', 1, "online",
                                                 time.time(), 0, json.dumps({"benchmark": {"tools": ["blender"], "fabrication": {"blender": True}}})))
        db.commit()
    client = TestClient(maestro.app)
    head = auth(maestro.MASTER_API_TOKEN)
    intent = client.post("/api/studio/agent/interpret", headers=head, json={"text": "crea un personaje pirata", "use_ai": False}).json()
    asset = client.post("/api/studio/agent/run", headers=head,
                        json={"action": "create", "kind": "personaje3d", "params": intent["params"]}).json()
    assert asset["status"] == "pending" and asset["kind"] == "personaje3d"
    with cluster.connect() as db:
        task = db.execute("SELECT kind,payload FROM tasks ORDER BY created_at DESC LIMIT 1").fetchone()
        payload = json.loads(task["payload"])
        assert task["kind"] == "render_3d" and payload["target_node_id"] == "kali-1"
        assert payload["filename"] == "pirata.glb" and payload["character"]["animacion"] == "Idle"
        assert db.execute("SELECT COUNT(*) FROM files WHERE name='pirata.glb'").fetchone()[0] == 1
