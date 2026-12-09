import hashlib
import time
import pytest
from fastapi import HTTPException
from starlette.requests import Request
import maestro

def test_invitation_single_use(tmp_path, monkeypatch):
    monkeypatch.setattr(maestro, "SALIDA_DIR", tmp_path)
    folder = tmp_path / "installers"
    folder.mkdir()
    (folder / "genesis-node.apk").write_bytes(b"test fixture, not an installer")
    monkeypatch.setenv("GENESIS_NODE_SHA256", hashlib.sha256(b"test fixture, not an installer").hexdigest())
    invitation = maestro.create_join_invitation(maestro.JoinInvitation(name="<test>"))
    code = invitation["path"].split("/")[-1]
    page = maestro.join_page(code, Request({"type":"http","scheme":"https","path":"/","headers":[]}))
    assert b"&lt;test&gt;" in page.body
    assert page.headers["cache-control"] == "no-store"
    request = Request({"type":"http","scheme":"https","path":"/","headers":[]})
    response = maestro.download_join_installer(code, request)
    assert response.media_type == "application/vnd.android.package-archive"
    with pytest.raises(HTTPException) as exc:
        maestro.download_join_installer(code, request)
    assert exc.value.status_code == 404

def test_revoked_invitation():
    invitation = maestro.create_join_invitation(maestro.JoinInvitation(name="test"))
    maestro.revoke_join_invitation(invitation["id"])
    with pytest.raises(HTTPException) as exc:
        maestro.join_page(invitation["path"].split("/")[-1], Request({"type":"http","scheme":"https","path":"/","headers":[]}))
    assert exc.value.status_code == 404

def test_expired_invitation():
    invitation = maestro.create_join_invitation(maestro.JoinInvitation(name="test"))
    with maestro._join_db() as db:
        db.execute("UPDATE join_invitations SET expires=? WHERE digest=?", (time.time()-1, invitation["id"]))
    with pytest.raises(HTTPException) as exc:
        maestro.join_page(invitation["path"].split("/")[-1], Request({"type":"http","scheme":"https","path":"/","headers":[]}))
    assert exc.value.status_code == 404

def test_https_public_routes_are_limited():
    from portal_server import app as portal_app
    routes = {(route.path, method) for route in portal_app.routes
              for method in (getattr(route, "methods", None) or [])}
    assert ("/unirse/{code}", "GET") in routes
    assert ("/unirse/{code}", "POST") in routes
    assert routes == {
        ("/", "GET"),  # Public login shell; MASTER API remains authenticated.
        ("/unirse/{code}", "GET"),
        ("/unirse/{code}", "POST"),
        ("/api/autolink/connect", "POST"),
        ("/api/autolink/master/connect", "POST"),
    }
