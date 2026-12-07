"""Compatibility endpoints for the branch's local-only AI policy."""
import pytest
from fastapi.testclient import TestClient

import maestro


def test_cloud_config_advertises_local_only():
    client = TestClient(maestro.app)
    headers = {"Authorization": f"Bearer {maestro.MASTER_API_TOKEN}"}
    response = client.get("/api/ai/cloud", headers=headers)
    assert response.status_code == 200
    assert response.json() == {"enabled": False, "local_only": True}


@pytest.mark.parametrize(("method", "path"), [("PUT", "/api/ai/cloud"), ("POST", "/api/ai/cloud/test")])
def test_external_provider_endpoints_are_retired(method, path):
    client = TestClient(maestro.app)
    headers = {"Authorization": f"Bearer {maestro.MASTER_API_TOKEN}"}
    assert client.request(method, path, headers=headers).status_code == 410
