from contextlib import closing
from types import SimpleNamespace

import pytest

import autolink
import maestro
import neural_core
import master_link
import pairing
from test_neural_core import CORE, LINK, PIN, auth, portal  # noqa: F401


@pytest.mark.parametrize("role,endpoint", [("node", LINK), ("master", LINK.replace("/connect", "/master/connect"))])
def test_pairing_deadline_duplicate_reject_renew_and_reconnect(portal, monkeypatch, role, endpoint):
    now = [1000.0]
    clock = SimpleNamespace(time=lambda: now[0])
    monkeypatch.setattr(autolink, "time", clock)
    monkeypatch.setattr(master_link, "time", clock)
    monkeypatch.setattr(neural_core, "time", clock)
    operator = auth(maestro.MASTER_API_TOKEN)
    secret = "43" * 32

    def send(**fields):
        response = portal.post(endpoint, headers=auth(secret), json={"name": "POCO", "protocol": 3, **fields})
        assert response.status_code == 200
        return response.json()

    def pending():
        return portal.get(CORE + "/requests", headers=operator).json()[
            "masters" if role == "master" else "nodes"
        ]

    offer = send()
    assert offer["status"] == "offered"
    assert not pending()
    now[0] += 230
    challenge = offer["challenge"]
    assert send(name="Realme")["challenge"] == challenge
    assert send(activate=challenge)["remaining_ms"] == 300000
    [entry] = pending()
    assert "code" not in entry
    assert entry["challenge"] == challenge
    now[0] += 299
    assert send(activate=challenge)["remaining_ms"] == 1000
    now[0] += 1
    assert send()["status"] == "expired"
    assert not pending()

    approval = f"{CORE}/requests/{role}/{entry['id']}"
    renewed = send(renew=challenge)["challenge"]
    assert renewed != challenge
    assert send(renew=challenge)["challenge"] == renewed
    assert send(activate=renewed)["remaining_ms"] == 300000
    assert pending()[0]["id"] == entry["id"]
    assert portal.post(approval + "/reject", json={"challenge": challenge}, headers=operator).status_code == 409
    assert portal.post(approval + "/reject", json={"challenge": renewed}, headers=operator).status_code == 200
    assert send()["status"] == "rejected"
    assert not pending()

    approved = send(renew=renewed)["challenge"]
    send(activate=approved)
    confirmation = {"code": pairing.code(secret, PIN, approved, role), "challenge": approved}
    if role == "master":
        assert portal.post(approval, headers=operator, json=confirmation).status_code == 422
        confirmation["grant_master"] = True
    assert portal.post(approval, headers=operator, json=confirmation).status_code == 200
    assert not pending()
    now[0] += 3600
    assert send()["status"] == "connected"
    with closing(autolink.database()) as db:
        history = db.execute("SELECT state FROM pairing_audit WHERE device=? ORDER BY id", (entry["id"],))
        assert [row["state"] for row in history] == [
            "offered", "pending", "expired", "offered", "pending", "rejected", "offered", "pending", "approved",
        ]


def test_qr_uses_public_https_pin_and_requires_operator(portal, monkeypatch):
    monkeypatch.setenv("GENESIS_PORTAL_ORIGIN", "https://192.168.1.20:8443")
    path = CORE + "/pairing/qr"
    assert portal.get(path).status_code == 403
    response = portal.get(path, headers=auth(maestro.MASTER_API_TOKEN))
    assert response.status_code == 200
    assert response.headers["X-Pairing-Address"] == "https://192.168.1.20:8443#" + PIN
    assert response.headers["content-type"] == "image/svg+xml"
    assert b"<svg" in response.content


def test_only_linked_master_can_review_node_and_sentinel_does_not_grant_production(portal, monkeypatch):
    monkeypatch.setattr(autolink.sentinel, "enabled", lambda: True)
    mobile = "/master/api/autolink/mobile/nodes"
    operator = auth(maestro.MASTER_API_TOKEN)
    master = "87" * 32
    node = "78" * 32

    def request_pairing(role, secret):
        path = LINK if role == "node" else "/api/autolink/master/connect"
        body = {"name": "Android", "protocol": 3}
        offer = portal.post(path, headers=auth(secret), json=body).json()
        challenge = offer["challenge"]
        assert portal.post(path, headers=auth(secret), json={**body, "activate": challenge}).status_code == 200
        entry = portal.get(CORE + "/requests", headers=operator).json()[role + "s"][0]
        return entry["id"], {"challenge": challenge, "code": pairing.code(secret, PIN, challenge, role)}

    master_id, credentials = request_pairing("master", master)
    credentials["grant_master"] = True
    assert portal.post(CORE + "/requests/master/" + master_id, headers=operator, json=credentials).status_code == 200
    token = portal.post("/api/autolink/master/connect", headers=auth(master), json={"name": "Android"}).json()["token"]
    node_id, confirmation = request_pairing("node", node)
    assert portal.get(mobile, headers=operator).status_code == 403
    assert portal.get(mobile, headers=auth(node)).status_code == 403
    assert portal.get(mobile, headers=auth(token)).json()["requests"][0]["id"] == node_id
    assert portal.post(CORE + "/requests/master/" + master_id, headers=auth(token), json=credentials).status_code == 403
    assert portal.post(mobile + "/" + node_id + "/approve", headers=auth(token), json=confirmation).status_code == 200
    assert portal.get(mobile, headers=auth(token)).json()["requests"] == []
    assert portal.post(LINK, headers=auth(node), json={"name": "Android","enroll":False}).json()["status"] == "maintenance"
    assert portal.get("/api/node/v2/tasks/next", headers=auth(node)).status_code == 403
