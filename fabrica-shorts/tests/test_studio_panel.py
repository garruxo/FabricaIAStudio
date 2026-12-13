import json
import time

from fastapi.testclient import TestClient

import cluster
import maestro
from test_neural_core import auth, portal  # noqa: F401


def test_studio_overview_uses_real_cluster_data(portal):
    client = TestClient(maestro.app)
    headers = auth(maestro.MASTER_API_TOKEN)
    assert client.get("/api/studio/overview", headers=auth("x")).status_code in (401, 403)
    empty = client.get("/api/studio/overview", headers=headers).json()
    assert empty["project"] is None and empty["nodes"] == []
    assert empty["synapse"] == {"active": 0, "rate_in": 0, "rate_out": 0}

    node = cluster.register_node(cluster.NodeRegistration(
        name="PS4 render", role="senior", capabilities=["render"], metadata={"node_type": "ps4", "cpu_percent": 61}))["node_id"]
    task = cluster.submit_task(cluster.TaskSubmission(kind="render", payload={}))["task_id"]
    now = time.time()
    with cluster.connect() as db:
        db.execute("UPDATE tasks SET status='running',assigned_node=? WHERE id=?", (node, task))
        db.execute("""INSERT INTO shorts_workflows(id,topic,status,stage,render_task_id,created_at,updated_at)
                      VALUES('w1','La enseñanza en Galilea','RUNNING','RENDER',?,?,?)""", (task, now, now))
        db.commit()
    data = client.get("/api/studio/overview", headers=headers).json()
    assert data["nodes"][0]["metadata"]["cpu_percent"] == 61
    project = data["project"]
    assert project["topic"] == "La enseñanza en Galilea" and project["has_video"] is False
    stages = {s["kind"]: s for s in project["stages"]}
    assert stages["render"]["status"] == "running" and stages["render"]["node_name"] == "PS4 render"
    assert stages["script"]["status"] is None  # sin tarea: no se inventa progreso


def test_studio_page_is_served(portal):
    client = TestClient(maestro.app)
    page = client.get("/studio")
    assert page.status_code == 200 and "GÉNESIS" in page.text
    assert client.get("/static/studio.js").status_code == 200
