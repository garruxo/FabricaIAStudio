import cluster
import pytest

@pytest.mark.parametrize("department", ["social", "quality", "archive"])
def test_creative_department(tmp_path, monkeypatch, department):
    monkeypatch.setattr(cluster, "ROOT", tmp_path)
    monkeypatch.setattr(cluster, "DB", tmp_path / "cluster.sqlite3")
    assert department in cluster.JUNIOR_TASKS
    node = cluster.register_node(cluster.NodeRegistration(
        name="Creative test", role="junior", capabilities=[department]))
    cluster.assign_departments(node["node_id"], cluster.DepartmentAssignment(departments=[department]))
    cluster.heartbeat(node["node_id"], cluster.Heartbeat(metadata={"benchmark": {
        "ollama_available": True, "tools": ["ollama"], "cpu_cores": 4,
        "ram_available_mb": 4096}}))
    task = cluster.create_department_task(cluster.WorkTaskSubmission(
        department=department, title="Prueba", instructions="Crear borrador editorial"))
    claimed = cluster.claim_task(node["node_id"])["task"]
    assert claimed["task_id"] == task["task_id"]
    assert claimed["kind"] == department
    assert claimed["payload"]["ai_provider"] == "local"
