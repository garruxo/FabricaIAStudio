import asyncio
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import hashlib
import threading
import time

from fastapi.testclient import TestClient
import httpx
import pytest
from starlette.websockets import WebSocketDisconnect

import cluster
import maestro
import portal_server
import synapse

LIVE = "/api/synapse/live"


@pytest.fixture
def live(tmp_path, monkeypatch):
    monkeypatch.setattr(cluster, "ROOT", tmp_path)
    monkeypatch.setattr(cluster, "DB", tmp_path / "cluster.sqlite3")
    monkeypatch.setattr(cluster, "FILES", tmp_path / "cluster_files")
    monkeypatch.setattr(synapse, "ROOT", tmp_path)
    monkeypatch.setattr(portal_server, "fingerprint", lambda: "12" * 32)
    token = "GMASTER_" + "ab" * 32
    with closing(cluster.connect()) as db, db:
        db.execute("""INSERT INTO device_tokens(id,name,ip_address,token_hash,created_at,role)
                      VALUES('live','MASTER','AutoLink',?,?,'master')""",
                   (hashlib.sha256(token.encode()).hexdigest(), time.time()))
    return {"Authorization": f"Bearer {token}"}


def bearer(node):
    return {"Authorization": f"Bearer {maestro.MASTER_API_TOKEN}", "X-Node-ID": node}


def assigned(kind="render", payload=None):
    node = cluster.register_node(cluster.NodeRegistration(name=f"Node {kind}", role="senior"))["node_id"]
    task = cluster.submit_task(cluster.TaskSubmission(kind=kind, payload=payload or {}))["task_id"]
    with closing(cluster.connect()) as db, db:
        db.execute("UPDATE tasks SET status='running',assigned_node=? WHERE id=?", (node, task))
    return node, task


def read_snapshot(socket, condition):
    # Other frames contain topology or lifecycle events.
    for _ in range(50):
        frame = socket.receive_json()
        if frame["type"] == "snapshot" and condition(frame):
            return frame
    pytest.fail("No se recibió el estado esperado")


def test_synapse_requires_wss_and_master(live):
    with TestClient(portal_server.app, base_url="https://centralita") as client:
        for headers in ({}, bearer("worker")):
            with pytest.raises(WebSocketDisconnect), client.websocket_connect("wss://centralita" + LIVE, headers=headers):
                pass
        with pytest.raises(WebSocketDisconnect), client.websocket_connect("ws://centralita" + LIVE, headers=live):
            pass


def test_two_real_uploads_live_restart_and_download(live):
    first, task = assigned("audio")
    second, task_two = assigned("assets")
    api = "/agent/api/cluster/files"
    received = threading.Event()
    release = threading.Event()
    chunk = b"real-file-bytes" * 4096

    async def upload(node, task_id, filename):
        async with httpx.AsyncClient(base_url="https://centralita", transport=httpx.ASGITransport(app=portal_server.app)) as client:
            async def parts():
                yield chunk
                await asyncio.sleep(.46)
                yield chunk
                received.set()
                while not release.is_set():
                    await asyncio.sleep(.01)
                yield chunk
            response = await client.put(api, headers={**bearer(node), "Content-Length": str(len(chunk) * 3)},
                                        params={"filename": filename, "task_id": task_id}, content=parts())
            response.raise_for_status()
            return response.json()

    async def both():
        return await asyncio.gather(upload(first, task, "voice.wav"), upload(second, task_two, "video.mp4"))

    with TestClient(portal_server.app, base_url="https://centralita") as client, ThreadPoolExecutor() as pool:
        future = pool.submit(lambda: asyncio.run(both()))
        try:
            assert received.wait(5)
            with client.websocket_connect("wss://centralita" + LIVE, headers=live) as socket:
                update = read_snapshot(socket, lambda frame: len(frame.get("active", [])) == 2
                                       and all(t["bytes"] > 0 for t in frame["active"]))
                data = update["active"]
                assert {t["origin"] for t in data} == {first, second}
                assert {t["destination"] for t in data} == {synapse.CENTRAL}
                assert all(t["bytes"] == len(chunk) * 2 and t["total"] == len(chunk) * 3 for t in data)
                ids = {t["id"] for t in data}
            with client.websocket_connect("wss://centralita" + LIVE, headers=live) as socket:
                resumed = read_snapshot(socket, lambda frame: len(frame.get("active", [])) == 2)
                assert {t["id"] for t in resumed["active"]} == ids
                release.set()
                files = future.result(timeout=5)
                complete = read_snapshot(socket, lambda frame: frame.get("active") == [])
                assert {t["id"] for t in complete["history"]} == ids
                assert all(t["state"] == "complete" and t["bytes"] == t["total"] for t in complete["history"])
                events = synapse.events_since(0)[1]
                for transfer_id in ids:
                    seen = [e for e in events if e["transfer_id"] == transfer_id]
                    assert seen[0]["state"] == "started" and seen[-1]["state"] == "complete"
                    assert len(seen) >= 3 and all(e["state"] == "progress" for e in seen[1:-1])
                    assert [e["bytes"] for e in seen] == sorted(e["bytes"] for e in seen)
        finally:
            release.set()

        download_node, download_task = assigned(payload={"audio_file_id": files[0]["file_id"]})
        path = api + "/" + files[0]["file_id"]
        response = client.get(path, headers={**bearer(download_node), "Range": "bytes=8-99"},
                              params={"task_id": download_task})
        assert response.status_code == 206 and response.content == chunk[8:100]
        latest = synapse.snapshot()["history"][0]
        assert (latest["origin"], latest["destination"], latest["bytes"], latest["total"]) == (
            synapse.CENTRAL, download_node, 92, 92)
        assert not synapse.snapshot()["active"]


def test_real_local_copy_both_directions_and_processing_separation(live, tmp_path):
    source, factory = tmp_path / "in.mp4", tmp_path / "production.mp4"
    source.write_bytes(b"first real payload" * 1024)
    incoming = tmp_path / "artifact.mp4"
    synapse.copy_to_production(source, factory, "job")
    synapse.copy_to_production(factory, incoming, "job", origin=synapse.FACTORY, destination=synapse.CENTRAL)
    assert incoming.read_bytes() == source.read_bytes()
    snapshot = synapse.snapshot()
    assert {(t["origin"], t["destination"], t["transport"]) for t in snapshot["history"]} == {
        (synapse.CENTRAL, synapse.FACTORY, "local"), (synapse.FACTORY, synapse.CENTRAL, "local")}
    assert not snapshot["production"]
    synapse.production("job", "render", "processed")
    assert synapse.snapshot()["production"][0]["state"] == "processed"
    assert not synapse.snapshot()["active"]


def test_upload_error_does_not_leave_active_transfer(live, monkeypatch):
    monkeypatch.setattr(cluster, "MAX_UPLOAD", 4)
    node, task = assigned()
    with TestClient(portal_server.app, base_url="https://centralita") as client:
        result = client.put("/agent/api/cluster/files", headers=bearer(node),
                            params={"filename": "error.png", "task_id": task}, content=b"too large")
        assert result.status_code == 413
        state = synapse.snapshot()
        assert not state["active"]
        assert state["history"][0]["state"] == "error"
        assert state["history"][0]["bytes"] == 0


def test_stream_disconnect_marks_transfer_cancelled(live, tmp_path):
    path = tmp_path / "cancel.mp4"
    path.write_bytes(b"abcdef" * 4096)
    async def simulate():
        disconnect = asyncio.Event()
        async def receive():
            await disconnect.wait()
            return {"type": "http.disconnect"}
        async def send(message):
            if message["type"] == "http.response.body":
                disconnect.set()
                await asyncio.sleep(10)
        await synapse.MeteredFile(path, origin="one", destination="two")(
            {"type": "http", "method": "GET", "headers": []}, receive, send)
    asyncio.run(simulate())
    snapshot = synapse.snapshot()
    assert not snapshot["active"]
    assert snapshot["history"][0]["state"] == "cancelled"
    assert snapshot["history"][0]["bytes"] == 0


def test_http_disconnect_after_final_body_is_completion(live, tmp_path):
    path = tmp_path / "large.mp4"
    raw = b"abcdef" * 55000
    path.write_bytes(raw)

    async def simulate():
        disconnect = asyncio.Event()
        body = bytearray()

        async def receive():
            await disconnect.wait()
            return {"type": "http.disconnect"}

        async def send(message):
            if message["type"] == "http.response.body":
                body.extend(message["body"])
                if not message.get("more_body"):
                    disconnect.set()

        await synapse.MeteredFile(path, origin="one", destination="two")(
            {"type": "http", "method": "GET", "headers": []}, receive, send)
        assert bytes(body) == raw

    asyncio.run(simulate())
    snapshot = synapse.snapshot()
    assert not snapshot["active"]
    assert snapshot["history"][0]["state"] == "complete"
    assert snapshot["history"][0]["bytes"] == len(raw)
