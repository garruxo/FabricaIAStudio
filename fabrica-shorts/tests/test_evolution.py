import base64
from contextlib import closing
import hashlib
import io
import json
from pathlib import Path
import subprocess
import tarfile
import time

from fastapi.testclient import TestClient
import pytest

import autolink
import cluster
import evolution
import evolution_client
import evolution_manifest
import maestro
import portal_server
import synapse

API = "/api/evolution"
ORIGIN = "https://centralita"
KEY = "ac" * 32
PIN = "22" * 32
BLOB = b"actual artifact bytes"


def signed_manifest(tmp_path, private, packages, tag="v2.1.0"):
    raw = json.dumps({"schema":1,"channel":"stable","tag":tag,"commit":"ab"*20,"packages":packages}).encode()
    return raw, subprocess.run(["openssl", "dgst", "-sha256", "-sign", str(private)],
                               input=raw, capture_output=True, check=True).stdout


def package(component="node", blob=BLOB):
    return {"component":component,"os":"android" if component in {"master","node"} else "linux",
            "arch":"x86_64" if component == "ps4-agent" else "any",
            "file":f"genesis-{component}."+("apk" if component in {"master","node"} else "tar.gz"),
            "build":12,"size":len(blob),"sha256":hashlib.sha256(blob).hexdigest()}


@pytest.fixture
def keys(tmp_path):
    private = tmp_path / "private.pem"
    public = tmp_path / "public.pem"
    subprocess.run(["openssl","genpkey","-algorithm","RSA","-pkeyopt","rsa_keygen_bits:2048","-out",str(private)],
                   check=True, capture_output=True)
    subprocess.run(["openssl","pkey","-in",str(private),"-pubout","-out",str(public)], check=True)
    return private, public


@pytest.fixture
def stack(tmp_path, monkeypatch, keys):
    monkeypatch.setattr(cluster, "ROOT", tmp_path)
    monkeypatch.setattr(cluster, "DB", tmp_path / "cluster.sqlite3")
    monkeypatch.setattr(synapse, "ROOT", tmp_path)
    monkeypatch.setattr(maestro, "SALIDA_DIR", tmp_path)
    monkeypatch.setattr(portal_server, "fingerprint", lambda: PIN)
    monkeypatch.setenv("GENESIS_EVOLUTION_PUBLIC_KEY", str(keys[1]))
    data, signature = signed_manifest(tmp_path, keys[0], [package(), package("central"), package("linux-agent")])
    with closing(evolution.db_open()) as db, db:
        db.execute("INSERT INTO evolution_release VALUES(?,?,?,?,?)",
                   ("v2.1.0",data,signature,json.dumps({package(c)["file"]:"https://github.com/download" for c in
                                                        ("node","central","linux-agent")}),time.time()))

    def github(url, *, limit, target, sha, meter):
        target.write(BLOB)
        meter.advance(len(BLOB))

    monkeypatch.setattr(evolution, "github", github)
    # ASGI transports exercise the authenticated protocol without contacting a real release.
    yield TestClient(portal_server.app, base_url=ORIGIN)


def headers(token):
    return {"Authorization":f"Bearer {token}"}


def enroll(stack):
    payload = {"name":"Móvil de prueba"}
    with closing(autolink.database()) as db, db:
        digest = autolink.digest_for(KEY)
        node = "android-" + digest[:32]
        db.execute("INSERT INTO autolink(id,digest,name,code,expires,approved) VALUES(?,?,?,?,?,1)",
                   (node, digest, payload["name"], "", time.time()+300))
        db.execute("""INSERT INTO nodes(id,name,role,capabilities,last_seen)
            VALUES(?,?,'junior','["node_image"]',?)""", (node,payload["name"],time.time()))
    return node


def test_signed_jobs_maintenance_reporting_and_observed_transfer(stack, keys):
    node = enroll(stack)
    client = headers(KEY)
    admin = headers(maestro.MASTER_API_TOKEN)
    profile = {"os":"android","arch":"any","build":2}
    check = API + "/devices/node/self/check"
    policy = API + f"/devices/node/{node}"
    assert stack.post(check, headers=headers("bad"), json=profile).status_code == 401
    assert stack.post(check, headers=client, json={**profile, "os":"linux"}).status_code == 422
    initial = stack.post(check, headers=client, json=profile).json()
    assert initial["mode"] == "manual" and initial["job"] is None and initial["available"]["build"] == 12
    assert stack.put(policy+"/policy",headers=client,json={"mode":"automatic"}).status_code == 403
    assert stack.put(policy+"/policy",headers=admin,json={"mode":"supervised"}).json()["mode"] == "supervised"
    assert stack.post(check, headers=client, json=profile).json()["job"] is None
    job = stack.post(policy+"/approve", headers=admin).json()["id"]
    root = API + f"/jobs/{job}"
    with closing(cluster.connect()) as db, db:
        cluster.assign_departments(node, cluster.DepartmentAssignment(departments=["audio"]))
    new_task=cluster.submit_task(cluster.TaskSubmission(kind="node_image",payload={"instruction":"hola"}))
    assert cluster.claim_for(node, android=True)["task"]["task_id"] == new_task["task_id"]
    assert stack.get(root+"/package",headers=client).status_code == 409
    cluster.complete_task(new_task["task_id"],cluster.TaskCompletion(),node)
    envelope=stack.get(root+"/manifest", headers=client).json()
    assert evolution_manifest.verify_manifest(base64.b64decode(envelope["payload"]),
                                              base64.b64decode(envelope["signature"]),keys[1])["tag"] == "v2.1.0"
    assert stack.get(root+"/package",headers=client).content == BLOB
    another=cluster.submit_task(cluster.TaskSubmission(kind="node_image",payload={"instruction":"hola"}))
    assert cluster.claim_for(node,android=True)["task"] is None
    assert stack.post(root+"/state",headers=client,json={"state":"prepared"}).status_code == 200
    assert stack.post(root+"/state",headers=client,json={"state":"applying"}).status_code == 200
    assert stack.post(root+"/state",headers=client,json={"state":"installed","build":12}).status_code == 409
    assert stack.post(check,headers=client,json={**profile,"build":12}).json()["available"] is None
    assert cluster.claim_for(node,android=True)["task"]["task_id"] == another["task_id"]
    view=stack.get(API+"/dashboard",headers=admin).json()
    assert view["jobs"][0]["state"] == "installed"
    assert {(t["origin"], t["destination"], t["bytes"]) for t in view["transfers"]} == {
        (synapse.CENTRAL,node,len(BLOB)),("github-releases",synapse.CENTRAL,len(BLOB))}


def test_automatic_catalog_and_central_drain(stack):
    admin = headers(maestro.MASTER_API_TOKEN)
    check=API+"/devices/central/central/check"
    body={"os":"linux","arch":"x86_64","build":5}
    assert stack.post(check,headers=admin,json=body).json()["job"] is None
    stack.put(API+"/devices/central/central/policy",headers=admin,json={"mode":"automatic"}).raise_for_status()
    job=stack.post(check,headers=admin,json=body).json()["job"]
    path=API+"/jobs/"+job["id"]
    assert stack.get(path+"/package",headers=admin).status_code == 409
    maestro.control_production_queue(maestro.QueueControlRequest(paused=True))
    assert stack.get(path+"/package",headers=admin).status_code == 200
    with pytest.raises(evolution.HTTPException):
        maestro.control_production_queue(maestro.QueueControlRequest(paused=False))
    assert stack.post(path+"/cancel",headers=admin).json()["state"] == "cancelled"
    assert stack.post(check,headers=admin,json=body).json()["job"] is None
    assert maestro.control_production_queue(maestro.QueueControlRequest(paused=False))["paused"] is False


def test_signature_compatibility_and_safe_archive(tmp_path, keys):
    raw, signature=signed_manifest(tmp_path,keys[0],[package("ps4-agent"),package("node")])
    verified=evolution_manifest.verify_manifest(raw,signature,keys[1])
    assert evolution_manifest.package_for(verified,"ps4-agent","linux","aarch64") is None
    assert evolution_manifest.package_for(verified,"ps4-agent","linux","x86_64")["build"] == 12
    with pytest.raises(ValueError):
        evolution_manifest.verify_manifest(raw+b" ",signature,keys[1])
    compressed=tmp_path/"package.tar.gz"
    destination=tmp_path/"destination";destination.mkdir()
    with tarfile.open(compressed,"w:gz") as archive:
        file=tarfile.TarInfo("../escape");file.size=3
        archive.addfile(file,io.BytesIO(b"bad"))
    with pytest.raises(ValueError):
        evolution_client.unpack(compressed,destination)
    assert not (tmp_path/"escape").exists()


def test_linux_deploy_and_health_rollback(tmp_path, keys, monkeypatch):
    folder=tmp_path/"deployment"
    folder.mkdir()
    old=folder/"old";old.mkdir()
    (folder/"current").symlink_to(old,target_is_directory=True)
    existing=tmp_path/"preserved";existing.write_text("config and identity")
    archive_data=io.BytesIO()
    with tarfile.open(fileobj=archive_data,mode="w:gz") as archive:
        member=tarfile.TarInfo("program");member.size=2
        archive.addfile(member,io.BytesIO(b"ok"))
    archive_bytes=archive_data.getvalue()
    raw,signature=signed_manifest(tmp_path,keys[0],[package("linux-agent",archive_bytes)])
    config={"url":ORIGIN,"root":str(folder),"component":"linux-agent","device":"node-id",
            "installed_build":1,"public_key":str(keys[1]),"idle":["idle"],"quiesce":["stop"],
            "restart":["start"],"health":["health"],"backup":[str(existing)]}
    client=evolution_client.Client(config,"worker")
    acknowledged, commands = [],[]
    fail_health=True
    monkeypatch.setattr(client,"api",lambda method,path,body=None: (
        {"mode":"supervised","job":{"id":"abc"}} if path.endswith("/check") else
        {"payload":base64.b64encode(raw).decode(),"signature":base64.b64encode(signature).decode(),
         "file":package("linux-agent")["file"]}))
    monkeypatch.setattr(client,"stage",lambda job,state,build=None:acknowledged.append((state,build)))
    monkeypatch.setattr(evolution_manifest,"retrieve",lambda url,target,*args,**kwargs:target.write(archive_bytes))

    def local(argv, current):
        commands.append(argv[0])
        if argv == ["health"] and (current/"program").exists() and fail_health:
            raise OSError("Unhealthy build")

    monkeypatch.setattr(evolution_client,"run_command",local)
    with pytest.raises(OSError):
        client.apply(False)
    assert client.current.resolve() == old
    assert acknowledged[-1][0] == "rolled_back"
    assert existing.read_text() == "config and identity"
    with tarfile.open(folder/"backups"/"abc.tar.gz","r:gz") as archive:
        assert archive.extractfile(str(existing).lstrip("/")).read() == existing.read_bytes()
    target=folder/"versions"/"v2.1.0-abc"
    target.rename(target.with_name("previous-attempt"))
    fail_health=False
    assert client.apply(False)["installed"] == 12
    assert (client.current/"program").read_bytes() == b"ok"
    assert acknowledged[-1] == ("installed",12)


def test_release_feed_keeps_independent_components_and_rejects_replaced_tags(tmp_path, keys, monkeypatch):
    monkeypatch.setattr(cluster, "ROOT", tmp_path)
    monkeypatch.setattr(cluster, "DB", tmp_path / "cluster.sqlite3")
    monkeypatch.setenv("GENESIS_EVOLUTION_PUBLIC_KEY", str(keys[1]))
    monkeypatch.setenv("GENESIS_EVOLUTION_REPOSITORY", "garruxo/FabricaIAStudio")
    feed = []
    objects = {}

    def publication(tag, target):
        files = {"genesis-manifest.json", "genesis-manifest.sig", package(target)["file"]}
        root = f"https://github.com/garruxo/FabricaIAStudio/releases/download/{tag}/"
        payload, signature = signed_manifest(tmp_path, keys[0], [package(target)], tag)
        objects[root+"genesis-manifest.json"] = payload
        objects[root+"genesis-manifest.sig"] = signature
        return {"tag_name":tag,"assets":[{"name":filename,"browser_download_url":root+filename}
                                         for filename in sorted(files)]}

    feed.extend([publication("v2.2.0", "node"), publication("v2.1.0", "linux-agent")])
    monkeypatch.setattr(evolution, "github", lambda url, **_: (
        json.dumps(feed).encode() if "?per_page=20" in url else objects[url]))
    assert evolution.import_latest()["tag"] == "v2.2.0"
    with closing(evolution.db_open()) as db:
        assert evolution.available(db,"linux-agent","linux","aarch64",1)[1] == "v2.1.0"
        assert evolution.available(db,"node","android","any",1)[1] == "v2.2.0"
    raw, signature = signed_manifest(tmp_path, keys[0], [package("master")], "v2.2.0")
    prefix = "https://github.com/garruxo/FabricaIAStudio/releases/download/v2.2.0/"
    objects[prefix+"genesis-manifest.json"] = raw
    objects[prefix+"genesis-manifest.sig"] = signature
    feed[0]["assets"].append({"name":package("master")["file"],"browser_download_url":prefix+package("master")["file"]})
    with pytest.raises(evolution.HTTPException) as error:
        evolution.import_latest()
    assert error.value.status_code == 502


def test_linux_worker_binding_cannot_claim_another_device(stack):
    admin = headers(maestro.MASTER_API_TOKEN)
    old = cluster.register_node(cluster.NodeRegistration(name="Agente persistente",role="junior"))["node_id"]
    token = "user-agent-individual"
    token_hash = hashlib.sha256(token.encode()).hexdigest()
    with closing(cluster.connect()) as db, db:
        db.execute("""INSERT INTO device_tokens(id,name,ip_address,token_hash,created_at,role)
            VALUES('worker-token','Agente','192.0.2.20',?,?,'worker')""", (token_hash,time.time()))
    path = API+f"/devices/linux-agent/{old}/check"
    profile = {"os":"linux","arch":"x86_64","build":1}
    with TestClient(portal_server.app,base_url=ORIGIN,client=("192.0.2.20",1234)) as agent:
        assert agent.post(path,headers=headers(token),json=profile).status_code == 403
        assert stack.post(API+"/bindings",headers=admin,json={"credential_id":"worker-token","node_id":old}).status_code == 200
        assert agent.post(path,headers=headers(token),json=profile).status_code == 200
        assert agent.post(path+"/other",headers=headers(token),json=profile).status_code == 404
        assert agent.post(path,headers=admin,json=profile).status_code == 403
