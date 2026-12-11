import os
import tkinter as tk
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import autolink
import cluster
import maestro
import pairing
from desktop_runtime import DesktopRuntime, request_keys
from test_neural_core import LINK, PIN, auth, portal  # noqa: F401


def enroll_request(portal, role, secret):
    path = LINK if role == "node" else "/api/autolink/master/connect"
    name = {"node":"Android NODE","master":"Android MASTER"}[role]
    body = {"name": name, "protocol": 3}
    offer = portal.post(path, headers=auth(secret), json=body).json()
    nonce = offer["challenge"]
    assert portal.post(path, headers=auth(secret), json={**body, "activate": nonce}).status_code == 200
    return path, body, nonce


def test_desktop_pairing_and_recent_master_presence(portal, monkeypatch):
    clock = [1000.0]
    monkeypatch.setattr(autolink, "time", SimpleNamespace(time=lambda:clock[0]))
    import master_link
    import neural_core
    monkeypatch.setattr(master_link, "time", SimpleNamespace(time=lambda:clock[0]))
    monkeypatch.setattr(neural_core, "time", SimpleNamespace(time=lambda:clock[0]))
    # Network liveness uses the same server wall clock as enrollment.
    monkeypatch.setattr(maestro, "time", SimpleNamespace(time=lambda:clock[0]))
    desktop = TestClient(maestro.app, base_url="http://127.0.0.1:18080")
    base = "/api/desktop/requests"
    administrator = auth(maestro.MASTER_API_TOKEN)
    master = "87" * 32
    node = "64" * 32
    master_path, master_body, master_nonce = enroll_request(portal,"master",master)
    _, _, node_nonce = enroll_request(portal,"node",node)
    assert desktop.get(base, headers=auth(node)).status_code == 403
    pending = request_keys(desktop.get(base,headers=administrator).json())
    assert len(pending) == 2
    master_key, node_key = pending
    assert request_keys(desktop.get(base,headers=administrator).json()).keys() == pending.keys()
    master_action = f"{base}/master/{master_key[1]}"
    approval = {"code":pairing.code(master,PIN,master_nonce,"master"),"challenge":master_nonce}
    assert desktop.post(master_action,headers=administrator,json=approval).status_code == 422
    assert desktop.post(master_action,headers=administrator,json={**approval,"grant_master":True}).status_code == 200
    def masters():
        return [row for row in TestClient(maestro.app).get("/api/network",headers=administrator).json()["nodes"]
                if row["role"] == "master"]
    assert [row["status"] for row in masters()] == ["offline"]
    token = portal.post(master_path,headers=auth(master),json=master_body).json()["token"]
    assert portal.get("/master/api/session",headers=auth(token)).status_code == 200
    assert [row["status"] for row in masters()] == ["online"]
    assert desktop.post(f"{base}/node/{node_key[1]}/reject",headers=administrator,
                       json={"challenge":node_nonce}).status_code == 200
    assert not request_keys(desktop.get(base,headers=administrator).json())
    enroll_request(portal,"node","b4" * 32)
    assert len(request_keys(desktop.get(base,headers=administrator).json())) == 1
    clock[0] += 301
    assert not request_keys(desktop.get(base,headers=administrator).json())
    assert [row["status"] for row in masters()] == ["offline"]


def test_desktop_node_approval_and_running_production(portal):
    key = "af" * 32
    path, body, nonce = enroll_request(portal,"node",key)
    operator = auth(maestro.MASTER_API_TOKEN)
    desktop = TestClient(maestro.app, base_url="http://127.0.0.1:18080")
    base = "/api/desktop/requests"
    [entry] = desktop.get(base,headers=operator).json()["nodes"]
    assert desktop.post(f"{base}/node/{entry['id']}",headers=operator,json={
        "code": pairing.code(key,PIN,nonce,"node"), "challenge": nonce}).status_code == 200
    assert portal.post(path,headers=auth(key),json={**body,"enroll":False}).json()["status"] == "connected"
    network = TestClient(maestro.app).get("/api/network",headers=operator).json()
    assert any(node["id"] == entry["id"] and node["status"] == "online" for node in network["nodes"])
    cluster.submit_task(cluster.TaskSubmission(kind="review"))
    assert desktop.post("/api/desktop/activity",headers=operator,json={"workers":0}).json() == {"busy":True}


def test_owned_containers_restart_and_shared_dependencies_stay_up(tmp_path, monkeypatch):
    runtime = DesktopRuntime(tmp_path)
    rows = {
        "redis":{"ID":"redis-shared","State":"running","Health":"healthy"},
        "maestro":{"ID":"master-owned","State":"exited"},
        "portal_https":{"ID":"portal-owned","State":"exited"},
        "autolink_discovery":{"ID":"discovery-owned","State":"exited"},
    }
    attempts = []
    def compose(*args, **kwargs):
        if args[:2] == ("config","--services"):
            return "\n".join(rows)
        if args[0] == "up":
            started = args[3:]
            attempts.append(started)
            for service in started:
                rows[service]["State"] = "running"
        return ""
    def run(args, **kwargs):
        if args[1] in {"start", "stop"}:
            for row in rows.values():
                if row["ID"] == args[-1]:
                    row["State"] = "exited" if args[1] == "stop" else "running"
                    attempts.append((args[1],args[-1]))
        return SimpleNamespace(returncode=0)
    monkeypatch.setattr(runtime,"containers",lambda:{name:dict(row) for name,row in rows.items()})
    monkeypatch.setattr(runtime,"compose",compose)
    monkeypatch.setattr(runtime,"run",run)
    monkeypatch.setattr("desktop_runtime.discovery_health",lambda:True)
    with runtime.lock:
        runtime.start()
        assert "redis" not in runtime.owned
        assert runtime.services()["autolink_discovery"] == "preparado"
        for attempt in range(4):
            rows["autolink_discovery"]["State"] = "exited"
            runtime.services()
        assert attempts.count(("start","discovery-owned")) == 3
        assert rows["autolink_discovery"]["State"] == "exited"
        rows["autolink_discovery"]["State"] = "running"
        runtime.stop()
        assert attempts[-1] == ("stop","discovery-owned")
        assert rows["redis"]["State"] == rows["portal_https"]["State"] == "running"


@pytest.mark.skipif(not os.getenv("DISPLAY"), reason="Requiere un servidor X para Tk")
def test_canvas_renders_real_status_without_browser(tmp_path, monkeypatch, portal):
    import desktop_app
    monkeypatch.setattr(desktop_app,"DATA_DIR",tmp_path)
    monkeypatch.setattr(desktop_app,"DB_PATH",tmp_path / "studio.db")
    monkeypatch.setattr(desktop_app.webbrowser,"open",lambda *_:pytest.fail("Se abrió un navegador"))
    root = tk.Tk()
    try:
        studio = desktop_app.Studio(root)
        monkeypatch.setattr(studio,"refresh_server_status",lambda:None)
        node = cluster.register_node(cluster.NodeRegistration(name="Nodo registrado",role="junior"))["node_id"]
        studio.network = TestClient(maestro.app).get("/api/network",headers=auth(maestro.MASTER_API_TOKEN)).json()
        studio.fresh = True
        studio.open_control()
        buttons = [
            child for box in studio.content.winfo_children() for child in box.winfo_children()
            if isinstance(child,tk.Button)]
        next(button for button in buttons if button.cget("text") == "ABRIR MAPA DE NODOS").invoke()
        root.update_idletasks()
        assert studio.view.canvas.winfo_toplevel() == root
        assert node in studio.view.hit
        assert len(studio.view.canvas.find_withtag("all")) > 9
        studio.view.selected = node
        studio.view.details()
        assert "Estado: online" in studio.view.info.get("1.0","end")
        studio.finish_close()
    finally:
        try:root.destroy()
        except tk.TclError:pass
