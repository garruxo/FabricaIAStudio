import hashlib
import shutil
import subprocess
import time

import pytest
from fastapi.testclient import TestClient

import cluster
import maestro
import multimodal
import reference_analysis
from test_neural_core import auth, portal

BASE = "/api/production/orders"


def mobile_headers():
    token = "GMASTER_" + "bc" * 32
    with cluster.connect() as db:
        db.execute("""INSERT INTO device_tokens(id,name,ip_address,token_hash,created_at,role)
                      VALUES('multimodal-test','MASTER','AutoLink',?,0,'master')""",
                   (hashlib.sha256(token.encode()).hexdigest(),))
    return auth(token)


def test_shared_references_have_real_formats_and_integrity(portal, tmp_path, monkeypatch):
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        pytest.skip("Requiere FFmpeg y ffprobe")
    desktop, mobile = auth(maestro.MASTER_API_TOKEN), mobile_headers()
    local = TestClient(maestro.app)
    assert local.get(BASE).status_code == 401
    order = local.post(BASE, headers=desktop, json={"kind": "character3d", "instruction": "Respeta el vestuario."})
    assert order.status_code == 201
    key = order.json()["id"]
    path = "/master" + BASE + "/" + key
    assets = [
        ("ref-a.png", ["-f", "lavfi", "-i", "color=blue:s=48x48", "-frames:v", "1", "-threads", "1"]),
        ("ref-b.png", ["-f", "lavfi", "-i", "color=green:s=48x48", "-frames:v", "1", "-threads", "1"]),
        ("ref.mp4", ["-f", "lavfi", "-i", "testsrc2=s=48x48:r=5", "-t", "1", "-c:v", "libx264"]),
    ]
    for name, args in assets:
        source = tmp_path / name
        subprocess.run(["ffmpeg", "-v", "error", *args, str(source)], check=True)
        raw = source.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        headers = {**mobile, "X-Reference-SHA256": digest}
        response = portal.put(path + "/references", headers=headers, content=raw, params={"name": name})
        assert response.status_code == 201, response.text
        ref = response.json()
        assert ref["sha256"] == digest
        again = portal.put(path + "/references", headers=headers, content=raw, params={"name": name})
        assert again.json()["id"] == ref["id"]
        download = BASE + "/" + key + "/references/" + ref["id"]
        assert local.get(download, headers=desktop).content == raw
        assert local.get(download).status_code == 401
    assert len(portal.get(path, headers=mobile).json()["references"]) == 3
    assert len(local.get(BASE + "/" + key, headers=desktop).json()["references"]) == 3
    assert portal.put(path + "/references", headers={**mobile, "X-Reference-SHA256": "0"*64},
                      content=b"bad", params={"name": "bad.png"}).status_code == 422
    wrong = {"X-Reference-SHA256": hashlib.sha256(b"bad").hexdigest(), **mobile}
    assert portal.put(path + "/references", headers=wrong, content=b"bad", params={"name": "bad.png"}).status_code == 415
    assert portal.put(path + "/references", headers=wrong, content=b"bad", params={"name": "../bad.png"}).status_code == 422
    monkeypatch.delenv("GENESIS_VISION_MODEL", raising=False)
    assert portal.post(path + "/analyze", headers=mobile).status_code == 409
    refs = portal.get(path, headers=mobile).json()["references"]
    assert reference_analysis.frames(multimodal.storage() / refs[0]["id"], "image/png")
    assert reference_analysis.frames(multimodal.storage() / refs[2]["id"], "video/mp4")
    assert portal.post(path + "/plan", headers=mobile).status_code == 409


def test_script_plan_requires_approval_and_single_task(portal):
    key = mobile_headers()
    registration = cluster.NodeRegistration(name="Guion local", role="junior", capabilities=["script"])
    node_id = cluster.register_node(registration)["node_id"]
    with cluster.connect() as db:
        db.execute("INSERT INTO node_departments VALUES (?,?,?)", (node_id, "script", time.time()))
    response = portal.post("/master" + BASE, headers=key, json={"kind": "script", "instruction": "Escribe un guion."})
    path = "/master" + BASE + "/" + response.json()["id"]
    assert portal.post(path + "/send", headers=key).status_code == 409
    assert portal.post(path + "/plan", headers=key).json()["node_id"] == node_id
    task = portal.post(path + "/send", headers=key).json()["task"]
    assert task["status"] == "queued"
    assert portal.post(path + "/send", headers=key).json()["task"]["id"] == task["id"]
    assert portal.post(path + "/cancel", headers=key).json()["task"]["status"] == "cancelled"


def test_audio_order_returns_a_verified_result(portal, tmp_path):
    import wave
    from test_neural_core import CORE, NODE, enroll

    secret, key = "ef" * 32, mobile_headers()
    node = enroll(portal, secret)
    assert portal.post(NODE + "/profile", headers=auth(secret),
                       json={"capabilities": ["node_audio"]}).status_code == 200
    assert portal.put(CORE + f"/nodes/{node}/departments", headers=auth(maestro.MASTER_API_TOKEN),
                      json={"departments": ["audio"]}).status_code == 200
    order = portal.post("/master" + BASE, headers=key, json={"kind": "audio", "instruction": "Texto de locución"})
    path = "/master" + BASE + "/" + order.json()["id"]
    assert portal.post(path + "/plan", headers=key).json()["node_id"] == node
    task = portal.post(path + "/send", headers=key).json()["task"]
    claimed = portal.get(NODE + "/tasks/next", headers=auth(secret)).json()["task"]
    assert claimed["task_id"] == task["id"]
    assert claimed["payload"]["instruction"] == "Texto de locución"
    audio = tmp_path / "voice.wav"
    with wave.open(str(audio), "wb") as track:
        track.setparams((1, 2, 8000, 0, "NONE", "not compressed"))
        track.writeframes(b"\x00\x00" * 800)
    data = audio.read_bytes()
    node_path = NODE + "/tasks/" + task["id"]
    uploaded = portal.put(node_path + "/file?filename=voice.wav", headers=auth(secret), content=data)
    completed = portal.post(node_path + "/complete", headers=auth(secret),
                            json={"file_id": uploaded.json()["file_id"]})
    assert completed.status_code == 200
    assert portal.get(path + "/result", headers=key).content == data
    assert portal.get(path + "/result", headers=auth(secret)).status_code == 403
    assert portal.post(path + "/approve", headers=key).json()["state"] == "approved"
