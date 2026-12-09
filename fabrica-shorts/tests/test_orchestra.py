import cluster
from test_center_workflow import master_session
from test_neural_core import auth, portal  # noqa: F401


def test_authorized_orchestra_runs_sequentially_and_requires_human_review(portal):
    master = master_session(portal)
    path = "/master/api/orchestra/plans"
    body = {"objective": "Crear un guion sobre el océano"}
    assert portal.post(path, headers=auth("invalid"), json=body).status_code == 403
    plan = portal.post(path, headers=master, json=body).json()["id"]
    assert portal.post(f"{path}/{plan}/approve", headers=master).status_code == 409
    kinds = ["organization", "rnd", "script", "marketing", "quality"]
    node = cluster.register_node(cluster.NodeRegistration(name="Estudio Linux", role="junior", capabilities=kinds))["node_id"]
    cluster.assign_departments(node, cluster.DepartmentAssignment(departments=kinds))
    cluster.heartbeat(node, cluster.Heartbeat(metadata={"benchmark":{"ollama_available":True,"tools":["ollama"]}}))
    for index in range(8):
        task = cluster.claim_task(node)["task"]
        assert task["payload"]["orchestra_plan"] == plan
        if index:
            assert f"Resultado anterior {index - 1}" in task["payload"]["context"]
        cluster.complete_task(task["task_id"], cluster.TaskCompletion(result={"output":f"Resultado anterior {index}"}), node)
    assert cluster.claim_task(node)["task"] is None
    [snapshot] = portal.get(path, headers=master).json()["plans"]
    assert [step["status"] for step in snapshot["steps"]] == ["completed"] * 8
    assert snapshot["state"] == "review"
    assert portal.post(f"{path}/{plan}/approve", headers=master).json()["state"] == "approved"


def test_failed_stage_never_releases_following_stage(portal):
    client = portal
    master = master_session(client)
    path = "/master/api/orchestra/plans"
    client.post(path, headers=master, json={"objective":"Plan que debe detenerse ante fallo"})
    node = cluster.register_node(cluster.NodeRegistration(name="Director Linux", role="junior", capabilities=["organization"]))["node_id"]
    cluster.assign_departments(node, cluster.DepartmentAssignment(departments=["organization"]))
    cluster.heartbeat(node, cluster.Heartbeat(metadata={"benchmark":{"ollama_available":True,"tools":["ollama"]}}))
    for _ in range(3):
        task = cluster.claim_task(node)["task"]
        cluster.fail_task(task["task_id"], "Motor no disponible", node)
    assert cluster.claim_task(node)["task"] is None
    [snapshot] = client.get(path, headers=master).json()["plans"]
    assert snapshot["state"] == "failed"
    assert len(snapshot["steps"]) == 1
