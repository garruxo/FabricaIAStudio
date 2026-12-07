import hashlib

import pytest
from fastapi.testclient import TestClient

import cluster
import maestro
import master_link
import portal_server

ENROLL = "/api/autolink/master/connect"
REQUESTS = "/api/autolink/master/requests"
SESSION = "/master/api/session"
SECRET = "11" * 32
PIN = "22" * 32


def bearer(secret):
    return {"Authorization": f"Bearer {secret}"}


@pytest.fixture
def clients(tmp_path, monkeypatch):
    monkeypatch.setattr(cluster, "ROOT", tmp_path)
    monkeypatch.setattr(cluster, "DB", tmp_path / "cluster.sqlite3")
    monkeypatch.setattr(portal_server, "fingerprint", lambda: PIN)
    return TestClient(maestro.app, client=("192.168.1.20", 5000)), TestClient(
        portal_server.app, base_url="https://centralita", client=("192.168.1.20", 5000))


def test_master_first_link_without_manual_ip_or_token(clients):
    kali, https_client = clients
    operator = bearer(maestro.MASTER_API_TOKEN)
    attempt = bearer(SECRET)
    with https_client as mobile:
        # The app creates an installation secret. It doesn't know the administrator token.
        pending = mobile.post(ENROLL, headers=attempt, json={"name": "MASTER Android"})
        assert pending.status_code == 200
        assert pending.headers["cache-control"] == "no-store"
        assert set(pending.json()) == {"status", "approval_commitment"}
        assert pending.json()["status"] == "pending"
        assert mobile.get(SESSION, headers=attempt).status_code == 403
        assert mobile.get(REQUESTS, headers=operator).status_code == 404

        rows = kali.get(REQUESTS, headers=operator).json()["requests"]
        assert len(rows) == 1
        assert set(rows[0]) == {"id", "name"}
        device_id = rows[0]["id"]
        approval = REQUESTS + f"/{device_id}/approve"
        # This is the protocol vector also used by the Android instrumentation test.
        code = master_link.confirmation_code(SECRET, PIN)
        assert code == "11549609"
        assert kali.post(approval, headers=attempt, json={"code": code, "grant_master": True}).status_code == 403
        assert kali.post(approval, headers=operator, json={"code": code, "grant_master": False}).status_code == 422
        wrong = "00000000" if code != "00000000" else "00000001"
        assert kali.post(approval, headers=operator, json={"code": wrong, "grant_master": True}).status_code == 403
        assert mobile.post(ENROLL, headers=attempt, json={"name": "MASTER Android"}).json()["status"] == "pending"

        assert kali.post(approval, headers=operator, json={"code": code, "grant_master": True}).json() == {"ok": True}
        assert kali.get(REQUESTS, headers=operator).json() == {"requests": []}
        assert mobile.post(ENROLL, headers=bearer("33" * 32), json={"name": "MASTER Android"}).json()["status"] == "pending"

        granted = mobile.post(ENROLL, headers=attempt, json={"name": "MASTER Android"}).json()
        assert granted["status"] == "connected"
        assert hashlib.sha256(bytes.fromhex(granted["approval_proof"])).hexdigest() == pending.json()["approval_commitment"]
        issued = bearer(granted["token"])
        assert mobile.post(ENROLL, headers=attempt, json={"name": "MASTER Android"}).json() == granted
        assert mobile.get(SESSION, headers=issued).json()["role"] == "master"
        assert mobile.get("/master/api/cluster/departments", headers=issued).status_code == 200
        assert mobile.get("/master/api/intelligence/task-types", headers=issued).status_code == 200
        assert mobile.get("/master" + REQUESTS, headers=issued).status_code == 404
        assert kali.get("/api/session", headers=issued).status_code == 401
        assert kali.get(REQUESTS, headers=issued).status_code == 403
        assert kali.get("/api/devices", headers=operator).json()["devices"][0]["id"] == device_id

    # Restarting the app and changing its IP require only the granted credential.
    with TestClient(portal_server.app, base_url="https://centralita", client=("192.168.1.57", 6000)) as restarted:
        assert restarted.get(SESSION, headers=issued).json()["role"] == "master"
        assert kali.delete("/api/devices/" + device_id, headers=operator).status_code == 200
        assert restarted.get(SESSION, headers=issued).status_code == 403
        assert restarted.post(ENROLL, headers=attempt, json={"name": "MASTER Android"}).status_code == 403


def test_master_link_https_and_legacy_auth(clients):
    kali, _ = clients
    operator = bearer(maestro.MASTER_API_TOKEN)
    device = kali.post("/api/devices", headers=operator,
                       json={"name": "Anterior", "ip_address": "192.168.1.20", "role": "master"}).json()
    assert kali.get("/api/session", headers=bearer(device["token"])).json()["role"] == "master"
    assert kali.get(REQUESTS, headers=bearer(device["token"])).status_code == 403
    with TestClient(portal_server.app) as cleartext:
        assert cleartext.post(ENROLL, headers=bearer(SECRET), json={"name": "MASTER"}).status_code == 400
        assert cleartext.get(SESSION, headers=operator).status_code == 403
