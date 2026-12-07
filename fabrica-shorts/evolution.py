"""Stable-release intake, per-device policy, production holds and measured distribution."""
import base64
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import time
from urllib.parse import urljoin

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, Field
import requests

import cluster
import evolution_manifest as manifest
import maestro
import master_link
import neural_node
import synapse
import sentinel

router = APIRouter(prefix="/api/evolution")
operator = Depends(maestro.require_kali_operator)


def db_open():
    db = cluster.connect()
    db.executescript("""
        CREATE TABLE IF NOT EXISTS evolution_bindings (
            token TEXT PRIMARY KEY, device TEXT UNIQUE NOT NULL
        );
        CREATE TABLE IF NOT EXISTS evolution_release (
            tag TEXT PRIMARY KEY, payload BLOB NOT NULL, signature BLOB NOT NULL,
            assets TEXT NOT NULL, imported REAL NOT NULL
        );
        CREATE TABLE IF NOT EXISTS evolution_devices (
            id TEXT NOT NULL, component TEXT NOT NULL, os TEXT NOT NULL, arch TEXT NOT NULL,
            build INTEGER NOT NULL, mode TEXT NOT NULL DEFAULT 'manual', last_seen REAL NOT NULL,
            PRIMARY KEY(id,component)
        );
        CREATE TABLE IF NOT EXISTS evolution_jobs (
            id TEXT PRIMARY KEY, device TEXT NOT NULL, component TEXT NOT NULL, tag TEXT NOT NULL,
            filename TEXT NOT NULL, build INTEGER NOT NULL, state TEXT NOT NULL, updated REAL NOT NULL
        );
        CREATE UNIQUE INDEX IF NOT EXISTS evolution_one_job ON evolution_jobs(device,component)
            WHERE state IN ('approved','downloading','prepared','applying');
        CREATE TABLE IF NOT EXISTS evolution_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT, job TEXT NOT NULL,
            state TEXT NOT NULL, stamp REAL NOT NULL
        );
    """)
    return db


def key_path():
    value = os.getenv("GENESIS_EVOLUTION_PUBLIC_KEY", "")
    if not value or not Path(value).is_file():
        raise HTTPException(503, "Instala la clave pública de publicación de EVOLUTION.")
    return Path(value)


def github(url, *, limit, target=None, sha=None, meter=None):
    """Read only GitHub assets and their approved release CDN redirects."""
    for _ in range(5):
        if not manifest.github_host(url):
            raise ValueError("GitHub devolvió un destino de descarga no permitido.")
        with requests.get(url, stream=True, allow_redirects=False, timeout=(8, 50)) as response:
            if response.is_redirect:
                url = urljoin(url, response.headers["Location"])
                continue
            response.raise_for_status()
            raw, total, digest = bytearray(), 0, hashlib.sha256()
            for chunk in response.iter_content(256 * 1024):
                total += len(chunk)
                if total > limit:
                    raise ValueError("El recurso supera el tamaño permitido.")
                if target is None:
                    raw.extend(chunk)
                else:
                    target.write(chunk)
                    digest.update(chunk)
                    if meter:
                        meter.advance(len(chunk))
            if sha is not None and (total != limit or digest.hexdigest() != sha):
                raise ValueError("La descarga no coincide con el manifiesto firmado.")
            return bytes(raw)
    raise ValueError("Demasiadas redirecciones de GitHub.")


def import_release(release, repo, public_key):
    assets = {asset["name"]: asset["browser_download_url"] for asset in release["assets"]}
    for url in assets.values():
        if not url.startswith(f"https://github.com/{repo}/releases/download/"):
            raise ValueError("El paquete pertenece a otro origen.")
    raw = github(assets["genesis-manifest.json"], limit=manifest.MAX_MANIFEST)
    signature = github(assets["genesis-manifest.sig"], limit=1024)
    verified = manifest.verify_manifest(raw, signature, public_key)
    if release["tag_name"] != verified["tag"] or any(p["file"] not in assets for p in verified["packages"]):
        raise ValueError("La publicación no coincide con el manifiesto.")
    with closing(db_open()) as db, db:
        prior = db.execute("SELECT payload,signature FROM evolution_release WHERE tag=?", (verified["tag"],)).fetchone()
        if prior and (prior["payload"] != raw or prior["signature"] != signature):
            raise ValueError("La etiqueta estable ya existe con otro contenido.")
        db.execute("INSERT OR IGNORE INTO evolution_release VALUES(?,?,?,?,?)",
                   (verified["tag"], raw, signature, json.dumps(assets), time.time()))
    return {"tag": verified["tag"], "packages": len(verified["packages"])}


def import_latest():
    public_key = key_path()
    repo = os.getenv("GENESIS_EVOLUTION_REPOSITORY", "garruxo/FabricaIAStudio")
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", repo):
        raise HTTPException(503, "Repositorio de versiones no válido.")
    try:
        feed = json.loads(github(f"https://api.github.com/repos/{repo}/releases?per_page=20", limit=2**20))
        stable = [release for release in feed if not release.get("draft") and not release.get("prerelease")
                  and any(asset.get("name") == "genesis-manifest.json" for asset in release["assets"])]
        if not stable:
            raise ValueError("GitHub no publicó una versión estable de EVOLUTION.")
        result = import_release(stable[0], repo, public_key)
        with closing(db_open()) as db:
            known = {row["tag"] for row in db.execute("SELECT tag FROM evolution_release")}
        for release in stable[1:]:
            if release["tag_name"] not in known:
                try:
                    import_release(release, repo, public_key)
                except (ValueError, KeyError, TypeError, OSError, requests.RequestException):
                    continue
        return result
    except (ValueError, KeyError, TypeError, OSError, requests.RequestException) as exc:
        raise HTTPException(502, "No se pudo verificar la publicación estable.") from exc


@router.post("/releases/refresh", dependencies=[operator])
def refresh():
    return import_latest()


def bearer(header):
    return header[7:] if header and header.startswith("Bearer ") else ""


def identify(request: Request, component: str, device: str, authorization):
    if request.url.scheme != "https":
        raise HTTPException(403, "HTTPS requerido.")
    token = bearer(authorization)
    if component == "node":
        node_id = neural_node.identity(request, authorization)
        if device in {"self", node_id}:
            return node_id
    elif component == "master" and master_link.authorized(authorization):
        digest = hashlib.sha256(token.encode()).hexdigest()
        with closing(cluster.connect()) as db:
            row = db.execute("""SELECT id FROM device_tokens WHERE token_hash=? AND revoked_at IS NULL
                                AND ip_address='AutoLink'""", (digest,)).fetchone()
        if row and device in {"self", row["id"]}:
            return row["id"]
    elif component in {"central", "production"}:
        maestro.require_kali_operator(authorization)
        if device == component:
            return
    elif component in {"linux-agent", "ps4-agent"} and sentinel.enabled():
        if sentinel.authenticate(request) == device:
            return
    elif component in {"linux-agent", "ps4-agent"} and device != "self":
        ip = request.client.host if request.client else None
        if ip and cluster.device_token_valid(token, ip, "worker"):
            digest = hashlib.sha256(token.encode()).hexdigest()
            with closing(db_open()) as db, db:
                bound = db.execute("SELECT device FROM evolution_bindings WHERE token=?", (digest,)).fetchone()
            if bound and bound["device"] == device:
                return
    raise HTTPException(403, "Dispositivo no autorizado para este componente.")


class Binding(BaseModel):
    credential_id: str = Field(max_length=80)
    node_id: str = Field(max_length=80)


@router.post("/bindings", dependencies=[operator])
def bind_linux(body: Binding):
    with closing(db_open()) as db, db:
        row = db.execute("SELECT token_hash FROM device_tokens WHERE id=? AND role='worker' AND revoked_at IS NULL",
                         (body.credential_id,)).fetchone()
        node = db.execute("SELECT 1 FROM nodes WHERE id=? AND id NOT LIKE 'android-%'", (body.node_id,)).fetchone()
        if not row or not node:
            raise HTTPException(404, "Credencial o agente Linux no encontrado.")
        db.execute("DELETE FROM evolution_bindings WHERE device=? OR token=?", (body.node_id, row["token_hash"]))
        db.execute("INSERT INTO evolution_bindings VALUES(?,?)", (row["token_hash"], body.node_id))
    return {"ok": True}


class Installed(BaseModel):
    os: str = Field(pattern=r"^(android|linux)$")
    arch: str = Field(pattern=r"^(any|x86_64|aarch64|armv7l)$")
    build: int = Field(ge=0, le=2100000000)


def available(db, component, system, arch, build):
    matching = []
    for row in db.execute("SELECT * FROM evolution_release"):
        package = manifest.package_for(json.loads(row["payload"]), component, system, arch)
        if package and package["build"] > build:
            matching.append((package["build"], row["tag"], package, row))
    return max(matching, key=lambda match: (match[0], match[1])) if matching else None


def events(db, job, state):
    now = time.time()
    db.execute("UPDATE evolution_jobs SET state=?,updated=? WHERE id=?", (state, now, job))
    db.execute("INSERT INTO evolution_events(job,state,stamp) VALUES(?,?,?)", (job, state, now))


def job_for(db, device, component, match):
    current = db.execute("""SELECT * FROM evolution_jobs WHERE device=? AND component=?
                    AND state IN ('approved','downloading','prepared','applying')""", (device, component)).fetchone()
    if current:
        return dict(current)
    if not match:
        return None
    build, tag, package, _ = match
    job = secrets.token_hex(16)
    db.execute("INSERT INTO evolution_jobs VALUES(?,?,?,?,?,?,?,?)",
               (job, device, component, tag, package["file"], build, "approved", time.time()))
    events(db, job, "approved")
    return dict(db.execute("SELECT * FROM evolution_jobs WHERE id=?", (job,)).fetchone())


@router.post("/devices/{component}/{device}/check")
def check(component: str, device: str, body: Installed, request: Request,
          authorization: str | None = Header(default=None)):
    device = identify(request, component, device, authorization) or device
    if body.os != ("android" if component in {"master", "node"} else "linux") or (
            component == "ps4-agent" and body.arch != "x86_64"):
        raise HTTPException(422, "Plataforma incompatible con el componente.")
    with closing(db_open()) as db, db:
        db.execute("""INSERT INTO evolution_devices(id,component,os,arch,build,last_seen) VALUES(?,?,?,?,?,?)
            ON CONFLICT(id,component) DO UPDATE SET os=excluded.os,arch=excluded.arch,
            build=excluded.build,last_seen=excluded.last_seen""",
                   (device, component, body.os, body.arch, body.build, time.time()))
        if component in {"master", "node"}:
            for job in db.execute("""SELECT id FROM evolution_jobs WHERE device=? AND component=?
                                   AND build<=? AND state='applying'""", (device, component, body.build)):
                events(db, job["id"], "installed")
                db.execute("DELETE FROM evolution_holds WHERE job=?", (job["id"],))
        mode = db.execute("SELECT mode FROM evolution_devices WHERE id=? AND component=?",
                          (device, component)).fetchone()[0]
        match = available(db, component, body.os, body.arch, body.build)
        previously_attempted = match and db.execute("""SELECT 1 FROM evolution_jobs
            WHERE device=? AND component=? AND build=? AND state IN ('failed','rolled_back','cancelled')""",
            (device, component, match[0])).fetchone()
        job = job_for(db, device, component, match if mode == "automatic" and not previously_attempted else None)
    return {"device":device, "mode":mode, "available":{"tag":match[1], **match[2]} if match else None, "job":job}


class Policy(BaseModel):
    mode: str = Field(pattern=r"^(manual|supervised|automatic)$")


@router.put("/devices/{component}/{device}/policy", dependencies=[operator])
def policy(component: str, device: str, body: Policy):
    with closing(db_open()) as db, db:
        if not db.execute("UPDATE evolution_devices SET mode=? WHERE id=? AND component=?",
                          (body.mode, device, component)).rowcount:
            raise HTTPException(404, "El componente aún no se registró.")
    return {"mode":body.mode}


@router.post("/devices/{component}/{device}/approve", dependencies=[operator])
def approve(component: str, device: str):
    with closing(db_open()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT * FROM evolution_devices WHERE id=? AND component=?", (device, component)).fetchone()
        if not row:
            raise HTTPException(404, "El componente aún no se registró.")
        match = available(db, component, row["os"], row["arch"], row["build"])
        job = job_for(db, device, component, match)
        if not job:
            raise HTTPException(409, "No hay una actualización compatible pendiente.")
    return job


def get_job(job_id, request, authorization):
    with closing(db_open()) as db:
        row = db.execute("SELECT * FROM evolution_jobs WHERE id=?", (job_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Actualización inexistente.")
    identify(request, row["component"], row["device"], authorization)
    return row


def package_context(job):
    with closing(db_open()) as db:
        release = db.execute("SELECT * FROM evolution_release WHERE tag=?", (job["tag"],)).fetchone()
    try:
        data = manifest.verify_manifest(release["payload"], release["signature"], key_path())
        package = next(p for p in data["packages"] if p["file"] == job["filename"] and p["component"] == job["component"])
    except (ValueError, StopIteration, OSError) as exc:
        raise HTTPException(409, "La versión ya no se puede verificar.") from exc
    return release, package


@router.get("/jobs/{job_id}/manifest")
def signed(job_id: str, request: Request, authorization: str | None = Header(default=None)):
    job = get_job(job_id, request, authorization)
    release, package = package_context(job)
    return {"payload":base64.b64encode(release["payload"]).decode(),
            "signature":base64.b64encode(release["signature"]).decode(), "file":package["file"]}


def reserve_download(job_id, job):
    with closing(db_open()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        state = db.execute("SELECT state FROM evolution_jobs WHERE id=?", (job_id,)).fetchone()[0]
        installed = db.execute("SELECT build FROM evolution_devices WHERE id=? AND component=?",
                               (job["device"], job["component"])).fetchone()
        if not installed or installed["build"] >= job["build"]:
            raise HTTPException(409, "La versión instalada ya alcanza este paquete.")
        if state not in {"approved", "downloading", "prepared"}:
            raise HTTPException(409, "La descarga no está disponible en este estado.")
        node = job["device"]
        shared = job["component"] in {"central", "production"}
        holder = "*" if shared else node
        if db.execute("SELECT 1 FROM evolution_holds WHERE device=? AND job!=?", (holder, job_id)).fetchone():
            raise HTTPException(409, "Ya hay otra actualización reservada para este entorno.")
        if shared:
            paused = db.execute("SELECT value FROM system_settings WHERE key='queue_paused'").fetchone()[0]
            if paused != "true" or db.execute("SELECT 1 FROM tasks WHERE status='running' LIMIT 1").fetchone() or db.execute(
                    "SELECT 1 FROM shorts_workflows WHERE status IN ('QUEUED','RUNNING') LIMIT 1").fetchone():
                raise HTTPException(409, "Pausa y drena la producción antes de actualizar el servidor.")
        elif db.execute("SELECT 1 FROM tasks WHERE assigned_node=? AND status='running'", (node,)).fetchone() or db.execute(
                "SELECT 1 FROM nodes WHERE id=? AND active_tasks>0", (node,)).fetchone():
            raise HTTPException(409, "El dispositivo tiene una tarea activa.")
        db.execute("INSERT OR IGNORE INTO evolution_holds(job,device) VALUES(?,?)",
                   (job_id, holder))
        if state == "approved":
            events(db, job_id, "downloading")


def checked_file(job, release, package):
    folder = maestro.SALIDA_DIR / "evolution-cache"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    file = folder / package["sha256"]
    if file.is_file():
        with file.open("rb") as source:
            if file.stat().st_size == package["size"] and hashlib.file_digest(source, "sha256").hexdigest() == package["sha256"]:
                return file
    temporary = folder / (file.name + "." + secrets.token_hex(8))
    meter = synapse.Transfer("github-releases", synapse.CENTRAL, package["file"],
                             package["size"], job["id"], "https")
    try:
        with temporary.open("xb") as target:
            github(json.loads(release["assets"])[package["file"]], limit=package["size"],
                   target=target, sha=package["sha256"], meter=meter)
        temporary.replace(file)
        meter.finish("complete")
    except (ValueError, OSError, requests.RequestException) as exc:
        meter.finish("error")
        raise HTTPException(502, "No se pudo obtener un paquete verificado.") from exc
    finally:
        temporary.unlink(missing_ok=True)
    return file


@router.get("/jobs/{job_id}/package")
def download(job_id: str, request: Request, authorization: str | None = Header(default=None)):
    job = get_job(job_id, request, authorization)
    release, package = package_context(job)
    reserve_download(job_id, job)
    try:
        file = checked_file(job, release, package)
    except HTTPException:
        with closing(db_open()) as db, db:
            current = db.execute("SELECT state FROM evolution_jobs WHERE id=?", (job_id,)).fetchone()
            if current and current["state"] == "downloading":
                events(db, job_id, "failed")
                db.execute("DELETE FROM evolution_holds WHERE job=?", (job_id,))
        raise
    destination = job["device"] if job["component"] not in {"central","production"} else synapse.FACTORY
    return synapse.MeteredFile(file, origin=synapse.CENTRAL, destination=destination, task_id=job_id,
                              transport="https", filename=package["file"], headers={"Cache-Control":"no-store"})


class Result(BaseModel):
    state: str = Field(pattern=r"^(prepared|applying|installed|failed|rolled_back|cancelled)$")
    build: int | None = None


TRANSITIONS = {"approved":{"cancelled"}, "downloading":{"prepared","failed","cancelled"},
               "prepared":{"applying","failed","cancelled","rolled_back"}, "applying":{"installed","failed","rolled_back","cancelled"}}
TERMINAL = {"installed","failed","rolled_back","cancelled"}


@router.post("/jobs/{job_id}/state")
def report(job_id: str, body: Result, request: Request, authorization: str | None = Header(default=None)):
    job = get_job(job_id, request, authorization)
    with closing(db_open()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        state = db.execute("SELECT state FROM evolution_jobs WHERE id=?", (job_id,)).fetchone()[0]
        if body.state == state:
            return {"state":state}
        if body.state not in TRANSITIONS.get(state, set()):
            raise HTTPException(409, "Transición de actualización inválida.")
        if body.state == "installed":
            if job["component"] in {"master","node"} or body.build != job["build"]:
                raise HTTPException(409, "La instalación requiere confirmar la versión en ejecución.")
            db.execute("UPDATE evolution_devices SET build=? WHERE id=? AND component=?",
                       (body.build, job["device"], job["component"]))
        events(db, job_id, body.state)
        if body.state in TERMINAL:
            db.execute("DELETE FROM evolution_holds WHERE job=?", (job_id,))
    return {"state":body.state}


@router.post("/jobs/{job_id}/cancel", dependencies=[operator])
def cancel_job(job_id: str):
    with closing(db_open()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT state FROM evolution_jobs WHERE id=?", (job_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Actualización inexistente.")
        if row["state"] not in {"approved", "downloading", "prepared"}:
            raise HTTPException(409, "La instalación ya comenzó o terminó.")
        events(db, job_id, "cancelled")
        db.execute("DELETE FROM evolution_holds WHERE job=?", (job_id,))
    return {"state":"cancelled"}


@router.get("/dashboard", dependencies=[operator])
def dashboard():
    with closing(db_open()) as db:
        devices = []
        for row in db.execute("SELECT * FROM evolution_devices ORDER BY component,id"):
            match = available(db, row["component"], row["os"], row["arch"], row["build"])
            devices.append({**dict(row), "available":{"tag":match[1], "build":match[0]} if match else None})
        jobs = [dict(row) for row in db.execute("SELECT * FROM evolution_jobs ORDER BY updated DESC LIMIT 100")]
        history = [dict(row) for row in db.execute("SELECT * FROM evolution_events ORDER BY id DESC LIMIT 100")]
    transfers = synapse.snapshot()
    return {"devices":devices,"jobs":jobs,"history":history,
            "transfers":[t for t in transfers["active"] + transfers["history"] if any(j["id"] == t["task_id"] for j in jobs)]}
