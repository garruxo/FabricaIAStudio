"""Approval and heartbeat for Android NODE, using the existing central database."""
import json
import hashlib
import secrets
import re
import time
from contextlib import closing

from fastapi import Header, HTTPException, Request, Response
from pydantic import BaseModel, Field

import cluster
import sentinel
from telemetry import measured_fields

TTL = 300
MAX_PENDING = 64
SECRET = re.compile(r"[0-9a-f]{64}")


class Enrollment(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    enroll: bool = True
    telemetry: dict[str, float | int | None] = Field(default_factory=dict, max_length=12)


def database():
    db = cluster.connect()
    db.execute("""CREATE TABLE IF NOT EXISTS autolink (
        id TEXT PRIMARY KEY, digest TEXT NOT NULL, name TEXT NOT NULL,
        code TEXT NOT NULL, expires REAL NOT NULL, approved INTEGER NOT NULL DEFAULT 0
    )""")
    return db


def credential(authorization):
    secret = authorization.removeprefix("Bearer ") if authorization else ""
    if not SECRET.fullmatch(secret):
        raise HTTPException(401, "Credencial AutoLink no válida.")
    return secret


def digest_for(secret):
    return hashlib.sha256(bytes.fromhex(secret)).hexdigest()


def confirmation_code(secret, fingerprint):
    digest = hashlib.sha256(bytes.fromhex(secret + fingerprint)).digest()
    return f"{int.from_bytes(digest[:4], 'big') % 100_000_000:08d}"


def connect_node(body: Enrollment, request: Request, response: Response,
                 authorization: str | None = Header(default=None)):
    if request.url.scheme != "https":
        raise HTTPException(400, "AutoLink requiere HTTPS.")
    response.headers["Cache-Control"] = "no-store"
    secret = credential(authorization)
    digest = digest_for(secret)
    node_id = "android-" + digest[:32]
    now = time.time()
    with closing(database()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("DELETE FROM autolink WHERE approved=0 AND expires<=?", (now,))
        row = db.execute("SELECT * FROM autolink WHERE id=? AND digest=?", (node_id, digest)).fetchone()
        if row and row["approved"] < 0:
            raise HTTPException(403, "Vinculación revocada.")
        if row and row["approved"] == 1:
            if sentinel.enabled() and not sentinel.active(db, node_id):
                return {"status": "maintenance", "node_id": node_id}
            if body.telemetry:
                metadata = json.dumps({"platform":"Android", "autolink": True,
                                       "telemetry": measured_fields(body.telemetry)})
                db.execute("UPDATE nodes SET last_seen=?,status='online',metadata=? WHERE id=?",
                           (now, metadata, node_id))
            else:
                db.execute("UPDATE nodes SET last_seen=?,status='online' WHERE id=?", (now, node_id))
            return {"status": "connected", "node_id": node_id}
        if not body.enroll:
            raise HTTPException(403, "Vinculación desconocida.")
        if row is None:
            if db.execute("SELECT COUNT(*) FROM autolink WHERE approved=0").fetchone()[0] >= MAX_PENDING:
                raise HTTPException(429, "Hay demasiadas solicitudes pendientes.")
            code = confirmation_code(secret, request.app.state.autolink_fingerprint)
            db.execute("INSERT INTO autolink(id,digest,name,code,expires) VALUES(?,?,?,?,?)",
                       (node_id, digest, body.name, code, now + TTL))
    return {"status": "pending"}


def pending_nodes():
    with closing(database()) as db:
        rows = db.execute("SELECT id,name,code FROM autolink WHERE approved=0 AND expires>? ORDER BY expires",
                          (time.time(),)).fetchall()
    return {"requests": [dict(row) for row in rows]}


def approve_node(node_id: str, *, code=None):
    now = time.time()
    with closing(database()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT * FROM autolink WHERE id=? AND approved>=0 AND expires>?", (node_id, now)).fetchone()
        if not row:
            raise HTTPException(404, "La solicitud ha caducado.")
        if not row["approved"]:
            if code is not None and not secrets.compare_digest(row["code"], code):
                raise HTTPException(403, "El código no coincide.")
            db.execute("UPDATE autolink SET approved=1,code='' WHERE id=?", (node_id,))
            db.execute("""INSERT INTO nodes(id,name,role,capabilities,last_seen,status,metadata)
                          VALUES(?,?,'junior','[]',?,'offline','{"platform":"Android","autolink":true}')""",
                       (node_id, row["name"], now))
    return {"ok": True}


def revoke_node(node_id: str):
    with closing(database()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("UPDATE autolink SET approved=-1,code='' WHERE id=? AND approved=1", (node_id,))
        if not row.rowcount:
            raise HTTPException(404, "Vinculación desconocida.")
        if sentinel.enabled() and db.execute("SELECT 1 FROM sentinel_identities WHERE node=?", (node_id,)).fetchone():
            sentinel.isolate(db, node_id, "revoked", "autolink_operator")
        else:
            db.execute("UPDATE nodes SET status='offline' WHERE id=?", (node_id,))
    return {"ok": True}
