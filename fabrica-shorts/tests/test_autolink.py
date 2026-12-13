import sqlite3

from fastapi.testclient import TestClient

import autolink
import cluster
import maestro
import portal_server


def test_autolink_approval_reconnect_and_revoke(tmp_path, monkeypatch):
    monkeypatch.setattr(cluster, "ROOT", tmp_path)
    monkeypatch.setattr(cluster, "DB", tmp_path / "cluster.sqlite3")
    pin = "f1" * 32
    monkeypatch.setattr(portal_server, "fingerprint", lambda: pin)
    secret = "a3" * 32
    node_headers = {"Authorization": f"Bearer {secret}"}
    master_headers = {"Authorization": f"Bearer {maestro.MASTER_API_TOKEN}"}
    admin = TestClient(maestro.app)
    requests_path = "/api/autolink/requests"
    connect_path = "/api/autolink/connect"

    with TestClient(portal_server.app, base_url="https://centralita") as portal:
        assert portal.get(requests_path, headers=master_headers).status_code == 404
        assert admin.post(connect_path, headers=node_headers, json={"name": "Tablet"}).status_code == 404
        assert portal.post(connect_path, json={"name": "Tablet"}).status_code == 401
        first = portal.post(connect_path, headers=node_headers, json={"name": "Tablet"})
        assert first.json() == {"status": "pending"}
        assert first.headers["cache-control"] == "no-store"
        assert admin.get(requests_path, headers=node_headers).status_code == 403
        assert admin.get("/api/network", headers=master_headers).json()["nodes"] == []

        rows = admin.get(requests_path, headers=master_headers).json()["requests"]
        assert len(rows) == 1
        assert rows[0]["code"] == autolink.confirmation_code(secret, pin)
        node_id = rows[0]["id"]
        approve = f"{requests_path}/{node_id}/approve"
        assert admin.post(approve, headers=node_headers).status_code == 403
        assert admin.post(approve, headers=master_headers).status_code == 200
        assert admin.post(approve, headers=master_headers).status_code == 200

        for _ in range(2):
            assert portal.post(connect_path, headers=node_headers, json={"name": "Tablet", "enroll": False}).json() == {
                "status": "connected", "node_id": node_id
            }

        nodes = admin.get("/api/network", headers=master_headers).json()["nodes"]
        assert [(node["id"], node["status"]) for node in nodes] == [(node_id, "online")]
        assert admin.get("/api/cluster/status", headers=node_headers).status_code == 403

        with sqlite3.connect(cluster.DB) as db:
            credential = db.execute("SELECT digest,code FROM autolink").fetchone()
        assert credential == (autolink.digest_for(secret), "")

        assert admin.delete(f"/api/autolink/nodes/{node_id}", headers=master_headers).status_code == 200
        assert portal.post(connect_path, headers=node_headers, json={"name": "Tablet"}).status_code == 403
        assert admin.get("/api/network", headers=master_headers).json()["nodes"][0]["status"] == "offline"
        assert admin.get(requests_path, headers=master_headers).json() == {"requests": []}


def test_autolink_expires_and_rejects_cleartext(tmp_path, monkeypatch):
    monkeypatch.setattr(cluster, "ROOT", tmp_path)
    monkeypatch.setattr(cluster, "DB", tmp_path / "cluster.sqlite3")
    monkeypatch.setattr(portal_server, "fingerprint", lambda: "12" * 32)
    monkeypatch.setattr(autolink, "TTL", -1)
    headers = {"Authorization": "Bearer " + "11" * 32}
    with TestClient(portal_server.app) as portal:
        assert portal.post("/api/autolink/connect", headers=headers, json={"name": "Tablet"}).status_code == 400
    with TestClient(portal_server.app, base_url="https://centralita") as portal:
        assert portal.post("/api/autolink/connect", headers=headers, json={"name": "Tablet"}).status_code == 200
    assert autolink.pending_nodes() == {"requests": []}
