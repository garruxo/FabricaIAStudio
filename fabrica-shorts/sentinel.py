"""Production-least-privilege policy. Provision and recover through the local console."""
from contextlib import closing
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import time
import wave

from fastapi import HTTPException

WINDOW = 300
THRESHOLD = 5
FILE_TYPES = {
    "node_image": {".png"}, "node_video": {".mp4"}, "node_audio": {".wav"},
    "node_text": {".txt"}, "audio": {".mp3", ".wav"}, "assets": {".mp4"},
    "video": {".mp4"}, "render": {".mp4"},
}


def enabled():
    return os.getenv("GENESIS_SENTINEL", "compatibility") == "enforce"


def schema(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS sentinel_identities (
          node TEXT PRIMARY KEY, digest TEXT NOT NULL UNIQUE, expires REAL NOT NULL,
          serial TEXT, status TEXT NOT NULL, department TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS sentinel_files (
          file TEXT PRIMARY KEY, node TEXT NOT NULL, task TEXT NOT NULL,
          attempt INTEGER NOT NULL, department TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS sentinel_audit (
          seq INTEGER PRIMARY KEY AUTOINCREMENT, at REAL NOT NULL, node TEXT NOT NULL,
          event TEXT NOT NULL, reason TEXT NOT NULL, previous TEXT NOT NULL, digest TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS sentinel_audit_subject ON sentinel_audit(node,event,at);
        CREATE TABLE IF NOT EXISTS sentinel_grants (
          task TEXT NOT NULL, file TEXT NOT NULL, PRIMARY KEY(task,file)
        );
    """)


def database():
    import cluster
    return cluster.connect()


def digest(raw):
    return hashlib.sha256(raw.encode()).hexdigest()


def audit_hash(at, node, event, reason, previous):
    return digest(json.dumps([at, node, event, reason, previous], separators=(",", ":"), ensure_ascii=True))


def audit(db, node, event, reason):
    row = db.execute("SELECT digest FROM sentinel_audit ORDER BY seq DESC LIMIT 1").fetchone()
    previous = row["digest"] if row else "0" * 64
    at = time.time()
    db.execute("INSERT INTO sentinel_audit(at,node,event,reason,previous,digest) VALUES(?,?,?,?,?,?)",
               (at, node, event, reason, previous, audit_hash(at, node, event, reason, previous)))


def verified(db):
    previous = "0" * 64
    count = 0
    for row in db.execute("SELECT * FROM sentinel_audit ORDER BY seq"):
        expected = audit_hash(row["at"], row["node"], row["event"], row["reason"], previous)
        if row["seq"] != count + 1 or row["previous"] != previous or not hmac.compare_digest(row["digest"], expected):
            raise ValueError("La cadena de auditoría no verifica.")
        previous = expected
        count += 1
    return {"count": count, "head": previous}


def active(db, node):
    row = db.execute("SELECT * FROM sentinel_identities WHERE node=? AND status='active' AND expires>?",
                     (node, time.time())).fetchone()
    return row


def enroll(node, days, serial=None, department=None):
    if not 1 <= days <= 90 or (serial and not re.fullmatch(r"[a-fA-F0-9]{1,128}", serial)):
        raise ValueError("Caducidad o número de serie no válidos.")
    token = "GS1_" + secrets.token_urlsafe(36)
    with closing(database()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        if not db.execute("SELECT 1 FROM nodes WHERE id=?", (node,)).fetchone():
            raise ValueError("Dispositivo desconocido.")
        assignments = {row["department"] for row in db.execute(
            "SELECT department FROM node_departments WHERE node_id=?", (node,))}
        if department is None and len(assignments) == 1:
            department = assignments.pop()
        elif department not in assignments:
            raise ValueError("Selecciona un departamento ya asignado a esta identidad.")
        if node.startswith("android-"):
            row = db.execute("SELECT digest FROM autolink WHERE id=? AND approved=1", (node,)).fetchone()
            if not row:
                raise ValueError("AutoLink debe estar autorizado primero.")
            credential_hash, token = row["digest"], None
        else:
            credential_hash = digest(token)
        db.execute("""INSERT INTO sentinel_identities VALUES(?,?,?,?, 'active',?) ON CONFLICT(node)
                      DO UPDATE SET digest=excluded.digest,expires=excluded.expires,
                                    serial=excluded.serial,status='active',department=excluded.department""",
                   (node, credential_hash, time.time() + days * 86400, serial.upper() if serial else None, department))
        audit(db, node, "issued", "operator")
    return token


def isolate(db, node, status, reason):
    db.execute("UPDATE sentinel_identities SET status=? WHERE node=?", (status, node))
    if node.startswith("android-"):
        db.execute("UPDATE autolink SET approved=-1,code='' WHERE id=?", (node,))
    db.execute("UPDATE nodes SET status='offline',active_tasks=0 WHERE id=?", (node,))
    db.execute("""UPDATE tasks SET status=CASE WHEN attempts>=3 THEN 'failed' ELSE 'queued' END,
                 assigned_node=NULL,lease_until=NULL,error='sentinel_isolated',updated_at=?
                 WHERE assigned_node=? AND status='running'""", (time.time(), node))
    audit(db, node, status, reason)


def revoke(node):
    with closing(database()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        if not db.execute("SELECT 1 FROM sentinel_identities WHERE node=?", (node,)).fetchone():
            raise ValueError("Identidad desconocida.")
        isolate(db, node, "revoked", "operator")


def deny(node, reason, status=403):
    with closing(database()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        audit(db, node, "denied", reason)
        recent = db.execute("""SELECT COUNT(*) FROM sentinel_audit
                               WHERE node=? AND event='denied' AND at>?""", (node, time.time() - WINDOW)).fetchone()[0]
        if recent >= THRESHOLD and active(db, node):
            isolate(db, node, "quarantined", "repeated_scope_denials")
    raise HTTPException(status, "SENTINEL denegó el alcance solicitado.")


def mtls(request, identity):
    required = os.getenv("GENESIS_SENTINEL_REQUIRE_MTLS") == "1"
    if not required and not identity["serial"]:
        return
    path = os.getenv("GENESIS_SENTINEL_PROXY_SECRET_FILE")
    try:
        secret = Path(path).read_text().strip() if path else ""
    except OSError:
        secret = ""
    supplied = request.headers.get("x-genesis-proxy", "")
    serial = request.headers.get("x-genesis-client-serial", "").upper()
    if not secret or not hmac.compare_digest(secret.encode(), supplied.encode()) or not serial or serial != identity["serial"]:
        # A copied token without its certificate must not quarantine the real device.
        raise HTTPException(403, "Se requiere un certificado cliente vinculado.")


def authenticate(request):
    header = request.headers.get("authorization", "")
    if request.url.scheme != "https" or not re.fullmatch(r"Bearer GS1_[A-Za-z0-9_-]{48}", header):
        raise HTTPException(401, "Se requiere una credencial individual SENTINEL por HTTPS.")
    with closing(database()) as db:
        row = db.execute("SELECT node FROM sentinel_identities WHERE digest=?", (digest(header[7:]),)).fetchone()
        identity = active(db, row["node"]) if row else None
    if not identity:
        raise HTTPException(403, "Identidad revocada, caducada o no aprovisionada.")
    mtls(request, identity)
    return identity["node"]


def android_identity(request, node, hashed):
    if not enabled():
        return
    with closing(database()) as db:
        row = active(db, node)
    if not row or not hmac.compare_digest(row["digest"], hashed):
        raise HTTPException(403, "NODE sin autorización vigente de SENTINEL.")
    request.state.sentinel_node = node


def department(task):
    from cluster import ANDROID_DEPARTMENTS, DEPARTMENTS
    kind = task["kind"]
    if kind == "node_setup":
        return None
    payload = json.loads(task["payload"])
    chosen = payload.get("department") or ANDROID_DEPARTMENTS.get(kind)
    if chosen:
        return chosen if chosen in DEPARTMENTS and (kind in DEPARTMENTS[chosen]["tasks"] or
                                                    ANDROID_DEPARTMENTS.get(kind) == chosen) else None
    if kind in {"text", "review", "metadata"}:
        return "script"
    return next((name for name, spec in DEPARTMENTS.items() if kind in spec["tasks"]), None)


def eligible(db, node, task):
    dep = department(task)
    identity = active(db, node)
    return dep and identity and identity["department"] == dep and db.execute("SELECT 1 FROM node_departments WHERE node_id=? AND department=?",
                                                   (node, dep)).fetchone()


def owned(db, node, task_id):
    row = db.execute("""SELECT * FROM tasks WHERE id=? AND assigned_node=?
                        AND status='running' AND lease_until>?""", (task_id, node, time.time())).fetchone()
    return row if row and eligible(db, node, row) else None


def output_file(db, node, task, file_id):
    return db.execute("""SELECT f.id,f.name,f.sha256,f.size FROM files f JOIN sentinel_files sf ON f.id=sf.file
                      WHERE sf.file=? AND sf.node=? AND sf.task=? AND sf.attempt=?""",
                      (file_id, node, task["id"], task["attempts"])).fetchone()


def media_valid(path, filename, kind):
    suffix = Path(filename).suffix.lower()
    if suffix not in FILE_TYPES.get(kind, set()):
        return False
    with path.open("rb") as source:
        header = source.read(16)
        if suffix == ".txt":
            if path.stat().st_size > 65536:
                return False
            source.seek(0)
            try:
                content = source.read().decode("utf-8")
            except UnicodeDecodeError:
                return False
            return all(ch in "\t\n\r" or ord(ch) >= 32 for ch in content) and "\x00" not in content
    if suffix == ".wav":
        try:
            with wave.open(str(path), "rb") as wav:
                frames = wav.getnframes()
                expected = frames * wav.getnchannels() * wav.getsampwidth()
                return (0 < expected <= path.stat().st_size and 1 <= wav.getnchannels() <= 8
                        and 1000 <= wav.getframerate() <= 384000)
        except (wave.Error, EOFError):
            return False
    if suffix == ".png":
        with path.open("rb") as source:
            first = source.read(33)
            if len(first) < 33 or not first.startswith(b"\x89PNG\r\n\x1a\n\x00\x00\x00\x0dIHDR"):
                return False
            if not all(0 < int.from_bytes(first[i:i + 4], "big") <= 8192 for i in (16, 20)):
                return False
            source.seek(-12, os.SEEK_END)
            return source.read(12) == b"\x00\x00\x00\x00IEND\xaeB`\x82"
    return {
        ".mp3": header.startswith(b"ID3") or len(header) >= 2 and header[0] == 255 and header[1] & 224 == 224,
        ".mp4": len(header) >= 12 and header[4:8] == b"ftyp",
    }.get(suffix, False)


def linux_scope(request):
    node = authenticate(request)
    path = request.scope["path"].removeprefix("/agent")
    method = request.method
    # Assigned node identity comes from the credential, never from a client-supplied header.
    node_route = re.fullmatch(r"/api/(?:cluster|intelligence)/nodes/([^/]+)/(heartbeat|benchmark|tasks/next)", path)
    task_route = re.fullmatch(r"/api/cluster/tasks/([^/]+)/(complete|fail)", path)
    file_route = re.fullmatch(r"/api/cluster/files(?:/([^/]+))?", path)
    if node_route:
        if node_route[1] != node:
            deny(node, "foreign_node")
    elif task_route or file_route:
        task_id = task_route[1] if task_route else request.query_params.get("task_id")
        with closing(database()) as db:
            task = owned(db, node, task_id)
            allowed = bool(task)
            if task and file_route and method == "GET":
                file = file_route[1]
                referenced = json.loads(task["payload"])
                source = db.execute("""SELECT sf.department,sf.node FROM sentinel_files sf JOIN tasks t ON sf.task=t.id
                                    WHERE sf.file=? AND t.status='completed' AND t.attempts=sf.attempt""",
                                    (file,)).fetchone()
                explicit = db.execute("SELECT 1 FROM sentinel_grants WHERE task=? AND file=?",
                                      (task_id, file)).fetchone()
                allowed = file in (referenced.get("video_file_id"), referenced.get("audio_file_id")) and (
                    bool(explicit) or bool(source and source["department"] == department(task) and active(db, source["node"])))
        if not allowed or request.headers.get("x-node-id", node) != node:
            deny(node, "foreign_task_or_file")
    else:
        deny(node, "route_not_allowed")
    return node


def incidents():
    with closing(database()) as db:
        rows = db.execute("""SELECT node,event,reason,at FROM sentinel_audit
                           WHERE event!='issued' ORDER BY seq DESC LIMIT 30""").fetchall()
    return [dict(row) for row in rows]
