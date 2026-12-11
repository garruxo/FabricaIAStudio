import json

import cluster


def test_junior_gets_light_tasks_and_senior_gets_render(tmp_path, monkeypatch):
    monkeypatch.setattr(cluster, "ROOT", tmp_path)
    monkeypatch.setattr(cluster, "DB", tmp_path / "cluster.sqlite3")
    monkeypatch.setattr(cluster, "FILES", tmp_path / "cluster_files")

    junior = cluster.register_node(cluster.NodeRegistration(
        name="junior-test", role="junior", capabilities=["text", "review", "metadata"],
        metadata={"benchmark": {"ollama_available": True, "tools": ["ollama"]}}
    ))["node_id"]
    senior = cluster.register_node(cluster.NodeRegistration(
        name="senior-test", role="senior", capabilities=["text", "review", "metadata", "video", "render"]
    ))["node_id"]
    cluster.assign_departments(junior, cluster.DepartmentAssignment(departments=["script"]))
    cluster.assign_departments(senior, cluster.DepartmentAssignment(departments=["audio"]))

    text_job = cluster.submit_task(cluster.TaskSubmission(
        kind="text", payload={"text": "test"}, priority=1
    ))["task_id"]
    claimed_text = cluster.claim_task(junior)["task"]
    assert claimed_text["task_id"] == text_job
    assert cluster.complete_task(
        text_job, cluster.TaskCompletion(result={"ok": True}), junior
    )["status"] == "completed"

    render_job = cluster.submit_task(cluster.TaskSubmission(
        kind="render", payload={"video_file_id": "v", "audio_file_id": "a"}
    ))["task_id"]
    assert cluster.claim_task(junior)["task"] is None
    claimed_render = cluster.claim_task(senior)["task"]
    assert claimed_render["task_id"] == render_job
    assert claimed_render["kind"] == "render"


def test_pexels_selector_prefers_configured_resolution(monkeypatch):
    import worker

    monkeypatch.setattr(worker, "PEXELS_MAX_HEIGHT", 1080)
    monkeypatch.setattr(worker, "PEXELS_MAX_WIDTH", 1920)
    data = {"videos": [{
        "video_files": [
            {"link": "https://cdn.example/4k.mp4", "width": 2160, "height": 3840},
            {"link": "https://cdn.example/1080.mp4", "width": 1080, "height": 1920},
        ]
    }]}
    assert worker._find_video_url(data) == "https://cdn.example/1080.mp4"



def test_department_assignment_and_specialized_task_queue(tmp_path, monkeypatch):
    monkeypatch.setattr(cluster, "ROOT", tmp_path)
    monkeypatch.setattr(cluster, "DB", tmp_path / "cluster.sqlite3")
    monkeypatch.setattr(cluster, "FILES", tmp_path / "cluster_files")

    node_id = cluster.register_node(cluster.NodeRegistration(
        name="multi-role", role="junior",
        capabilities=["text", "review", "metadata", "script", "marketing", "organization"],
        metadata={"benchmark": {"ollama_available": True, "tools": ["ollama"]}}
    ))["node_id"]
    assigned = cluster.assign_departments(node_id, cluster.DepartmentAssignment(
        departments=["script", "marketing", "organization"]
    ))
    assert set(assigned["departments"]) == {"script", "marketing", "organization"}

    task = cluster.create_department_task(cluster.WorkTaskSubmission(
        department="marketing", title="Campaña de lanzamiento",
        instructions="Diseña una campaña para presentar un vídeo educativo.",
        context="Público general", priority=3
    ))
    assert task["status"] == "queued"
    assert task["kind"] == "marketing"
    assert cluster.claim_task(node_id)["task"]["task_id"] == task["task_id"]


def test_junior_cannot_be_assigned_audio(tmp_path, monkeypatch):
    monkeypatch.setattr(cluster, "ROOT", tmp_path)
    monkeypatch.setattr(cluster, "DB", tmp_path / "cluster.sqlite3")
    monkeypatch.setattr(cluster, "FILES", tmp_path / "cluster_files")
    node_id = cluster.register_node(cluster.NodeRegistration(
        name="junior-audio", role="junior", capabilities=["text", "review", "metadata"]
    ))["node_id"]
    import pytest
    with pytest.raises(Exception):
        cluster.assign_departments(node_id, cluster.DepartmentAssignment(departments=["audio"]))


def test_auto_node_uses_hardware_profile_and_can_claim_render(tmp_path, monkeypatch):
    monkeypatch.setattr(cluster, "ROOT", tmp_path)
    monkeypatch.setattr(cluster, "DB", tmp_path / "cluster.sqlite3")
    monkeypatch.setattr(cluster, "FILES", tmp_path / "cluster_files")
    node_id = cluster.register_node(cluster.NodeRegistration(
        name="auto-render", role="auto",
        capabilities=["text", "review", "metadata", "audio", "video", "render"]
    ))["node_id"]
    cluster.assign_departments(node_id, cluster.DepartmentAssignment(departments=["audio"]))
    job_id = cluster.submit_task(cluster.TaskSubmission(
        kind="render", payload={"video_file_id": "video", "audio_file_id": "audio"}
    ))["task_id"]
    claimed = cluster.claim_task(node_id)["task"]
    assert claimed["task_id"] == job_id
    assert claimed["kind"] == "render"


def test_factory_intelligence_rejects_missing_required_tool():
    import intelligence

    node = {
        "id": "node-1", "name": "Browser-only", "role": "auto",
        "status": "online", "active_tasks": 0, "capacity": 1,
        "capabilities": ["render", "video"],
        "metadata": {"benchmark": {"ram_available_mb": 4096,
            "cpu_cores": 4, "gpu_available": False,
            "load_percent": 5, "tools": ["web-app"]}},
    }
    score, reasons = intelligence._score(node, "render")
    assert score == -1
    assert "No declara capacidad o herramienta compatible" in reasons


def test_factory_intelligence_scores_node_with_local_render_tools():
    import intelligence

    node = {
        "id": "node-2", "name": "Render Worker", "role": "auto",
        "status": "online", "active_tasks": 0, "capacity": 2,
        "capabilities": ["render", "video"],
        "metadata": {"benchmark": {"ram_available_mb": 8192,
            "cpu_cores": 8, "gpu_available": True, "vram_mb": 8192,
            "load_percent": 10, "tools": ["ffmpeg"]}},
    }
    score, reasons = intelligence._score(node, "render")
    assert score > 100
    assert "Aceleración GPU disponible" in reasons


def test_node_setup_commands_are_only_claimed_by_target_device(tmp_path, monkeypatch):
    monkeypatch.setattr(cluster, "ROOT", tmp_path)
    monkeypatch.setattr(cluster, "DB", tmp_path / "cluster.sqlite3")
    monkeypatch.setattr(cluster, "FILES", tmp_path / "cluster_files")
    first = cluster.register_node(cluster.NodeRegistration(
        name="node-first", role="auto", capabilities=["text", "review", "metadata"]
    ))["node_id"]
    second = cluster.register_node(cluster.NodeRegistration(
        name="node-second", role="auto", capabilities=["text", "review", "metadata"]
    ))["node_id"]
    job_id = cluster.submit_task(cluster.TaskSubmission(
        kind="node_setup",
        payload={"target_node_id": first, "action": "install_model", "model": "qwen3:1.7b"},
        priority=1,
    ))["task_id"]
    assert cluster.claim_task(second)["task"] is None
    claimed = cluster.claim_task(first)["task"]
    assert claimed["task_id"] == job_id
    assert claimed["payload"]["target_node_id"] == first


def test_ai_model_recommendation_scales_to_local_hardware(monkeypatch):
    import node_agent

    monkeypatch.setattr(node_agent.shutil, "which", lambda _name: None)
    def no_local_ollama(*_args, **_kwargs):
        raise node_agent.requests.RequestException("not running")
    monkeypatch.setattr(node_agent.requests, "get", no_local_ollama)
    small = node_agent.discover_ai(6000, 20, 0, 2, [])
    large = node_agent.discover_ai(13000, 30, 0, 8, [])
    assert small["recommended_model"] == "qwen3:1.7b"
    assert large["recommended_model"] == "qwen3:8b"
    assert not small["ollama_available"]


def test_voice_preview_job_is_routed_to_selected_audio_node(tmp_path, monkeypatch):
    monkeypatch.setattr(cluster, "ROOT", tmp_path)
    monkeypatch.setattr(cluster, "DB", tmp_path / "cluster.sqlite3")
    monkeypatch.setattr(cluster, "FILES", tmp_path / "cluster_files")
    voice_node = cluster.register_node(cluster.NodeRegistration(
        name="voice-node", role="auto", capabilities=["text", "review", "metadata", "audio"]
    ))["node_id"]
    other_node = cluster.register_node(cluster.NodeRegistration(
        name="other-node", role="auto", capabilities=["text", "review", "metadata", "audio"]
    ))["node_id"]
    task_id = cluster.submit_task(cluster.TaskSubmission(
        kind="audio", payload={"target_node_id": voice_node, "text": "Prueba de voz"}
    ))["task_id"]
    assert cluster.claim_task(other_node)["task"] is None
    claimed = cluster.claim_task(voice_node)["task"]
    assert claimed["task_id"] == task_id
    assert claimed["kind"] == "audio"


def test_heartbeat_renews_long_running_task_lease(tmp_path, monkeypatch):
    import time

    monkeypatch.setattr(cluster, "ROOT", tmp_path)
    monkeypatch.setattr(cluster, "DB", tmp_path / "cluster.sqlite3")
    monkeypatch.setattr(cluster, "FILES", tmp_path / "cluster_files")
    node_id = cluster.register_node(cluster.NodeRegistration(
        name="setup-worker", role="auto", capabilities=["text", "review", "metadata"]
    ))["node_id"]
    task_id = cluster.submit_task(cluster.TaskSubmission(
        kind="node_setup", payload={"target_node_id": node_id, "action": "install_model"}
    ))["task_id"]
    cluster.claim_task(node_id)
    with cluster.connect() as db:
        db.execute("UPDATE tasks SET lease_until=? WHERE id=?", (time.time() + 1, task_id))
        db.commit()
    cluster.heartbeat(node_id, cluster.Heartbeat(active_tasks=1, status="busy"))
    with cluster.connect() as db:
        lease = db.execute("SELECT lease_until FROM tasks WHERE id=?", (task_id,)).fetchone()[0]
    assert lease > time.time() + cluster.LEASE_SECONDS - 2



def test_assets_download_is_routed_to_senior_media_node(tmp_path, monkeypatch):
    monkeypatch.setattr(cluster, "ROOT", tmp_path)
    monkeypatch.setattr(cluster, "DB", tmp_path / "cluster.sqlite3")
    monkeypatch.setattr(cluster, "FILES", tmp_path / "cluster_files")
    junior = cluster.register_node(cluster.NodeRegistration(
        name="junior-assets", role="junior",
        capabilities=["text", "review", "metadata", "script"]
    ))["node_id"]
    senior = cluster.register_node(cluster.NodeRegistration(
        name="senior-assets", role="auto",
        capabilities=["text", "review", "metadata", "audio", "video", "render"]
    ))["node_id"]
    cluster.assign_departments(senior, cluster.DepartmentAssignment(departments=["audio"]))
    task_id = cluster.submit_task(cluster.TaskSubmission(
        kind="assets", payload={"query": "ocean waves"}, priority=2
    ))["task_id"]
    assert cluster.claim_task(junior)["task"] is None
    claimed = cluster.claim_task(senior)["task"]
    assert claimed["task_id"] == task_id
    assert claimed["kind"] == "assets"


def test_workflow_schema_tracks_asset_worker_contribution(tmp_path, monkeypatch):
    monkeypatch.setattr(cluster, "ROOT", tmp_path)
    monkeypatch.setattr(cluster, "DB", tmp_path / "cluster.sqlite3")
    monkeypatch.setattr(cluster, "FILES", tmp_path / "cluster_files")
    with cluster.connect() as db:
        columns = {row["name"] for row in db.execute("PRAGMA table_info(shorts_workflows)")}
    assert "assets_task_id" in columns


def test_device_credentials_enforce_master_role_and_registered_ip(tmp_path, monkeypatch):
    import hashlib
    import time

    monkeypatch.setattr(cluster, "ROOT", tmp_path)
    monkeypatch.setattr(cluster, "DB", tmp_path / "cluster.sqlite3")
    monkeypatch.setattr(cluster, "FILES", tmp_path / "cluster_files")
    cluster.connect().close()
    master_token = "master-secret-test"
    worker_token = "worker-secret-test"
    with cluster.connect() as db:
        db.execute(
            "INSERT INTO device_tokens(id,name,ip_address,token_hash,created_at,role) VALUES(?,?,?,?,?,?)",
            ("master-id", "Master phone", "192.168.1.20", hashlib.sha256(master_token.encode()).hexdigest(), time.time(), "master"),
        )
        db.execute(
            "INSERT INTO device_tokens(id,name,ip_address,token_hash,created_at,role) VALUES(?,?,?,?,?,?)",
            ("worker-id", "Worker node", "192.168.1.21", hashlib.sha256(worker_token.encode()).hexdigest(), time.time(), "worker"),
        )
        db.commit()
    assert cluster.device_token_valid(master_token, "192.168.1.20", required_role="master")
    assert not cluster.device_token_valid(worker_token, "192.168.1.21", required_role="master")
    assert not cluster.device_token_valid(master_token, "192.168.1.99", required_role="master")
    assert cluster.device_token_valid(worker_token, "192.168.1.21")


def test_paused_production_queue_does_not_assign_new_tasks(tmp_path, monkeypatch):
    monkeypatch.setattr(cluster, "ROOT", tmp_path)
    monkeypatch.setattr(cluster, "DB", tmp_path / "cluster.sqlite3")
    monkeypatch.setattr(cluster, "FILES", tmp_path / "cluster_files")
    node_id = cluster.register_node(cluster.NodeRegistration(
        name="pause-worker", role="auto", capabilities=["text", "review", "metadata", "script"],
        metadata={"benchmark": {"ollama_available": True, "tools": ["ollama"]}}
    ))["node_id"]
    cluster.assign_departments(node_id, cluster.DepartmentAssignment(departments=["script"]))
    task_id = cluster.submit_task(cluster.TaskSubmission(
        kind="text", payload={"text": "test"}, priority=1
    ))["task_id"]
    with cluster.connect() as db:
        db.execute("UPDATE system_settings SET value='true' WHERE key='queue_paused'")
        db.commit()
    assert cluster.claim_task(node_id).get("paused") is True
    with cluster.connect() as db:
        db.execute("UPDATE system_settings SET value='false' WHERE key='queue_paused'")
        db.commit()
    assert cluster.claim_task(node_id)["task"]["task_id"] == task_id


def test_legacy_cloud_request_requires_local_ollama(tmp_path, monkeypatch):
    monkeypatch.setattr(cluster, "ROOT", tmp_path)
    monkeypatch.setattr(cluster, "DB", tmp_path / "cluster.sqlite3")
    monkeypatch.setattr(cluster, "FILES", tmp_path / "cluster_files")
    (tmp_path / ".cloud_ai.json").write_text(json.dumps({
        "enabled": True, "api_key": "test-key", "model": "demo-cloud"
    }), encoding="utf-8")
    node_id = cluster.register_node(cluster.NodeRegistration(
        name="cloud-worker", role="junior",
        capabilities=["text", "review", "metadata", "script"],
        metadata={"benchmark": {"tools": [], "ram_available_mb": 4096, "cpu_cores": 4}},
    ))["node_id"]
    cluster.assign_departments(node_id, cluster.DepartmentAssignment(departments=["script"]))
    task = cluster.create_department_task(cluster.WorkTaskSubmission(
        department="script", title="Guion cloud", instructions="Escribe un guion breve.",
        ai_provider="cloud", ai_model="demo-cloud"
    ))
    assert cluster.claim_task(node_id)["task"] is None
    with cluster.connect() as db:
        row = db.execute("SELECT status,payload FROM tasks WHERE id=?", (task["task_id"],)).fetchone()
    assert row["status"] == "queued"
    assert json.loads(row["payload"])["ai_provider"] == "local"


def test_only_master_device_can_use_master_administration(tmp_path, monkeypatch):
    import hashlib
    import time
    import pytest
    from fastapi import HTTPException
    from starlette.requests import Request

    monkeypatch.setattr(cluster, "ROOT", tmp_path)
    monkeypatch.setattr(cluster, "DB", tmp_path / "cluster.sqlite3")
    monkeypatch.setattr(cluster, "FILES", tmp_path / "cluster_files")
    monkeypatch.setattr(cluster, "TOKEN", "server-master-secret")
    with cluster.connect() as db:
        for device_id, role, token in [
            ("master", "master", "mobile-master"),
            ("worker", "worker", "mobile-worker"),
        ]:
            db.execute(
                "INSERT INTO device_tokens(id,name,ip_address,token_hash,created_at,role) VALUES(?,?,?,?,?,?)",
                (device_id, device_id, "192.168.1.30" if role == "master" else "192.168.1.31",
                 hashlib.sha256(token.encode()).hexdigest(), time.time(), role),
            )
        db.commit()

    def request_from(ip):
        return Request({"type": "http", "method": "GET", "path": "/", "headers": [],
                        "query_string": b"", "server": ("test", 80), "client": (ip, 1234),
                        "scheme": "http"})

    assert cluster.auth_master(request_from("192.168.1.30"), "Bearer mobile-master")
    with pytest.raises(HTTPException) as error:
        cluster.auth_master(request_from("192.168.1.31"), "Bearer mobile-worker")
    assert error.value.status_code == 403


def test_local_ai_task_is_not_assigned_when_ollama_is_not_running(tmp_path, monkeypatch):
    monkeypatch.setattr(cluster, "ROOT", tmp_path)
    monkeypatch.setattr(cluster, "DB", tmp_path / "cluster.sqlite3")
    monkeypatch.setattr(cluster, "FILES", tmp_path / "cluster_files")
    node_id = cluster.register_node(cluster.NodeRegistration(
        name="node-without-running-ollama", role="junior",
        capabilities=["text", "review", "metadata", "script", "marketing"],
        metadata={"benchmark": {"tools": ["ollama"], "ollama_available": False,
                                "ram_available_mb": 8192, "cpu_cores": 4}},
    ))["node_id"]
    cluster.assign_departments(node_id, cluster.DepartmentAssignment(departments=["script"]))
    task = cluster.create_department_task(cluster.WorkTaskSubmission(
        department="script", title="Guion local", instructions="Escribe un guion."
    ))
    claimed = cluster.claim_task(node_id)
    assert claimed.get("task") is None
    with cluster.connect() as db:
        row = db.execute("SELECT status FROM tasks WHERE id=?", (task["task_id"],)).fetchone()
    assert row["status"] == "queued"


def test_remote_ollama_is_not_started_on_the_worker(monkeypatch, tmp_path):
    import pytest
    import node_agent

    monkeypatch.setattr(node_agent, "WORK_DIR", tmp_path)
    monkeypatch.setenv("OLLAMA_URL", "http://kali.local:11434")
    for action in ("install_ollama", "start_ollama"):
        with pytest.raises(RuntimeError, match="en ese servidor"):
            node_agent.install_setup_action({"action": action}, "test")


def test_scheduler_uses_compatibility_resources_and_capacity(tmp_path, monkeypatch):
    monkeypatch.setattr(cluster, "ROOT", tmp_path)
    monkeypatch.setattr(cluster, "DB", tmp_path / "cluster.sqlite3")
    monkeypatch.setattr(cluster, "FILES", tmp_path / "cluster_files")

    def node(name, ram, cores):
        key = cluster.register_node(cluster.NodeRegistration(
            name=name, role="auto", capabilities=["render"], capacity=4,
            metadata={"benchmark": {"serial_execution": True, "tools": ["ffmpeg"], "ram_available_mb": ram,
                                    "cpu_cores": cores, "disk_free_gb": 10}}
        ))["node_id"]
        cluster.assign_departments(key, cluster.DepartmentAssignment(departments=["audio"]))
        return key

    faster = node("Potente", 16000, 12)
    fallback = node("Disponible", 4000, 4)
    weak = node("Ligero", 1200, 2)
    first = cluster.submit_task(cluster.TaskSubmission(kind="render", payload={}))["task_id"]
    second = cluster.submit_task(cluster.TaskSubmission(kind="render", payload={}))["task_id"]
    pinned = cluster.submit_task(cluster.TaskSubmission(kind="render", payload={"target_node_id": weak}))["task_id"]
    assert cluster.claim_task(fallback)["task"] is None
    assert cluster.claim_task(faster)["task"]["task_id"] == first
    cluster.heartbeat(faster, cluster.Heartbeat(active_tasks=0, status="online"))
    assert cluster.claim_task(faster)["task"] is None
    assert cluster.claim_task(fallback)["task"]["task_id"] == second
    assert cluster.claim_task(weak)["task"] is None
    assert cluster.task_status(pinned)["status"] == "queued"


def test_agent_keeps_node_identity_when_central_is_temporarily_unreachable(monkeypatch, tmp_path):
    import pytest
    import node_agent

    monkeypatch.setattr(node_agent, "NODE_ID", "existing")
    monkeypatch.setattr(node_agent, "NODE_ID_FILE", tmp_path / "node_id")

    def offline(method, path, **kwargs):
        assert path.endswith("/existing/heartbeat")
        raise node_agent.requests.ConnectionError("Centralita desconectada")

    monkeypatch.setattr(node_agent, "api", offline)
    with pytest.raises(node_agent.requests.ConnectionError):
        node_agent.register()
    assert node_agent.NODE_ID == "existing"
