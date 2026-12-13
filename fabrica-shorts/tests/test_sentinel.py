from contextlib import closing
import io
import time
import wave

from fastapi.testclient import TestClient
import pytest

import cluster
import maestro
import portal_server
import sentinel
import sentinel_admin
import synapse

BASE = "https://centralita"
AGENT = "/agent/api/cluster"


@pytest.fixture
def perimeter(tmp_path, monkeypatch):
    monkeypatch.setenv("GENESIS_SENTINEL", "enforce")
    monkeypatch.setattr(cluster, "ROOT", tmp_path)
    monkeypatch.setattr(cluster, "DB", tmp_path / "cluster.sqlite3")
    monkeypatch.setattr(cluster, "FILES", tmp_path / "files")
    monkeypatch.setattr(synapse, "ROOT", tmp_path)
    return TestClient(portal_server.app, base_url=BASE)


def agent(name, capabilities, departments, serial=None):
    info = {"benchmark": {"tools": ["ffmpeg", "edge-tts", "ollama"], "ollama_available": True}}
    node = cluster.register_node(cluster.NodeRegistration(name=name, role="senior",
                                capabilities=capabilities, metadata=info))["node_id"]
    cluster.assign_departments(node, cluster.DepartmentAssignment(departments=departments))
    return node, {"Authorization": "Bearer " + sentinel.enroll(node, 30, serial)}


def claim(client, node, headers):
    return client.get(f"{AGENT}/nodes/{node}/tasks/next", headers=headers)


def test_department_isolation_for_order_file_and_management(perimeter):
    producer, legitimate = agent("Audio", ["audio"], ["audio"])
    outsider, restricted = agent("Guion", ["script", "render"], ["script"])
    task = cluster.submit_task(cluster.TaskSubmission(kind="audio", payload={"text":"hola"}))["task_id"]
    assert claim(perimeter, outsider, restricted).json()["task"] is None
    assert claim(perimeter, producer, legitimate).json()["task"]["task_id"] == task
    out = io.BytesIO()
    with wave.open(out, "wb") as wav:
        wav.setparams((1, 2, 8000, 0, "NONE", "not compressed"))
        wav.writeframes(b"\x00\x00" * 8)
    upload = AGENT + "/files"
    params = {"filename":"voice.wav","task_id":task}
    assert perimeter.put(upload, headers=restricted, params=params, content=out.getvalue()).status_code == 403
    assert perimeter.put(upload, headers=legitimate, params=params, content=b"not a wav").status_code == 422
    response = perimeter.put(upload, headers=legitimate, params=params, content=out.getvalue())
    assert response.status_code == 200
    artifact = response.json()
    assert perimeter.get(f"{upload}/{artifact['file_id']}", headers=restricted,
                         params={"task_id":task}).status_code == 403
    assert perimeter.post(f"{AGENT}/tasks/{task}/complete", headers=restricted, json={"result": {}}).status_code == 403
    assert perimeter.get("/api/evolution/dashboard", headers=restricted).status_code == 403
    assert perimeter.get("/api/core/requests", headers=restricted).status_code == 403
    assert perimeter.get("/api/cluster/tasks/" + task, headers=restricted).status_code == 404
    assert TestClient(maestro.app).get("/api/cluster/tasks/" + task, headers=restricted).status_code == 401
    result = perimeter.post(f"{AGENT}/tasks/{task}/complete", headers=legitimate,
                            json={"result":{"artifact":artifact, "ignore":"discarded"}})
    assert result.status_code == 200
    assert set(cluster.task_status(task)["result"]) == {"artifact"}
    renderer, render_auth = agent("Render", ["render"], ["audio"])
    render = cluster.submit_task(cluster.TaskSubmission(kind="render", payload={
        "audio_file_id":artifact["file_id"]}))["task_id"]
    assert claim(perimeter, renderer, render_auth).json()["task"]["task_id"] == render
    file_path = f"{upload}/{artifact['file_id']}"
    assert perimeter.get(file_path,headers=render_auth,params={"task_id":render}).content == out.getvalue()
    (cluster.FILES / artifact["file_id"]).write_bytes(b"unexpected change")
    assert perimeter.get(file_path,headers=render_auth,params={"task_id":render}).status_code == 409


def test_quarantine_requeues_and_revocation_survives_backup(perimeter, tmp_path):
    offender, credential = agent("Agente aislado", ["script"], ["script"])
    task = cluster.submit_task(cluster.TaskSubmission(kind="script",
                               payload={"department":"script","instructions":"bosquejo"}))["task_id"]
    assert claim(perimeter, offender, credential).json()["task"]["task_id"] == task
    healthy, healthy_credential = agent("Agente de reserva", ["script"], ["script"])
    for _ in range(sentinel.THRESHOLD):
        assert claim(perimeter, healthy, credential).status_code == 403
    assert claim(perimeter, offender, credential).status_code == 403
    assert cluster.task_status(task)["status"] == "queued"
    assert claim(perimeter, healthy, healthy_credential).json()["task"]["task_id"] == task
    sentinel.revoke(healthy)
    assert claim(perimeter, healthy, healthy_credential).status_code == 403
    assert {row["event"] for row in maestro.synapse_topology()["sentinel_incidents"]} >= {"quarantined","revoked"}
    copy = tmp_path / "protected.sqlite3"
    anchor = sentinel_admin.snapshot(copy)
    assert sentinel_admin.verify(copy) == anchor
    with closing(cluster.connect()) as db, db:
        db.execute("UPDATE sentinel_audit SET reason='changed' WHERE seq=1")
    with closing(cluster.connect()) as db:
        with pytest.raises(ValueError):
            sentinel.verified(db)


def test_expiry_and_mtls_binding(perimeter, monkeypatch, tmp_path):
    node, credential = agent("Agente TLS", ["text"], ["script"], "123ABC")
    proxy_secret = tmp_path / "proxy"
    proxy_secret.write_text("test-only-proxy-assertion")
    monkeypatch.setenv("GENESIS_SENTINEL_PROXY_SECRET_FILE", str(proxy_secret))
    monkeypatch.setenv("GENESIS_SENTINEL_REQUIRE_MTLS", "1")
    assert claim(perimeter, node, credential).status_code == 403
    assert claim(perimeter, node, {**credential, "X-Genesis-Client-Serial":"123ABC"}).status_code == 403
    verified = {**credential,"X-Genesis-Client-Serial":"123ABC","X-Genesis-Proxy":proxy_secret.read_text()}
    assert claim(perimeter, node, verified).status_code == 200
    with closing(cluster.connect()) as db, db:
        db.execute("UPDATE sentinel_identities SET expires=? WHERE node=?", (time.time()-1,node))
    assert claim(perimeter, node, verified).status_code == 403


def test_autolink_revocation_blocks_android_and_evolution(perimeter, monkeypatch):
    from autolink import confirmation_code, digest_for

    monkeypatch.setattr(portal_server, "fingerprint", lambda: "aa" * 32)
    token = "b2" * 32
    android = {"Authorization": "Bearer " + token}
    node = "android-" + digest_for(token)[:32]
    operator = {"Authorization": "Bearer " + maestro.MASTER_API_TOKEN}
    link = "/api/autolink/connect"
    name = {"name":"Móvil aislado"}
    update = f"/api/evolution/devices/node/{node}"
    with perimeter as client:
        assert client.post(link, headers=android, json=name).json()["status"] == "pending"
        assert client.post(f"/api/core/requests/node/{node}", headers=operator,
                           json={"code":confirmation_code(token, "aa" * 32)}).status_code == 200
        assert client.post(link, headers=android, json=name).json()["status"] == "maintenance"
        cluster.assign_departments(node, cluster.DepartmentAssignment(departments=["audio"]))
        sentinel.enroll(node, 30)
        assert client.post(link, headers=android, json=name).json()["status"] == "connected"
        assert client.post("/api/node/v2/profile", headers=android,
                           json={"capabilities":["node_image"]}).status_code == 200
        profile = {"os":"android","arch":"any","build":3}
        assert client.post(update + "/check", headers=android, json=profile).status_code == 200
        assert client.put(update + "/policy", headers=android, json={"mode":"automatic"}).status_code == 403
        assert client.post(update + "/approve", headers=android).status_code == 403
        task = cluster.submit_task(cluster.TaskSubmission(kind="node_image",payload={"instruction":"Prueba"}))["task_id"]
        assert client.get("/api/node/v2/tasks/next",headers=android).json()["task"]["task_id"] == task
        assert client.delete(f"/api/core/devices/{node}", headers=operator).status_code == 200
        assert client.post(link, headers=android, json=name).status_code == 403
        assert client.post(update + "/check", headers=android, json=profile).status_code == 403
        assert cluster.task_status(task)["status"] == "queued"
        with pytest.raises(ValueError):
            sentinel.enroll(node, 30)


def test_master_reads_synapse_and_cannot_administer_credentials(perimeter, monkeypatch):
    import hashlib

    monkeypatch.setattr(portal_server, "fingerprint", lambda: "aa" * 32)
    token = "GMASTER_" + "44" * 32
    headers = {"Authorization": "Bearer " + token}
    node, _ = agent("Incidente", ["script"], ["script"])
    sentinel.revoke(node)
    with closing(cluster.connect()) as db, db:
        db.execute("""INSERT INTO device_tokens(id,name,ip_address,token_hash,created_at,role)
                      VALUES('master-lab','MASTER','AutoLink',?,?,'master')""",
                   (hashlib.sha256(token.encode()).hexdigest(), time.time()))
    with perimeter as client:
        assert client.get("/master/api/session", headers=headers).status_code == 200
        assert client.get("/master/api/autolink/requests", headers=headers).status_code == 403
        with client.websocket_connect("wss://centralita/api/synapse/live", headers=headers) as socket:
            topology = socket.receive_json()
            assert topology["type"] == "topology"
            assert any(row["node"] == node and row["event"] == "revoked" for row in topology["sentinel_incidents"])
            assert any(row["id"] == node and row["sentinel_status"] == "revoked" for row in topology["nodes"])


def test_untrusted_heartbeat_does_not_replace_validated_benchmark(perimeter):
    producer, legitimate = agent("Agente validado", ["script"], ["script"])
    outsider, _ = agent("Otro departamento", ["audio"], ["audio"])
    with closing(cluster.connect()) as db, db:
        db.execute("UPDATE nodes SET metadata=? WHERE id=?",
                   ('{"benchmark":{"tools":[{}],"load_percent":[]}}', outsider))
    response = perimeter.post(f"{AGENT}/nodes/{producer}/heartbeat", headers=legitimate,
                              json={"metadata":{"benchmark":{"cpu_cores":"invalid","tools":[{}]}}})
    assert response.status_code == 200
    task = cluster.submit_task(cluster.TaskSubmission(kind="script",payload={"instructions":"texto"}))["task_id"]
    assert claim(perimeter, producer, legitimate).json()["task"]["task_id"] == task


def test_local_registration_scopes_new_agents_in_strict_mode(perimeter):
    node = sentinel_admin.register_linux("Nuevo agente", "script")
    auth = {"Authorization": "Bearer " + sentinel.enroll(node, 1)}
    assert claim(perimeter, node, auth).status_code == 200
    assert perimeter.post(AGENT + "/nodes/register", headers=auth,
                          json={"name":"Otro", "role":"junior"}).status_code == 403


def test_retry_cannot_publish_artifact_from_previous_attempt(perimeter):
    producer, legitimate = agent("Agente con reintento", ["audio"], ["audio"])
    task = cluster.submit_task(cluster.TaskSubmission(kind="audio", payload={"text":"hola"}))["task_id"]
    assert claim(perimeter, producer, legitimate).json()["task"]["task_id"] == task
    out = io.BytesIO()
    with wave.open(out, "wb") as wav:
        wav.setparams((1, 2, 8000, 0, "NONE", "not compressed"))
        wav.writeframes(b"\x00\x00" * 8)
    response = perimeter.put(AGENT + "/files", headers=legitimate,
                             params={"filename":"voice.wav","task_id":task}, content=out.getvalue())
    assert response.status_code == 200
    artifact = response.json()
    assert perimeter.post(f"{AGENT}/tasks/{task}/fail", headers=legitimate).json()["status"] == "queued"
    assert claim(perimeter, producer, legitimate).json()["task"]["task_id"] == task
    assert perimeter.post(f"{AGENT}/tasks/{task}/complete", headers=legitimate,
                          json={"result":{"artifact":artifact}}).status_code == 422
    assert cluster.task_status(task)["status"] == "running"


def test_quarantine_denies_new_requests_but_does_not_cancel_open_download(perimeter, monkeypatch):
    import asyncio

    producer, producer_headers = agent("Productor de prueba", ["audio"], ["audio"])
    renderer, renderer_headers = agent("Receptor de prueba", ["render"], ["audio"])
    task = cluster.submit_task(cluster.TaskSubmission(kind="audio", payload={"text": "hola"}))["task_id"]
    assert claim(perimeter, producer, producer_headers).json()["task"]["task_id"] == task
    out = io.BytesIO()
    with wave.open(out, "wb") as wav:
        wav.setparams((1, 2, 8000, 0, "NONE", "not compressed"))
        wav.writeframes(b"\x00\x00" * 80000)
    payload = out.getvalue()
    response = perimeter.put(AGENT + "/files", headers=producer_headers,
                             params={"filename": "voice.wav", "task_id": task}, content=payload)
    assert response.status_code == 200
    artifact = response.json()
    assert perimeter.post(f"{AGENT}/tasks/{task}/complete", headers=producer_headers,
                          json={"result": {"artifact": artifact}}).status_code == 200
    render = cluster.submit_task(cluster.TaskSubmission(kind="render", payload={
        "audio_file_id": artifact["file_id"]}))["task_id"]
    assert claim(perimeter, renderer, renderer_headers).json()["task"]["task_id"] == render
    file_path = f"{AGENT}/files/{artifact['file_id']}"
    monkeypatch.setattr(synapse.MeteredFile, "chunk_size", 16384)

    async def download():
        from urllib.parse import urlencode

        body = bytearray()
        status = None
        isolated_at = None
        headers = [(key.lower().encode(), value.encode()) for key, value in renderer_headers.items()]
        scope = {"type": "http", "method": "GET", "scheme": "https", "http_version": "1.1",
                 "path": file_path, "root_path": "", "headers": headers,
                 "query_string": urlencode({"task_id": render}).encode(), "server": ("centralita", 443),
                 "client": ("127.0.0.1", 12345)}
        disconnected = asyncio.Event()

        async def receive():
            await disconnected.wait()
            return {"type": "http.disconnect"}

        async def send(message):
            nonlocal status, isolated_at
            if message["type"] == "http.response.start":
                status = message["status"]
            if message["type"] == "http.response.body":
                body.extend(message.get("body", b""))
                if isolated_at is None and body:
                    assert message["more_body"]
                    isolated_at = len(body)
                    # Pause the response after its first chunk and trigger real policy denials.
                    for _ in range(sentinel.THRESHOLD):
                        denied = await asyncio.to_thread(claim, perimeter, producer, renderer_headers)
                        assert denied.status_code == 403
                    denied = await asyncio.to_thread(perimeter.get, file_path, headers=renderer_headers,
                                                    params={"task_id": render})
                    assert denied.status_code == 403

        await portal_server.app(scope, receive, send)
        assert status == 200 and body == payload
        assert 0 < isolated_at < len(body)

    asyncio.run(download())
    assert cluster.task_status(render)["status"] == "queued"
    assert any(event["event"] == "quarantined" and event["node"] == renderer for event in sentinel.incidents())
    assert any(entry["state"] == "complete" and entry["bytes"] == len(payload)
               for entry in synapse.snapshot()["history"] if entry["destination"] == renderer)
