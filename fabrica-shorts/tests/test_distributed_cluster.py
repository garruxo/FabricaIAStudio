import json

import cluster


def test_junior_gets_light_tasks_and_senior_gets_render(tmp_path, monkeypatch):
    monkeypatch.setattr(cluster, "ROOT", tmp_path)
    monkeypatch.setattr(cluster, "DB", tmp_path / "cluster.sqlite3")
    monkeypatch.setattr(cluster, "FILES", tmp_path / "cluster_files")

    junior = cluster.register_node(cluster.NodeRegistration(
        name="junior-test", role="junior", capabilities=["text", "review", "metadata"]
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
        capabilities=["text", "review", "metadata", "script", "marketing", "organization"]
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
