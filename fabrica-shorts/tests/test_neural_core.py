import hashlib

from fastapi.testclient import TestClient
import pytest
from starlette.websockets import WebSocketDisconnect

import autolink
import cluster
import maestro
import portal_server
import synapse

SITE = "https://centralita"
LINK = "/api/autolink/connect"
NODE = "/api/node/v2"
CORE = "/api/core"
PIN = "22" * 32


def auth(secret):
    return {"Authorization": f"Bearer {secret}"}


@pytest.fixture
def portal(tmp_path, monkeypatch):
    monkeypatch.setattr(cluster, "ROOT", tmp_path)
    monkeypatch.setattr(cluster, "DB", tmp_path / "cluster.sqlite3")
    monkeypatch.setattr(cluster, "FILES", tmp_path / "cluster_files")
    monkeypatch.setattr(synapse, "ROOT", tmp_path)
    monkeypatch.setattr(maestro, "SALIDA_DIR", tmp_path)
    monkeypatch.setattr(portal_server, "fingerprint", lambda: PIN)
    with TestClient(portal_server.app, base_url=SITE) as client:
        yield client


def enroll(client, key):
    operator = auth(maestro.MASTER_API_TOKEN)
    assert client.post(LINK, headers=auth(key), json={"name":"Móvil Android"}).json()["status"] == "pending"
    node_id = "android-" + autolink.digest_for(key)[:32]
    code = autolink.confirmation_code(key, PIN)
    approval = CORE + "/requests/node/" + node_id
    assert client.post(approval, headers=auth(key), json={"code":code}).status_code == 403
    wrong = "00000000" if code != "00000000" else "00000001"
    assert client.post(approval, headers=operator, json={"code":wrong}).status_code == 403
    assert client.post(approval, headers=operator, json={"code":code}).json()["ok"]
    assert client.post(LINK, headers=auth(key), json={"name":"Móvil Android","enroll":False}).json()["status"] == "connected"
    return node_id


def test_native_node_approval_capabilities_order_and_artifact(portal):
    key, outsider = "bb" * 32, "cc" * 32
    operator = auth(maestro.MASTER_API_TOKEN)
    assert portal.get(NODE + "/tasks/next", headers=auth(key)).status_code == 403
    node_id = enroll(portal, key)
    enroll(portal, outsider)
    assert portal.post(NODE + "/profile", headers=auth(key), json={"capabilities":["render"]}).status_code == 422
    assert portal.post(NODE + "/profile", headers=auth(key), json={"capabilities":["node_image","node_text"]}).status_code == 200
    assert portal.post(CORE + "/orders", headers=operator, json={"kind":"node_image","instruction":"Tarjeta"}).status_code == 202
    assert portal.get(NODE + "/tasks/next", headers=auth(key)).json()["task"] is None
    department_path = CORE + f"/nodes/{node_id}/departments"
    result = portal.put(department_path, headers=operator, json={"departments":["audio","script"]})
    assert result.json()["departments"] == ["audio","script"]
    task = portal.get(NODE + "/tasks/next", headers=auth(key)).json()["task"]
    assert task["kind"] == "node_image"
    assert task["payload"]["instruction"] == "Tarjeta"
    path = NODE + "/tasks/" + task["task_id"]
    assert portal.get(NODE + "/tasks/next", headers=auth(key)).json()["task"] is None
    assert portal.put(path + "/file?filename=tarjeta.png", headers=auth(outsider), content=b"otro dispositivo").status_code == 409
    raw = bytes.fromhex("89504e470d0a1a0a") + b"payload de prueba"
    upload = portal.put(path + "/file?filename=tarjeta.png", headers=auth(key), content=raw)
    assert upload.status_code == 200
    assert portal.post(path + "/complete", headers=auth(key), json={"file_id":upload.json()["file_id"]}).json()["status"] == "completed"
    replay = portal.post(path + "/complete", headers=auth(key), json={"file_id":upload.json()["file_id"]})
    assert replay.json()["status"] == "completed"
    download = portal.get(CORE + f"/tasks/{task['task_id']}/artifact", headers=operator)
    assert download.content == raw
    history = synapse.snapshot()["history"]
    assert {row["kind"] for row in history} == {"image","order"}
    assert any(row["destination"] == "production-client" and row["bytes"] == len(raw) for row in history)
    assert synapse.snapshot()["production"][0]["state"] == "processed"
    assert portal.delete(CORE + "/devices/" + node_id, headers=operator).status_code == 200
    assert portal.get(NODE + "/tasks/next", headers=auth(key)).status_code == 403


def test_kali_browser_websocket_requires_origin_and_operator(portal):
    with pytest.raises(WebSocketDisconnect), portal.websocket_connect("wss://centralita/api/core/live",
                                                                      headers={"Origin":"https://otro"}):
        pass
    with portal.websocket_connect("wss://centralita/api/core/live", headers={"Origin":SITE}) as socket:
        socket.send_json({"authorization":"Bearer incorrecto"})
        with pytest.raises(WebSocketDisconnect):
            socket.receive_json()
    with portal.websocket_connect("wss://centralita/api/core/live", headers={"Origin":SITE}) as socket:
        socket.send_json({"authorization":"Bearer "+maestro.MASTER_API_TOKEN})
        assert socket.receive_json()["type"] == "topology"
        assert socket.receive_json()["active"] == []


def test_master_apk_is_individually_authorized_and_checked(portal, tmp_path, monkeypatch):
    key = "dd" * 32
    path = tmp_path / "installers" / "genesis-master.apk"
    path.parent.mkdir()
    content = b"fixture apk"
    path.write_bytes(content)
    assert portal.get(NODE + "/master-apk", headers=auth(key)).status_code == 403
    enroll(portal, key)
    assert portal.get(NODE + "/master-apk", headers=auth(key)).status_code == 404
    monkeypatch.setenv("GENESIS_MASTER_SHA256", "0" * 64)
    assert portal.get(NODE + "/master-apk", headers=auth(key)).status_code == 409
    sha = hashlib.sha256(content).hexdigest()
    monkeypatch.setenv("GENESIS_MASTER_SHA256", sha)
    response = portal.get(NODE + "/master-apk", headers=auth(key))
    assert response.content == content
    assert response.headers["X-APK-SHA256"] == sha


def test_linux_node_setup_still_uses_original_queue(tmp_path, monkeypatch):
    monkeypatch.setattr(cluster, "ROOT", tmp_path)
    monkeypatch.setattr(cluster, "DB", tmp_path / "cluster.sqlite3")
    node = cluster.register_node(cluster.NodeRegistration(name="Linux",role="junior",capabilities=["node_setup"]))["node_id"]
    task = cluster.submit_task(cluster.TaskSubmission(kind="node_setup",payload={"target_node_id":node}))
    assert cluster.claim_task(node)["task"]["task_id"] == task["task_id"]


def test_master_mobile_orders_require_approved_compatible_node(portal):
    key = "af" * 32
    node_id = enroll(portal, key)
    master = "GMASTER_" + "ac" * 32
    with cluster.connect() as db:
        db.execute("""INSERT INTO device_tokens(id,name,ip_address,token_hash,created_at,role)
                      VALUES('test-master','MASTER','AutoLink',?,0,'master')""",
                   (hashlib.sha256(master.encode()).hexdigest(),))
    path = "/master/api/cluster/work/orders"
    order = {"kind": "node_audio", "node_id": node_id, "instruction": " Texto para voz. "}
    assert portal.post(path, headers=auth(key), json=order).status_code == 403
    assert portal.post(path, headers=auth(master), json=order).status_code == 409
    assert portal.post(NODE + "/profile", headers=auth(key), json={"capabilities": ["node_audio"]}).status_code == 200
    department_path = CORE + f"/nodes/{node_id}/departments"
    assert portal.put(department_path, headers=auth(maestro.MASTER_API_TOKEN),
                      json={"departments": ["audio"]}).status_code == 200
    response = portal.post(path, headers=auth(master), json=order)
    assert response.status_code == 202
    edit = path + "/" + response.json()["task_id"]
    change = {"node_id": node_id, "instruction": " Texto corregido. ", "priority": 2}
    assert portal.put(edit, headers=auth(key), json=change).status_code == 403
    assert portal.put(edit, headers=auth(master), json=change).status_code == 200
    task = portal.get(NODE + "/tasks/next", headers=auth(key)).json()["task"]
    assert task["task_id"] == response.json()["task_id"]
    assert task["kind"] == "node_audio"
    assert task["payload"]["instruction"] == "Texto corregido."
    assert task["payload"]["_priority"] == 2
    assert portal.put(edit, headers=auth(master), json=change).status_code == 409
