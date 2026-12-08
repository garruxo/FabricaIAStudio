import json

import pytest

import cluster
import maestro
from test_neural_core import CORE, PIN, auth, portal  # noqa: F401


def finished(portal, kind="script"):
    node_id = cluster.register_node(cluster.NodeRegistration(name="Estudio", role="junior", capabilities=[kind]))["node_id"]
    task_id = cluster.submit_task(cluster.TaskSubmission(kind=kind, payload={"instructions":"Guion original"}))["task_id"]
    with cluster.connect() as db:
        db.execute("UPDATE tasks SET status='completed',assigned_node=?,result=? WHERE id=?",
                   (node_id, json.dumps({"output":"Primera versión"}), task_id))
    return node_id, task_id


def master_session(portal):
    import master_link
    secret = "31" * 32
    path = "/api/autolink/master/connect"
    portal.post(path, headers=auth(secret), json={"name":"Control"})
    operator = auth(maestro.MASTER_API_TOKEN)
    [entry] = portal.get(CORE + "/requests", headers=operator).json()["masters"]
    assert portal.post(f"{CORE}/requests/master/{entry['id']}", headers=operator, json={
        "code":master_link.confirmation_code(secret, PIN), "grant_master":True}).status_code == 200
    return auth(portal.post(path, headers=auth(secret), json={"name":"Control"}).json()["token"])


def test_mobile_review_revision_history_and_memory_scope(portal):
    master = master_session(portal)
    node, task = finished(portal)
    prefix = "/master/api/cluster"
    review = f"{prefix}/work/tasks/{task}/review"
    body = {"decision":"revise","feedback":"Conserva las referencias del guion."}
    assert portal.post(review, headers=auth("invalid"), json=body).status_code == 403
    response = portal.post(review, headers=master, json=body)
    assert response.status_code == 200, response.text
    revision = response.json()["revision_task_id"]
    assert portal.post(review, headers=master, json=body).status_code == 409
    rows = portal.get(f"{prefix}/work/tasks", params={"node_id":node}, headers=master).json()["tasks"]
    indexed = {row["id"]:row for row in rows}
    assert indexed[task]["result"]["output"] == "Primera versión"
    assert indexed[revision]["revision_of"] == task
    assert indexed[revision]["payload"]["target_node_id"] == node
    assert body["feedback"] in indexed[revision]["payload"]["instructions"]
    memory = f"{prefix}/nodes/{node}/review-memory"
    [lesson] = portal.get(memory, headers=master).json()["lessons"]
    endpoint = f"{memory}/{lesson['id']}"
    other = endpoint.replace(node, "other")
    assert portal.delete(other, headers=master).status_code == 404
    assert portal.put(endpoint, headers=master, json={"feedback":"Verifica las referencias."}).status_code == 200
    claimed = cluster.claim_task(node)["task"]
    assert claimed["task_id"] == revision
    assert claimed["payload"]["review_lessons"] == ["Verifica las referencias."]
    assert portal.delete(endpoint, headers=master).status_code == 200
    assert portal.get(memory, headers=master).json()["lessons"] == []


@pytest.mark.parametrize("decision", ["approved", "rejected"])
def test_distributed_stage_uses_only_human_approved_result(portal, decision):
    _, task = finished(portal)
    with pytest.raises(TimeoutError):
        maestro._workflow_task(task, timeout=0, reviewed=True)
    cluster.review_completed_work(task, cluster.MasterReview(decision=decision, feedback="Decisión editorial"))
    if decision == "approved":
        assert maestro._workflow_task(task, timeout=1, reviewed=True) == {"output":"Primera versión"}
    else:
        with pytest.raises(RuntimeError, match="MASTER rechazó"):
            maestro._workflow_task(task, timeout=1, reviewed=True)


def test_reward_requires_approved_owner_and_does_not_change_permissions(portal):
    node, task = finished(portal)
    proposal = cluster.RewardProposal(node_id=node, requested_capability="Edición", justification="Mejora los cortes.")
    with pytest.raises(cluster.HTTPException):
        cluster.propose_node_reward(task, proposal)
    cluster.review_completed_work(task, cluster.MasterReview(decision="approved"))
    with pytest.raises(cluster.HTTPException):
        cluster.propose_node_reward(task, proposal.model_copy(update={"node_id":"other"}))
    assert cluster.propose_node_reward(task, proposal)["capability_granted"] is False
    with pytest.raises(cluster.HTTPException):
        cluster.propose_node_reward(task, proposal)
